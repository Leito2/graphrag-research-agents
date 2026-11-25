from researchcore.indexing import EmbeddedChunk, NoteGraph, ResolvedLink
from researchcore.retrieval import LocalRetriever, VectorRetriever
from researchcore.testing import FakeGraphQuery, FakeGraphStore, FakeVectorStore

QUESTION = (1.0, 0.0, 0.0, 0.0)


class FixedEmbedder:
    """Every query embeds to QUESTION, so chunk vectors alone decide the similarity."""

    dim = 4

    def embed_query(self, text):
        return list(QUESTION)

    def embed_passages(self, texts):
        return [list(QUESTION) for _ in texts]


def world(tags_for_e=("ml",)):
    """A and C are the most similar; B is linked from A, but less similar than the unlinked N1 and N2."""
    graph, vectors = FakeGraphStore(), FakeVectorStore()
    link_b = ResolvedLink("note", "B.md", "b", "b")
    notes = {
        "A.md": ((link_b,), ("ml",)),
        "B.md": ((), ()),
        "C.md": ((), ()),
        "N1.md": ((), ()),
        "N2.md": ((), ()),
        "E.md": ((), tags_for_e),
    }
    for path, (links, tags) in notes.items():
        graph.upsert_note(NoteGraph(path, path, "h", 1.0, False, (), tags, (), links))
    similarity = {"A.md": 0.95, "C.md": 0.9, "N1.md": 0.8, "N2.md": 0.79, "B.md": 0.6, "E.md": 0.5}
    vectors.upsert(
        [
            EmbeddedChunk(f"{p}#H#0@h", f"{p}#H", p, "H", "h", f"text {p}", (s, (1 - s * s) ** 0.5, 0, 0))
            for p, s in similarity.items()
        ]
    )
    return FakeGraphQuery(graph, vectors), vectors


def notes_of(evidence):
    return [e.locator.split("#")[0] for e in evidence]


def test_req_39_local_mode_adds_linked_neighbors_and_reranks():
    query, vectors = world()
    vector_mode = VectorRetriever(vectors, FixedEmbedder(), k=4).retrieve("q")
    local = LocalRetriever(vectors, FixedEmbedder(), query, k=4).retrieve("q")
    assert notes_of(vector_mode) == ["A.md", "C.md", "N1.md", "N2.md"]
    assert notes_of(local) == ["A.md", "C.md", "N1.md", "B.md"]  # B enters through the neighbor share
    assert LocalRetriever(vectors, FixedEmbedder(), query, k=4, neighbor_share=0).retrieve("q") == vector_mode


def test_unused_neighbor_slots_go_back_to_the_seeds():
    query, vectors = world()
    local = LocalRetriever(vectors, FixedEmbedder(), query, k=4, neighbor_share=0.75).retrieve("q")
    assert notes_of(local) == [
        "A.md",
        "C.md",
        "N1.md",
        "B.md",
    ]  # one neighbor chunk exists: 2 slots fall back
    wide = LocalRetriever(vectors, FixedEmbedder(), query, k=5, neighbor_share=0.75).retrieve("q")
    assert notes_of(wide) == ["A.md", "C.md", "N1.md", "N2.md", "B.md"]


def test_req_41_tag_variant_fills_the_same_cap():
    query, vectors = world()
    tagged = LocalRetriever(vectors, FixedEmbedder(), query, k=4, via_tags=True)
    assert tagged.name == "local+tags" and "E.md" in notes_of(tagged.retrieve("q"))
    assert LocalRetriever(vectors, FixedEmbedder(), query).name == "local"


def test_local_link_prediction_ranks_distinct_notes():
    query, vectors = world()
    ranked = LocalRetriever(vectors, FixedEmbedder(), query, k=4).rank_notes("q", 3, exclude="A.md")
    assert "A.md" not in ranked and len(ranked) == len(set(ranked)) == 3
