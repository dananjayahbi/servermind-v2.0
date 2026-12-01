"""Health and system information."""

from __future__ import annotations

from fastapi import APIRouter

from servermind.api.deps import OperatorDep, StateDep

router = APIRouter(tags=["system"])


@router.get("/health")
async def health(state: StateDep) -> dict:
    return state.health()


@router.get("/system/info")
async def system_info(state: StateDep, _operator: OperatorDep) -> dict:
    return {
        **state.health(),
        "host": state.config.host,
        "port": state.config.port,
        "frontend_dist": str(state.paths.frontend_dist) if state.paths.frontend_dist else None,
        "mcp_url": f"http://{state.config.host}:{state.config.port}/mcp",
        "mcp_enabled": state.config.mcp_enabled,
        "data_dir": str(state.paths.root),
    }
