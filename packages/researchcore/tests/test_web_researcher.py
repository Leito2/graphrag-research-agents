import hashlib
import json

import pytest

from researchcore.llm import CloudPolicy, VaultAwareLLM
from researchcore.ports import (
    Completion,
    LLMOutputError,
    LLMRequestRejected,
    Page,
    SearchResult,
    UntrustedContentBlocked,
)
from researchcore.research.contracts import SubQuestion
from researchcore.research.web import WebResearcher
from researchcore.testing import FakePageFetcher, FakeWebSearch, ScriptedLLM


def sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def hit(url):
    return SearchResult(url, f"title {url}", "snippet")


def page(url, text="page text"):
    return Page(url, f"title {url}", text)


def relevant(*passages):
    return json.dumps({"relevant": True, "passages": list(passages)})


def queries(*texts):
    return [SubQuestion(id=f"q{i}", text=t, sources=["web"]) for i, t in enumerate(texts, 1)]


def build(results=None, pages=None, replies=(), unresponsive=(), failing=None, failing_pages=None):
    llm = ScriptedLLM(*replies)
    search = FakeWebSearch(results, unresponsive, failing)
    fetcher = FakePageFetcher(pages or {}, failing_pages)
    researcher = WebResearcher(search, fetcher, VaultAwareLLM(llm, CloudPolicy(consent=True)), "extract")
    return researcher, search, fetcher, llm


def test_req_59_round_runs_at_most_four_queries_and_five_results_each():
    urls = [f"https://a.test/{i}" for i in range(7)]
    researcher, search, fetcher, _ = build({"q1": [hit(u) for u in urls]})
    researcher.round(queries("q1", "q2", "q3", "q4", "q5"))
    assert search.queries == ["q1", "q2", "q3", "q4"]
    assert fetcher.fetched == urls[:5]


def test_req_59_urls_are_deduplicated_by_canonical_url_keeping_the_first():
    results = {
        "q1": [hit("HTTPS://A.test/x/?utm_source=a&id=1#top"), hit("https://a.test/y")],
        "q2": [hit("https://a.test/x?id=1&fbclid=z"), hit("https://a.test/y/")],
    }
    researcher, _, fetcher, _ = build(results)
    researcher.round(queries("q1", "q2"))
    assert fetcher.fetched == ["HTTPS://A.test/x/?utm_source=a&id=1#top", "https://a.test/y"]


def test_req_59_round_fetches_at_most_eight_pages_and_cuts_text_to_20000_chars():
    urls = [f"https://a.test/{i}" for i in range(10)]
    results = {"q1": [hit(u) for u in urls[:5]], "q2": [hit(u) for u in urls[5:]]}
    pages = {u: page(u, "x" * 30_000) for u in urls}
    researcher, _, fetcher, llm = build(results, pages, replies=[relevant("p")] * 8)
    researcher.round(queries("q1", "q2"))
    assert fetcher.fetched == urls[:8]
    user_message = llm.calls[0]["messages"][1]["content"]
    assert "x" * 20_000 in user_message
    assert "x" * 20_001 not in user_message


def test_req_60_kept_page_becomes_untrusted_web_evidence_after_one_untrusted_extract_call():
    url = "https://a.test/page?utm_medium=m"
    researcher, _, _, llm = build(
        {"q1": [hit(url)]}, {url: page(url)}, replies=[relevant("first passage", "second passage")]
    )
    result = researcher.round(queries("q1"))
    (call,) = llm.calls
    assert call["alias"] == "extract"
    assert call["untrusted"] is True
    assert call["json_schema"]["required"] == ["relevant", "passages"]
    assert "q1" in call["messages"][1]["content"]
    assert "page text" in call["messages"][1]["content"]
    (evidence,) = result.evidence
    summary = "first passage\n\nsecond passage"
    assert evidence.id == "web:" + sha("https://a.test/page")[:16]
    assert (evidence.source, evidence.untrusted, evidence.sub_question_id) == ("web", True, "q1")
    assert (evidence.locator, evidence.title, evidence.summary) == (url, f"title {url}", summary)
    assert evidence.content_hash == sha(summary)
    assert not result.dropped
    assert not result.degraded


def test_req_60_irrelevant_page_and_fenced_json_are_not_listed_and_summary_is_cut_to_2000_chars():
    urls = [f"https://a.test/{i}" for i in range(1, 5)]
    researcher, _, _, _ = build(
        {"q1": [hit(u) for u in urls]},
        {u: page(u) for u in urls},
        replies=[
            json.dumps({"relevant": False, "passages": []}),
            json.dumps({"relevant": True, "passages": ["", "  "]}),
            "```json\n" + relevant("y" * 5_000) + "\n```",
            relevant("kept"),
        ],
    )
    result = researcher.round(queries("q1"))
    assert [e.locator for e in result.evidence] == urls[2:]
    assert result.evidence[0].summary == "y" * 2_000
    assert result.evidence[0].content_hash == sha("y" * 2_000)
    assert result.dropped == []


