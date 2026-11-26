"""The vault tools (REQ-68 – REQ-73): validation, disclosure and result shapes over the ports (ADR-035)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING

from researchcore.tools.errors import ToolInputError, bounded, services

if TYPE_CHECKING:
    from researchcore.indexing.model import Gap
    from researchcore.ports import GraphQuery
    from researchcore.research.ask import Retriever
    from researchcore.research.contracts import Evidence
    from researchcore.tools.disclosure import Disclosure

MODES = ("vector", "local", "global")
MAX_HITS = 8
COMMUNITY = "community:"
PARAGRAPH = "\n\n"


@dataclass(frozen=True)
class Hit:
    path: str            # a note path; a community id (`community:<id>`) for a global-mode hit
    heading: str
    score: float
    text: str | None     # None without consent


@dataclass(frozen=True)
class NoteView:
    path: str
    title: str
    tags: list[str]
    headings: list[str]
    text: str | None     # None without consent


class VaultTools:
    def __init__(self, retrievers: Callable[[str], Retriever], query: GraphQuery, disclosure: Disclosure):
        self._retrievers, self._query, self._disclosure = retrievers, query, disclosure

    def search_notes(self, q: str, mode: str = "local") -> list[Hit]:
        if mode not in MODES:
            raise ToolInputError("mode", f"must be one of {', '.join(MODES)}")
        if not q.strip():
            raise ToolInputError("q", "must not be empty")
        with services():
            evidence = self._retrievers(mode).retrieve(q)
        hits = [self._hit(e) for e in evidence]
        shown = set(self._disclosure.only_visible([h.path for h in hits if not h.path.startswith(COMMUNITY)]))
        return [h for h in hits if h.path.startswith(COMMUNITY) or h.path in shown][:MAX_HITS]

    def _hit(self, evidence: Evidence) -> Hit:
        path, _, heading = evidence.locator.partition("#")
        text = evidence.summary if self._disclosure.allows_text else None
        return Hit(path, heading, evidence.score or 0.0, text)

    def get_note(self, path: str, heading: str | None = None) -> NoteView:
        """A note rebuilt from its indexed chunks: the filesystem is never read (REQ-72)."""
        info = self._disclosure.require(path)
        with services():
            chunks = self._query.chunks([path])
        headings = [h for h in dict.fromkeys(c.heading_path for c in chunks) if h]
        if heading is not None:
            under = heading + " > "
            chunks = [c for c in chunks if c.heading_path == heading or c.heading_path.startswith(under)]
            if not chunks:
                raise ToolInputError("heading", "no such heading")
        text = PARAGRAPH.join(c.text for c in chunks) if self._disclosure.allows_text else None
        return NoteView(path, info.title, list(info.tags), headings, text)

    def backlinks(self, path: str, limit: int = 20) -> list[str]:
        bounded("limit", limit)
        self._disclosure.require(path)
        with services():
            return self._disclosure.only_visible(self._query.backlinks(path, limit))

    def unresolved_links(self, limit: int = 20) -> list[Gap]:
        bounded("limit", limit)
        with services():
            return self._query.unresolved(limit)

    def orphans(self, limit: int = 20) -> list[str]:
        bounded("limit", limit)
        with services():
            return self._disclosure.only_visible(self._query.orphans(limit))

    def notes_by_tag(self, tag: str, limit: int = 20) -> list[str]:
        bounded("limit", limit)
        if not tag.strip():
            raise ToolInputError("tag", "must not be empty")
        with services():
            return self._disclosure.only_visible(self._query.notes_by_tag(tag.strip().lstrip("#"), limit))
