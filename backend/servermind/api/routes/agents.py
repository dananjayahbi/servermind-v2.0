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
    )
    state.audit.emit(
        category="SECURITY",
        level="INFO",
        action="agent.created",
        message=f"Created agent key '{payload.name}'",
        actor_type="OPERATOR",
        actor_name="operator",
        agent_id=data["id"],
        payload={"key_prefix": data["key_prefix"]},
    )
    state.broker.publish("agent.changed", {"action": "created", "agent": {**data, "api_key": None}})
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
    state.audit.emit(
        category="SECURITY",
        level="WARNING",
        action="agent.revoked",
        message="Agent key revoked",
        actor_type="OPERATOR",
        actor_name="operator",
        agent_id=agent_id,
        payload={"revoked_leases": data["revoked_leases"]},
    )
    state.broker.publish("agent.changed", {"action": "revoked", "agent_id": agent_id})
    return data


@router.delete("/agents/{agent_id}", status_code=204)
async def delete_agent(agent_id: str, state: StateDep, _operator: OperatorDep) -> None:
    state.agents.delete(agent_id)
