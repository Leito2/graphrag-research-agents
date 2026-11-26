import httpx
import pytest

from researchadapters.searxng import SearxngSearch
from researchcore.ports import SearchResult, SearchUnavailable


class Clock:
    """Fake time: `sleep` only advances it and records the pause."""

    def __init__(self):
        self.now, self.sleeps = 100.0, []

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


def searxng(handler, clock=None, **options):
    clock = clock or Clock()
    return SearxngSearch("http://searx.test/", transport=httpx.MockTransport(handler), sleep=clock.sleep,
                         clock=lambda: clock.now, **options)


def answer(payload):
    def handler(request: httpx.Request) -> httpx.Response:
        handler.requests.append(request)
        return httpx.Response(200, json=payload)
    handler.requests = []
    return handler


def test_req_59_the_query_goes_as_q_with_json_format():
    handler = answer({"results": []})
    searxng(handler).search("graph rag")
    request = handler.requests[0]
    assert request.method == "GET" and request.url.path == "/search"
    assert dict(request.url.params) == {"q": "graph rag", "format": "json"}


def test_req_59_results_use_content_as_snippet_and_skip_entries_without_url():
    handler = answer({"results": [
        {"url": "https://a.test/x", "title": "A", "content": "about a"},
        {"title": "no url", "content": "dropped"},
        {"url": "", "title": "empty url"},
        {"url": "https://b.test/y", "title": "B"},
    ]})
    found = searxng(handler).search("q")
    assert found.results == [SearchResult("https://a.test/x", "A", "about a"),
                             SearchResult("https://b.test/y", "B", "")]
    assert found.unresponsive == []


def test_req_59_results_without_an_absolute_http_url_are_skipped():
    handler = answer({"results": [
        {"url": "/go/v1/AaIu", "title": "engine redirect"},
        {"url": "https:///x", "title": "no host"},
        {"url": "ftp://a.test/f", "title": "ftp"},
        {"url": "http://c.test/z", "title": "C"},
    ]})
    assert searxng(handler).search("q").results == [SearchResult("http://c.test/z", "C", "")]


def test_req_06_unresponsive_engines_keep_names_only_without_duplicates_in_order():
    handler = answer({"results": [], "unresponsive_engines": [
        ["brave", "HTTP error"], ["bing", "timeout"], ["brave", "CAPTCHA"]]})
    assert searxng(handler).search("q").unresponsive == ["brave", "bing"]


def test_req_59_the_second_query_sleeps_the_remainder_of_the_interval_and_the_first_does_not():
    clock = Clock()
    search = searxng(answer({"results": []}), clock, min_interval=1.0)
    search.search("one")
    assert clock.sleeps == []
    clock.now += 0.25
    search.search("two")
    assert clock.sleeps == [pytest.approx(0.75)]
    clock.now += 5
    search.search("three")
    assert len(clock.sleeps) == 1


@pytest.mark.parametrize("status", [429, 403, 500])
def test_req_62_an_unsuccessful_status_raises_search_unavailable_with_the_code(status):
    search = searxng(lambda request: httpx.Response(status))
    with pytest.raises(SearchUnavailable, match=str(status)) as caught:
        search.search("secret question")
    assert "secret question" not in str(caught.value)


def test_req_62_invalid_json_raises_search_unavailable():
    search = searxng(lambda request: httpx.Response(200, text="<html>not json</html>"))
    with pytest.raises(SearchUnavailable, match="invalid JSON"):
        search.search("q")


@pytest.mark.parametrize("error", [httpx.ConnectError("refused"), httpx.ReadTimeout("slow")])
def test_req_62_transport_errors_and_timeouts_raise_search_unavailable_with_the_error_class(error):
    def handler(request):
        raise error
    with pytest.raises(SearchUnavailable, match=type(error).__name__):
        searxng(handler).search("q")
