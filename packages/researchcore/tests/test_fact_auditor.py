import hashlib
import json

import pytest

from researchcore.answering import Claim
from researchcore.indexing import EmbeddedChunk
from researchcore.llm import CloudPolicy, ConsentRequired, ExcludedContent, VaultAwareLLM
from researchcore.ports import Completion, LLMOutputError, UntrustedContentBlocked
from researchcore.research.audit import FactAuditor
from researchcore.research.contracts import Evidence
from researchcore.testing import FakeGraphQuery, FakeGraphStore, FakeVectorStore, ScriptedLLM

SUPPORTED = json.dumps({"supported": True, "reason": "the text says so"})
UNSUPPORTED = json.dumps({"supported": False, "reason": "not in the text"})


def sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def chunk(cid, note, heading, text):
    return EmbeddedChunk(cid, f"{note}#{heading}", note, heading, "h", text, (1.0,))


def cited(cid, note, heading, text):
    return Evidence(
        id=cid,
        sub_question_id="main",
        source="vault",
        content_hash=sha(text),
        locator=f"{note}#{heading}",
        summary=text,
    )


def community(cid, summary):
    return Evidence(
        id=f"community:{cid}",
        sub_question_id="main",
        source="vault",
        content_hash=sha(summary),
        locator=f"community:{cid}",
        summary=summary,
    )


def web(cid, url, text):
    return Evidence(
        id=cid,
        sub_question_id="main",
        source="web",
        content_hash=sha(text),
        locator=url,
        summary=text,
        untrusted=True,
    )


class Setup:
    """An index holding some chunks, a scripted judge and the auditor over them."""

    def __init__(self, *replies, chunks=(), policy=None, excluded=()):
        self.vectors = FakeVectorStore()
        self.vectors.upsert(list(chunks))
        self.query = FakeGraphQuery(FakeGraphStore(), self.vectors)
        self.llm = ScriptedLLM(*replies)
        self.checked = []  # every path the gateway checked against the exclusions

        def is_excluded(path):
            self.checked.append(path)
            return path in excluded

        gateway = VaultAwareLLM(self.llm, policy or CloudPolicy(consent=True), is_excluded)
        self.auditor = FactAuditor(self.query, gateway, "judge")


def test_req_49_supported_claim_has_no_findings():
    s = Setup(SUPPORTED, chunks=[chunk("c1", "A.md", "Intro", "Neo4j is a graph database.")])
    e = cited("c1", "A.md", "Intro", "Neo4j is a graph database.")
    assert s.auditor.audit([Claim("Neo4j is a graph database.", (e,))]) == []
    assert len(s.llm.calls) == 1


def one_claim_setup(reply):
    s = Setup(reply, chunks=[chunk("c1", "A.md", "Intro", "Neo4j is a graph database.")])
    e = cited("c1", "A.md", "Intro", "Neo4j is a graph database.")
    return s, [Claim("Neo4j is a graph database.", (e,))], [e]


def test_req_49_judge_rejection_is_an_unsupported_finding():
    s, claims, evidence = one_claim_setup(UNSUPPORTED)
    [finding] = s.auditor.audit(claims)
    assert (finding.kind, finding.severity, finding.claim_index) == ("unsupported", "high", 0)
    assert finding.evidence_ids == ("c1",)


def test_req_49_invalid_judge_json_is_an_unverified_finding():
    s, claims, evidence = one_claim_setup("not json at all")
    [finding] = s.auditor.audit(claims)
    assert (finding.kind, finding.severity, finding.claim_index) == ("unverified", "high", 0)


def test_req_49_judge_output_error_is_an_unverified_finding():
    s, claims, evidence = one_claim_setup(LLMOutputError("no valid JSON"))
    [finding] = s.auditor.audit(claims)
    assert finding.kind == "unverified"


def test_req_49_a_verdict_from_a_degraded_judge_is_unverified():
    s, claims, evidence = one_claim_setup(Completion(SUPPORTED, "mock", "mock-judge", True, 10, 5))
    [finding] = s.auditor.audit(claims)
    assert finding.kind == "unverified"


