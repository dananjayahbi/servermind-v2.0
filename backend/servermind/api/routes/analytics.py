"""Dashboard analytics."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query

from servermind.api.deps import OperatorDep, StateDep

router = APIRouter(tags=["analytics"])


@router.get("/analytics/summary")
async def analytics_summary(state: StateDep, _operator: OperatorDep) -> dict[str, Any]:
    data = state.analytics.summary()
    data["runtime"] = {
        "connections": state.runtime.count_by_state(),
        "leases": state.leases.counts(),
        "access_requests": state.access.counts(),
        "agents": len(state.agents.list()),
        "workflows": state.workflows.counts(),
        "artifacts": state.uploads.counts()["artifacts"],
    }
    data["health"] = state.health()
    return data


@router.get("/analytics/legacy-summary", deprecated=True)
async def legacy_analytics_summary(
    state: StateDep, operator: OperatorDep
) -> dict[str, Any]:
    """Deprecated compatibility alias for /analytics/summary."""
    return await analytics_summary(state, operator)


@router.get("/servers/published/{published_id}/metrics")
async def published_metrics(
    published_id: str,
    state: StateDep,
    _operator: OperatorDep,
    hours: int = Query(default=6, ge=1, le=168),
) -> list[dict[str, Any]]:
    return state.analytics.metrics_for_server(published_id, hours=hours)


@router.get("/servers/published/{published_id}/collect")
async def collect_published_metrics(
    published_id: str, state: StateDep, _operator: OperatorDep
) -> dict[str, Any]:
    server = state.published.get(published_id)
    import asyncio

    return await asyncio.to_thread(state.commands.stats_for_connection, server["connection_id"])
