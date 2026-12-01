"""Streamable HTTP MCP server construction."""

from __future__ import annotations

from typing import Any

from servermind.mcp.tools import build_http_mcp


def create_mcp(app_state: Any):
    mcp = build_http_mcp(app_state)
    mcp_app = mcp.streamable_http_app()
    return mcp, mcp_app
