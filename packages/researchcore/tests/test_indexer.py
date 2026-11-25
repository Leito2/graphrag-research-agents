from researchcore.indexing import Gap, Indexer, IndexReport, VaultEvent
from researchcore.testing import FakeClock, FakeEmbedder, FakeGraphStore, FakeVault, FakeVectorStore
from researchcore.vault import IndexPolicy


def make(files, attachments=None, policy=None):
    vault = FakeVault(files, attachments)
    graph, vectors, embedder = FakeGraphStore(), FakeVectorStore(), FakeEmbedder()
    indexer = Indexer(vault, graph, vectors, embedder, FakeClock(), policy or IndexPolicy())
    return indexer, vault, graph, vectors, embedder


def targets(graph, path):
    return {(link.kind, link.target) for link in graph.notes[path].links if link.kind != "excluded"}


def test_req_15_full_index_adds_every_eligible_note():
    indexer, _, graph, vectors, _ = make({
        "A/One.md": "# One\nsee [[Two]]",
        "A/Two.md": "# Two\nbody",
        "Secret/S.md": "# S\nhidden by folder",
        "A/Hidden.md": "# H\n#private note",
    }, policy=IndexPolicy(exclude_folders=("Secret",)))
    report = indexer.full_index()
    assert set(graph.notes) == {"A/One.md", "A/Two.md"}
    assert {c.note_path for c in vectors.chunks.values()} == {"A/One.md", "A/Two.md"}
    assert isinstance(report, IndexReport) and report.indexed == 2
    assert graph.schema_calls == 1 and vectors.dim == 8
    assert targets(graph, "A/One.md") == {("note", "A/Two.md")}


def test_req_18_invalid_frontmatter_still_indexed_and_flagged():
    indexer, vault, graph, _, _ = make({"Bad.md": "---\nbad: [unclosed\n---\n# Bad\ntext", "Ok.md": "# Ok\nx",
                                        "Binary.md": "x"})
    vault.unreadable.add("Binary.md")
    report = indexer.full_index()
    assert set(graph.notes) == {"Bad.md", "Ok.md"}                    # unreadable: skipped, run goes on
    assert graph.notes["Bad.md"].frontmatter_error is True
    assert report.frontmatter_errors == ["Bad.md"] and report.unreadable == ["Binary.md"]


def test_req_19_unchanged_content_is_not_reembedded():
    indexer, vault, _, _, embedder = make({"A.md": "# A\ntext", "B.md": "# B\nmore"})
    indexer.full_index()
    done = embedder.passages_embedded
    second = indexer.full_index()
    assert embedder.passages_embedded == done and second.unchanged == 2 and second.indexed == 0
    indexer.apply(VaultEvent("modified", "A.md"))                     # a save that changed nothing
    assert embedder.passages_embedded == done


def test_req_02_modified_note_updates_chunks_and_links():
    indexer, vault, graph, vectors, _ = make({"A.md": "# A\nold [[B]]", "B.md": "# B\nb", "C.md": "# C\nc"})
    indexer.full_index()
    old_hash = graph.notes["A.md"].hash
    vault.write("A.md", "# A\nnew text [[C]]\n## Extra\nmore")
    indexer.apply(VaultEvent("modified", "A.md"))
    assert graph.notes["A.md"].hash != old_hash
    assert targets(graph, "A.md") == {("note", "C.md")}
    assert [s.heading_path for s in graph.notes["A.md"].sections] == ["A", "A > Extra"]
    mine = [c for c in vectors.chunks.values() if c.note_path == "A.md"]
    assert mine and {c.hash for c in mine} == {graph.notes["A.md"].hash}     # no vectors of the old version


def test_req_02_delete_turns_incoming_links_into_gaps():
    indexer, vault, graph, vectors, _ = make({"A.md": "# A\n[[B]]", "B.md": "# B\nb"})
    indexer.full_index()
    vault.remove("B.md")
    report = indexer.apply(VaultEvent("deleted", "B.md"))
    assert "B.md" not in graph.notes and report.removed == 1
    assert not [c for c in vectors.chunks.values() if c.note_path == "B.md"]
    assert targets(graph, "A.md") == {("missing", "b")}
    assert graph.gaps() == [Gap("b", 1)]


def test_req_02_new_note_wins_basename_resolution():
    files = {"Deep/Course/Neo4j.md": "# Neo4j\ndeep", "Src.md": "# Src\n[[Neo4j]]"}
    indexer, vault, graph, _, _ = make(files)
    indexer.full_index()
    assert targets(graph, "Src.md") == {("note", "Deep/Course/Neo4j.md")}
    vault.write("Neo4j.md", "# Neo4j\nshallower")
    indexer.apply(VaultEvent("created", "Neo4j.md"))
    assert targets(graph, "Src.md") == {("note", "Neo4j.md")}


def test_req_02_creating_a_note_fills_gaps_and_folder_links():
    indexer, vault, graph, _, _ = make({"Src.md": "# Src\n[[Future]] and [[Course]]"})
    indexer.full_index()
    assert targets(graph, "Src.md") == {("missing", "future"), ("missing", "course")}
    vault.write("Course/Future.md", "# Future\nhere")
    indexer.apply(VaultEvent("created", "Course/Future.md"))
    assert targets(graph, "Src.md") == {("note", "Course/Future.md"), ("folder", "Course")}
    assert graph.gaps() == []


def test_req_19_relink_does_not_reembed():
    indexer, vault, graph, _, embedder = make({"Src.md": "# Src\n[[Future]]", "Other.md": "# O\n[[Future]]"})
    indexer.full_index()
    before = embedder.passages_embedded
    vault.write("Future.md", "# Future\none chunk")
    report = indexer.apply(VaultEvent("created", "Future.md"))
    assert embedder.passages_embedded == before + 1                  # only the new note was embedded
    assert report.indexed == 1 and report.relinked == 2
    assert targets(graph, "Src.md") == {("note", "Future.md")}
