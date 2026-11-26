"""The two MCP servers (REQ-68): one decorated function per tool, over the core's tool layer.

Input schemas come from the type hints. A failure reaches the client as a one-line tool error that names the
argument or the service (REQ-70, REQ-73); anything else is `internal error`, and its detail stays in the log.
"""

from __future__ import annotations

import functools
import logging
from collections.abc import Callable
from dataclasses import asdict
from typing import Annotated, Any, Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from researchadapters.gateway_llm import GatewayUnavailable
from researchcore.retrieval.global_ import StaleCommunities
from researchcore.tools import GraphTools, ServiceUnavailable, ToolInputError, VaultTools

log = logging.getLogger("mcp_servers")

Limit = Annotated[int, Field(ge=1, le=50)]


def _as_tool_error(tool: Callable[..., Any]) -> Callable[..., Any]:
    @functools.wraps(tool)
    def guarded(*args: Any, **kwargs: Any) -> Any:
        try:
            return tool(*args, **kwargs)
        except (ToolInputError, ServiceUnavailable) as error:
            raise ToolError(str(error)) from error
        except GatewayUnavailable as error:
            raise ToolError(str(ServiceUnavailable("gateway"))) from error
        except StaleCommunities as error:  # global mode on communities older than the index
            raise ToolError("communities are out of date: run `python -m ingest communities`") from error
        except Exception as error:
            log.exception("tool %s failed", tool.__name__)
            raise ToolError("internal error") from error

    return guarded


def vault_server(tools: VaultTools) -> MCPServer:
    server = MCPServer("vault-mcp")

    @server.tool()
    @_as_tool_error
    def search_notes(q: str, mode: Literal["vector", "local", "global"] = "local") -> list[dict[str, Any]]:
        """Search the vault by meaning. At most 8 hits: note path, heading, score and, with consent, text."""
        return [asdict(hit) for hit in tools.search_notes(q, mode)]

    @server.tool()
    @_as_tool_error
    def get_note(path: str, heading: str | None = None) -> dict[str, Any]:
        """A note from the index: title, tags, headings and, with consent, its text (or one heading's)."""
        return asdict(tools.get_note(path, heading))

    @server.tool()
    @_as_tool_error
    def backlinks(path: str, limit: Limit = 20) -> list[str]:
        """Notes that link to `path`."""
        return tools.backlinks(path, limit)

    @server.tool()
    @_as_tool_error
    def unresolved_links(limit: Limit = 20) -> list[dict[str, Any]]:
        """Link targets that match no note, with how many links point at each."""
        return [asdict(gap) for gap in tools.unresolved_links(limit)]

    @server.tool()
    @_as_tool_error
    def orphans(limit: Limit = 20) -> list[str]:
        """Notes with no links in or out."""
        return tools.orphans(limit)

    @server.tool()
    @_as_tool_error
    def notes_by_tag(tag: str, limit: Limit = 20) -> list[str]:
        """Notes with a tag, nested tags included."""
        return tools.notes_by_tag(tag, limit)

    return server


def graph_server(tools: GraphTools) -> MCPServer:
    server = MCPServer("graph-mcp")

    @server.tool()
    @_as_tool_error
    def shortest_path(a: str, b: str) -> list[str]:
        """The shortest chain of links between two notes; empty if none."""
        return tools.shortest_path(a, b)

    @server.tool()
    @_as_tool_error
    def community_of(note: str) -> dict[str, Any]:
        """The community a note belongs to: its members and, with consent, its summary."""
        return asdict(tools.community_of(note))

    @server.tool()
    @_as_tool_error
    def community_summaries(top_k: Limit = 5) -> list[dict[str, Any]]:
        """The `top_k` largest communities, with their summaries when consent allows."""
        return [asdict(view) for view in tools.community_summaries(top_k)]

    return server
