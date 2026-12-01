"""Health and system information."""

from __future__ import annotations

import asyncio

from fastapi import APIRouter

from servermind.api.deps import OperatorDep, StateDep

router = APIRouter(tags=["system"])


@router.get("/health")
async def health(state: StateDep, deep: bool = False) -> dict:
    # The health check touches the database; keep it off the event loop so
    # concurrent requests do not serialize behind one another.
    return await asyncio.to_thread(state.health, deep=deep)


@router.get("/system/info")
async def system_info(state: StateDep, _operator: OperatorDep) -> dict:
    payload = await asyncio.to_thread(state.health, deep=True)
    return {
        **payload,
        "host": state.config.host,
        "port": state.config.port,
        "frontend_dist": str(state.paths.frontend_dist) if state.paths.frontend_dist else None,
        "mcp_url": f"http://{state.config.host}:{state.config.port}/mcp",
        "mcp_enabled": state.config.mcp_enabled,
        "data_dir": str(state.paths.root),
    }
