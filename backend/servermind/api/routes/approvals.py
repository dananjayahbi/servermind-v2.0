"""Operator review of agent approval requests."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field

from servermind.api.deps import OperatorDep, StateDep

router = APIRouter(tags=["approvals"])


class ResolveRequest(BaseModel):
    note: str | None = Field(default=None, max_length=4000)


@router.get("/approvals")
async def list_approvals(
    state: StateDep,
    _operator: OperatorDep,
    status: str | None = Query(default=None),
    agent_id: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
) -> list[dict[str, Any]]:
    return state.approvals.list(status=status, agent_id=agent_id, limit=limit)


@router.get("/approvals/{approval_id}")
async def get_approval(
    approval_id: str, state: StateDep, _operator: OperatorDep
) -> dict[str, Any]:
    return state.approvals.get(approval_id)


@router.post("/approvals/{approval_id}/approve")
async def approve(
    approval_id: str,
    payload: ResolveRequest,
    state: StateDep,
    operator: OperatorDep,
) -> dict[str, Any]:
    data = state.approvals.resolve(
        approval_id, approved=True, actor=operator, note=payload.note
    )
    state.broker.publish("approval.changed", {"action": "approved", "approval": data})
    return data


@router.post("/approvals/{approval_id}/reject")
async def reject(
    approval_id: str,
    payload: ResolveRequest,
    state: StateDep,
    operator: OperatorDep,
) -> dict[str, Any]:
    data = state.approvals.resolve(
        approval_id, approved=False, actor=operator, note=payload.note
    )
    state.broker.publish("approval.changed", {"action": "rejected", "approval": data})
    return data
