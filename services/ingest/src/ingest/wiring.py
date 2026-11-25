"""Composition root (ADR-012): the only place that picks real adapters for the core's ports."""

import time
from collections.abc import Callable
from dataclasses import dataclass

from ingest.settings import Settings
from researchcore.indexing import Indexer
from researchcore.llm import VaultAwareLLM
from researchcore.ports import CommunityStore, Embedder, GraphQuery


class SystemClock:
    def now(self) -> float:
        return time.time()


@dataclass
class Runtime:
    settings: Settings
    indexer: Indexer
    close: Callable[[], None]
    vault_llm: Callable[[], VaultAwareLLM] | None = None  # `communities` only: gateway behind consent
    community_tools: Callable[[], tuple[CommunityStore, GraphQuery, Embedder]] | None = None  # live index


def build_runtime(settings: Settings) -> Runtime:
    from researchadapters.e5_embedder import E5Embedder
    from researchadapters.fs_vault import FsVault
    from researchadapters.gateway_llm import GatewayLLM
    from researchadapters.neo4j_communities import Neo4jCommunityStore
    from researchadapters.neo4j_graph import Neo4jGraphStore
    from researchadapters.neo4j_query import Neo4jGraphQuery
    from researchadapters.neo4j_vectors import Neo4jVectorStore
    from researchcore.llm import CloudPolicy

    graph = Neo4jGraphStore(settings.neo4j_uri, settings.neo4j_user, settings.neo4j_password)
    vectors = Neo4jVectorStore(settings.neo4j_uri, settings.neo4j_user, settings.neo4j_password)
    # FsVault lists everything but .obsidian: excluded and private notes must stay visible to the resolver,
    # so links to them are not reported as gaps. The indexing policy decides what gets indexed.
    vault = FsVault(settings.vault_path)
    policy = settings.policy()
    embedder = E5Embedder(settings.embedding_model)
    indexer = Indexer(vault, graph, vectors, embedder, SystemClock(), policy)
    opened: list = []

    def vault_llm() -> VaultAwareLLM:
        gateway = GatewayLLM(settings.gateway_url, settings.gateway_key)
        opened.append(gateway)
        cloud = CloudPolicy(consent=settings.consent, local_alias=settings.local_alias)
        return VaultAwareLLM(gateway, cloud, is_excluded=lambda path: not policy.is_indexable(path))

    def community_tools() -> tuple[CommunityStore, GraphQuery, Embedder]:
        conn = (settings.neo4j_uri, settings.neo4j_user, settings.neo4j_password)
        store, query = Neo4jCommunityStore(*conn), Neo4jGraphQuery(*conn)
        opened.extend([store, query])
        return store, query, embedder

    def close() -> None:
        graph.close()
        vectors.close()
        for resource in opened:
            resource.close()

    return Runtime(
        settings=settings, indexer=indexer, close=close, vault_llm=vault_llm, community_tools=community_tools
    )
