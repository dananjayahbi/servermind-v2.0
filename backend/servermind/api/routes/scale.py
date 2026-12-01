"""Scale and performance controls (SCL-01..SCL-12)."""

from __future__ import annotations

import asyncio
from typing import Any

import httpx
from fastapi import APIRouter, Query
from fastapi.responses import PlainTextResponse

from servermind.api.deps import OperatorDep, StateDep
from servermind.core.errors import ValidationError

router = APIRouter(prefix="/scale", tags=["scale"])


@router.get("/overview")
async def overview(state: StateDep, _operator: OperatorDep) -> dict[str, Any]:
    return await asyncio.to_thread(state.scale.overview)


@router.get("/jobs")
async def jobs(
    state: StateDep,
    _operator: OperatorDep,
    status: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
) -> list[dict[str, Any]]:
    return state.scale.jobs(status=status, limit=limit)


@router.get("/jobs/{job_id}")
async def job(state: StateDep, _operator: OperatorDep, job_id: str) -> dict[str, Any]:
    return state.scale.job(job_id)


@router.post("/jobs", status_code=201)
async def enqueue_job(
    state: StateDep, _operator: OperatorDep, payload: dict[str, Any]
) -> dict[str, Any]:
    kind = str(payload.get("kind") or "").strip()
    if not kind:
        raise ValidationError("kind is required")
    return state.scale.enqueue(
        kind,
        payload.get("payload") or {},
        priority=int(payload.get("priority") or 50),
        idempotency_key=payload.get("idempotency_key"),
    )


@router.post("/cache/clear")
async def clear_cache(state: StateDep, _operator: OperatorDep) -> dict[str, Any]:
    state.scale.cache.clear()
    return state.scale.cache.stats()


@router.get("/events")
async def events(state: StateDep, _operator: OperatorDep) -> dict[str, Any]:
    return state.scale.events()


@router.get("/connections")
async def connections(state: StateDep, _operator: OperatorDep) -> dict[str, Any]:
    return state.scale.connections()


@router.get("/gateway")
async def gateway(state: StateDep, _operator: OperatorDep) -> dict[str, Any]:
    return state.scale.gateway()


@router.get("/fairness")
async def fairness(state: StateDep, _operator: OperatorDep) -> dict[str, Any]:
    return state.scale.fairness()


@router.get("/admission")
async def admission(state: StateDep, _operator: OperatorDep) -> dict[str, Any]:
    return state.scale.admission()


@router.get("/partitions")
async def partitions(state: StateDep, _operator: OperatorDep) -> dict[str, Any]:
    return state.scale.partitions()


@router.post("/partitions/rollup")
async def rollup(
    state: StateDep,
    _operator: OperatorDep,
    payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return await asyncio.to_thread(
        state.scale.rollup_metrics, months=(payload or {}).get("months")
    )


@router.get("/outputs")
async def outputs(state: StateDep, _operator: OperatorDep) -> list[dict[str, Any]]:
    return state.scale.outputs()


@router.get("/outputs/{output_id}", response_class=PlainTextResponse)
async def read_output(
    state: StateDep, _operator: OperatorDep, output_id: str
) -> PlainTextResponse:
    _name, content = state.scale.read_output(output_id)
    return PlainTextResponse(content)


@router.post("/load-test")
async def load_test(
    state: StateDep, _operator: OperatorDep, payload: dict[str, Any] | None = None
) -> dict[str, Any]:
    payload = payload or {}
    concurrency = int(payload.get("concurrency") or 20)
    iterations = int(payload.get("iterations") or concurrency)
    url = f"http://{state.config.host}:{state.config.port}/api/v1/health"

    def task(_index: int) -> None:
        with httpx.Client(timeout=10) as client:
            client.get(url).raise_for_status()

    return await asyncio.to_thread(
        state.scale.load_test, task, concurrency=concurrency, iterations=iterations
    )
