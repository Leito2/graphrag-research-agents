"""The MCP tool layer over the fakes (GRA-006 T1, REQ-69 – REQ-73): no MCP, no Neo4j."""

from dataclasses import dataclass

import pytest

from researchcore.indexing import EmbeddedChunk, NoteGraph, ResolvedLink
from researchcore.ports import StoreUnavailable
from researchcore.retrieval import LocalRetriever, VectorRetriever
from researchcore.testing import (
    FakeCommunityStore,
    FakeEmbedder,
    FakeGraphQuery,
    FakeGraphStore,
    FakeVectorStore,
)
from researchcore.tools import Disclosure, GraphTools, ServiceUnavailable, ToolInputError, VaultTools
from researchcore.vault.policy import IndexPolicy


@dataclass
class World:
    tools: VaultTools
    graph: FakeGraphStore
    vectors: FakeVectorStore
    query: FakeGraphQuery
    disclosure: Disclosure


def add_note(graph, vectors, path, *, tags=(), links=(), sections=None):
    sections = sections or (("Intro", f"text of {path}"),)
    refs = tuple(ResolvedLink("note", t, t.lower(), t.lower()) for t in links)
    graph.upsert_note(NoteGraph(path, path.removesuffix(".md"), "h", 1.0, False, (), tuple(tags), (), refs))
    embedder = FakeEmbedder()
    chunks = [
        EmbeddedChunk(
            f"{path}#{heading}#0@h", f"{path}#{heading}", path, heading, "h", text,
            tuple(embedder.embed_query(text)),
        )
        for heading, text in sections
    ]
    vectors.upsert(chunks)


def build(notes=None, *, consent=True, exclude=("_private",), retrievers=None):
    graph, vectors = FakeGraphStore(), FakeVectorStore()
    for path, extra in (notes or {"A.md": {}, "B.md": {}}).items():
        add_note(graph, vectors, path, **extra)
    query = FakeGraphQuery(graph, vectors)
    disclosure = Disclosure(IndexPolicy(exclude_folders=exclude), consent, query)
    embedder = FakeEmbedder()
    retrievers = retrievers or (
        lambda mode: VectorRetriever(vectors, embedder)
        if mode == "vector"
        else LocalRetriever(vectors, embedder, query)
    )
    return World(VaultTools(retrievers, query, disclosure), graph, vectors, query, disclosure)


def test_req_69_search_notes_returns_at_most_8_hits_with_path_heading_score_and_text():
    world = build({f"N{i}.md": {} for i in range(12)})
    hits = world.tools.search_notes("text of N3.md")
    assert len(hits) == 8
    top = hits[0]
    assert (top.path, top.heading, top.text) == ("N3.md", "Intro", "text of N3.md")
    assert top.score == pytest.approx(1.0)


class Untouched:
    """A port that fails the test if anything calls it: validation must come first (REQ-70)."""

    def __getattr__(self, name):
        raise AssertionError(f"port called before validation: {name}")


def untouched_tools():
    return VaultTools(lambda mode: Untouched(), Untouched(), Disclosure(IndexPolicy(), True, Untouched()))


@pytest.mark.parametrize(
    ("call", "arg"),
    [
        (lambda t: t.search_notes("x", mode="bogus"), "mode"),
        (lambda t: t.search_notes("  "), "q"),
        (lambda t: t.backlinks("A.md", limit=0), "limit"),
        (lambda t: t.backlinks("A.md", limit=51), "limit"),
        (lambda t: t.unresolved_links(limit=51), "limit"),
        (lambda t: t.orphans(limit=0), "limit"),
        (lambda t: t.notes_by_tag("x", limit=-1), "limit"),
        (lambda t: t.notes_by_tag(" "), "tag"),
    ],
)
def test_req_70_invalid_input_names_the_argument_before_any_port_call(call, arg):
    with pytest.raises(ToolInputError) as error:
        call(untouched_tools())
    assert error.value.arg == arg and arg in str(error.value)


def test_req_70_a_note_outside_the_index_is_rejected_naming_the_path():
    world = build()
    with pytest.raises(ToolInputError) as error:
        world.tools.get_note("Missing.md")
    assert (error.value.arg, error.value.reason) == ("path", "no such note")
    with pytest.raises(ToolInputError) as error:
        world.tools.backlinks("Missing.md")
    assert error.value.arg == "path"


