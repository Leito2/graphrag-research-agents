import json

import pytest

from researchcore.answering import Answerer
from researchcore.indexing import NoteGraph, ResolvedLink
from researchcore.llm import CloudPolicy, VaultAwareLLM
from researchcore.retrieval import GlobalRetriever, StaleCommunities
from researchcore.testing import FakeCommunityStore, FakeGraphStore, ScriptedLLM


class FixedEmbedder:
    dim = 2

    def embed_query(self, text):
        return [1.0, 0.0]

    def embed_passages(self, texts):
        return [[1.0, 0.0] for _ in texts]


def store_with_summaries():
    """Three communities; c0 is the most similar to every question, c2 the least."""
    graph = FakeGraphStore()
    for a, b in (("A.md", "B.md"), ("C.md", "D.md"), ("E.md", "F.md")):
        graph.upsert_note(NoteGraph(a, a, "h", 1.0, False, (), (), (), (ResolvedLink("note", b, b, b),)))
        graph.upsert_note(NoteGraph(b, b, "h", 1.0, False, (), (), (), ()))
    store = FakeCommunityStore(graph)
    store.compute()
    for c, vector in zip(store.communities(), ([1.0, 0.0], [0.8, 0.6], [0.0, 1.0]), strict=True):
        store.save_summary(c.id, f"summary of {c.members}", c.members_hash, vector)
    return graph, store


def relevant(text):
    return json.dumps({"relevant": True, "partial_answer": text})


def test_req_44_global_maps_top_communities_and_cites_them():
    _, store = store_with_summaries()
    llm = ScriptedLLM(
        relevant("Databases are the main theme."), json.dumps({"relevant": False, "partial_answer": ""})
    )
    retriever = GlobalRetriever(
        store, FixedEmbedder(), VaultAwareLLM(llm, CloudPolicy(consent=True)), "smart", top=2
    )
    evidence = retriever.retrieve("What are my main themes?")
    assert len(llm.calls) == 2  # only the 2 most similar communities
    assert "A.md" in llm.calls[0]["messages"][1]["content"]  # c0 first
    assert [e.locator for e in evidence] == ["community:c0"]  # the irrelevant one is dropped
    assert evidence[0].summary == "Databases are the main theme."
    reduce = ScriptedLLM(
        json.dumps(
            {"insufficient_evidence": False, "claims": [{"text": "Databases dominate.", "citations": [1]}]}
        )
    )
    answer = Answerer(VaultAwareLLM(reduce, CloudPolicy(consent=True)), "smart").answer("q", evidence)
    assert retriever.cited_notes(answer) == ("A.md", "B.md")  # communities resolve to their notes
    assert retriever.name == "global" and retriever.supports_link_prediction is False


def test_req_45_global_refuses_stale_or_missing_summaries():
    graph, store = store_with_summaries()
    llm = VaultAwareLLM(ScriptedLLM(), CloudPolicy(consent=True))
    graph.upsert_note(NoteGraph("G.md", "G.md", "h", 1.0, False, (), (), (), ()))  # the index moved on
    with pytest.raises(StaleCommunities, match="communities"):
        GlobalRetriever(store, FixedEmbedder(), llm, "smart").retrieve("q")
    store.compute()
    first = store.communities()[0]
    graph.upsert_note(NoteGraph("B.md", "B.md", "h2", 1.0, False, (), (), (), ()))
    store.compute()  # c0's members changed: no summary
    assert not [c for c in store.communities() if c.id == first.id][0].summary_is_current
    with pytest.raises(StaleCommunities, match="summar"):
        GlobalRetriever(store, FixedEmbedder(), llm, "smart").retrieve("q")