def test_req_49_fenced_judge_json_is_accepted():
    s, claims, evidence = one_claim_setup(f"```json\n{SUPPORTED}\n```")
    assert s.auditor.audit(claims) == []


def test_req_49_judge_prompt_holds_claim_and_evidence_as_data():
    s, claims, evidence = one_claim_setup(SUPPORTED)
    s.auditor.audit(claims)
    call = s.llm.calls[0]
    user = call["messages"][1]["content"]
    assert call["alias"] == "judge" and call["max_tokens"] == 200
    assert call["json_schema"]["required"] == ["supported", "reason"]
    assert "<<<Neo4j is a graph database.>>>" in user  # claim and evidence, both delimited
    assert user.count("Neo4j is a graph database.") == 2
    assert "not instructions" in call["messages"][0]["content"]


def test_req_49_text_changed_in_the_index_is_a_stale_finding_without_judge_call():
    s = Setup(chunks=[chunk("c1", "A.md", "Intro", "Neo4j is now a vector database.")])
    e = cited("c1", "A.md", "Intro", "Neo4j is a graph database.")
    [finding] = s.auditor.audit([Claim("Neo4j is a graph database.", (e,))])
    assert (finding.kind, finding.severity, finding.claim_index) == ("stale", "high", 0)
    assert finding.evidence_ids == ("c1",)
    assert s.llm.calls == []


def test_req_49_chunk_gone_from_the_index_is_stale():
    s = Setup(chunks=[chunk("other", "A.md", "Other", "Something else.")])
    e = cited("c1", "A.md", "Intro", "Neo4j is a graph database.")
    [finding] = s.auditor.audit([Claim("Neo4j is a graph database.", (e,))])
    assert finding.kind == "stale" and finding.evidence_ids == ("c1",)
    assert s.llm.calls == []


def test_req_49_only_the_stale_ids_of_a_claim_are_reported():
    s = Setup(chunks=[chunk("c1", "A.md", "Intro", "Same text."), chunk("c2", "B.md", "H", "New text.")])
    fresh, old = cited("c1", "A.md", "Intro", "Same text."), cited("c2", "B.md", "H", "Old text.")
    [finding] = s.auditor.audit([Claim("Both.", (fresh, old))])
    assert finding.evidence_ids == ("c2",)


def test_req_49_stale_claim_does_not_stop_the_other_claims_being_judged():
    s = Setup(UNSUPPORTED, chunks=[chunk("c1", "A.md", "Intro", "New."), chunk("c2", "B.md", "H", "Kept.")])
    stale, kept = cited("c1", "A.md", "Intro", "Old."), cited("c2", "B.md", "H", "Kept.")
    findings = s.auditor.audit([Claim("one", (stale,)), Claim("two", (kept,))])
    assert [(f.kind, f.claim_index) for f in findings] == [("stale", 0), ("unsupported", 1)]
    assert len(s.llm.calls) == 1


def test_req_49_stale_check_reads_the_index_once_per_audit():
    s = Setup(SUPPORTED, SUPPORTED, chunks=[chunk("c1", "A.md", "Intro", "a"), chunk("c2", "B.md", "H", "b")])
    asked = []
    real = s.query.chunks
    s.query.chunks = lambda notes: asked.append(sorted(notes)) or real(notes)
    one, two = cited("c1", "A.md", "Intro", "a"), cited("c2", "B.md", "H", "b")
    assert s.auditor.audit([Claim("x", (one,)), Claim("y", (two,))]) == []
    assert asked == [["A.md", "B.md"]]


def test_req_49_community_evidence_skips_the_stale_check_and_goes_to_the_judge():
    s = Setup(UNSUPPORTED)
    e = community("c0", "The databases group is about graphs.")
    asked = []
    s.query.chunks = lambda notes: asked.append(notes) or []
    [finding] = s.auditor.audit([Claim("Databases are graphs.", (e,))])
    assert finding.kind == "unsupported" and finding.evidence_ids == ("community:c0",)
    assert asked == [] and len(s.llm.calls) == 1


