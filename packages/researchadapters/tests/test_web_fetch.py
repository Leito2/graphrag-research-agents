import httpx
import pytest

from researchadapters.web_fetch import HttpPageFetcher
from researchcore.ports import NotExtractable, Page

ARTICLE = """<html><head><title>Graph databases explained</title></head><body>
<nav><a href="/">Home</a></nav>
<article><h1>Graph databases explained</h1>
<p>A graph database stores nodes and relationships as first-class citizens, so traversals follow pointers
instead of computing joins at query time.</p>
<p>Property graphs attach key-value properties to both nodes and relationships, which makes them a natural
fit for modelling linked notes, citations and concepts.</p>
<p>Query languages such as Cypher describe the pattern to match, and the engine finds every subgraph that
satisfies it, usually starting from an index lookup on a label and a property.</p>
</article><footer>Copyright</footer></body></html>"""


def web(pages: dict[str, httpx.Response | Exception], **options):
    """A fetcher over a fake web: `pages` maps a full URL to a response or an error; no entry gives 404."""
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        answer = pages.get(str(request.url), httpx.Response(404))
        if isinstance(answer, Exception):
            raise answer
        return answer

    options.setdefault("resolve", lambda host: ["93.184.216.34"])  # a public address
    fetcher = HttpPageFetcher(transport=httpx.MockTransport(handler), **options)
    fetcher.seen = seen
    return fetcher


def html(body: str = ARTICLE, content_type: str = "text/html; charset=utf-8") -> httpx.Response:
    return httpx.Response(200, text=body, headers={"content-type": content_type})


def test_req_59_html_is_extracted_with_its_title_and_the_final_url():
    page = web({"https://a.test/x": html()}).fetch("https://a.test/x")
    assert page.url == "https://a.test/x" and page.title == "Graph databases explained"
    assert "nodes and relationships as first-class citizens" in page.text
    assert "Copyright" not in page.text


def test_req_59_text_plain_passes_through_without_a_title():
    plain = httpx.Response(200, text="just some notes", headers={"content-type": "text/plain"})
    assert web({"https://a.test/n.txt": plain}).fetch("https://a.test/n.txt") == Page(
        "https://a.test/n.txt", "", "just some notes")


def test_req_59_a_redirect_is_followed_and_the_final_url_is_returned():
    redirect = httpx.Response(301, headers={"location": "https://b.test/final"})
    page = web({"https://a.test/old": redirect, "https://b.test/final": html()}).fetch("https://a.test/old")
    assert page.url == "https://b.test/final"


def test_req_59_the_user_agent_is_sent_on_the_page_and_on_robots():
    fetcher = web({"https://a.test/x": html()}, user_agent="agent-test/9")
    fetcher.fetch("https://a.test/x")
    assert {request.headers["user-agent"] for request in fetcher.seen} == {"agent-test/9"}


def test_req_59_only_http_and_https_urls_are_fetched():
    fetcher = web({})
    for url in ("ftp://a.test/f", "file:///etc/passwd", "javascript:alert(1)"):
        with pytest.raises(NotExtractable, match="unsupported scheme"):
            fetcher.fetch(url)
    assert fetcher.seen == []


def test_req_61_a_url_without_a_host_is_not_extractable_and_requests_nothing():
    fetcher = web({})
    for url in ("https:///robots-less", "http:/a.test/x", "https://"):
        with pytest.raises(NotExtractable, match="invalid url"):
            fetcher.fetch(url)
    assert fetcher.seen == []


def test_req_59_robots_txt_that_disallows_blocks_the_page_without_requesting_it():
    robots = httpx.Response(200, text="User-agent: *\nDisallow: /private/")
    fetcher = web({"https://a.test/robots.txt": robots, "https://a.test/private/x": html(),
                   "https://a.test/open": html()})
    with pytest.raises(NotExtractable, match="robots.txt disallows"):
        fetcher.fetch("https://a.test/private/x")
    assert fetcher.fetch("https://a.test/open").title
    assert "https://a.test/private/x" not in [str(request.url) for request in fetcher.seen]


@pytest.mark.parametrize("robots", [httpx.Response(404), httpx.Response(403), httpx.Response(500),
                                    httpx.ConnectError("down")])
def test_req_59_a_missing_or_unreachable_robots_txt_allows_everything(robots):
    assert web({"https://a.test/robots.txt": robots, "https://a.test/x": html()}).fetch("https://a.test/x")


def test_req_59_robots_txt_is_read_once_per_host():
    fetcher = web({"https://a.test/robots.txt": httpx.Response(404), "https://a.test/1": html(),
                   "https://a.test/2": html(), "https://b.test/1": html()})
    for url in ("https://a.test/1", "https://a.test/2", "https://b.test/1"):
        fetcher.fetch(url)
    robots = [str(request.url) for request in fetcher.seen if request.url.path == "/robots.txt"]
    assert robots == ["https://a.test/robots.txt", "https://b.test/robots.txt"]


