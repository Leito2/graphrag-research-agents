"""One behavior suite for every GraphStore: the in-memory fake and the Neo4j adapter run the same tests,
so the fake cannot drift from the real thing (design §13)."""
import pytest

from researchcore.indexing import Gap, NoteGraph, ResolvedLink
from researchcore.testing import FakeGraphStore
from researchcore.vault import LinkResolver


@pytest.fixture(params=["fake", pytest.param("neo4j", marks=pytest.mark.integration)])
def store(request):
    if request.param == "fake":
        s = FakeGraphStore()
    else:
        from researchadapters.neo4j_graph import Neo4jGraphStore

        s = Neo4jGraphStore(*request.getfixturevalue("neo4j_conn"))
    s.ensure_schema()
    yield s
    if request.param == "neo4j":
        s.close()


def note(path, *links, hash_="h1", tags=()):
    return NoteGraph(path=path, title=path.rsplit("/", 1)[-1].removesuffix(".md"), hash=hash_, mtime=1.0,
                     frontmatter_error=False, folders=(), tags=tuple(tags), sections=(), links=tuple(links))


def to_note(target, **kw):
    return ResolvedLink("note", target, *LinkResolver([]).link_key(target), **kw)


def to_gap(name):
    return ResolvedLink("missing", name, name, name)


def test_ensure_schema_is_idempotent(store):
    store.ensure_schema()
    store.ensure_schema()


def test_upsert_commits_the_hash_and_replaces_the_note(store):
    store.upsert_note(note("A.md", to_gap("x"), hash_="h1"))
    assert store.note_hashes() == {"A.md": "h1"}
    store.upsert_note(note("A.md", hash_="h2"))
    assert store.note_hashes() == {"A.md": "h2"}
    assert store.gaps() == []                                  # the old links went away with the old version


def test_req_17_unresolved_links_become_gaps(store):
    store.upsert_note(note("A.md", to_gap("ghost"), to_gap("rare")))
    store.upsert_note(note("B.md", to_gap("ghost")))
    assert store.gaps() == [Gap("ghost", 2), Gap("rare", 1)]   # most linked first


def test_a_gap_disappears_when_nothing_links_to_it_anymore(store):
    store.upsert_note(note("A.md", to_gap("ghost")))
    store.upsert_note(note("B.md", to_gap("ghost")))
    store.relink("A.md", [to_note("B.md")])
    assert store.gaps() == [Gap("ghost", 1)]
    store.delete_note("B.md")
    assert store.gaps() == [Gap("b", 1)]                       # B's own link is gone; A's link to B is a gap
    store.relink("A.md", [])
    assert store.gaps() == []


def test_req_17_orphans_listed(store):
    store.upsert_note(note("A.md", to_note("B.md"), to_note("A.md")))      # a self link does not count
    store.upsert_note(note("B.md"))
    store.upsert_note(note("C.md", to_note("D.md", embed=True)))            # an embed is an incoming edge
    store.upsert_note(note("D.md"))
    assert store.orphans() == ["A.md", "C.md"]


def test_relink_rewrites_links_only(store):
    store.upsert_note(note("A.md", to_gap("ghost"), hash_="h1"))
    store.upsert_note(note("B.md"))
    store.relink("A.md", [to_note("B.md")])
    assert store.gaps() == [] and store.orphans() == ["A.md"]
    assert store.note_hashes()["A.md"] == "h1"


def test_sources_linking_matches_target_keys_and_names(store):
    store.upsert_note(note("A.md", to_note("Course/Neo4j.md")))
    store.upsert_note(note("B.md", ResolvedLink("note", "X.md", "x", "neo4j")))
    store.upsert_note(note("C.md", to_note("Other.md")))
    assert store.sources_linking({"course/neo4j"}, set()) == {"A.md"}
    assert store.sources_linking(set(), {"neo4j"}) == {"A.md", "B.md"}
    assert store.sources_linking({"nothing"}, {"nothing"}) == set()


def test_links_to_excluded_notes_are_findable_but_are_not_gaps(store):
    store.upsert_note(note("A.md", ResolvedLink("excluded", "secret", "private/secret", "secret")))
    assert store.gaps() == []
    assert store.sources_linking({"private/secret"}, set()) == {"A.md"}
    assert store.sources_linking(set(), {"secret"}) == {"A.md"}


def test_delete_note_removes_it(store):
    store.upsert_note(note("A.md"))
    store.delete_note("A.md")
    store.delete_note("A.md")                                  # deleting twice is fine
    assert store.note_hashes() == {}


def test_sources_are_still_found_after_the_note_they_link_to_is_deleted(store):
    store.upsert_note(note("A.md", to_note("B.md")))
    store.upsert_note(note("B.md"))
    store.delete_note("B.md")
    assert store.sources_linking({"b"}, set()) == {"A.md"}      # so the indexer can relink them into gaps
    assert store.note_hashes() == {"A.md": "h1"}
    store.relink("A.md", [to_gap("b")])
    assert store.gaps() == [Gap("b", 1)] and store.orphans() == ["A.md"]


def test_deleting_a_note_forgets_the_previous_paths_that_pointed_at_it(store):
    store.upsert_note(note("Course/New.md"))
    store.record_move("Course/Old.md", "Course/New.md")
    store.delete_note("Course/New.md")
    assert store.previous_paths() == {}


def test_record_move_keeps_the_old_key_and_follows_chains(store):
    store.upsert_note(note("Course/New.md"))
    store.record_move("Course/Old.md", "Course/New.md")
    assert store.previous_paths() == {"course/old": "Course/New.md"}
    store.record_move("Course/New.md", "Course/Newer.md")
    assert store.previous_paths() == {"course/old": "Course/Newer.md", "course/new": "Course/Newer.md"}
