"""PageFetcher over httpx and trafilatura (ADR-032, ADR-033): text/html and text/plain only, robots.txt kept.

A page that cannot be fetched or read raises `NotExtractable` with a short reason. The adapter does not cut
the text. Search results are untrusted, so a URL or redirect to a loopback, private, link-local or reserved
address is refused: it could read the local Neo4j, the gateway or the LAN (SSRF).
"""
import ipaddress
import socket
from collections.abc import Callable
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

import httpx
import trafilatura

from researchcore.ports import NotExtractable, Page


class HttpPageFetcher:
    def __init__(self, timeout: float = 10.0, transport: httpx.BaseTransport | None = None,
                 user_agent: str = "graphrag-research-agents/0.1",
                 resolve: Callable[[str], list[str]] | None = None, allow_private: bool = False):
        """`allow_private` is for a local test server only; `resolve` maps a host to its IP addresses."""
        self._user_agent, self._resolve, self._allow_private = user_agent, resolve or _resolve, allow_private
        self._client = httpx.Client(timeout=timeout, transport=transport, follow_redirects=True,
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
                response = self._client.get(f"{origin}/robots.txt")
                if response.status_code == 200:
                    lines = response.text.splitlines()
            except httpx.HTTPError:
                pass
            rules.parse(lines)
            self._robots[origin] = rules
        return self._robots[origin].can_fetch(self._user_agent, url)

    def fetch(self, url: str) -> Page:
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https"):
            raise NotExtractable("unsupported scheme")
        if not parts.hostname:  # search results are untrusted: `https:///x` would reach httpx without a host
            raise NotExtractable("invalid url")
        if not self._allowed(url):
            raise NotExtractable("robots.txt disallows")
        try:
            response = self._client.get(url)
        except httpx.TimeoutException as error:
            raise NotExtractable("timeout") from error
        except httpx.HTTPError as error:
            raise NotExtractable("unreachable") from error
        if response.status_code != 200:
            raise NotExtractable(f"HTTP {response.status_code}")
        kind = response.headers.get("content-type", "").split(";")[0].strip().lower()
        if kind == "text/plain":
            text, title = response.text, ""
        elif kind == "text/html":
            text = trafilatura.extract(response.text, include_comments=False, include_tables=True)
            metadata = trafilatura.extract_metadata(response.text)
            title = (metadata.title if metadata else None) or ""
        else:
            raise NotExtractable("unsupported content type")
        if not text or not text.strip():
            raise NotExtractable("no extractable text")
        return Page(url=str(response.url), title=title, text=text)


def _resolve(host: str) -> list[str]:
    return [info[4][0] for info in socket.getaddrinfo(host, None)]
