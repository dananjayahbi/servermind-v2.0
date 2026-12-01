"""Operator lease inspection, scheduling control, and analytics."""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field

from servermind.api.deps import OperatorDep, StateDep
from servermind.services.lease_rules import parse_timestamp

router = APIRouter(tags=["leases"])


class HandoffRequest(BaseModel):
    to_agent: str = Field(min_length=1, max_length=120)
    reason: str = Field(default="handoff", max_length=2000)
    note: str | None = Field(default=None, max_length=4000)


class PreemptRequest(BaseModel):
    reason: str = Field(default="preempted_by_operator", max_length=2000)
    priority: int | None = Field(default=None, ge=0, le=100)


class ReservationCreate(BaseModel):
    published_server_id: str
    agent_id: str
    starts_at: str
    ends_at: str
    priority: int = Field(default=50, ge=0, le=100)
    mode: str = "EXCLUSIVE"
    capabilities: list[str] | None = None
    intent: dict[str, Any] | None = None
    justification: str | None = None


class PoolCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    description: str | None = None
    member_ids: list[str] = Field(default_factory=list)
    max_slots: int | None = Field(default=None, ge=1, le=500)
    enabled: bool = True


class PoolUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    description: str | None = None
    member_ids: list[str] | None = None
    max_slots: int | None = Field(default=None, ge=1, le=500)
    enabled: bool | None = None


@router.get("/leases")
async def list_leases(
    state: StateDep,
    _operator: OperatorDep,
    status: str | None = Query(default=None),
    agent_id: str | None = Query(default=None),
) -> list[dict[str, Any]]:
    return await asyncio.to_thread(state.leases.list, status=status, agent_id=agent_id)


@router.get("/leases/counts")
async def lease_counts(state: StateDep, _operator: OperatorDep) -> dict[str, Any]:
    def build() -> dict[str, Any]:
        return {
            "leases": state.leases.counts(),
            "queue": len(state.leases.list_queue(status="WAITING", limit=1000)),
            "reservations": len(state.leases.list_reservations(status="SCHEDULED"))
            + len(state.leases.list_reservations(status="ACTIVE")),
        }

    return await asyncio.to_thread(build)


@router.get("/leases/analytics")
async def lease_analytics(
    state: StateDep,
    _operator: OperatorDep,
    days: int | None = Query(default=None, ge=1, le=365),
) -> dict[str, Any]:
    return await asyncio.to_thread(state.leases.analytics, days=days)


@router.get("/leases/queue")
async def list_lease_queue(
    state: StateDep,
    _operator: OperatorDep,
    status: str | None = Query(default=None),
    agent_id: str | None = Query(default=None),
    published_server_id: str | None = Query(default=None),
) -> list[dict[str, Any]]:
    return await asyncio.to_thread(
        state.leases.list_queue,
        status=status,
        agent_id=agent_id,
        published_id=published_server_id,
        limit=500,
    )


@router.delete("/leases/queue/{queue_id}")
async def cancel_queue_entry(
    queue_id: str, state: StateDep, _operator: OperatorDep
) -> dict[str, Any]:
    entry = next(
        (row for row in state.leases.list_queue(status=None, limit=1000) if row["id"] == queue_id),
        None,
    )
    if entry is None:
        from servermind.core.errors import QueueEntryNotFoundError

        raise QueueEntryNotFoundError("Queue entry not found", details={"queue_id": queue_id})
    agent = state.agents.get(entry["agent_id"])
    return state.leases.cancel_queue_entry(agent, queue_id)


@router.get("/lease-reservations")
async def list_reservations(
    state: StateDep,
    _operator: OperatorDep,
    status: str | None = Query(default=None),
    agent_id: str | None = Query(default=None),
) -> list[dict[str, Any]]:
    return state.leases.list_reservations(status=status, agent_id=agent_id)


@router.post("/lease-reservations", status_code=201)
async def create_reservation(
    payload: ReservationCreate, state: StateDep, _operator: OperatorDep
) -> dict[str, Any]:
    agent = state.agents.get(payload.agent_id)
    return state.leases.reserve(
        agent,
        server=payload.published_server_id,
        starts_at=parse_timestamp(payload.starts_at, field="starts_at"),
        ends_at=parse_timestamp(payload.ends_at, field="ends_at"),
        priority=payload.priority,
        mode=payload.mode,
        capabilities=payload.capabilities,
        intent=payload.intent,
        justification=payload.justification,
    )


@router.delete("/lease-reservations/{reservation_id}")
async def cancel_reservation(
    reservation_id: str, state: StateDep, _operator: OperatorDep
) -> dict[str, Any]:
    return state.leases.cancel_reservation(None, reservation_id)


@router.get("/server-pools")
async def list_pools(state: StateDep, _operator: OperatorDep) -> list[dict[str, Any]]:
    return state.leases.list_pools()


@router.post("/server-pools", status_code=201)
async def create_pool(
    payload: PoolCreate, state: StateDep, _operator: OperatorDep
) -> dict[str, Any]:
    return state.leases.create_pool(
        name=payload.name,
        description=payload.description,
        member_ids=payload.member_ids,
        max_slots=payload.max_slots,
        enabled=payload.enabled,
    )


@router.put("/server-pools/{pool_id}")
async def update_pool(
    pool_id: str, payload: PoolUpdate, state: StateDep, _operator: OperatorDep
) -> dict[str, Any]:
    return state.leases.update_pool(pool_id, payload.model_dump(exclude_unset=True))


@router.delete("/server-pools/{pool_id}", status_code=204)
async def delete_pool(pool_id: str, state: StateDep, _operator: OperatorDep) -> None:
    state.leases.delete_pool(pool_id)


@router.get("/leases/{lease_id}")
async def get_lease(lease_id: str, state: StateDep, _operator: OperatorDep) -> dict[str, Any]:
    return state.leases.get(lease_id)


@router.delete("/leases/{lease_id}")
async def revoke_lease(lease_id: str, state: StateDep, _operator: OperatorDep) -> dict[str, Any]:
    return state.leases.revoke(lease_id)


@router.post("/leases/{lease_id}/preempt")
async def preempt_lease(
    lease_id: str,
    payload: PreemptRequest,
    state: StateDep,
    _operator: OperatorDep,
) -> dict[str, Any]:
    return state.leases.preempt(
        lease_id,
        actor_name="operator",
        reason=payload.reason,
        priority=payload.priority,
    )


@router.post("/leases/{lease_id}/handoff")
async def handoff_lease(
    lease_id: str,
    payload: HandoffRequest,
    state: StateDep,
    _operator: OperatorDep,
) -> dict[str, Any]:
    return state.leases.transfer(
        lease_id,
        to_agent=payload.to_agent,
        actor_name="operator",
        reason=payload.reason,
        note=payload.note,
    )