def test_req_71_without_consent_no_result_carries_note_text():
    notes = {"A.md": {"sections": (("Intro", "alpha secret body"), ("Deep > Part", "beta body"))}}
    world = build(notes, consent=False)
    assert all(hit.text is None for hit in world.tools.search_notes("alpha secret body", mode="vector"))
    view = world.tools.get_note("A.md")
    assert view.text is None
    assert (view.title, view.headings) == ("A", ["Intro", "Deep > Part"])  # titles and headings stay


def test_req_71_with_consent_get_note_rebuilds_the_note_and_filters_by_heading():
    sections = (("Intro", "alpha body"), ("Deep", "x"), ("Deep > Part", "beta"))
    notes = {"A.md": {"tags": ["rag"], "sections": sections}}
    tools = build(notes).tools
    assert tools.get_note("A.md").text == "alpha body\n\nx\n\nbeta"
    assert tools.get_note("A.md", heading="Deep").text == "x\n\nbeta"
    assert tools.get_note("A.md").tags == ["rag"]
    with pytest.raises(ToolInputError) as error:
        tools.get_note("A.md", heading="Nope")
    assert error.value.arg == "heading"


def test_req_71_a_community_hit_from_global_mode_is_note_text_and_follows_consent():
    from researchcore.research.contracts import Evidence

    evidence = [Evidence(id="community:c0", sub_question_id="main", source="vault", content_hash="x",
                         locator="community:c0", summary="partial answer written from notes")]

    class Global:
        def retrieve(self, question):
            return evidence

    for consent, expected in ((True, "partial answer written from notes"), (False, None)):
        tools = build(consent=consent, retrievers=lambda mode: Global()).tools
        hits = tools.search_notes("q", mode="global")
        assert [(h.path, h.text) for h in hits] == [("community:c0", expected)]


def hidden_world(**kwargs):
    """The index holds a note the policy hides, as if it had been indexed before the folder was excluded."""
    notes = {
        "A.md": {"links": ["Open.md", "_private/Secret.md"]},
        "Open.md": {"tags": ["rag", "rag/eval"]},
        "_private/Secret.md": {"tags": ["rag"], "links": ["A.md"], "sections": (("Intro", "secret words"),)},
        "Lonely.md": {},
    }
    return build(notes, **kwargs)


def test_req_72_hidden_paths_never_appear_in_any_result():
    tools = hidden_world().tools
    hits = tools.search_notes("secret words", mode="vector")
    assert sorted(h.path for h in hits) == ["A.md", "Lonely.md", "Open.md"]  # the hidden note matches best
    assert tools.backlinks("A.md") == []  # only the hidden note links to A
    assert "_private/Secret.md" not in tools.orphans()
    assert tools.notes_by_tag("rag") == ["Open.md"]


def test_req_72_a_hidden_note_gives_the_same_error_as_a_missing_one():
    tools = hidden_world().tools
    errors = []
    for path in ("_private/Secret.md", "Nowhere.md"):
        for call in (tools.get_note, tools.backlinks):
            with pytest.raises(ToolInputError) as error:
                call(path)
            errors.append((error.value.arg, error.value.reason, str(error.value)))
    assert len(set(errors)) == 1 and errors[0][:2] == ("path", "no such note")


def test_req_68_notes_by_tag_includes_nested_tags_ordered_by_path_and_capped():
    tools = hidden_world().tools
    assert tools.notes_by_tag("rag") == ["Open.md"]
    assert tools.notes_by_tag("#rag/eval") == ["Open.md"]
    many = build({f"N{i:02d}.md": {"tags": ["t/x"]} for i in range(5)}).tools
    assert many.notes_by_tag("t", limit=3) == ["N00.md", "N01.md", "N02.md"]


def test_req_68_unresolved_links_and_orphans_are_bounded_by_limit():
    notes = {"A.md": {"links": ["Open.md"]}, "Open.md": {}, "L1.md": {}, "L2.md": {}}
    tools = build(notes).tools
    assert tools.orphans(limit=1) == ["A.md"]
    assert tools.unresolved_links() == []


