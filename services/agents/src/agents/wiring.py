"""Composition root (ADR-012): the only place that picks real adapters for the agents' ports."""

import time
from collections.abc import Callable
from contextlib import ExitStack
from dataclasses import dataclass
from typing import TYPE_CHECKING

from agents.graph import ResearchAgent, checkpoint_serde
from agents.settings import AgentSettings

if TYPE_CHECKING:
    from langgraph.checkpoint.base import BaseCheckpointSaver

    from researchcore.research.ask import Retriever


@dataclass
class AgentRuntime:
    agent: ResearchAgent
    use_mode: Callable[[str], None]  # choose the retrieval mode of the next run (vector|local|...)
    close: Callable[[], None]


class _SystemClock:
    def now(self) -> float:
        return time.time()


class _ModeRetriever:
    """The retriever of the chosen mode, built on first use: `resume` learns the mode from the thread."""

    def __init__(self, factory: "Callable[[str], Retriever]"):
        self._factory, self._built, self.name = factory, {}, "local"

    def retrieve(self, question: str):
        if self.name not in self._built:
            self._built[self.name] = self._factory(self.name)
        return self._built[self.name].retrieve(question)


def build_agent(settings: AgentSettings, checkpointer: "BaseCheckpointSaver | None" = None) -> AgentRuntime:
    from langgraph.checkpoint.postgres import PostgresSaver

    from researchadapters.e5_embedder import E5Embedder
    from researchadapters.fs_writer import FsNoteWriter
    from researchadapters.gateway_llm import GatewayLLM
    from researchadapters.neo4j_query import Neo4jGraphQuery
    from researchadapters.neo4j_vectors import Neo4jVectorStore
    from researchadapters.searxng import SearxngSearch
    from researchadapters.web_fetch import HttpPageFetcher
    from researchcore.answering import Answerer
    from researchcore.llm import CloudPolicy, VaultAwareLLM
    from researchcore.research.ask import AskSteps
    from researchcore.research.audit import FactAuditor
    from researchcore.research.deep import DeepSteps, build_research_messages
    from researchcore.research.web import WebResearcher
    from researchcore.retrieval import GlobalRetriever, LocalRetriever, VectorRetriever

    stack = ExitStack()
    if checkpointer is None:  # `from_conn_string` is a context manager that owns the connection
        checkpointer = stack.enter_context(PostgresSaver.from_conn_string(settings.checkpointer_dsn))
        checkpointer.serde = checkpoint_serde()  # `from_conn_string` takes no serializer
        checkpointer.setup()
    conn = (settings.neo4j_uri, settings.neo4j_user, settings.neo4j_password)
    vectors, query = Neo4jVectorStore(*conn), Neo4jGraphQuery(*conn)
    gateway = GatewayLLM(
        settings.gateway_url, settings.gateway_key, retry_delays=settings.gateway_retry_delays
    )
    search, fetcher = SearxngSearch(settings.searxng_url), HttpPageFetcher()
    for resource in (vectors, query, gateway, search, fetcher):
        stack.callback(resource.close)
    policy = settings.policy()
    llm = VaultAwareLLM(
        gateway,
        CloudPolicy(consent=settings.consent, local_alias=settings.local_alias),
        is_excluded=lambda path: not policy.is_indexable(path),
    )
    embedder = E5Embedder(settings.embedding_model)

    def retriever_for(mode: str) -> "Retriever":
        if mode == "vector":
            return VectorRetriever(vectors, embedder)
        if mode in ("local", "local+tags"):
            return LocalRetriever(vectors, embedder, query, via_tags=mode == "local+tags")
        if mode == "global":
            from researchadapters.neo4j_communities import Neo4jCommunityStore

            store = Neo4jCommunityStore(*conn)
            stack.callback(store.close)
            return GlobalRetriever(store, embedder, llm, settings.answer_alias)
        raise ValueError(f"unknown retrieval mode {mode!r}")

    retriever = _ModeRetriever(retriever_for)
    auditor = FactAuditor(query, llm, settings.judge_alias)
    steps = AskSteps(retriever, Answerer(llm, settings.answer_alias), auditor, _SystemClock(), llm=llm)
    deep = DeepSteps(
        steps,
        retriever,
        WebResearcher(search, fetcher, llm, settings.extract_alias),
        Answerer(llm, settings.answer_alias, build=build_research_messages),
        auditor,
        llm,
        planner_alias=settings.planner_alias,
        consent=settings.consent,
    )
    writer = FsNoteWriter(settings.vault_path, settings.output_dir)
    agent = ResearchAgent(steps, writer, checkpointer, settings.output_dir, deep=deep)

    def use_mode(mode: str) -> None:
        retriever.name = mode

    return AgentRuntime(agent=agent, use_mode=use_mode, close=stack.close)
