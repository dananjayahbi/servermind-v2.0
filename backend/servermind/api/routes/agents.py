"""Agent key management."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field

from servermind.api.deps import OperatorDep, StateDep

router = APIRouter(tags=["agents"])


class AgentCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    description: str | None = None
    scopes: list[str] | None = None
    expires_in_days: int | None = Field(default=None, ge=1, le=3650)
    profile: str = "operator"
    approval_mode: str = "review"
    instructions: str | None = None
    rate_limit_per_minute: int | None = Field(default=None, ge=1, le=100000)
    max_concurrent_calls: int | None = Field(default=None, ge=1, le=64)
    max_output_bytes: int | None = Field(default=None, ge=1024, le=268435456)
    tool_allowlist: list[str] | None = None
    argument_policies: dict[str, Any] | None = None
    team: str | None = None
    max_active_leases: int | None = Field(default=None, ge=1, le=10000)
    max_queued_leases: int | None = Field(default=None, ge=1, le=10000)


class AgentUpdate(BaseModel):
    description: str | None = None
    scopes: list[str] | None = None
    profile: str | None = None
    approval_mode: str | None = None
    instructions: str | None = None
    rate_limit_per_minute: int | None = Field(default=None, ge=1, le=100000)
    max_concurrent_calls: int | None = Field(default=None, ge=1, le=64)
    max_output_bytes: int | None = Field(default=None, ge=1024, le=268435456)
    tool_allowlist: list[str] | None = None
    argument_policies: dict[str, Any] | None = None
    team: str | None = None
    max_active_leases: int | None = Field(default=None, ge=1, le=10000)
    max_queued_leases: int | None = Field(default=None, ge=1, le=10000)


@router.get("/agents/meta")
async def agent_meta(state: StateDep, _operator: OperatorDep) -> dict[str, Any]:
    """Profiles, scopes, approval modes, and the tool catalogue for the console."""
    from servermind.mcp.catalog import LEASE_CAPABILITY_DESCRIPTIONS, public_tool_catalog

    return {
        **state.agents.scope_reference(),
        "approval_modes": ["review", "auto"],
        "lease_capabilities": LEASE_CAPABILITY_DESCRIPTIONS,
        "lease_modes": ["EXCLUSIVE", "SHARED_READ"],
        "catalog": public_tool_catalog(),
    }


@router.get("/agents")
async def list_agents(state: StateDep, _operator: OperatorDep) -> list[dict[str, Any]]:
    return state.agents.list()


@router.post("/agents", status_code=201)
async def create_agent(
    payload: AgentCreate, state: StateDep, _operator: OperatorDep
) -> dict[str, Any]:
    data = state.agents.create(
        name=payload.name,
        description=payload.description,
        scopes=payload.scopes,
        expires_in_days=payload.expires_in_days,
        profile=payload.profile,
        approval_mode=payload.approval_mode,
        instructions=payload.instructions,
        rate_limit_per_minute=payload.rate_limit_per_minute,
        max_concurrent_calls=payload.max_concurrent_calls,
        max_output_bytes=payload.max_output_bytes,
        tool_allowlist=payload.tool_allowlist,
        argument_policies=payload.argument_policies,
        team=payload.team,
        max_active_leases=payload.max_active_leases,
        max_queued_leases=payload.max_queued_leases,
    )
    state.audit.emit(
        category="SECURITY",
        level="INFO",
        action="agent.created",
        message=f"Created agent key '{payload.name}' ({payload.profile})",
        actor_type="OPERATOR",
        actor_name="operator",
        agent_id=data["id"],
        payload={
            "key_prefix": data["key_prefix"],
            "profile": payload.profile,
            "approval_mode": payload.approval_mode,
            "scopes": data["scopes"],
        },
    )
    state.broker.publish("agent.changed", {"action": "created", "agent": {**data, "api_key": None}})
    return data


@router.patch("/agents/{agent_id}")
async def update_agent(
    agent_id: str,
    payload: AgentUpdate,
    state: StateDep,
    _operator: OperatorDep,
) -> dict[str, Any]:
    fields = payload.model_dump(exclude_unset=True)
    data = state.agents.update(agent_id, fields)
    state.audit.emit(
        category="SECURITY",
        level="INFO",
        action="agent.updated",
        message="Agent policy updated",
        actor_type="OPERATOR",
        actor_name="operator",
        agent_id=agent_id,
        payload={"fields": sorted(fields)},
    )
    state.broker.publish("agent.changed", {"action": "updated", "agent": data})
    return data


@router.post("/agents/{agent_id}/rotate")
async def rotate_agent(agent_id: str, state: StateDep, _operator: OperatorDep) -> dict[str, Any]:
    data = state.agents.rotate(agent_id)
    state.audit.emit(
        category="SECURITY",
        level="WARNING",
        action="agent.key_rotated",
        message="Agent API key rotated",
        actor_type="OPERATOR",
        actor_name="operator",
        agent_id=agent_id,
        payload={"key_prefix": data["key_prefix"]},
    )
    return data


@router.post("/agents/{agent_id}/revoke")
async def revoke_agent(agent_id: str, state: StateDep, _operator: OperatorDep) -> dict[str, Any]:
    data = state.agents.revoke(agent_id)
    tunnels_closed = state.tunnels.stop_for_agent(agent_id)
    state.audit.emit(
        category="SECURITY",
        level="WARNING",
        action="agent.revoked",
        message="Agent key revoked",
        actor_type="OPERATOR",
        actor_name="operator",
        agent_id=agent_id,
        payload={"revoked_leases": data["revoked_leases"], "tunnels_closed": tunnels_closed},
    )
    state.broker.publish("agent.changed", {"action": "revoked", "agent_id": agent_id})
    return {**data, "tunnels_closed": tunnels_closed}


@router.delete("/agents/{agent_id}", status_code=204)
async def delete_agent(agent_id: str, state: StateDep, _operator: OperatorDep) -> None:
    state.agents.delete(agent_id)
