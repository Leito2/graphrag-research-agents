"""WebSearch over a self-hosted SearXNG (ADR-032, PLAN §6): its JSON API, one query at a time with a pause.

Failures raise `SearchUnavailable` with a short reason (status code or error class). The reason never
carries the query text.
"""
import time
from collections.abc import Callable
from urllib.parse import urlsplit

import httpx

from researchcore.ports import SearchResult, SearchResults, SearchUnavailable


class SearxngSearch:
    def __init__(self, url: str, min_interval: float = 1.0, timeout: float = 10.0,
                 transport: httpx.BaseTransport | None = None,
                 sleep: Callable[[float], None] = time.sleep, clock: Callable[[], float] = time.monotonic):
        self._client = httpx.Client(base_url=url.rstrip("/"), timeout=timeout, transport=transport)
        self._min_interval, self._sleep, self._clock = min_interval, sleep, clock
        self._last_start: float | None = None

    def close(self) -> None:
        self._client.close()

    def _pause(self) -> None:
        if self._last_start is not None:
            remaining = self._min_interval - (self._clock() - self._last_start)
            if remaining > 0:
                self._sleep(remaining)
        self._last_start = self._clock()

    def search(self, query: str) -> SearchResults:
        self._pause()
        try:
            response = self._client.get("/search", params={"q": query, "format": "json"})
        except httpx.HTTPError as error:
            raise SearchUnavailable(f"searxng unreachable ({type(error).__name__})") from error
        if response.status_code != 200:
            raise SearchUnavailable(f"searxng answered HTTP {response.status_code}")
        try:
            payload = response.json()
        except ValueError as error:
            raise SearchUnavailable("searxng answered invalid JSON") from error
        if not isinstance(payload, dict):
            raise SearchUnavailable("searxng answered invalid JSON")
        results = [SearchResult(item["url"], item.get("title") or "", item.get("content") or "")
                   for item in payload.get("results") or []
                   if isinstance(item, dict) and _absolute(item.get("url"))]
        engines = [entry[0] for entry in payload.get("unresponsive_engines") or []
                   if isinstance(entry, (list, tuple)) and entry]
        return SearchResults(results=results, unresponsive=list(dict.fromkeys(engines)))


def _absolute(url: object) -> bool:
    """Only absolute http(s) URLs are results: some engines hand back relative `/go/...` redirects."""
    if not isinstance(url, str):
        return False
    parts = urlsplit(url)
    return parts.scheme in ("http", "https") and bool(parts.hostname)
