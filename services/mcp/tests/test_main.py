"""`python -m mcp_servers vault|graph`: the real wiring and the entry point (REQ-68, REQ-73)."""

from test_servers import run

from mcp_servers import graph_server, vault_server


def test_req_73_the_real_wiring_names_neo4j_when_it_is_down():
    from mcp_servers.settings import McpSettings
    from mcp_servers.wiring import build_graph_tools, build_vault_tools

    dead = McpSettings.from_env({"NEO4J_URI": "bolt://127.0.0.1:1"})
    vault_tools, close_vault = build_vault_tools(dead)
    graph_tools, close_graph = build_graph_tools(dead)
    try:
        for server, tool in (
            (vault_server(vault_tools), "orphans"),
            (graph_server(graph_tools), "community_summaries"),
        ):
            result = run(server, tool)
            assert result.is_error and "neo4j" in result.content[0].text
    finally:
        close_vault()
        close_graph()


def test_req_68_main_serves_the_server_chosen_on_the_command_line():
    from mcp_servers.__main__ import main

    served = []
    for name in ("vault", "graph"):
        assert main([name], {"NEO4J_URI": "bolt://127.0.0.1:1"}, serve=served.append) == 0
    assert [server.name for server in served] == ["vault-mcp", "graph-mcp"]
