"""SSH local port forwarding."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field

from servermind.api.deps import OperatorDep, StateDep

router = APIRouter(tags=["tunnels"])


class TunnelStart(BaseModel):
    connection_id: str
    local_port: int = Field(ge=1, le=65535)
    remote_host: str = "localhost"
    remote_port: int = Field(default=80, ge=1, le=65535)


@router.get("/tunnels")
async def list_tunnels(state: StateDep, _operator: OperatorDep) -> list[dict[str, Any]]:
    return state.tunnels.list()


@router.post("/tunnels", status_code=201)
async def start_tunnel(
    payload: TunnelStart, state: StateDep, _operator: OperatorDep
) -> dict[str, Any]:
    return state.tunnels.start(
        connection_id=payload.connection_id,
        local_port=payload.local_port,
        remote_host=payload.remote_host,
        remote_port=payload.remote_port,
    )


@router.delete("/tunnels/{tunnel_id}")
async def stop_tunnel(tunnel_id: str, state: StateDep, _operator: OperatorDep) -> dict[str, Any]:
    return state.tunnels.stop(tunnel_id)
