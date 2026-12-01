"""Observability endpoints: traces, SLOs, anomalies, exports, and Prometheus."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import APIRouter, Query
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, ConfigDict

from servermind.api.deps import OperatorDep, StateDep

router = APIRouter(tags=["observability"])
public_router = APIRouter(tags=["observability"], include_in_schema=False)


class SloInput(BaseModel):
    model_config = ConfigDict(extra="allow")

    name: str
    description: str | None = None
    kind: str = "success_rate"
    target: float = 99.0
    threshold_ms: int = 2000
    threshold_sec: int = 300
    window_days: int = 30
    scope: dict[str, Any] = {}
    enabled: bool = True


class SloUpdate(BaseModel):
    model_config = ConfigDict(extra="allow")

    name: str | None = None
    description: str | None = None
    kind: str | None = None
    target: float | None = None
    threshold_ms: int | None = None
    threshold_sec: int | None = None
    window_days: int | None = None
    scope: dict[str, Any] | None = None
    enabled: bool | None = None


class SavedSearchInput(BaseModel):
    name: str
    kind: str = "audit"
    query: dict[str, Any] = {}
    pinned: bool = False
    owner: str | None = None


class SavedSearchUpdate(BaseModel):
    name: str | None = None
    kind: str | None = None
    query: dict[str, Any] | None = None
    pinned: bool | None = None


class LogTailRequest(BaseModel):
    published_server_id: str
    source: str = "journal"
    lines: int = 200
    unit: str | None = None
    path: str | None = None
    container: str | None = None
    grep: str | None = None


class ChannelTest(BaseModel):
    kind: str = "webhook"
    target: str = ""
    message: str | None = None


class AnchorInput(BaseModel):
    note: str | None = None


@public_router.get("/metrics", response_class=PlainTextResponse)
async def prometheus_metrics(state: StateDep) -> PlainTextResponse:
    """Prometheus scrape endpoint. Loopback-only, no operator token needed."""
    if not state.settings.get("prometheus_enabled", True):
        return PlainTextResponse("# Prometheus metrics are disabled\n", status_code=200)
    return PlainTextResponse(state.observability.prometheus(), media_type="text/plain; version=0.0.4")


@router.get("/observability/prometheus", response_class=PlainTextResponse)
async def prometheus_metrics_api(state: StateDep, _operator: OperatorDep) -> PlainTextResponse:
    return PlainTextResponse(
        state.observability.prometheus(), media_type="text/plain; version=0.0.4"
    )


@router.get("/observability/overview")
async def observability_overview(state: StateDep, _operator: OperatorDep) -> dict[str, Any]:
    return state.observability.overview()


@router.get("/observability/traces")
async def list_traces(
    state: StateDep,
    _operator: OperatorDep,
    limit: int = Query(default=50, ge=1, le=500),
    component: str | None = Query(default=None),
    status: str | None = Query(default=None),
    agent_id: str | None = Query(default=None),
    correlation_id: str | None = Query(default=None),
    since: datetime | None = Query(default=None),
) -> list[dict[str, Any]]:
    return state.observability.list_traces(
        limit=limit,
        component=component,
        status=status,
        agent_id=agent_id,
        correlation_id=correlation_id,
        since=since,
    )


@router.get("/observability/traces/{trace_id}")
async def get_trace(trace_id: str, state: StateDep, _operator: OperatorDep) -> dict[str, Any]:
    return state.observability.get_trace(trace_id)


@router.get("/observability/trace-stats")
async def trace_stats(
    state: StateDep,
    _operator: OperatorDep,
    hours: int = Query(default=24, ge=1, le=720),
) -> dict[str, Any]:
    return state.observability.trace_stats(hours)


@router.get("/observability/correlations")
async def search_correlations(
    state: StateDep,
    _operator: OperatorDep,
    q: str = Query(min_length=1),
    limit: int = Query(default=25, ge=1, le=100),
) -> list[dict[str, Any]]:
    return state.observability.search_correlations(q, limit=limit)


@router.get("/observability/correlation/{correlation_id}")
async def correlation(
    correlation_id: str, state: StateDep, _operator: OperatorDep
) -> dict[str, Any]:
    return state.observability.correlation(correlation_id)


@router.get("/observability/timeline")
async def timeline(
    state: StateDep,
    _operator: OperatorDep,
    published_server_id: str | None = Query(default=None),
    profile_id: str | None = Query(default=None),
    correlation_id: str | None = Query(default=None),
    since: datetime | None = Query(default=None),
    until: datetime | None = Query(default=None),
    limit: int = Query(default=200, ge=1, le=1000),
) -> dict[str, Any]:
    return state.observability.timeline(
        published_server_id=published_server_id,
        profile_id=profile_id,
        correlation_id=correlation_id,
        since=since,
        until=until,
        limit=limit,
    )


@router.post("/observability/log-tail")
async def log_tail(
    payload: LogTailRequest, state: StateDep, _operator: OperatorDep
) -> dict[str, Any]:
    return state.observability.tail_logs(**payload.model_dump(), actor="operator")


@router.get("/observability/alerts/deliveries")
async def alert_deliveries(
    state: StateDep,
    _operator: OperatorDep,
    limit: int = Query(default=100, ge=1, le=1000),
    status: str | None = Query(default=None),
) -> list[dict[str, Any]]:
    return state.observability.list_deliveries(limit=limit, status=status)


@router.post("/observability/alerts/test-channel")
async def test_channel(
    payload: ChannelTest, state: StateDep, _operator: OperatorDep
) -> dict[str, Any]:
    return state.observability.test_channel(
        {"kind": payload.kind, "target": payload.target, "enabled": True},
        message=payload.message,
    )


@router.get("/observability/slos")
async def list_slos(state: StateDep, _operator: OperatorDep) -> list[dict[str, Any]]:
    return state.observability.list_slos(evaluate=True)


@router.get("/observability/slos/status")
async def slo_status(state: StateDep, _operator: OperatorDep) -> list[dict[str, Any]]:
    return state.observability.list_slos(evaluate=True)


@router.post("/observability/slos", status_code=201)
async def create_slo(
    payload: SloInput, state: StateDep, _operator: OperatorDep
) -> dict[str, Any]:
    return state.observability.create_slo(payload.model_dump())


@router.put("/observability/slos/{slo_id}")
async def update_slo(
    slo_id: str, payload: SloUpdate, state: StateDep, _operator: OperatorDep
) -> dict[str, Any]:
    return state.observability.update_slo(
        slo_id, {key: value for key, value in payload.model_dump().items() if value is not None}
    )


@router.delete("/observability/slos/{slo_id}", status_code=204)
async def delete_slo(slo_id: str, state: StateDep, _operator: OperatorDep) -> None:
    state.observability.delete_slo(slo_id)


@router.get("/observability/anomalies")
async def anomalies(
    state: StateDep,
    _operator: OperatorDep,
    sigma: float | None = Query(default=None, ge=1, le=10),
    limit: int = Query(default=100, ge=1, le=500),
) -> dict[str, Any]:
    return state.observability.anomalies(sigma=sigma, limit=limit)


@router.get("/observability/cost")
async def cost(
    state: StateDep,
    _operator: OperatorDep,
    days: int = Query(default=30, ge=1, le=365),
) -> dict[str, Any]:
    return state.observability.cost(days=days)


@router.get("/observability/latency")
async def latency(
    state: StateDep,
    _operator: OperatorDep,
    hours: int = Query(default=24, ge=1, le=720),
) -> dict[str, Any]:
    return state.observability.latency(hours=hours)


@router.get("/observability/contention")
async def contention(
    state: StateDep,
    _operator: OperatorDep,
    days: int = Query(default=30, ge=1, le=365),
) -> dict[str, Any]:
    return state.observability.contention(days=days)


@router.get("/observability/saved-searches")
async def list_saved_searches(
    state: StateDep, _operator: OperatorDep
) -> list[dict[str, Any]]:
    return state.observability.list_saved_searches()


@router.post("/observability/saved-searches", status_code=201)
async def create_saved_search(
    payload: SavedSearchInput, state: StateDep, _operator: OperatorDep
) -> dict[str, Any]:
    return state.observability.create_saved_search(payload.model_dump())


@router.put("/observability/saved-searches/{search_id}")
async def update_saved_search(
    search_id: str, payload: SavedSearchUpdate, state: StateDep, _operator: OperatorDep
) -> dict[str, Any]:
    return state.observability.update_saved_search(
        search_id, {key: value for key, value in payload.model_dump().items() if value is not None}
    )


@router.delete("/observability/saved-searches/{search_id}", status_code=204)
async def delete_saved_search(
    search_id: str, state: StateDep, _operator: OperatorDep
) -> None:
    state.observability.delete_saved_search(search_id)


@router.post("/observability/saved-searches/{search_id}/run")
async def run_saved_search(
    search_id: str, state: StateDep, _operator: OperatorDep
) -> dict[str, Any]:
    return state.observability.run_saved_search(search_id)


@router.get("/observability/recordings/{recording_id}/playback")
async def recording_playback(
    recording_id: str, state: StateDep, _operator: OperatorDep
) -> dict[str, Any]:
    return state.observability.playback(recording_id)


@router.get("/observability/audit/integrity")
async def audit_integrity(
    state: StateDep,
    _operator: OperatorDep,
    limit: int | None = Query(default=None, ge=1, le=100000),
) -> dict[str, Any]:
    return state.observability.audit_integrity(limit=limit)


@router.get("/observability/audit/anchors")
async def audit_anchors(
    state: StateDep,
    _operator: OperatorDep,
    limit: int = Query(default=50, ge=1, le=500),
) -> list[dict[str, Any]]:
    return state.audit.list_anchors(limit=limit)


@router.post("/observability/audit/anchor", status_code=201)
async def anchor_audit(
    payload: AnchorInput, state: StateDep, _operator: OperatorDep
) -> dict[str, Any]:
    return state.observability.anchor_audit(note=payload.note)


@router.get("/observability/export/siem", response_class=PlainTextResponse)
async def siem_export(
    state: StateDep,
    _operator: OperatorDep,
    format: str = Query(default="jsonl"),
    limit: int = Query(default=5000, ge=1, le=20000),
    since: datetime | None = Query(default=None),
    until: datetime | None = Query(default=None),
    category: str | None = Query(default=None),
    level: str | None = Query(default=None),
) -> PlainTextResponse:
    body, content_type = state.observability.siem_export(
        fmt=format,
        limit=limit,
        since=since,
        until=until,
        category=category,
        level=level,
    )
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    return PlainTextResponse(
        body,
        media_type=content_type,
        headers={
            "Content-Disposition": f'attachment; filename="servermind-siem-{stamp}.{format}"'
        },
    )


@router.get("/observability/export/otlp")
async def otlp_export(
    state: StateDep,
    _operator: OperatorDep,
    limit: int = Query(default=1000, ge=1, le=20000),
    since: datetime | None = Query(default=None),
) -> dict[str, Any]:
    return state.observability.otlp_export(limit=limit, since=since)


@router.get("/observability/forecast")
async def forecast(
    state: StateDep,
    _operator: OperatorDep,
    horizon_days: int | None = Query(default=None, ge=1, le=365),
    window_days: int | None = Query(default=None, ge=1, le=365),
    metric: str | None = Query(default=None),
) -> dict[str, Any]:
    return state.observability.forecast(
        horizon_days=horizon_days, window_days=window_days, metric=metric
    )
