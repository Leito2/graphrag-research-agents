"""The `vector` retrieval mode, B0 (REQ-33): top-k chunks by vector similarity, nothing else."""

from __future__ import annotations

import hashlib
from typing import TYPE_CHECKING

from researchcore.research.contracts import Evidence

if TYPE_CHECKING:
    from researchcore.indexing.model import Hit
    from researchcore.ports import Embedder, VectorStore

DEFAULT_K = 8  # shared by every mode (REQ-34)


def as_evidence(hit: Hit, sub_question_id: str = "main") -> Evidence:
    return Evidence(
        id=hit.chunk_id,
        sub_question_id=sub_question_id,
        source="vault",
        content_hash=hashlib.sha256(hit.text.encode("utf-8")).hexdigest(),
        locator=f"{hit.note_path}#{hit.heading_path}",
        summary=hit.text,
        score=hit.score,
    )


class VectorRetriever:
    name = "vector"

    def __init__(self, vectors: VectorStore, embedder: Embedder, k: int = DEFAULT_K):
        self._vectors, self._embedder, self.k = vectors, embedder, k

    def retrieve(self, question: str) -> list[Evidence]:
        return [
            as_evidence(hit) for hit in self._vectors.search(self._embedder.embed_query(question), self.k)
        ]

    def rank_notes(self, query: str, n: int, exclude: str | None = None) -> list[str]:
        """The first `n` distinct notes for a query (link prediction, ADR-021)."""
        ranked: list[str] = []
        for hit in self._vectors.search(self._embedder.embed_query(query), n * 5):
            if hit.note_path != exclude and hit.note_path not in ranked:
                ranked.append(hit.note_path)
        return ranked[:n]
