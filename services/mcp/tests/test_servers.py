"""The MCP servers through the SDK's in-memory client (GRA-006 T3, REQ-68, REQ-70, REQ-71, REQ-73)."""

import json

import anyio
import pytest
from mcp.client import Client

from mcp_servers import graph_server, vault_server
from researchcore.indexing import EmbeddedChunk, NoteGraph, ResolvedLink
from researchcore.ports import StoreUnavailable
from researchcore.retrieval import LocalRetriever
from researchcore.testing import (
    FakeCommunityStore,
    FakeEmbedder,
    FakeGraphQuery,
    FakeGraphStore,
    FakeVectorStore,
)
from researchcore.tools import Disclosure, GraphTools, VaultTools
from researchcore.vault.policy import IndexPolicy


class Down:
    """A port whose every call finds the store down."""

    def __getattr__(self, name):
        def fail(*args, **kwargs):
            raise StoreUnavailable("neo4j")

        return fail


def world(consent=True, retrievers=None, query=None):
    graph, vectors, embedder = FakeGraphStore(), FakeVectorStore(), FakeEmbedder()
    for path, links in {"A.md": ("B.md",), "B.md": ("A.md",), "C.md": ()}.items():
        refs = tuple(ResolvedLink("note", t, t.lower(), t.lower()) for t in links)
        graph.upsert_note(NoteGraph(path, path[:-3], "h", 1.0, False, (), (), (), refs))
        text = f"text of {path}"
        chunk = EmbeddedChunk(
            f"{path}#I#0@h", f"{path}#I", path, "I", "h", text, tuple(embedder.embed_query(text))
        )
        vectors.upsert([chunk])
    query = query or FakeGraphQuery(graph, vectors)
    disclosure = Disclosure(IndexPolicy(), consent, query)
    retrievers = retrievers or (lambda mode: LocalRetriever(vectors, embedder, query))
    communities = FakeCommunityStore(graph)
    communities.compute()
    return (
        vault_server(VaultTools(retrievers, query, disclosure)),
        graph_server(GraphTools(query, communities, disclosure)),
    )


def run(server, name=None, arguments=None):
    """List the tools (no `name`) or call one; one in-memory session per call."""

    async def session():
        async with Client(server) as client:
            if name is None:
                return (await client.list_tools()).tools
            return await client.call_tool(name, arguments or {})

    return anyio.run(session)


def payload(result):
    """The structured result: a list comes wrapped as `{"result": [...]}`."""
    data = result.structured_content
    return data["result"] if list(data) == ["result"] else data


def test_req_68_each_server_lists_its_tools_with_an_input_schema():
    vault, graph = world()
    names = lambda server: {tool.name for tool in run(server)}  # noqa: E731
    assert names(vault) == {
        "search_notes",
        "get_note",
        "backlinks",
        "unresolved_links",
        "orphans",
        "notes_by_tag",
    }
    assert names(graph) == {"shortest_path", "community_of", "community_summaries"}
    assert all(tool.input_schema["type"] == "object" for tool in run(vault) + run(graph))


def test_req_70_the_schemas_declare_the_bounds_and_the_modes():
    vault, graph = world()
    props = {t.name: t.input_schema["properties"] for t in run(vault) + run(graph)}
    assert (props["orphans"]["limit"]["minimum"], props["orphans"]["limit"]["maximum"]) == (1, 50)
    assert props["community_summaries"]["top_k"]["maximum"] == 50
    assert set(props["search_notes"]["mode"]["enum"]) == {"vector", "local", "global"}


def test_req_68_a_valid_call_returns_json_built_from_the_tool_results():
    vault, graph = world()
    assert payload(run(vault, "backlinks", {"path": "A.md"})) == ["B.md"]
    assert payload(run(graph, "shortest_path", {"a": "A.md", "b": "B.md"})) == ["A.md", "B.md"]
    hit = payload(run(vault, "search_notes", {"q": "text of C.md"}))[0]
    assert (hit["path"], hit["heading"], hit["text"]) == ("C.md", "I", "text of C.md")


@pytest.mark.parametrize(
    ("tool", "arguments", "named"),
    [
        ("search_notes", {"q": "x", "mode": "bogus"}, "mode"),
        ("orphans", {"limit": 51}, "limit"),
        ("backlinks", {"path": "Missing.md"}, "path"),
        ("notes_by_tag", {"tag": " "}, "tag"),
    ],
)
def test_req_70_invalid_input_is_a_tool_error_that_names_the_argument_without_a_traceback(
    tool, arguments, named
):
    vault, _ = world()
    result = run(vault, tool, arguments)
    text = result.content[0].text
    assert result.is_error and named in text and "Traceback" not in text and 'File "' not in text


def test_req_70_the_server_serves_a_valid_call_after_an_error():
    vault, _ = world()

    async def session():
        async with Client(vault) as client:
            bad = await client.call_tool("backlinks", {"path": "Missing.md"})
            good = await client.call_tool("backlinks", {"path": "A.md"})
            return bad, good

    bad, good = anyio.run(session)
    assert bad.is_error and not good.is_error and payload(good) == ["B.md"]


def test_req_73_a_store_that_is_down_is_a_tool_error_naming_the_service():
    vault, _ = world(query=Down())
    result = run(vault, "unresolved_links", {})
    assert result.is_error and "neo4j" in result.content[0].text


def test_req_73_a_gateway_that_is_down_is_a_tool_error_naming_the_gateway():
    from researchadapters.gateway_llm import GatewayUnavailable

    def broken(mode):
        raise GatewayUnavailable("no provider")

    vault, _ = world(retrievers=broken)
    result = run(vault, "search_notes", {"q": "x", "mode": "global"})
    assert (
        result.is_error
        and "gateway" in result.content[0].text
        and "no provider" not in result.content[0].text
    )


def test_req_70_stale_communities_in_global_mode_say_how_to_refresh_them():
    from researchcore.retrieval.global_ import StaleCommunities

    def stale(mode):
        raise StaleCommunities("summaries do not match the index")

    vault, _ = world(retrievers=stale)
    result = run(vault, "search_notes", {"q": "x", "mode": "global"})
    assert result.is_error and "python -m ingest communities" in result.content[0].text


def test_req_70_an_unexpected_failure_is_an_internal_error_with_no_detail():
    def broken(mode):
        raise KeyError("secret detail")

    vault, _ = world(retrievers=broken)
    result = run(vault, "search_notes", {"q": "x"})
    assert result.is_error and "internal error" in result.content[0].text
    assert "secret detail" not in result.content[0].text


def test_req_71_without_consent_a_tool_result_carries_no_text():
    vault, graph = world(consent=False)
    assert payload(run(vault, "search_notes", {"q": "text of C.md"}))[0]["text"] is None
    note = payload(run(vault, "get_note", {"path": "A.md"}))
    assert note["text"] is None and "text of A.md" not in json.dumps(note)
    assert all(c["summary"] is None for c in payload(run(graph, "community_summaries", {})))
