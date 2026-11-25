"""A full index of a fixture vault into the real Neo4j graph and vector index (REQ-15, REQ-16, REQ-17)."""
import pytest
from neo4j import GraphDatabase

from researchadapters.fs_vault import FsVault
from researchadapters.neo4j_graph import Neo4jGraphStore
from researchadapters.neo4j_vectors import Neo4jVectorStore
from researchcore.indexing import Gap, Indexer
from researchcore.testing import FakeClock, FakeEmbedder
from researchcore.vault import IndexPolicy

pytestmark = pytest.mark.integration

INTRO = """---
tags: [ml]
---
# Intro
See [[Graphs]], the folder [[Area]], ![[diagram.png]], [[Ghost]] and [[Secret]].

## Setup
how to set up the thing
"""


@pytest.fixture
def vault_dir(tmp_path):
    files = {"Area/Course/Intro.md": INTRO, "Area/Graphs.md": "# Graphs\nback to [[Intro]]",
             "Private/Secret.md": "# Secret\n#private hidden", ".obsidian/app.json": "{}"}
    for rel, text in files.items():
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text(text, encoding="utf-8")
    (tmp_path / "Area" / "img").mkdir()
    (tmp_path / "Area" / "img" / "diagram.png").write_bytes(b"png")
    return tmp_path


@pytest.fixture
def stores(neo4j_conn):
    graph, vectors = Neo4jGraphStore(*neo4j_conn), Neo4jVectorStore(*neo4j_conn)
    yield graph, vectors, neo4j_conn
    graph.close()
    vectors.close()


def test_req_15_full_index_adds_every_eligible_note_to_both_stores(vault_dir, stores):
    graph, vectors, conn = stores
    embedder = FakeEmbedder()
    indexer = Indexer(FsVault(vault_dir), graph, vectors, embedder, FakeClock(), IndexPolicy())
    report = indexer.full_index()
    assert report.indexed == 2
    assert set(graph.note_hashes()) == {"Area/Course/Intro.md", "Area/Graphs.md"}      # the private note is out

    assert graph.gaps() == [Gap("ghost", 1)]                       # [[Secret]] is excluded, not a gap
    assert graph.orphans() == []                                   # Intro and Graphs link to each other
    with GraphDatabase.driver(conn[0], auth=conn[1:]) as driver:
        kinds = {r["kind"] for r in driver.execute_query(
            "MATCH (:Note {path: 'Area/Course/Intro.md'})-[r:LINKS_TO|EMBEDS]->(t) "
            "RETURN labels(t)[0] + ':' + type(r) AS kind").records}
        assert kinds == {"Note:LINKS_TO", "Folder:LINKS_TO", "Attachment:EMBEDS", "MissingNote:LINKS_TO"}
        # The vector store and the graph store agree on chunk ids: every chunk of a section has its vector.
        chunks = driver.execute_query(
            "MATCH (:Note)-[:HAS_SECTION]->(:Section)-[:HAS_CHUNK]->(c:Chunk) "
            "RETURN count(c) AS total, count(c.embedding) AS embedded").records[0]
        assert chunks["total"] >= 3 and chunks["total"] == chunks["embedded"]

    with GraphDatabase.driver(conn[0], auth=conn[1:]) as driver:
        stored = driver.execute_query(
            "MATCH (c:Chunk {heading_path: 'Intro > Setup'}) RETURN c.text AS text").records[0]["text"]
    assert stored.endswith("how to set up the thing")
    top = vectors.search(embedder.embed_query(stored), 1)[0]      # the fake embeds the same text to the same vector
    assert (top.note_path, top.heading_path) == ("Area/Course/Intro.md", "Intro > Setup")


def test_req_19_a_second_full_index_changes_nothing_and_embeds_nothing(vault_dir, stores):
    graph, vectors, _ = stores
    embedder = FakeEmbedder()
    indexer = Indexer(FsVault(vault_dir), graph, vectors, embedder, FakeClock(), IndexPolicy())
    indexer.full_index()
    embedded = embedder.passages_embedded
    second = indexer.full_index()
    assert second.indexed == 0 and second.unchanged == 2 and embedder.passages_embedded == embedded
    assert graph.gaps() == [Gap("ghost", 1)]
