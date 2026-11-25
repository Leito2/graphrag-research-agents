import pytest

from researchcore.indexing import EmbeddedChunk, Gap, Indexer, VaultEvent
from researchcore.testing import FakeClock, FakeEmbedder, FakeGraphStore, FakeVault, FakeVectorStore
from researchcore.vault import IndexPolicy


def make(files, attachments=None, policy=None, graph=None):
    vault = FakeVault(files, attachments)
    graph = graph or FakeGraphStore()
    vectors, embedder, clock = FakeVectorStore(), FakeEmbedder(), FakeClock()
    indexer = Indexer(vault, graph, vectors, embedder, clock, policy or IndexPolicy())
    return indexer, vault, graph, vectors, clock


def targets(graph, path):
    return {(link.kind, link.target) for link in graph.notes[path].links if link.kind != "excluded"}


def vector_paths(vectors):
    return {c.note_path for c in vectors.chunks.values()}


def test_req_02_rename_keeps_incoming_links():
    files = {"Course/Old Name.md": "# Old\nbody", "Src.md": "# S\n[[Old Name]]"}
    indexer, vault, graph, vectors, _ = make(files)
    indexer.full_index()
    vault.write("Course/New Name.md", vault.files.pop("Course/Old Name.md"))
    indexer.apply(VaultEvent("moved", "Course/New Name.md", old_path="Course/Old Name.md"))
    assert set(graph.notes) == {"Course/New Name.md", "Src.md"}
    assert vector_paths(vectors) == {"Course/New Name.md", "Src.md"}
    assert targets(graph, "Src.md") == {("note", "Course/New Name.md")}      # the link still says "Old Name"
    assert graph.previous_paths() == {"course/old name": "Course/New Name.md"}
    vault.write("Course/Old Name.md", "# Reborn\nnew note at the old path")
    indexer.apply(VaultEvent("created", "Course/Old Name.md"))
    assert targets(graph, "Src.md") == {("note", "Course/Old Name.md")}      # an exact path wins over the map


def test_req_02_moving_a_folder_moves_every_note_in_it():
    indexer, vault, graph, _, _ = make({"Course/One.md": "# One\n1", "Course/Two.md": "# Two\n2",
                                        "Src.md": "# S\n[[Course/One]] [[Two]]"})
    indexer.full_index()
    for name in ("One", "Two"):
        vault.write(f"Renamed/{name}.md", vault.files.pop(f"Course/{name}.md"))
    indexer.apply(VaultEvent("moved", "Renamed", old_path="Course"))
    assert set(graph.notes) == {"Renamed/One.md", "Renamed/Two.md", "Src.md"}
    assert targets(graph, "Src.md") == {("note", "Renamed/One.md"), ("note", "Renamed/Two.md")}


def test_req_16_note_becoming_private_is_removed():
    indexer, vault, graph, vectors, _ = make({"A.md": "# A\nbody", "Src.md": "# S\n[[A]]"})
    indexer.full_index()
    vault.write("A.md", "# A\n#private body")
    report = indexer.apply(VaultEvent("modified", "A.md"))
    assert "A.md" not in graph.notes and report.removed == 1
    assert vector_paths(vectors) == {"Src.md"}
    assert targets(graph, "Src.md") == set() and graph.gaps() == []         # excluded targets are not gaps
    vault.write("A.md", "# A\nbody again")
    indexer.apply(VaultEvent("modified", "A.md"))
    assert targets(graph, "Src.md") == {("note", "A.md")}                   # and the reverse is a create


def test_req_20_freshness_recorded_per_change():
    indexer, vault, _, _, clock = make({"A.md": "# A\nbody"})
    indexer.full_index()
    vault.write("A.md", "# A\nedited", mtime=clock.now())
    clock.advance(1.5)
    report = indexer.apply(VaultEvent("modified", "A.md"))
    assert [(f.path, f.seconds) for f in report.freshness] == [("A.md", 1.5)]
    assert report.freshness[0].committed_at == clock.now()
    unchanged = indexer.apply(VaultEvent("modified", "A.md"))
    assert unchanged.freshness == []                                         # nothing was committed


