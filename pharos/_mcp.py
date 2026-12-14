"""Resolve the MCP server class by import availability across mcp 1.x and 2.x."""

from __future__ import annotations

import functools

try:  # mcp 1.x
    from mcp.server.fastmcp import FastMCP
    from mcp.server.fastmcp.exceptions import ToolError
except ImportError:  # mcp 2.x
    from mcp.server.mcpserver import MCPServer as FastMCP
    from mcp.server.mcpserver.exceptions import ToolError

__all__ = ["FastMCP", "ToolError", "tool_errors_as_text"]


def tool_errors_as_text(fn):
    """``fn`` with any exception it raises turned into a ``ToolError`` carrying
    ``<ExcType>: <text>``, so the agent reads why the call failed."""
    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except ToolError:
            raise
        except Exception as exc:
            raise ToolError(f"{type(exc).__name__}: {exc}") from exc
    return wrapper
