"""`python -m mcp_servers vault|graph`: one MCP server over stdio. Logs go to stderr, not stdout."""

import argparse
import logging
import os
import sys
from collections.abc import Callable, Mapping
from pathlib import Path

from mcp.server.mcpserver import MCPServer

from mcp_servers.servers import graph_server, vault_server
from mcp_servers.settings import McpSettings
from mcp_servers.wiring import build_graph_tools, build_vault_tools
from researchadapters.dotenv import environment

Serve = Callable[[MCPServer], None]


def _stdio(server: MCPServer) -> None:
    server.run("stdio")


def main(argv: list[str] | None = None, env: Mapping[str, str] | None = None, serve: Serve = _stdio) -> int:
    parser = argparse.ArgumentParser(prog="mcp_servers", description=__doc__)
    parser.add_argument("server", choices=("vault", "graph"))
    args = parser.parse_args(argv)
    logging.basicConfig(stream=sys.stderr, level=logging.INFO)
    settings = McpSettings.from_env(environment(Path(".env"), os.environ) if env is None else env)
    if args.server == "vault":
        vault_tools, close = build_vault_tools(settings)
        server = vault_server(vault_tools)
    else:
        graph_tools, close = build_graph_tools(settings)
        server = graph_server(graph_tools)
    try:
        serve(server)
    finally:
        close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
