"""HTTP agent API. Mirrors the MCP tools for the stdio bridge and tests."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field

from servermind.api.deps import AgentDep, StateDep

router = APIRouter(prefix="/agent", tags=["agent"])


class AccessRequestCreate(BaseModel):
    profile_id: str
    reason: str = Field(min_length=1, max_length=2000)
    requested_ttl_seconds: int = Field(default=900, ge=60, le=86400)


class ClaimRequest(BaseModel):
    server: str
    ttl_seconds: int | None = Field(default=None, ge=1, le=604800)


class RenewRequest(BaseModel):
    ttl_seconds: int | None = Field(default=None, ge=1, le=604800)


class ExecRequest(BaseModel):
    command: str = Field(min_length=1)
    timeout_sec: int | None = Field(default=None, ge=1, le=86400)


class ScriptRequest(BaseModel):
    script: str = Field(min_length=1)
    timeout_sec: int | None = Field(default=None, ge=1, le=86400)


class UploadRequest(BaseModel):
    local_path: str
    remote_path: str


class TerminalRequest(BaseModel):
    input: str = Field(min_length=1)
    timeout_sec: int = Field(default=60, ge=1, le=600)


@router.get("/me")
async def me(state: StateDep, agent: AgentDep) -> dict[str, Any]:
    return state.agents.public(agent)


@router.get("/servers")
async def list_servers(state: StateDep, agent: AgentDep) -> dict[str, Any]:
    return await state.build_agent_operations(agent).list_servers()


@router.post("/access-requests", status_code=201)
async def request_access(
    payload: AccessRequestCreate, state: StateDep, agent: AgentDep
) -> dict[str, Any]:
    return await state.build_agent_operations(agent).request_access(
        profile_id=payload.profile_id,
        reason=payload.reason,
        requested_ttl_seconds=payload.requested_ttl_seconds,
    )


@router.get("/access-requests")
async def list_access_requests(state: StateDep, agent: AgentDep) -> dict[str, Any]:
    return await state.build_agent_operations(agent).list_access_requests()


@router.get("/leases")
async def list_leases(state: StateDep, agent: AgentDep) -> dict[str, Any]:
    return await state.build_agent_operations(agent).list_my_leases()


@router.post("/leases", status_code=201)
async def claim_lease(payload: ClaimRequest, state: StateDep, agent: AgentDep) -> dict[str, Any]:
    return await state.build_agent_operations(agent).claim_server(
        server=payload.server, ttl_seconds=payload.ttl_seconds
    )


@router.get("/leases/{lease_id}")
async def lease_status(lease_id: str, state: StateDep, agent: AgentDep) -> dict[str, Any]:
    return await state.build_agent_operations(agent).get_lease_status(lease_id=lease_id)


@router.post("/leases/{lease_id}/renew")
async def renew_lease(
    lease_id: str,
    payload: RenewRequest,
    state: StateDep,
    agent: AgentDep,
) -> dict[str, Any]:
    return await state.build_agent_operations(agent).renew_lease(
        lease_id=lease_id, ttl_seconds=payload.ttl_seconds
    )


@router.delete("/leases/{lease_id}")
async def release_lease(lease_id: str, state: StateDep, agent: AgentDep) -> dict[str, Any]:
    return await state.build_agent_operations(agent).release_lease(lease_id=lease_id)


@router.post("/leases/{lease_id}/exec")
async def execute_command(
    lease_id: str,
    payload: ExecRequest,
    state: StateDep,
    agent: AgentDep,
) -> dict[str, Any]:
    return await state.build_agent_operations(agent).execute_command(
        lease_id=lease_id, command=payload.command, timeout_sec=payload.timeout_sec
    )


@router.post("/leases/{lease_id}/script")
async def execute_script(
    lease_id: str,
    payload: ScriptRequest,
    state: StateDep,
    agent: AgentDep,
) -> dict[str, Any]:
    return await state.build_agent_operations(agent).execute_script(
        lease_id=lease_id, script=payload.script, timeout_sec=payload.timeout_sec
    )


@router.post("/leases/{lease_id}/upload")
async def upload_file(
    lease_id: str,
    payload: UploadRequest,
    state: StateDep,
    agent: AgentDep,
) -> dict[str, Any]:
    return await state.build_agent_operations(agent).upload_file(
        lease_id=lease_id,
        local_path=payload.local_path,
        remote_path=payload.remote_path,
    )


@router.get("/leases/{lease_id}/stats")
async def server_stats(lease_id: str, state: StateDep, agent: AgentDep) -> dict[str, Any]:
    return await state.build_agent_operations(agent).get_server_stats(lease_id=lease_id)


@router.post("/leases/{lease_id}/terminal")
async def terminal_input(
    lease_id: str,
    payload: TerminalRequest,
    state: StateDep,
    agent: AgentDep,
) -> dict[str, Any]:
    return await state.build_agent_operations(agent).send_terminal_input(
        lease_id=lease_id, input=payload.input, timeout_sec=payload.timeout_sec
    )


@router.get("/logs")
async def read_logs(
    state: StateDep,
    agent: AgentDep,
    limit: int = Query(default=50, ge=1, le=500),
) -> dict[str, Any]:
    return await state.build_agent_operations(agent).read_logs(limit=limit)
