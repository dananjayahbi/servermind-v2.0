"""Operator-created connections and command execution."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field

from servermind.api.deps import OperatorDep, StateDep

router = APIRouter(tags=["connections"])


class ConnectionCreate(BaseModel):
    profile_id: str
    kind: Literal["workflow", "terminal", "operator"] = "workflow"


class ExecRequest(BaseModel):
    command: str = Field(min_length=1)
    timeout_sec: int | None = Field(default=None, ge=1, le=86400)
    script: bool = False


@router.get("/connections")
async def list_connections(state: StateDep, _operator: OperatorDep) -> list[dict[str, Any]]:
    return state.connections.list()


@router.get("/connections/{connection_id}")
async def get_connection(
    connection_id: str, state: StateDep, _operator: OperatorDep
) -> dict[str, Any]:
    return state.connections.get(connection_id)


@router.post("/connections", status_code=201)
async def create_connection(
    payload: ConnectionCreate, state: StateDep, _operator: OperatorDep
) -> dict[str, Any]:
    return state.connections.create(profile_id=payload.profile_id, kind=payload.kind)


@router.delete("/connections/{connection_id}", status_code=204)
async def delete_connection(connection_id: str, state: StateDep, _operator: OperatorDep) -> None:
    state.connections.disconnect(connection_id)


@router.post("/connections/{connection_id}/reconnect")
async def reconnect_connection(
    connection_id: str, state: StateDep, _operator: OperatorDep
) -> dict[str, Any]:
    return state.connections.reconnect(connection_id)


@router.post("/connections/{connection_id}/exec")
async def exec_on_connection(
    connection_id: str,
    payload: ExecRequest,
    state: StateDep,
    _operator: OperatorDep,
) -> dict[str, Any]:
    import asyncio

    return await asyncio.to_thread(
        state.commands.execute_operator,
        connection_id=connection_id,
        command=payload.command,
        timeout_sec=payload.timeout_sec,
        script=payload.script,
    )


@router.get("/connections/{connection_id}/stats")
async def connection_stats(
    connection_id: str, state: StateDep, _operator: OperatorDep
) -> dict[str, Any]:
    import asyncio

    return await asyncio.to_thread(state.commands.stats_for_connection, connection_id)
