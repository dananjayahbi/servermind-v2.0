"""Plugin and extension status API (DEV-06/07/08)."""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter

from servermind.api.deps import OperatorDep, StateDep

router = APIRouter(tags=["plugins"])


@router.get("/plugins")
async def list_plugins(state: StateDep, _operator: OperatorDep) -> dict[str, Any]:
    return state.plugins.status()


@router.post("/plugins/reload")
async def reload_plugins(state: StateDep, _operator: OperatorDep) -> dict[str, Any]:
    result = await asyncio.to_thread(state.plugins.reload)
    result["mcp_restart_required"] = True
    return result


@router.get("/plugins/nodes")
async def list_nodes(state: StateDep, _operator: OperatorDep) -> list[dict[str, Any]]:
    return state.plugins.status()["workflow_nodes"]


@router.get("/plugins/tools")
async def list_tools(state: StateDep, _operator: OperatorDep) -> list[dict[str, Any]]:
    return state.plugins.status()["mcp_tools"]
