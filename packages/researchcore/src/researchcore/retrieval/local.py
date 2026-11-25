"""The `local` GraphRAG mode, B2 (REQ-39 as amended, REQ-41; ADR-022).

Seeds come from vector search. One hop of note-to-note links (and, in the `local+tags` variant, shared tags)
brings in neighbor notes. Seed chunks and neighbor chunks are ranked separately by the cosine to the question
(the stored e5 vectors), and a share of the k slots is reserved for neighbors; unused slots go back to
the seeds.
"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

from researchcore.indexing.model import Hit
from researchcore.retrieval.vector import DEFAULT_K, as_evidence

if TYPE_CHECKING:
    from researchcore.indexing.model import EmbeddedChunk
    from researchcore.ports import Embedder, GraphQuery, VectorStore
    from researchcore.research.contracts import Evidence


def _cosine(a: list[float], b: tuple[float, ...]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    norm = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    return dot / norm if norm else 0.0


class LocalRetriever:
    def __init__(
        self,
        vectors: VectorStore,
        embedder: Embedder,
        graph: GraphQuery,
        k: int = DEFAULT_K,
        per_note: int = 5,
        via_tags: bool = False,
        neighbor_share: float = 0.5,
    ):
        self._vectors, self._embedder, self._graph = vectors, embedder, graph
        self.k, self.per_note, self.via_tags, self.neighbor_share = k, per_note, via_tags, neighbor_share
        self.name = "local+tags" if via_tags else "local"

    def _ranked(self, chunks: list[EmbeddedChunk], query: list[float]) -> list[tuple[float, EmbeddedChunk]]:
        return sorted(((_cosine(query, c.vector), c) for c in chunks), key=lambda sc: (-sc[0], sc[1].id))

    def _evidence(self, question: str, k: int) -> list[Evidence]:
        query = self._embedder.embed_query(question)
        seed_notes = list(dict.fromkeys(hit.note_path for hit in self._vectors.search(query, k)))
        linked = self._graph.neighbors(seed_notes, self.per_note, self.via_tags)
        neighbor_notes = [
            n for n in dict.fromkeys(p for ps in linked.values() for p in ps) if n not in seed_notes
        ]
        seeds = self._ranked(self._graph.chunks(seed_notes), query)
        neighbors = self._ranked(self._graph.chunks(neighbor_notes), query) if neighbor_notes else []
        used = min(round(k * self.neighbor_share), len(neighbors))
        chosen = seeds[: k - used] + neighbors[:used]
        return [as_evidence(Hit(c.id, c.note_path, c.heading_path, c.text, score)) for score, c in chosen]

    def retrieve(self, question: str) -> list[Evidence]:
        return self._evidence(question, self.k)

    def rank_notes(self, query: str, n: int, exclude: str | None = None) -> list[str]:
        """Distinct notes in evidence order, for link prediction (ADR-021)."""
        notes = [e.locator.split("#", 1)[0] for e in self._evidence(query, max(self.k, n * 2))]
        return [p for p in dict.fromkeys(notes) if p != exclude][:n]