def test_req_62_a_timeout_and_a_transport_error_are_not_extractable_with_their_reason():
    fetcher = web({"https://a.test/slow": httpx.ReadTimeout("slow"),
                   "https://a.test/down": httpx.ConnectError("x")})
    with pytest.raises(NotExtractable, match="^timeout$"):
        fetcher.fetch("https://a.test/slow")
    with pytest.raises(NotExtractable, match="^unreachable$"):
        fetcher.fetch("https://a.test/down")


def test_req_62_a_non_200_status_is_not_extractable_with_the_code():
    with pytest.raises(NotExtractable, match="^HTTP 503$"):
        web({"https://a.test/x": httpx.Response(503)}).fetch("https://a.test/x")


def test_req_62_a_content_type_other_than_html_or_text_is_not_extractable():
    pdf = httpx.Response(200, content=b"%PDF-1.7", headers={"content-type": "application/pdf"})
    with pytest.raises(NotExtractable, match="unsupported content type"):
        web({"https://a.test/f.pdf": pdf}).fetch("https://a.test/f.pdf")


@pytest.mark.parametrize("body", ["<html><body><script>render()</script></body></html>", "", "<html></html>"])
def test_req_62_a_page_without_readable_text_is_not_extractable(body):
    with pytest.raises(NotExtractable, match="no extractable text"):
        web({"https://a.test/x": html(body)}).fetch("https://a.test/x")


@pytest.mark.parametrize(
    "url", ["http://localhost:7474/", "http://127.0.0.1:8080/v1/models", "http://[::1]/", "http://10.0.0.5/x"]
)
def test_req_09_local_and_private_addresses_are_never_fetched(url):
    fetcher = web({url: html()}, resolve=lambda host: [host.strip("[]") if host[0].isdigit() or ":" in host
                                                        else "127.0.0.1"])
    with pytest.raises(NotExtractable, match="private address"):
        fetcher.fetch(url)
    assert fetcher.seen == []


def test_req_09_a_redirect_to_a_private_address_is_not_followed():
    redirect = httpx.Response(302, headers={"location": "http://internal.test/admin"})
    ips = {"a.test": ["93.184.216.34"], "internal.test": ["192.168.1.10"]}
    pages = {"https://a.test/x": redirect, "http://internal.test/admin": html()}
    fetcher = web(pages, resolve=ips.__getitem__)
    with pytest.raises(NotExtractable, match="private address"):
        fetcher.fetch("https://a.test/x")
    assert "internal.test" not in [r.url.host for r in fetcher.seen]


def test_req_09_a_host_that_does_not_resolve_is_unreachable():
    def fail(host):
        raise OSError("no such host")

    with pytest.raises(NotExtractable, match="unreachable"):
        web({}, resolve=fail).fetch("https://nowhere.test/")


def test_local_addresses_can_be_allowed_for_a_local_test_server():
    page = web({"http://127.0.0.1:9/x": html()}, resolve=lambda h: ["127.0.0.1"], allow_private=True)
    assert page.fetch("http://127.0.0.1:9/x").title == "Graph databases explained"


def test_req_59_a_body_past_the_byte_cap_is_not_extractable_and_is_not_read_to_the_end():
    read = []

    def body():
        for n in range(10):
            read.append(n)
            yield b"x" * 50

    big = httpx.Response(200, content=body(), headers={"content-type": "text/plain"})
    with pytest.raises(NotExtractable, match="^too large$"):
        web({"https://a.test/big": big}, max_bytes=120).fetch("https://a.test/big")
    assert len(read) < 10


def test_req_59_a_page_that_drips_past_the_total_deadline_is_a_timeout_even_if_each_read_is_fast():
    now = [0.0]

    def body():
        for _ in range(100):
            now[0] += 4.0  # each chunk arrives in time for the per-read timeout, the page never ends
            yield b"x"

    drip = httpx.Response(200, content=body(), headers={"content-type": "text/plain"})
    fetcher = web({"https://a.test/drip": drip}, timeout=10.0, clock=lambda: now[0])
    with pytest.raises(NotExtractable, match="^timeout$"):
        fetcher.fetch("https://a.test/drip")
    assert now[0] < 100.0


def test_req_59_a_redirect_to_a_page_that_robots_txt_disallows_is_not_requested():
    redirect = httpx.Response(302, headers={"location": "https://b.test/private/x"})
    robots = httpx.Response(200, text="User-agent: *\nDisallow: /private/")
    fetcher = web({"https://a.test/x": redirect, "https://b.test/robots.txt": robots,
                   "https://b.test/private/x": html()})
    with pytest.raises(NotExtractable, match="robots.txt disallows"):
        fetcher.fetch("https://a.test/x")
    assert "https://b.test/private/x" not in [str(request.url) for request in fetcher.seen]


def test_req_59_more_than_five_redirects_are_not_extractable():
    loop = httpx.Response(302, headers={"location": "https://a.test/loop"})
    fetcher = web({"https://a.test/loop": loop})
    with pytest.raises(NotExtractable, match="^too many redirects$"):
        fetcher.fetch("https://a.test/loop")
    assert len([r for r in fetcher.seen if r.url.path == "/loop"]) == 6
