"""Reliability operations API (REL-01..REL-12)."""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, Query

from servermind.api.deps import OperatorDep, StateDep

router = APIRouter(prefix="/reliability", tags=["reliability"])


@router.get("/status")
async def status(state: StateDep, _operator: OperatorDep) -> dict[str, Any]:
    return await asyncio.to_thread(state.reliability.status_board)


@router.get("/dependencies")
async def dependencies(state: StateDep, _operator: OperatorDep) -> dict[str, Any]:
    return state.reliability.dependencies()


@router.get("/history")
async def history(
    state: StateDep,
    _operator: OperatorDep,
    limit: int = Query(default=100, ge=1, le=1000),
) -> list[dict[str, Any]]:
    return state.reliability.health_history(limit)


@router.post("/synthetic")
async def synthetic(state: StateDep, _operator: OperatorDep) -> dict[str, Any]:
    return await asyncio.to_thread(state.reliability.synthetic)


@router.get("/breakers")
async def breakers(
    state: StateDep, _operator: OperatorDep, key: str | None = Query(default=None)
) -> Any:
    return state.reliability.breaker_state(key)


@router.post("/breakers/reset")
async def reset_breakers(
    state: StateDep, _operator: OperatorDep, payload: dict[str, Any] | None = None
) -> dict[str, Any]:
    return state.reliability.reset_breakers((payload or {}).get("key"))


@router.post("/resume-interrupted")
async def resume_interrupted(
    state: StateDep, _operator: OperatorDep, payload: dict[str, Any] | None = None
) -> dict[str, Any]:
    return await asyncio.to_thread(
        state.reliability.resume_interrupted, limit=int((payload or {}).get("limit") or 50)
    )


@router.get("/runbooks")
async def failure_runbooks(state: StateDep, _operator: OperatorDep) -> list[dict[str, Any]]:
    return state.reliability.failure_runbooks()


@router.post("/runbooks/{signature}")
async def run_runbook(
    state: StateDep, _operator: OperatorDep, signature: str
) -> dict[str, Any]:
    return await asyncio.to_thread(state.reliability.run_runbook, signature)


@router.post("/reconcile")
async def reconcile(state: StateDep, _operator: OperatorDep) -> dict[str, Any]:
    return await asyncio.to_thread(state.reliability.reconcile)


@router.post("/restore-drill")
async def restore_drill(
    state: StateDep, _operator: OperatorDep, payload: dict[str, Any] | None = None
) -> dict[str, Any]:
    return await asyncio.to_thread(
        state.reliability.restore_drill, (payload or {}).get("backup_id")
    )


@router.delete("/restore-drill/copy")
async def delete_drill_copy(state: StateDep, _operator: OperatorDep) -> dict[str, Any]:
    return state.reliability.delete_drill_copy()


@router.get("/error-budgets")
async def error_budgets(state: StateDep, _operator: OperatorDep) -> dict[str, Any]:
    return state.reliability.error_budgets()


@router.get("/chaos")
async def chaos(state: StateDep, _operator: OperatorDep) -> list[dict[str, Any]]:
    return state.reliability.chaos_scenarios()


@router.post("/chaos/{scenario_id}")
async def run_chaos(
    state: StateDep, _operator: OperatorDep, scenario_id: str
) -> dict[str, Any]:
    return state.reliability.run_chaos(scenario_id)
