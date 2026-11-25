from researchcore.communities import plan_refresh, refresh_summaries
from researchcore.indexing import EmbeddedChunk, NoteGraph, ResolvedLink
from researchcore.llm import CloudPolicy, VaultAwareLLM
from researchcore.ports import Completion
from researchcore.testing import (
    FakeCommunityStore,
    FakeEmbedder,
    FakeGraphQuery,
    FakeGraphStore,
    FakeVectorStore,
    ScriptedLLM,
)


def world():
    graph, vectors = FakeGraphStore(), FakeVectorStore()
    for path, target in (("A.md", "B.md"), ("B.md", None), ("D.md", "E.md"), ("E.md", None)):
        links = (ResolvedLink("note", target, target.lower(), target.lower()),) if target else ()
        graph.upsert_note(NoteGraph(path, path, "h", 1.0, False, (), (), (), links))
    vectors.upsert(
        [
            EmbeddedChunk(f"{p}#H#{i}@h", f"{p}#H", p, "H", "h", f"{p} chunk {i}", (1.0, 0.0))
            for p in ("A.md", "B.md", "D.md", "E.md")
            for i in (0, 1)
        ]
    )
    store = FakeCommunityStore(graph)
    store.compute()
    return store, FakeGraphQuery(graph, vectors)


def test_req_43_only_changed_communities_are_summarized():
    store, query = world()
    first = store.communities()[0]
    store.save_summary(first.id, "already summarized", first.members_hash, [0.5, 0.5])
    assert [c.id for c in plan_refresh(store.communities())] == [store.communities()[1].id]
    llm = ScriptedLLM("The notes D and E describe one topic.", provider="google", model="gemma-4-26b-a4b-it")
    report = refresh_summaries(
        store, query, VaultAwareLLM(llm, CloudPolicy(consent=True)), FakeEmbedder(), alias="extract"
    )
    assert (report.summarized, report.reused, report.failed) == (1, 1, 0)
    assert len(llm.calls) == 1 and llm.calls[0]["alias"] == "extract"
    prompt = llm.calls[0]["messages"][1]["content"]
    assert "D.md chunk 0" in prompt and "D.md chunk 1" not in prompt  # the first chunk of each note
    second = store.communities()[1]
    assert second.summary_is_current and second.vector is not None


def test_degraded_or_failed_summaries_are_not_stored():
    store, query = world()
    degraded = Completion("Mock reply", "mock", "mock-smart", True, 1, 1)
    llm = ScriptedLLM(degraded, degraded)
    report = refresh_summaries(
        store, query, VaultAwareLLM(llm, CloudPolicy(consent=True)), FakeEmbedder(), alias="extract"
    )
    assert report.failed == 2 and all(c.summary is None for c in store.communities())