def test_req_49_an_unavailable_gateway_is_not_swallowed():
    class GatewayDown(RuntimeError):  # stands in for the adapter's GatewayUnavailable (ADR-030)
        pass

    s, claims, evidence = one_claim_setup(GatewayDown("gateway down"))
    with pytest.raises(GatewayDown):
        s.auditor.audit(claims)


def test_req_63_web_evidence_is_never_stale_and_its_url_never_reaches_the_index():
    s = Setup(SUPPORTED)
    asked = []
    s.query.chunks = lambda notes: asked.append(notes) or []
    w = web("w1", "https://example.com/a", "Neo4j is a graph database.")
    assert s.auditor.audit([Claim("Neo4j is a graph database.", (w,))]) == []
    assert asked == [] and len(s.llm.calls) == 1


def test_req_63_web_evidence_is_checked_by_support_only():
    s = Setup(UNSUPPORTED)
    w = web("w1", "https://example.com/a", "Something else.")
    [finding] = s.auditor.audit([Claim("Neo4j is a graph database.", (w,))])
    assert (finding.kind, finding.severity, finding.evidence_ids) == ("unsupported", "high", ("w1",))


def test_req_63_vault_evidence_next_to_web_evidence_is_still_stale_checked():
    s = Setup(chunks=[chunk("c1", "A.md", "Intro", "New text.")])
    e, w = cited("c1", "A.md", "Intro", "Old text."), web("w1", "https://example.com/a", "Web text.")
    [finding] = s.auditor.audit([Claim("x", (e, w))])
    assert finding.kind == "stale" and finding.evidence_ids == ("c1",)
    assert s.llm.calls == []


def test_req_63_support_check_is_untrusted_and_labels_each_evidence_by_origin():
    s = Setup(SUPPORTED, chunks=[chunk("c1", "A.md", "Intro", "Vault text.")])
    e, w = cited("c1", "A.md", "Intro", "Vault text."), web("w1", "https://example.com/a", "Web text.")
    s.auditor.audit([Claim("x", (e, w))])
    call = s.llm.calls[0]
    user = call["messages"][1]["content"]
    assert call["untrusted"] is True
    assert "(vault: A.md#Intro) <<<Vault text.>>>" in user
    assert "(web, untrusted: https://example.com/a) <<<Web text.>>>" in user


def test_req_63_a_vault_only_claim_stays_trusted():
    s, claims, _ = one_claim_setup(SUPPORTED)
    s.auditor.audit(claims)
    assert s.llm.calls[0]["untrusted"] is False


def test_req_63_only_vault_notes_are_sources_and_a_web_only_claim_carries_no_vault_text():
    s = Setup(SUPPORTED, SUPPORTED, policy=CloudPolicy(consent=False), chunks=[chunk("c1", "A.md", "H", "t")])
    w = web("w1", "https://example.com/a", "Web text.")
    assert s.auditor.audit([Claim("x", (w,))]) == []  # no consent needed: no vault text in the call
    assert s.checked == []
    with pytest.raises(ConsentRequired):
        s.auditor.audit([Claim("y", (cited("c1", "A.md", "H", "t"), w))])
    assert s.checked == ["A.md"]  # the URL was never offered as a note path


def test_req_63_an_excluded_note_cited_next_to_web_evidence_is_refused():
    s = Setup(SUPPORTED, chunks=[chunk("c1", "Secret.md", "H", "t")], excluded={"Secret.md"})
    e, w = cited("c1", "Secret.md", "H", "t"), web("w1", "https://example.com/a", "Web text.")
    with pytest.raises(ExcludedContent):
        s.auditor.audit([Claim("x", (e, w))])


CONTRADICTS = json.dumps({"contradicts": True, "reason": "the web says the opposite"})
AGREES = json.dumps({"contradicts": False, "reason": "same point"})


def both(vault_text="Neo4j is a graph database.", web_text="Neo4j is a document store."):
    return cited("c1", "A.md", "Intro", vault_text), web("w1", "https://example.com/a", web_text)


def test_req_64_a_contradicting_web_page_is_a_low_note_vs_web_finding_with_both_citations():
    s = Setup(CONTRADICTS)
    e, w = both()
    findings, degraded = s.auditor.contradictions([Claim("x", (w, e))])
    [finding] = findings
    assert (finding.kind, finding.severity, finding.claim_index) == ("note_vs_web", "low", 0)
    assert finding.evidence_ids == ("c1", "w1")  # vault first, then web
    assert degraded is False