class Down:
    """A GraphQuery whose store is down."""

    def __getattr__(self, name):
        def fail(*args, **kwargs):
            raise StoreUnavailable("neo4j")

        return fail


def test_req_73_a_store_that_is_down_becomes_a_service_unavailable_naming_it():
    tools = VaultTools(lambda mode: Untouched(), Down(), Disclosure(IndexPolicy(), True, Down()))
    for call in (lambda: tools.orphans(), lambda: tools.get_note("A.md"), lambda: tools.backlinks("A.md")):
        with pytest.raises(ServiceUnavailable) as error:
            call()
        assert error.value.service == "neo4j"


def test_req_73_an_embedder_that_cannot_load_is_named_in_search_errors():
    class NoModel:
        def retrieve(self, question):
            raise StoreUnavailable("embedder")

    tools = build(retrievers=lambda mode: NoModel()).tools
    with pytest.raises(ServiceUnavailable) as error:
        tools.search_notes("anything")
    assert error.value.service == "embedder"


def graph_world(*, consent=True):
    notes = {
        "A.md": {"links": ["B.md"]},
        "B.md": {"links": ["C.md", "_private/Secret.md"]},
        "C.md": {},
        "_private/Secret.md": {"links": ["B.md"]},
        "D.md": {"links": ["E.md"]},
        "E.md": {},
        "F.md": {},
    }
    world = build(notes, consent=consent)
    store = FakeCommunityStore(world.graph)
    store.compute()
    for community in store.communities():
        summary = "about " + "+".join(community.members)
        store.save_summary(community.id, summary, community.members_hash, [1.0])
    return world, GraphTools(world.query, store, world.disclosure)


def test_req_68_shortest_path_connects_two_notes_and_is_bounded():
    _, tools = graph_world()
    assert tools.shortest_path("A.md", "C.md") == ["A.md", "B.md", "C.md"]
    assert tools.shortest_path("A.md", "D.md") == []
    assert tools.shortest_path("A.md", "C.md", max_hops=1) == []
    with pytest.raises(ToolInputError) as error:
        tools.shortest_path("A.md", "C.md", max_hops=0)
    assert error.value.arg == "max_hops"
    with pytest.raises(ToolInputError) as error:
        tools.shortest_path("A.md", "Nowhere.md")
    assert (error.value.arg, error.value.reason) == ("b", "no such note")


def test_req_72_a_path_through_a_hidden_note_is_refused_like_a_missing_one():
    _, tools = graph_world()
    with pytest.raises(ToolInputError) as error:
        tools.shortest_path("_private/Secret.md", "C.md")
    assert (error.value.arg, error.value.reason) == ("a", "no such note")
    assert tools.shortest_path("A.md", "C.md") == ["A.md", "B.md", "C.md"]


def test_req_72_community_members_never_list_a_hidden_note():
    _, tools = graph_world()
    view = tools.community_of("A.md")
    assert view.members == ["A.md", "B.md", "C.md"] and view.size == 3
    with pytest.raises(ToolInputError) as error:
        tools.community_of("_private/Secret.md")
    assert error.value.arg == "note"


def test_req_68_community_summaries_come_largest_first_and_are_capped_by_top_k():
    _, tools = graph_world()
    views = tools.community_summaries(top_k=5)
    assert [v.size for v in views] == [3, 2]
    assert views[1].summary == "about D.md+E.md"
    assert len(tools.community_summaries(top_k=1)) == 1
    with pytest.raises(ToolInputError) as error:
        tools.community_summaries(top_k=51)
    assert error.value.arg == "top_k"


def test_req_71_without_consent_a_community_summary_is_none():
    _, tools = graph_world(consent=False)
    assert tools.community_of("A.md").summary is None
    assert all(v.summary is None for v in tools.community_summaries())
    assert [v.size for v in tools.community_summaries()] == [3, 2]  # shapes stay


def test_req_73_a_community_store_that_is_down_names_neo4j():
    world, _ = graph_world()

    class DownStore:
        def communities(self):
            raise StoreUnavailable("neo4j")

    tools = GraphTools(world.query, DownStore(), world.disclosure)
    with pytest.raises(ServiceUnavailable) as error:
        tools.community_summaries()
    assert error.value.service == "neo4j"
