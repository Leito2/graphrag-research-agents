"""In-memory fakes of the ports. They live in the package so the contract tests can run them next to the
real adapters, which keeps the fakes from drifting."""

from researchcore.testing.fakes import (
    FakeClock,
    FakeCommunityStore,
    FakeEmbedder,
    FakeGraphQuery,
    FakeGraphStore,
    FakeNoteWriter,
    FakePageFetcher,
    FakeVault,
    FakeVectorStore,
    FakeWebSearch,
    ScriptedLLM,
)

__all__ = [
    "FakeClock",
    "FakeCommunityStore",
    "FakeEmbedder",
    "FakeGraphQuery",
    "FakeGraphStore",
    "FakeNoteWriter",
    "FakePageFetcher",
    "FakeVault",
    "FakeVectorStore",
    "FakeWebSearch",
    "ScriptedLLM",
]
