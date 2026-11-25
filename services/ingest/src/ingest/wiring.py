"""Composition root (ADR-012): the only place that picks real adapters for the core's ports."""
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from ingest.settings import Settings
from researchcore.indexing import Indexer


class SystemClock:
    def now(self) -> float:
        return time.time()


@dataclass
class Runtime:
    settings: Settings
    indexer: Indexer
    vault_root: Path
    close: Callable[[], None]


def build_runtime(settings: Settings) -> Runtime:
    from researchadapters.e5_embedder import E5Embedder
    from researchadapters.fs_vault import FsVault
    from researchadapters.neo4j_graph import Neo4jGraphStore
    from researchadapters.neo4j_vectors import Neo4jVectorStore

    graph = Neo4jGraphStore(settings.neo4j_uri, settings.neo4j_user, settings.neo4j_password)
    vectors = Neo4jVectorStore(settings.neo4j_uri, settings.neo4j_user, settings.neo4j_password)
    # FsVault lists everything but .obsidian: excluded and private notes must stay visible to the resolver,
    # so links to them are not reported as gaps. The indexing policy decides what gets indexed.
    vault = FsVault(settings.vault_path)
    indexer = Indexer(vault, graph, vectors, E5Embedder(settings.embedding_model), SystemClock(),
                      settings.policy())

    def close() -> None:
        graph.close()
        vectors.close()

    return Runtime(settings=settings, indexer=indexer, vault_root=settings.vault_path, close=close)
