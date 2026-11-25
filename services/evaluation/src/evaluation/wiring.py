"""Composition root of the evaluation service: real adapters for the snapshot, the eval index and the LLM."""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from evaluation.settings import EvalSettings
from researchadapters.fs_snapshot import FsSnapshotter
from researchcore.indexing import Indexer
from researchcore.ports import VaultReader


@dataclass
class EvalRuntime:
    settings: EvalSettings
    vault: VaultReader  # the live vault, read-only
    snapshotter: FsSnapshotter
    eval_indexer: Callable[[Path], Indexer]  # an Indexer over a folder, writing to neo4j-eval
    close: Callable[[], None]


def build_eval_runtime(settings: EvalSettings) -> EvalRuntime:
    from ingest.wiring import SystemClock
    from researchadapters.caching_embedder import CachingEmbedder
    from researchadapters.e5_embedder import E5Embedder
    from researchadapters.fs_vault import FsVault
    from researchadapters.neo4j_graph import Neo4jGraphStore
    from researchadapters.neo4j_vectors import Neo4jVectorStore

    v = settings.vault
    snapshotter = FsSnapshotter(
        settings.eval_home,
        manifests_dir=settings.repo_root / "eval" / "snapshot",
        forbidden=[settings.repo_root, v.vault_path],
    )
    opened = []

    def eval_indexer(folder: Path) -> Indexer:
        graph = Neo4jGraphStore(settings.eval_neo4j_uri, v.neo4j_user, v.neo4j_password)
        vectors = Neo4jVectorStore(settings.eval_neo4j_uri, v.neo4j_user, v.neo4j_password)
        opened.extend([graph, vectors])
        embedder = CachingEmbedder(
            E5Embedder(v.embedding_model), settings.eval_home / "embeddings", model=v.embedding_model
        )
        return Indexer(FsVault(folder), graph, vectors, embedder, SystemClock(), v.policy())

    def close() -> None:
        for store in opened:
            store.close()

    return EvalRuntime(settings, FsVault(v.vault_path), snapshotter, eval_indexer, close)
