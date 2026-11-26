"""The graph tools (REQ-68 – REQ-73): paths and communities over the structural graph (ADR-035)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from researchcore.graph.tools import MAX_HOPS
from researchcore.tools.errors import ToolInputError, bounded, services

if TYPE_CHECKING:
    from researchcore.communities import Community
    from researchcore.ports import CommunityStore, GraphQuery
    from researchcore.tools.disclosure import Disclosure


@dataclass(frozen=True)
class CommunityView:
    id: str
    size: int
    members: list[str]       # only the notes a result may show
    summary: str | None      # None without consent: a model wrote it from the notes (REQ-71)


class GraphTools:
    def __init__(self, query: GraphQuery, communities: CommunityStore, disclosure: Disclosure):
        self._query, self._communities, self._disclosure = query, communities, disclosure

    def shortest_path(self, a: str, b: str, max_hops: int = 6) -> list[str]:
        bounded("max_hops", max_hops, 1, MAX_HOPS)
        self._disclosure.require(a, "a")
        self._disclosure.require(b, "b")
        with services():
            path = self._query.shortest_path(a, b, max_hops)
        return path if len(self._disclosure.only_visible(path)) == len(path) else []

    def community_of(self, note: str) -> CommunityView:
        self._disclosure.require(note, "note")
        with services():
            communities = self._communities.communities()
        found = next((c for c in communities if note in c.members), None)
        if found is None:
            raise ToolInputError("note", "no community")
        return self._view(found)

    def community_summaries(self, top_k: int = 5) -> list[CommunityView]:
        bounded("top_k", top_k)
        with services():
            communities = self._communities.communities()
        views = [self._view(c) for c in communities]
        return sorted(views, key=lambda v: (-v.size, v.id))[:top_k]

    def _view(self, community: Community) -> CommunityView:
        members = self._disclosure.only_visible(list(community.members))
        summary = community.summary if community.summary_is_current and self._disclosure.allows_text else None
        return CommunityView(community.id, len(members), members, summary)
