"""MCP setup information for the console."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from servermind.api.deps import OperatorDep, StateDep
from servermind.mcp.clients import build_client_snippets

router = APIRouter(tags=["mcp"])


@router.get("/mcp/info")
async def mcp_info(state: StateDep, _operator: OperatorDep) -> dict[str, Any]:
    url = f"http://{state.config.host}:{state.config.port}/mcp"
    return {
        "enabled": state.config.mcp_enabled and bool(state.settings.get("mcp_enabled", True)),
        "url": url,
        "transport": "streamable-http",
        "stateless": True,
        "stdio_command": "servermind-mcp",
        "clients": build_client_snippets(url),
        "tools": [
            "list_servers",
            "request_server_access",
            "list_access_requests",
            "claim_server",
            "renew_lease",
            "release_lease",
            "get_lease_status",
            "list_my_leases",
            "execute_command",
            "execute_script",
            "upload_file",
            "get_server_stats",
            "send_terminal_input",
            "read_logs",
        ],
    }
