"""One behavior suite for every VectorStore: the in-memory fake and the Neo4j vector index (ADR-016) run the
same tests. Scores are not compared: Neo4j normalizes cosine to 0..1, the fake returns the raw cosine."""
import os

import pytest

from researchcore.indexing import EmbeddedChunk
from researchcore.testing import FakeVectorStore

DIM = 4


def _neo4j_store():
    from neo4j import GraphDatabase

    from researchadapters.neo4j_vectors import Neo4jVectorStore

    uri = os.environ.get("NEO4J_URI", "bolt://localhost:7687")
    auth = (os.environ.get("NEO4J_USER", "neo4j"), os.environ.get("NEO4J_PASSWORD", "research-dev-only"))
    with GraphDatabase.driver(uri, auth=auth) as driver:
        driver.execute_query("MATCH (n) DETACH DELETE n")
    return Neo4jVectorStore(uri, auth[0], auth[1])


@pytest.fixture(params=["fake", pytest.param("neo4j", marks=pytest.mark.integration)])
def store(request):
    s = FakeVectorStore() if request.param == "fake" else _neo4j_store()
    s.ensure_collection(DIM)
    yield s
    if request.param == "neo4j":
        s.close()


def chunk(cid, vector, note="A.md", hash_="h1", text="text", heading="H"):
    return EmbeddedChunk(id=cid, section_id=f"{note}#{heading}", note_path=note, heading_path=heading,
                         hash=hash_, text=text, vector=vector)


E1, E2, E3 = (1.0, 0.0, 0.0, 0.0), (0.0, 1.0, 0.0, 0.0), (0.0, 0.0, 1.0, 0.0)
NEAR_E1 = (0.9, 0.1, 0.0, 0.0)


def test_ensure_collection_is_idempotent(store):
    store.ensure_collection(DIM)
    store.ensure_collection(DIM)


def test_req_02_search_ranks_by_similarity_and_returns_the_chunk_fields(store):
    store.upsert([chunk("c1", E1, note="A.md", text="about neo4j", heading="Intro"),
                  chunk("c2", E2, note="B.md", text="about spark"),
                  chunk("c3", E3, note="C.md", text="about redis")])
    hits = store.search(list(NEAR_E1), 3)
    assert [h.chunk_id for h in hits][0] == "c1" and {h.chunk_id for h in hits} == {"c1", "c2", "c3"}
    top = hits[0]
    assert (top.note_path, top.heading_path, top.text) == ("A.md", "Intro", "about neo4j")
    assert hits[0].score >= hits[1].score >= hits[2].score


def test_search_respects_k_and_an_empty_store_returns_nothing(store):
    assert store.search(list(E1), 5) == []
    store.upsert([chunk("c1", E1), chunk("c2", E2), chunk("c3", E3)])
    assert len(store.search(list(E1), 2)) == 2


def test_req_02_a_new_chunk_is_searchable_right_after_the_upsert(store):
    store.upsert([chunk("fresh", E3, text="just saved")])
    assert [h.chunk_id for h in store.search(list(E3), 1)] == ["fresh"]


def test_upserting_the_same_id_replaces_the_chunk(store):
    store.upsert([chunk("c1", E1, text="old text")])
    store.upsert([chunk("c1", E2, text="new text")])
    hits = store.search(list(E2), 5)
    assert [(h.chunk_id, h.text) for h in hits] == [("c1", "new text")]


def test_delete_note_removes_its_chunks_but_keeps_those_with_the_given_hash(store):
    store.upsert([chunk("old", E1, note="A.md", hash_="v1"), chunk("new", E2, note="A.md", hash_="v2"),
                  chunk("other", E3, note="B.md", hash_="v1")])
    store.delete_note("A.md", except_hash="v2")
    assert {h.chunk_id for h in store.search(list(E1), 10)} == {"new", "other"}
    store.delete_note("A.md")
    assert {h.chunk_id for h in store.search(list(E1), 10)} == {"other"}
    store.delete_note("A.md")                                  # deleting twice is fine
