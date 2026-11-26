"""Indexing: the model, the pure delta and the Indexer application service."""
from researchcore.indexing.delta import build_note_graph, resolve_links
from researchcore.indexing.events import Freshness, IndexReport, VaultEvent, VaultReport
from researchcore.indexing.indexer import Indexer
from researchcore.indexing.model import EmbeddedChunk, Gap, Hit, NoteGraph, NoteInfo, ResolvedLink, vector_id

__all__ = ["EmbeddedChunk", "Freshness", "Gap", "Hit", "IndexReport", "Indexer", "NoteGraph", "NoteInfo",
           "ResolvedLink",
           "VaultEvent", "VaultReport", "build_note_graph", "resolve_links", "vector_id"]
