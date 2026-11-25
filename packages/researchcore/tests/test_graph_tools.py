from researchcore.graph import tools
from researchcore.indexing import NoteGraph, ResolvedLink
from researchcore.testing import FakeGraphQuery, FakeGraphStore, FakeVectorStore


def hub_with(n: int) -> FakeGraphQuery:
    graph = FakeGraphStore()
    graph.upsert_note(NoteGraph("Hub.md", "Hub", "h", 1.0, False, (), (), (), ()))
    for i in range(n):
        link = ResolvedLink("note", "Hub.md", "hub", "hub")
        graph.upsert_note(NoteGraph(f"N{i:03d}.md", f"N{i}", "h", 1.0, False, (), (), (), (link,)))
    return FakeGraphQuery(graph, FakeVectorStore())


def test_req_46_graph_tools_are_parameterized_read_only_and_capped():
    graph = hub_with(120)
    assert len(tools.backlinks(graph, "Hub.md", limit=1000)) == tools.MAX_ROWS
    assert len(tools.orphans(graph, limit=1000)) == tools.MAX_ROWS
    assert tools.backlinks(graph, "Hub.md", limit=0) == ["N000.md"]  # at least one row
    assert tools.central(graph, limit=3)[0][0] == "Hub.md"
    assert tools.shortest_path(graph, "N000.md", "N001.md", max_hops=99) == ["N000.md", "Hub.md", "N001.md"]
    assert tools.unresolved(graph) == []
