"""PageFetcher over httpx and trafilatura (ADR-032, ADR-033): text/html and text/plain only, robots.txt kept.

A page that cannot be fetched or read raises `NotExtractable` with a short reason. The adapter does not cut
the text. Search results are untrusted, so a URL or redirect to a loopback, private, link-local or reserved
address is refused: it could read the local Neo4j, the gateway or the LAN (SSRF).
"""
import ipaddress
import socket
import time
from collections.abc import Callable
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

import httpx
import trafilatura

from researchcore.ports import NotExtractable, Page


MAX_REDIRECTS = 5


class HttpPageFetcher:
    def __init__(self, timeout: float = 10.0, transport: httpx.BaseTransport | None = None,
                 user_agent: str = "graphrag-research-agents/0.1",
                 resolve: Callable[[str], list[str]] | None = None, allow_private: bool = False,
                 max_bytes: int = 2_000_000, clock: Callable[[], float] = time.monotonic):
        """`allow_private` is for a local test server only; `resolve` maps a host to its IP addresses;
        `max_bytes` caps the body; `timeout` is also the whole-page deadline, measured by `clock`."""
        self._user_agent, self._resolve, self._allow_private = user_agent, resolve or _resolve, allow_private
        self._max_bytes, self._timeout, self._clock = max_bytes, timeout, clock
        self._client = httpx.Client(timeout=timeout, transport=transport, follow_redirects=False,
                                    max_redirects=5, headers={"User-Agent": user_agent},
                                    event_hooks={"request": [self._check_address]})
        self._robots: dict[str, RobotFileParser] = {}

    def close(self) -> None:
        self._client.close()

    def _check_address(self, request: httpx.Request) -> None:
        """Runs before every request, redirects and robots.txt included."""
        if self._allow_private:
            return
        try:
            addresses = self._resolve(request.url.host)
        except OSError as error:
            raise NotExtractable("unreachable") from error
        if not addresses or any(not ipaddress.ip_address(a.split("%")[0]).is_global for a in addresses):
            raise NotExtractable("private address")

    def _allowed(self, url: str) -> bool:
        parts = urlsplit(url)
        origin = f"{parts.scheme}://{parts.netloc}"
        if origin not in self._robots:
            rules = RobotFileParser()
            lines: list[str] = []                 # no rules (4xx, 5xx, unreachable) allows everything
            try:
                response = self._client.get(f"{origin}/robots.txt", follow_redirects=True)
                if response.status_code == 200:
                    lines = response.text.splitlines()
            except httpx.HTTPError:
                pass
            rules.parse(lines)
            self._robots[origin] = rules
        return self._robots[origin].can_fetch(self._user_agent, url)

    def _check_url(self, url: str) -> None:
        """Scheme, host and robots.txt of one hop: a redirect target gets the same checks as the first URL."""
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https"):
            raise NotExtractable("unsupported scheme")
        if not parts.hostname:  # search results are untrusted: `https:///x` would reach httpx without a host
            raise NotExtractable("invalid url")
        if not self._allowed(url):
            raise NotExtractable("robots.txt disallows")

    def fetch(self, url: str) -> Page:
        deadline = self._clock() + self._timeout
        final_url = url
        try:
            for _ in range(MAX_REDIRECTS + 1):  # redirects are followed by hand, so each hop is checked
                self._check_url(final_url)
                with self._client.stream("GET", final_url) as response:
                    if response.has_redirect_location:
                        final_url = str(response.url.join(response.headers["location"]))
                        continue
                    if response.status_code != 200:
                        raise NotExtractable(f"HTTP {response.status_code}")
                    kind = response.headers.get("content-type", "").split(";")[0].strip().lower()
                    if kind not in ("text/plain", "text/html"):
                        raise NotExtractable("unsupported content type")
                    body = self._read(response, deadline)
                    raw = body.decode(response.encoding or "utf-8", errors="replace")
                    break
            else:
                raise NotExtractable("too many redirects")
        except httpx.TimeoutException as error:
            raise NotExtractable("timeout") from error
        except httpx.HTTPError as error:
            raise NotExtractable("unreachable") from error
        if kind == "text/plain":
            text, title = raw, ""
        elif kind == "text/html":
            text = trafilatura.extract(raw, include_comments=False, include_tables=True)
            metadata = trafilatura.extract_metadata(raw)
            title = (metadata.title if metadata else None) or ""
        if not text or not text.strip():
            raise NotExtractable("no extractable text")
        return Page(url=final_url, title=title, text=text)

    def _read(self, response: httpx.Response, deadline: float) -> bytes:
        """The decoded body, read in chunks; refused past `max_bytes` or once the deadline has passed."""
        body = bytearray()
        for chunk in response.iter_bytes():
            body += chunk
            if len(body) > self._max_bytes:
                raise NotExtractable("too large")
            if self._clock() > deadline:
                raise NotExtractable("timeout")
        return bytes(body)


def _resolve(host: str) -> list[str]:
    return [info[4][0] for info in socket.getaddrinfo(host, None)]
