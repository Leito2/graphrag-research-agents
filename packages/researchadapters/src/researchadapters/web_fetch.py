"""PageFetcher over httpx and trafilatura (ADR-032, ADR-033): text/html and text/plain only, robots.txt kept.

A page that cannot be fetched or read raises `NotExtractable` with a short reason. The adapter does not cut
the text.
"""
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

import httpx
import trafilatura

from researchcore.ports import NotExtractable, Page


class HttpPageFetcher:
    def __init__(self, timeout: float = 10.0, transport: httpx.BaseTransport | None = None,
                 user_agent: str = "graphrag-research-agents/0.1"):
        self._user_agent = user_agent
        self._client = httpx.Client(timeout=timeout, transport=transport, follow_redirects=True,
                                    max_redirects=5, headers={"User-Agent": user_agent})
        self._robots: dict[str, RobotFileParser] = {}

    def close(self) -> None:
        self._client.close()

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
        if urlsplit(url).scheme not in ("http", "https"):
            raise NotExtractable("unsupported scheme")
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
