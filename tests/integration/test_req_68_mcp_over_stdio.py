"""vault-mcp as a real stdio subprocess over neo4j-test and the real e5 model (REQ-68)."""
import sys

import anyio
import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from researchadapters.e5_embedder import E5Embedder
from researchadapters.fs_vault import FsVault
from researchadapters.neo4j_graph import Neo4jGraphStore
from researchadapters.neo4j_vectors import Neo4jVectorStore
from researchcore.indexing import Indexer
from researchcore.testing import FakeClock
from researchcore.vault import IndexPolicy

pytestmark = pytest.mark.integration

NOTES = {
    "Retrieval/Chunking.md": "# Chunking\nSplit long documents into overlapping chunks. See [[Embeddings]].",
    "Retrieval/Embeddings.md": "# Embeddings\nDense vectors capture meaning. Back to [[Chunking]].",
    "Lonely.md": "# Lonely\nSourdough bread needs a long, slow fermentation.",
}
TOOLS = {"search_notes", "get_note", "backlinks", "unresolved_links", "orphans", "notes_by_tag"}


@pytest.fixture
def indexed(tmp_path, neo4j_conn):
    vault = tmp_path / "vault"
    for rel, text in NOTES.items():
        (vault / rel).parent.mkdir(parents=True, exist_ok=True)
        (vault / rel).write_text(text, encoding="utf-8")
    graph, vectors = Neo4jGraphStore(*neo4j_conn), Neo4jVectorStore(*neo4j_conn)
    try:
        Indexer(FsVault(vault), graph, vectors, E5Embedder(), FakeClock(), IndexPolicy()).full_index()
    finally:
        graph.close()
        vectors.close()
    return neo4j_conn


def server_params(conn, cwd):
    """The real server, from an empty folder so no `.env` is read; the settings come from this env only."""
    env = {"NEO4J_URI": conn[0], "NEO4J_USER": conn[1], "NEO4J_PASSWORD": conn[2],
           "VAULT_CLOUD_CONSENT": "true"}
    args = ["-m", "mcp_servers", "vault"]
    return StdioServerParameters(command=sys.executable, args=args, env=env, cwd=cwd)


async def scenario(params):
    with anyio.fail_after(180):  # the first search loads e5
        async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
            await session.initialize()
            tools = {tool.name for tool in (await session.list_tools()).tools}
            orphans = await session.call_tool("orphans", {})
            search = {"q": "splitting documents into chunks", "mode": "vector"}
            hits = await session.call_tool("search_notes", search)
            bad = await session.call_tool("orphans", {"limit": 0})
            after = await session.call_tool("orphans", {})
    return tools, orphans, hits, bad, after


def test_req_68_vault_server_answers_over_real_stdio_and_survives_a_tool_error(indexed, tmp_path):
    cwd = tmp_path / "empty"
    cwd.mkdir()
    tools, orphans, hits, bad, after = anyio.run(scenario, server_params(indexed, cwd))

    assert tools == TOOLS
    assert not orphans.is_error and orphans.structured_content["result"] == ["Lonely.md"]
    assert not hits.is_error
    found = [hit["path"] for hit in hits.structured_content["result"]]
    assert "Retrieval/Chunking.md" in found
    assert bad.is_error and "Traceback" not in bad.content[0].text
    assert not after.is_error and after.structured_content["result"] == ["Lonely.md"]
