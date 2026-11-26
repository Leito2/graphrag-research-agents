"""Composition root (ADR-012): the real adapters behind the tool layer, built once per server process."""

from collections.abc import Callable
from contextlib import ExitStack
from typing import TYPE_CHECKING

from mcp_servers.settings import McpSettings
from researchcore.tools import Disclosure, GraphTools, VaultTools

if TYPE_CHECKING:
    from researchcore.research.ask import Retriever

# A dead Neo4j fails a tool call in seconds, not after the driver's 30 s of retries (REQ-73).
RETRY_SECONDS = 2


def build_vault_tools(settings: McpSettings) -> tuple[VaultTools, Callable[[], None]]:
    from researchadapters.e5_embedder import E5Embedder
    from researchadapters.gateway_llm import GatewayLLM
    from researchadapters.neo4j_communities import Neo4jCommunityStore
    from researchadapters.neo4j_query import Neo4jGraphQuery
    from researchadapters.neo4j_vectors import Neo4jVectorStore
    from researchcore.llm import CloudPolicy, VaultAwareLLM
    from researchcore.retrieval import GlobalRetriever, LocalRetriever, VectorRetriever

    stack = ExitStack()
    conn = (settings.neo4j_uri, settings.neo4j_user, settings.neo4j_password)
    vectors = Neo4jVectorStore(*conn, max_retry_seconds=RETRY_SECONDS)
    query = Neo4jGraphQuery(*conn, max_retry_seconds=RETRY_SECONDS)
    for resource in (vectors, query):
        stack.callback(resource.close)
    embedder = E5Embedder(settings.embedding_model)  # the model loads on the first search, not here
    policy = settings.policy()

    def retriever_for(mode: str) -> "Retriever":
        if mode == "vector":
            return VectorRetriever(vectors, embedder)
        if mode == "local":
            return LocalRetriever(vectors, embedder, query)
        gateway = GatewayLLM(settings.gateway_url, settings.gateway_key)
        store = Neo4jCommunityStore(*conn, max_retry_seconds=RETRY_SECONDS)
        stack.callback(gateway.close)
        stack.callback(store.close)
        llm = VaultAwareLLM(
            gateway,
            CloudPolicy(consent=settings.consent, local_alias=settings.local_alias),
            is_excluded=lambda path: not policy.is_indexable(path),
        )
        return GlobalRetriever(store, embedder, llm, settings.answer_alias)

    built: dict[str, Retriever] = {}

    def cached(mode: str) -> "Retriever":
        if mode not in built:
            built[mode] = retriever_for(mode)
        return built[mode]

    return VaultTools(cached, query, Disclosure(policy, settings.consent, query)), stack.close


def build_graph_tools(settings: McpSettings) -> tuple[GraphTools, Callable[[], None]]:
    from researchadapters.neo4j_communities import Neo4jCommunityStore
    from researchadapters.neo4j_query import Neo4jGraphQuery

    conn = (settings.neo4j_uri, settings.neo4j_user, settings.neo4j_password)
    query = Neo4jGraphQuery(*conn, max_retry_seconds=RETRY_SECONDS)
    store = Neo4jCommunityStore(*conn, max_retry_seconds=RETRY_SECONDS)

    def close() -> None:
        query.close()
        store.close()

    return GraphTools(query, store, Disclosure(settings.policy(), settings.consent, query)), close