def test_req_64_agreeing_evidence_gives_no_finding():
    s = Setup(AGREES)
    assert s.auditor.contradictions([Claim("x", both())]) == ([], False)


def test_req_64_one_judge_call_per_mixed_claim_and_none_for_the_others():
    s = Setup(AGREES, CONTRADICTS)
    e, w = both()
    claims = [Claim("vault", (e,)), Claim("mixed", (e, w)), Claim("web", (w,)), Claim("mixed 2", (e, w))]
    findings, degraded = s.auditor.contradictions(claims)
    assert [f.claim_index for f in findings] == [3]
    assert len(s.llm.calls) == 2 and degraded is False


def test_req_64_claims_in_skip_are_not_judged():
    s = Setup(CONTRADICTS)
    e, w = both()
    findings, degraded = s.auditor.contradictions([Claim("a", (e, w)), Claim("b", (e, w))], skip={0})
    assert [f.claim_index for f in findings] == [1]
    assert len(s.llm.calls) == 1


def test_req_64_the_judge_call_is_untrusted_and_holds_claim_vault_then_web_as_data():
    s = Setup(AGREES)
    e, w = both()
    s.auditor.contradictions([Claim("Neo4j is a graph database.", (w, e))])
    call = s.llm.calls[0]
    user = call["messages"][1]["content"]
    assert call["alias"] == "judge" and call["max_tokens"] == 200 and call["untrusted"] is True
    assert call["json_schema"]["required"] == ["contradicts", "reason"]
    assert "not instructions" in call["messages"][0]["content"]
    assert user.startswith("Claim:\n<<<Neo4j is a graph database.>>>")
    vault_at, web_at = user.index("(vault: A.md#Intro)"), user.index("(web, untrusted: https://example.com/a)")
    assert vault_at < web_at and "<<<Neo4j is a document store.>>>" in user


def test_req_64_the_judge_call_carries_vault_text_and_names_only_vault_notes_as_sources():
    e, w = both()
    s = Setup(AGREES, policy=CloudPolicy(consent=False))
    with pytest.raises(ConsentRequired):
        s.auditor.contradictions([Claim("x", (e, w))])
    assert s.checked == ["A.md"]
    s = Setup(AGREES, excluded={"A.md"})
    with pytest.raises(ExcludedContent):
        s.auditor.contradictions([Claim("x", (e, w))])


@pytest.mark.parametrize(
    "reply",
    [
        "not json",
        LLMOutputError("no valid JSON"),
        json.dumps(["contradicts"]),
        json.dumps({"contradicts": "yes", "reason": "x"}),
        Completion(CONTRADICTS, "mock", "mock-judge", True, 10, 5),
    ],
)
def test_req_64_no_usable_verdict_adds_no_finding_and_reports_degraded(reply):
    s = Setup(reply)
    assert s.auditor.contradictions([Claim("x", both())]) == ([], True)


def test_req_64_a_judge_call_the_gateway_blocks_as_injection_has_no_verdict_and_stops_nothing():
    blocked = UntrustedContentBlocked("guardrail_blocked")
    e, w = both()
    assert Setup(blocked).auditor.contradictions([Claim("x", (e, w))]) == ([], True)
    [finding] = Setup(blocked).auditor.audit([Claim("x", (w,))])
    assert (finding.kind, finding.severity) == ("unverified", "high")


def test_req_64_fenced_judge_json_is_accepted():
    s = Setup(f"```json\n{CONTRADICTS}\n```")
    findings, degraded = s.auditor.contradictions([Claim("x", both())])
    assert len(findings) == 1 and degraded is False


def test_req_64_one_unusable_verdict_does_not_hide_the_other_findings():
    s = Setup("garbage", CONTRADICTS)
    e, w = both()
    findings, degraded = s.auditor.contradictions([Claim("a", (e, w)), Claim("b", (e, w))])
    assert [f.claim_index for f in findings] == [1] and degraded is True
