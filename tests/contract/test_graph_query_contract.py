"""GraphQuery behaves the same on the fakes and on Neo4j (GRA-003 design §2, REQ-40, REQ-46)."""

import pytest

from researchcore.indexing import EmbeddedChunk, Gap, NoteGraph, NoteInfo, ResolvedLink
from researchcore.testing import FakeGraphQuery, FakeGraphStore, FakeVectorStore


def note(path, *links, tags=()):
    return NoteGraph(
        path=path,
        title=path.removesuffix(".md"),
        hash="h",
        mtime=1.0,
        frontmatter_error=False,
        folders=(),
        tags=tuple(tags),
        sections=(),
        links=tuple(links),
    )


def to(target, kind="note"):
    key = target.removesuffix(".md").lower()
    return ResolvedLink(kind, target if kind != "missing" else key, key, key)


def chunk(path, i=0):
    return EmbeddedChunk(
        f"{path}#H#{i}@h", f"{path}#H", path, "H", "h", f"text of {path} {i}", (1.0, 0.0, 0.0, 0.0)
    )


@pytest.fixture(params=["fake", pytest.param("neo4j", marks=pytest.mark.integration)])
def world(request):
    """A seed note A with links to B, C (hub) and a folder and a gap; D links to A; E shares A's tag."""
    if request.param == "fake":
        graph, vectors = FakeGraphStore(), FakeVectorStore()
        query, close = FakeGraphQuery(graph, vectors), lambda: None
    else:
        from researchadapters.neo4j_graph import Neo4jGraphStore
        from researchadapters.neo4j_query import Neo4jGraphQuery
        from researchadapters.neo4j_vectors import Neo4jVectorStore

        conn = request.getfixturevalue("neo4j_conn")
        graph, vectors, query = Neo4jGraphStore(*conn), Neo4jVectorStore(*conn), Neo4jGraphQuery(*conn)

        def close():
            for store in (graph, vectors, query):
                store.close()

    graph.ensure_schema()
    vectors.ensure_collection(4)
    graph.upsert_note(
        note("A.md", to("B.md"), to("C.md"), to("Course", "folder"), to("Ghost", "missing"), tags=("ml",))
    )
    for path in ("B.md", "C.md"):
        graph.upsert_note(note(path))
    graph.upsert_note(note("D.md", to("A.md"), to("C.md"), to("G.md"), to("H.md")))
    graph.upsert_note(note("G.md", tags=("ml/nlp",)))
    graph.upsert_note(note("H.md", tags=("mlops",)))
    graph.upsert_note(note("E.md", to("C.md"), tags=("ml",)))
    graph.upsert_note(note("F.md", to("C.md"), to("E.md")))
    vectors.upsert([chunk(p, i) for p in ("A.md", "B.md", "C.md", "D.md") for i in (0, 1)])
    yield query
    close()


def test_req_40_expansion_skips_folders_gaps_and_excluded_and_caps_neighbors(world):
    assert world.neighbors(["A.md"], per_note=5) == {
        "A.md": ["D.md", "B.md", "C.md"]
    }  # fewest incoming first, hub C last
    assert world.neighbors(["A.md"], per_note=2) == {"A.md": ["D.md", "B.md"]}
    assert world.neighbors(["Nope.md"], per_note=5) == {"Nope.md": []}


def test_req_41_tag_variant_fills_the_same_cap(world):
    assert world.neighbors(["A.md"], per_note=4, via_tags=True) == {"A.md": ["D.md", "B.md", "C.md", "E.md"]}
    assert world.neighbors(["A.md"], per_note=3, via_tags=True) == {"A.md": ["D.md", "B.md", "C.md"]}


def test_chunks_come_with_their_vectors(world):
    chunks = world.chunks(["B.md", "D.md"])
    assert sorted(c.id for c in chunks) == ["B.md#H#0@h", "B.md#H#1@h", "D.md#H#0@h", "D.md#H#1@h"]
    assert all(len(c.vector) == 4 for c in chunks)


def test_req_46_tools_answer_with_bounded_rows(world):
    assert world.backlinks("C.md", limit=10) == ["A.md", "D.md", "E.md", "F.md"]
    assert world.backlinks("C.md", limit=2) == ["A.md", "D.md"]
    assert world.shortest_path("B.md", "E.md", max_hops=4) == ["B.md", "A.md", "C.md", "E.md"]
    assert world.shortest_path("B.md", "E.md", max_hops=2) == []
    assert world.orphans(limit=10) == ["D.md", "F.md"]
    assert world.unresolved(limit=10) == [Gap("ghost", 1)]
    central = world.central(limit=2)
    assert central[0][0] == "C.md" and len(central) == 2  # four notes link to C


def test_req_72_notes_by_tag_includes_nested_tags_ordered_by_path_and_bounded(world):
    assert world.notes_by_tag("ml", limit=10) == ["A.md", "E.md", "G.md"]  # "ml/nlp" yes, "mlops" no
    assert world.notes_by_tag("ml", limit=2) == ["A.md", "E.md"]
    assert world.notes_by_tag("mlops", limit=10) == ["H.md"]
    assert world.notes_by_tag("ml/nlp", limit=10) == ["G.md"]
    assert world.notes_by_tag("nope", limit=10) == []


def test_req_72_note_infos_answer_only_for_indexed_notes(world):
    infos = world.note_infos(["A.md", "B.md", "G.md", "Ghost.md", "Course"])
    assert infos == {
        "A.md": NoteInfo("A.md", "A", ("ml",)),
        "B.md": NoteInfo("B.md", "B", ()),
        "G.md": NoteInfo("G.md", "G", ("ml/nlp",)),
    }
    assert world.note_infos([]) == {}
