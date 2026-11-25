"""CommunityStore behaves the same on the fake and on Neo4j with GDS Leiden (REQ-42, ADR-023, ADR-025)."""

import pytest

from researchcore.indexing import NoteGraph, ResolvedLink
from researchcore.testing import FakeCommunityStore, FakeGraphStore


def note(path, *targets, hash_="h"):
    links = []
    for target in targets:
        key = target.removesuffix(".md").lower()
        kind = "note" if target.endswith(".md") else ("folder" if target == "Course" else "missing")
        links.append(ResolvedLink(kind, target if kind != "missing" else key, key, key))
    return NoteGraph(path, path, hash_, 1.0, False, (), (), (), tuple(links))


@pytest.fixture(params=["fake", pytest.param("neo4j", marks=pytest.mark.integration)])
def stores(request):
    if request.param == "fake":
        graph = FakeGraphStore()
        yield graph, FakeCommunityStore(graph)
        return
    from researchadapters.neo4j_communities import Neo4jCommunityStore
    from researchadapters.neo4j_graph import Neo4jGraphStore

    conn = request.getfixturevalue("neo4j_conn")
    graph, communities = Neo4jGraphStore(*conn), Neo4jCommunityStore(*conn)
    if not communities.available():
        pytest.skip("the graph-data-science plugin is not installed in this Neo4j")
    graph.ensure_schema()
    yield graph, communities
    graph.close()
    communities.close()


def two_clusters(graph):
    """{A, B, C} and {D, E} are linked inside; a shared folder or gap must not join them; F is alone."""
    graph.upsert_note(note("A.md", "B.md", "C.md", "Course", "Ghost"))
    graph.upsert_note(note("B.md", "C.md"))
    graph.upsert_note(note("C.md"))
    graph.upsert_note(note("D.md", "E.md", "Course", "Ghost"))
    graph.upsert_note(note("E.md"))
    graph.upsert_note(note("F.md"))


def test_req_42_communities_use_note_to_note_links_only(stores):
    graph, communities = stores
    two_clusters(graph)
    fingerprint = communities.compute()
    found = sorted(c.members for c in communities.communities())
    assert found == [("A.md", "B.md", "C.md"), ("D.md", "E.md")]  # F has no links: no community
    assert communities.computed_fingerprint() == fingerprint == communities.fingerprint()
    assert all(len(c.members_hash) == 64 and c.summary is None for c in communities.communities())


def test_summaries_survive_a_recompute_only_while_their_members_are_unchanged(stores):
    graph, communities = stores
    two_clusters(graph)
    communities.compute()
    for c in communities.communities():
        communities.save_summary(c.id, f"summary of {c.members[0]}", c.members_hash, [1.0, 0.0])
    communities.compute()
    assert {c.summary for c in communities.communities()} == {"summary of A.md", "summary of D.md"}
    graph.upsert_note(note("C.md", hash_="h2"))  # C's content changed
    assert communities.fingerprint() != communities.computed_fingerprint()
    communities.compute()
    by_first = {c.members[0]: c for c in communities.communities()}
    assert by_first["A.md"].summary is None and by_first["D.md"].summary == "summary of D.md"
    assert by_first["D.md"].vector == (1.0, 0.0)
