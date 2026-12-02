"""Composition root of the evaluation service: real adapters for the snapshot, the eval index and the LLM."""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from evaluation.settings import EvalSettings
from researchadapters.fs_sets import FsSets
from researchadapters.fs_snapshot import FsSnapshotter
from researchadapters.results_fs import FsResults
from researchcore.indexing import Indexer
from researchcore.llm import VaultAwareLLM
from researchcore.ports import CommunityStore, Embedder, GraphQuery, VaultReader
from researchcore.retrieval import VectorRetriever


@dataclass
class EvalRuntime:
    settings: EvalSettings
    vault: VaultReader  # the live vault, read-only
    snapshotter: FsSnapshotter
    eval_indexer: Callable[[Path], Indexer]  # an Indexer over a folder, writing to neo4j-eval
    close: Callable[[], None]
    sets: FsSets | None = None
    vault_llm: Callable[[], VaultAwareLLM] | None = None  # consent routing + redaction over the gateway
    coverage: Callable[[], Callable[[str], bool]] | None = None  # "does the eval index answer this?"
    retriever: Callable[[str], VectorRetriever] | None = None  # mode name -> retriever over the eval index
    results: FsResults | None = None
    graph_tools: Callable[[], tuple[CommunityStore, GraphQuery, Embedder]] | None = None  # eval index


def build_eval_runtime(settings: EvalSettings) -> EvalRuntime:
    from ingest.wiring import SystemClock
    from researchadapters.caching_embedder import CachingEmbedder
    from researchadapters.e5_embedder import E5Embedder
    from researchadapters.fs_vault import FsVault
    from researchadapters.gateway_llm import GatewayLLM
    from researchadapters.neo4j_graph import Neo4jGraphStore
    from researchadapters.neo4j_vectors import Neo4jVectorStore
    from researchcore.llm import CloudPolicy

    v = settings.vault
    eval_dir = settings.repo_root / "eval"
    snapshotter = FsSnapshotter(
        settings.eval_home, manifests_dir=eval_dir / "snapshot", forbidden=[settings.repo_root, v.vault_path]
    )
    opened: list = []
    embedder = CachingEmbedder(
        E5Embedder(v.embedding_model), settings.eval_home / "embeddings", model=v.embedding_model
    )

    def eval_stores() -> tuple[Neo4jGraphStore, Neo4jVectorStore]:
        graph = Neo4jGraphStore(settings.eval_neo4j_uri, v.neo4j_user, v.neo4j_password)
        vectors = Neo4jVectorStore(settings.eval_neo4j_uri, v.neo4j_user, v.neo4j_password)
        opened.extend([graph, vectors])
        return graph, vectors

    def eval_indexer(folder: Path) -> Indexer:
        graph, vectors = eval_stores()
        return Indexer(FsVault(folder), graph, vectors, embedder, SystemClock(), v.policy())

    def vault_llm() -> VaultAwareLLM:
        gateway = GatewayLLM(
            settings.gateway_url, settings.gateway_key, retry_delays=settings.gateway_retry_delays
        )
        opened.append(gateway)
        policy = CloudPolicy(consent=settings.consent, local_alias=settings.local_alias)
        return VaultAwareLLM(gateway, policy, is_excluded=lambda path: not v.policy().is_indexable(path))

    def coverage() -> Callable[[str], bool]:
        _, vectors = eval_stores()

        def is_covered(question: str) -> bool:
            hits = vectors.search(embedder.embed_query(question), 1)
            return bool(hits) and hits[0].score >= settings.unanswerable_max_score

        return is_covered

    def retriever(mode: str) -> VectorRetriever:
        from researchadapters.neo4j_communities import Neo4jCommunityStore
        from researchadapters.neo4j_query import Neo4jGraphQuery
        from researchcore.retrieval import GlobalRetriever, LocalRetriever

        _, vectors = eval_stores()
        if mode == "vector":
            return VectorRetriever(vectors, embedder)
        conn = (settings.eval_neo4j_uri, v.neo4j_user, v.neo4j_password)
        if mode in ("local", "local+tags"):
            query = Neo4jGraphQuery(*conn)
            opened.append(query)
            return LocalRetriever(vectors, embedder, query, via_tags=mode == "local+tags")
        if mode == "global":
            store = Neo4jCommunityStore(*conn)
            opened.append(store)
            return GlobalRetriever(store, embedder, vault_llm(), settings.answer_alias)
        raise ValueError(f"unknown retrieval mode {mode!r}: vector, local, local+tags or global")

    def graph_tools() -> tuple[CommunityStore, GraphQuery, Embedder]:
        from researchadapters.neo4j_communities import Neo4jCommunityStore
        from researchadapters.neo4j_query import Neo4jGraphQuery

        store = Neo4jCommunityStore(settings.eval_neo4j_uri, v.neo4j_user, v.neo4j_password)
        query = Neo4jGraphQuery(settings.eval_neo4j_uri, v.neo4j_user, v.neo4j_password)
        opened.extend([store, query])
        return store, query, embedder

    def close() -> None:
        for resource in opened:
            resource.close()

    return EvalRuntime(
        settings,
        FsVault(v.vault_path),
        snapshotter,
        eval_indexer,
        close,
        sets=FsSets(settings.eval_home, eval_dir / "sets"),
        vault_llm=vault_llm,
        coverage=coverage,
        retriever=retriever,
        graph_tools=graph_tools,
        results=FsResults(settings.eval_home, eval_dir / "results"),
    )
