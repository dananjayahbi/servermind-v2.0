"""HTTP agent API. Mirrors the MCP tools for the stdio bridge and tests."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field

from servermind.api.deps import AgentDep, StateDep

router = APIRouter(prefix="/agent", tags=["agent"])

AGENT_OPS = {
    "get_capabilities",
    "check_access",
    "get_tool_catalog",
    "list_error_codes",
    "get_agent_diagnostics",
    "get_server_memory",
    "set_server_memory",
    "chat_ops",
    "list_servers",
    "request_access",
    "list_access_requests",
    "claim_server",
    "heartbeat_lease",
    "renew_lease",
    "release_lease",
    "get_lease_status",
    "list_my_leases",
    "join_lease_queue",
    "list_lease_queue",
    "cancel_queue_entry",
    "claim_lease_bundle",
    "release_lease_bundle",
    "reserve_server",
    "list_reservations",
    "cancel_reservation",
    "request_lease_handoff",
    "complete_lease_handoff",
    "get_lease_analytics",
    "list_server_pools",
    "execute_command",
    "execute_script",
    "explain_command",
    "batch_execute",
    "file_list",
    "file_stat",
    "file_read",
    "file_search",
    "upload_file",
    "sync_directory",
    "start_tunnel",
    "list_tunnels",
    "stop_tunnel",
    "service_action",
    "send_terminal_input",
    "get_server_stats",
    "read_logs",
    "request_approval",
    "check_approval",
    "set_workspace_context",
    "get_workspace_context",
    "clear_workspace_context",
    "list_gateways",
    "call_peer_tool",
    "list_workflows",
    "run_workflow",
    "list_deploy_targets",
    "preview_deployment",
    "start_deployment",
    "get_deployment",
    "list_releases",
    "rollback_deployment",
    "list_traces",
    "get_trace",
    "search_correlation",
    "tail_server_logs",
}


class OperationRequest(BaseModel):
    method: str = Field(min_length=1, max_length=80)
    args: dict[str, Any] = Field(default_factory=dict)


class AccessRequestCreate(BaseModel):
    profile_id: str
    reason: str = Field(min_length=1, max_length=2000)
    requested_ttl_seconds: int = Field(default=900, ge=60, le=86400)
    idempotency_key: str | None = Field(default=None, max_length=200)


class ClaimRequest(BaseModel):
    server: str
    ttl_seconds: int | None = Field(default=None, ge=1, le=604800)
    mode: str = "EXCLUSIVE"
    capabilities: list[str] | None = None
    priority: int | None = Field(default=None, ge=0, le=100)
    preemptible: bool = True
    intent: dict[str, Any] | None = None
    break_glass: bool = False
    justification: str | None = None
    wait: bool = False
    wait_seconds: int | None = Field(default=None, ge=30, le=604800)
    preempt: bool = True
    affinity_tags: list[str] | None = None
    anti_affinity_tags: list[str] | None = None
    pool: str | None = None
    approval_id: str | None = None
    idempotency_key: str | None = Field(default=None, max_length=200)


class RenewRequest(BaseModel):
    ttl_seconds: int | None = Field(default=None, ge=1, le=604800)
    idempotency_key: str | None = Field(default=None, max_length=200)


class ExecRequest(BaseModel):
    command: str = Field(min_length=1)
    timeout_sec: int | None = Field(default=None, ge=1, le=86400)
    dry_run: bool = False
    approval_id: str | None = None
    idempotency_key: str | None = Field(default=None, max_length=200)


class ScriptRequest(BaseModel):
    script: str = Field(min_length=1)
    timeout_sec: int | None = Field(default=None, ge=1, le=86400)
    dry_run: bool = False
    approval_id: str | None = None
    idempotency_key: str | None = Field(default=None, max_length=200)


class UploadRequest(BaseModel):
    local_path: str
    remote_path: str
    dry_run: bool = False
    idempotency_key: str | None = Field(default=None, max_length=200)


class TerminalRequest(BaseModel):
    input: str = Field(min_length=1)
    timeout_sec: int = Field(default=60, ge=1, le=600)
    idempotency_key: str | None = Field(default=None, max_length=200)


@router.post("/ops")
async def agent_operation(
    payload: OperationRequest, state: StateDep, agent: AgentDep
) -> dict[str, Any]:
    """Single dispatch point used by the stdio bridge.

    The method allowlist is explicit; private helpers and service objects are not
    reachable. Authorization, policy, idempotency, and approvals are enforced by
    AgentOperations exactly as they are over Streamable HTTP.
    """
    from servermind.core.errors import ValidationError
    from servermind.mcp.custom import CUSTOM_TOOL_SPECS

    allowed = AGENT_OPS | set(CUSTOM_TOOL_SPECS)
    if payload.method not in allowed:
        raise ValidationError(
            f"Unknown agent operation: {payload.method}",
            details={"allowed": sorted(allowed)},
        )
    if any(key.startswith("_") or key == "self" for key in payload.args):
        raise ValidationError("Reserved argument name")
    ops = state.build_agent_operations(agent)
    async with state.budget.slot(agent.id, state.concurrency_limit(agent)):
        if payload.method in CUSTOM_TOOL_SPECS:
            return await ops.call_custom_tool(payload.method, payload.args)
        method = getattr(ops, payload.method)
        return await method(**payload.args)


@router.get("/capabilities")
async def capabilities(state: StateDep, agent: AgentDep) -> dict[str, Any]:
    return await state.build_agent_operations(agent).get_capabilities()


@router.get("/diagnostics")
async def diagnostics(state: StateDep, agent: AgentDep) -> dict[str, Any]:
    return await state.build_agent_operations(agent).get_agent_diagnostics()


@router.get("/tools")
async def tool_catalog(state: StateDep, agent: AgentDep) -> dict[str, Any]:
    return await state.build_agent_operations(agent).get_tool_catalog()


@router.get("/errors")
async def error_codes(state: StateDep, agent: AgentDep) -> dict[str, Any]:
    return await state.build_agent_operations(agent).list_error_codes()


@router.get("/tunnels")
async def list_tunnels(state: StateDep, agent: AgentDep) -> dict[str, Any]:
    return await state.build_agent_operations(agent).list_tunnels()


@router.delete("/tunnels/{tunnel_id}")
async def stop_tunnel(tunnel_id: str, state: StateDep, agent: AgentDep) -> dict[str, Any]:
    return await state.build_agent_operations(agent).stop_tunnel(tunnel_id=tunnel_id)


@router.get("/approvals")
async def list_approvals(state: StateDep, agent: AgentDep) -> dict[str, Any]:
    return {"approvals": state.approvals.list(agent_id=agent.id, limit=100)}


@router.get("/approvals/{approval_id}")
async def get_approval(approval_id: str, state: StateDep, agent: AgentDep) -> dict[str, Any]:
    return state.approvals.get(approval_id, agent=agent)


@router.get("/context")
async def get_context(state: StateDep, agent: AgentDep) -> dict[str, Any]:
    return await state.build_agent_operations(agent).get_workspace_context()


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
        idempotency_key=payload.idempotency_key,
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
        server=payload.server,
        ttl_seconds=payload.ttl_seconds,
        mode=payload.mode,
        capabilities=payload.capabilities,
        priority=payload.priority,
        preemptible=payload.preemptible,
        intent=payload.intent,
        break_glass=payload.break_glass,
        justification=payload.justification,
        wait=payload.wait,
        wait_seconds=payload.wait_seconds,
        preempt=payload.preempt,
        affinity_tags=payload.affinity_tags,
        anti_affinity_tags=payload.anti_affinity_tags,
        pool=payload.pool,
        approval_id=payload.approval_id,
        idempotency_key=payload.idempotency_key,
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
        lease_id=lease_id,
        ttl_seconds=payload.ttl_seconds,
        idempotency_key=payload.idempotency_key,
    )


@router.post("/leases/{lease_id}/heartbeat")
async def heartbeat_lease(
    lease_id: str,
    payload: RenewRequest,
    state: StateDep,
    agent: AgentDep,
) -> dict[str, Any]:
    return await state.build_agent_operations(agent).heartbeat_lease(
        lease_id=lease_id, ttl_seconds=payload.ttl_seconds
    )


@router.get("/lease-queue")
async def list_lease_queue(state: StateDep, agent: AgentDep) -> dict[str, Any]:
    return await state.build_agent_operations(agent).list_lease_queue()


@router.delete("/leases/{lease_id}")
async def release_lease(
    lease_id: str,
    state: StateDep,
    agent: AgentDep,
    idempotency_key: str | None = Query(default=None, max_length=200),
) -> dict[str, Any]:
    return await state.build_agent_operations(agent).release_lease(
        lease_id=lease_id, idempotency_key=idempotency_key
    )


@router.post("/leases/{lease_id}/exec")
async def execute_command(
    lease_id: str,
    payload: ExecRequest,
    state: StateDep,
    agent: AgentDep,
) -> dict[str, Any]:
    return await state.build_agent_operations(agent).execute_command(
        lease_id=lease_id,
        command=payload.command,
        timeout_sec=payload.timeout_sec,
        dry_run=payload.dry_run,
        approval_id=payload.approval_id,
        idempotency_key=payload.idempotency_key,
    )


@router.post("/leases/{lease_id}/script")
async def execute_script(
    lease_id: str,
    payload: ScriptRequest,
    state: StateDep,
    agent: AgentDep,
) -> dict[str, Any]:
    return await state.build_agent_operations(agent).execute_script(
        lease_id=lease_id,
        script=payload.script,
        timeout_sec=payload.timeout_sec,
        dry_run=payload.dry_run,
        approval_id=payload.approval_id,
        idempotency_key=payload.idempotency_key,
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
        dry_run=payload.dry_run,
        idempotency_key=payload.idempotency_key,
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
        lease_id=lease_id,
        input=payload.input,
        timeout_sec=payload.timeout_sec,
        idempotency_key=payload.idempotency_key,
    )


@router.get("/logs")
async def read_logs(
    state: StateDep,
    agent: AgentDep,
    limit: int = Query(default=50, ge=1, le=500),
) -> dict[str, Any]:
    return await state.build_agent_operations(agent).read_logs(limit=limit)
