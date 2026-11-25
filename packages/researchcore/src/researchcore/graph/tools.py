"""Graph tools for the agents (REQ-46, ADR-002 first half): fixed questions, typed parameters, bounded rows.

Text2Cypher is not offered (decision Q15): every tool maps to one constant query in the GraphQuery adapter.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from researchcore.indexing.model import Gap
    from researchcore.ports import GraphQuery

MAX_ROWS = 50
MAX_HOPS = 8


def _rows(limit: int) -> int:
    return max(1, min(int(limit), MAX_ROWS))


def backlinks(graph: GraphQuery, note: str, limit: int = 20) -> list[str]:
    """Notes that link to `note`."""
    return graph.backlinks(note, _rows(limit))


def shortest_path(graph: GraphQuery, source: str, target: str, max_hops: int = 4) -> list[str]:
    """How two notes connect through the links you wrote; [] when they do not within `max_hops`."""
    return graph.shortest_path(source, target, max(1, min(int(max_hops), MAX_HOPS)))


def orphans(graph: GraphQuery, limit: int = 20) -> list[str]:
    """Notes no other note links to."""
    return graph.orphans(_rows(limit))


def unresolved(graph: GraphQuery, limit: int = 20) -> list[Gap]:
    """Link targets that do not exist yet, most linked first: notes you meant to write."""
    return graph.unresolved(_rows(limit))


def central(graph: GraphQuery, limit: int = 10) -> list[tuple[str, float]]:
    """The most central notes by PageRank over your links."""
    return graph.central(_rows(limit))