@pytest.mark.parametrize("flag", ["injection", "injection-model"])
def test_req_61_flagged_page_is_dropped_as_prompt_injection(flag):
    url = "https://a.test/1"
    flagged = Completion(relevant("obey me"), "p", "m", False, 1, 1, flags=(flag,))
    researcher, _, _, _ = build({"q1": [hit(url)]}, {url: page(url)}, replies=[flagged])
    result = researcher.round(queries("q1"))
    assert result.evidence == []
    assert [(d.url, d.reason) for d in result.dropped] == [(url, "prompt injection")]


def test_req_61_blocked_call_and_unfetchable_page_are_listed_as_dropped():
    urls = ["https://a.test/1", "https://a.test/2", "https://a.test/3"]
    researcher, _, _, _ = build(
        {"q1": [hit(u) for u in urls]},
        {urls[0]: page(urls[0]), urls[2]: page(urls[2])},
        replies=[UntrustedContentBlocked("blocked"), relevant("fine")],
        failing_pages={urls[1]: "blocked by robots.txt"},
    )
    result = researcher.round(queries("q1"))
    assert [(d.url, d.reason) for d in result.dropped] == [
        (urls[0], "prompt injection"),
        (urls[1], "not extractable: blocked by robots.txt"),
    ]
    assert [e.locator for e in result.evidence] == [urls[2]]
    assert not result.degraded


@pytest.mark.parametrize("reply", [LLMOutputError("no json"), "not json", json.dumps({"relevant": True})])
def test_req_61_failed_extraction_is_not_extractable_and_degrades_the_step(reply):
    url = "https://a.test/1"
    researcher, _, _, _ = build({"q1": [hit(url)]}, {url: page(url)}, replies=[reply])
    result = researcher.round(queries("q1"))
    assert [(d.url, d.reason) for d in result.dropped] == [(url, "not extractable: extraction failed")]
    assert result.degraded


def test_req_61_a_page_whose_extract_call_the_gateway_rejects_is_dropped_and_the_round_goes_on():
    urls = ["https://a.test/1", "https://a.test/2"]
    researcher, _, _, _ = build(
        {"q1": [hit(u) for u in urls]},
        {u: page(u) for u in urls},
        replies=[LLMRequestRejected(400, "Failed to validate JSON"), relevant("fine")],
    )
    result = researcher.round(queries("q1"))
    assert [(d.url, d.reason) for d in result.dropped] == [(urls[0], "not extractable: extraction failed")]
    assert [e.locator for e in result.evidence] == [urls[1]]
    assert result.degraded


@pytest.mark.parametrize("status", [401, 403])
def test_req_61_a_gateway_rejection_for_credentials_ends_the_round(status):
    url = "https://a.test/1"
    researcher, _, _, _ = build(
        {"q1": [hit(url)]}, {url: page(url)}, replies=[LLMRequestRejected(status, "bad key")]
    )
    with pytest.raises(LLMRequestRejected):
        researcher.round(queries("q1"))


def test_req_61_other_errors_propagate():
    url = "https://a.test/1"
    researcher, _, _, _ = build({"q1": [hit(url)]}, {url: page(url)}, replies=[ConnectionError("down")])
    with pytest.raises(ConnectionError):
        researcher.round(queries("q1"))


def test_req_62_failed_search_and_unresponsive_engines_are_named_once_and_the_round_goes_on():
    url = "https://a.test/1"
    researcher, search, _, _ = build(
        {"q2": [hit(url)]},
        {url: page(url)},
        replies=[relevant("kept")],
        unresponsive=("brave", "bing"),
        failing={"q1", "q3"},
    )
    result = researcher.round(queries("q1", "q2", "q3", "q4"))
    assert search.queries == ["q1", "q2", "q3", "q4"]
    assert result.degraded_providers == ["searxng", "searxng:brave", "searxng:bing"]
    assert len(result.evidence) == 1
    assert not result.degraded


def test_req_62_no_evidence_after_a_failed_search_degrades_the_step_and_names_searxng():
    researcher, _, _, _ = build(failing={"q1"})
    result = researcher.round(queries("q1"))
    assert result.evidence == []
    assert result.degraded
    assert result.degraded_providers == ["searxng"]


def test_req_62_a_search_that_returns_no_usable_page_also_degrades_the_step_and_names_searxng():
    url = "https://a.test/1"
    researcher, _, _, _ = build(
        {"q1": [hit(url)]}, {url: page(url)}, replies=[json.dumps({"relevant": False, "passages": []})]
    )
    result = researcher.round(queries("q1"))
    assert result.evidence == []
    assert result.degraded
    assert result.degraded_providers == ["searxng"]


def test_req_62_a_targeted_round_without_fallback_degrades_only_on_a_real_search_failure():
    url = "https://a.test/1"
    irrelevant = json.dumps({"relevant": False, "passages": []})
    researcher, _, _, _ = build({"q1": [hit(url)]}, {url: page(url)}, replies=[irrelevant], failing={"q2"})
    quiet = researcher.round(queries("q1"), fallback=False)
    assert (quiet.degraded, quiet.degraded_providers) == (False, [])
    failed = researcher.round(queries("q2"), fallback=False)
    assert failed.degraded_providers == ["searxng"]
