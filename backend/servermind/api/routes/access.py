"""Access request review and approval."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query
from pydantic import BaseModel

from servermind.api.deps import OperatorDep, StateDep

router = APIRouter(tags=["access"])


class ApproveRequest(BaseModel):
    alias: str | None = None
    note: str | None = None


class RejectRequest(BaseModel):
    note: str | None = None


@router.get("/access-requests")
async def list_access_requests(
    state: StateDep,
    _operator: OperatorDep,
    status: str | None = Query(default=None),
) -> list[dict[str, Any]]:
    return state.access.list(status=status)


@router.post("/access-requests/{request_id}/approve")
async def approve_access_request(
    request_id: str,
    payload: ApproveRequest,
    state: StateDep,
    _operator: OperatorDep,
) -> dict[str, Any]:
    return state.access.approve(request_id, alias=payload.alias, note=payload.note)


@router.post("/access-requests/{request_id}/reject")
async def reject_access_request(
    request_id: str,
    payload: RejectRequest,
    state: StateDep,
    _operator: OperatorDep,
) -> dict[str, Any]:
    return state.access.reject(request_id, note=payload.note)
