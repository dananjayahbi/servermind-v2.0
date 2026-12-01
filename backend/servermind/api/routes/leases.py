"""Operator lease inspection and revocation."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query

from servermind.api.deps import OperatorDep, StateDep

router = APIRouter(tags=["leases"])


@router.get("/leases")
async def list_leases(
    state: StateDep,
    _operator: OperatorDep,
    status: str | None = Query(default=None),
    agent_id: str | None = Query(default=None),
) -> list[dict[str, Any]]:
    return state.leases.list(status=status, agent_id=agent_id)


@router.get("/leases/{lease_id}")
async def get_lease(lease_id: str, state: StateDep, _operator: OperatorDep) -> dict[str, Any]:
    return state.leases.get(lease_id)


@router.delete("/leases/{lease_id}")
async def revoke_lease(lease_id: str, state: StateDep, _operator: OperatorDep) -> dict[str, Any]:
    return state.leases.revoke(lease_id)
