import hashlib
import json

import pytest

from researchcore.answering import Claim
from researchcore.indexing import EmbeddedChunk
from researchcore.llm import CloudPolicy, VaultAwareLLM
from researchcore.ports import Completion, LLMOutputError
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


class Setup:
    """An index holding some chunks, a scripted judge and the auditor over them."""

    def __init__(self, *replies, chunks=()):
        self.vectors = FakeVectorStore()
        self.vectors.upsert(list(chunks))
        self.query = FakeGraphQuery(FakeGraphStore(), self.vectors)
        self.llm = ScriptedLLM(*replies)
        self.auditor = FactAuditor(self.query, VaultAwareLLM(self.llm, CloudPolicy(consent=True)), "judge")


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
