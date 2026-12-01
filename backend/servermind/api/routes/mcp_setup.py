"""MCP setup information for the console."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from servermind.api.deps import OperatorDep, StateDep
from servermind.mcp.catalog import (
    CATALOG_VERSION,
    LEASE_CAPABILITY_DESCRIPTIONS,
    PROFILES,
    SCOPE_DESCRIPTIONS,
    tool_names,
)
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
        "catalog_version": CATALOG_VERSION,
        "clients": build_client_snippets(url),
        "tools": tool_names(),
        "profiles": {
            name: {
                "label": profile.label,
                "description": profile.description,
                "scopes": list(profile.scopes),
            }
            for name, profile in PROFILES.items()
        },
        "scopes": SCOPE_DESCRIPTIONS,
        "lease_capabilities": LEASE_CAPABILITY_DESCRIPTIONS,
    }