def test_reconcile_picks_up_edits_made_while_the_watcher_was_down():
    indexer, vault, graph, vectors, _ = make({"A.md": "# A\nv1", "B.md": "# B\nb", "C.md": "# C\nc"})
    indexer.full_index()
    vault.write("A.md", "# A\nv2")
    vault.remove("B.md")
    vault.write("D.md", "# D\nnew")
    report = indexer.reconcile()
    assert set(graph.notes) == {"A.md", "C.md", "D.md"}
    assert report.indexed == 2 and report.removed == 1 and report.unchanged == 1
    assert vector_paths(vectors) == {"A.md", "C.md", "D.md"}


def test_reconcile_purges_vectors_that_do_not_match_the_committed_hash():
    indexer, _, graph, vectors, _ = make({"A.md": "# A\nbody"})
    indexer.full_index()
    stray = EmbeddedChunk("A.md#A#0@zzz", "A.md#A", "A.md", "A", "zzz", "crash leftover", (0.0,) * 8)
    vectors.upsert([stray])
    indexer.reconcile()
    assert {c.hash for c in vectors.chunks.values()} == {graph.notes["A.md"].hash}


class CrashingGraph(FakeGraphStore):
    """Fails after the vectors were written, like a process killed between the two stores (ADR-014)."""
    crash = False

    def upsert_note(self, graph):
        if self.crash:
            raise RuntimeError("killed between the stores")
        super().upsert_note(graph)


def test_reconcile_recovers_from_a_crash_between_the_two_stores():
    indexer, vault, graph, vectors, _ = make({"A.md": "# A\nv1"}, graph=CrashingGraph())
    indexer.full_index()
    old_hash = graph.notes["A.md"].hash
    vault.write("A.md", "# A\nv2")
    graph.crash = True
    with pytest.raises(RuntimeError):
        indexer.apply(VaultEvent("modified", "A.md"))
    assert graph.notes["A.md"].hash == old_hash                              # the marker was never advanced
    assert len({c.hash for c in vectors.chunks.values()}) == 2               # old and orphaned new vectors
    graph.crash = False
    indexer.reconcile()
    assert {c.hash for c in vectors.chunks.values()} == {graph.notes["A.md"].hash} != {old_hash}


def test_report_lists_gaps_orphans_frontmatter_errors_unreadable_and_freshness():
    indexer, vault, _, _, clock = make({
        "Hub.md": "# Hub\n[[Spoke]] [[Ghost]]", "Spoke.md": "# Spoke\n[[Ghost]]", "Lonely.md": "# Lonely\nx",
        "Bad.md": "---\nbad: [x\n---\n# Bad", "Broken.md": "x"})
    vault.unreadable.add("Broken.md")
    indexer.full_index()
    for i in (1, 2, 3, 4):
        vault.write("Lonely.md", f"# Lonely\nedit {i}", mtime=clock.now())
        clock.advance(float(i))
        indexer.apply(VaultEvent("modified", "Lonely.md"))
    report = indexer.report()
    assert report.gaps == [Gap("ghost", 2)]
    assert report.orphans == ["Bad.md", "Hub.md", "Lonely.md"]
    assert report.frontmatter_errors == ["Bad.md"] and report.unreadable == ["Broken.md"]
    assert (report.freshness_p50, report.freshness_p95) == (2.0, 4.0)       # seconds 1, 2, 3, 4
    assert report.notes == 4


def test_a_fresh_indexer_can_report_problems_found_by_scanning_the_vault():
    indexer, vault, _, _, _ = make({"Bad.md": "---\nbad: [x\n---\n# Bad", "Broken.md": "x", "Ok.md": "# Ok"})
    vault.unreadable.add("Broken.md")
    indexer.full_index()
    fresh = Indexer(vault, indexer._graph, FakeVectorStore(), FakeEmbedder(), FakeClock(), IndexPolicy())
    report = fresh.report()                                    # a separate process, like `ingest report`
    assert report.frontmatter_errors == ["Bad.md"] and report.unreadable == ["Broken.md"]
