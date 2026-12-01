"""Audit log queries and export."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import APIRouter, Query
from fastapi.responses import PlainTextResponse

from servermind.api.deps import OperatorDep, StateDep

router = APIRouter(tags=["logs"])


@router.get("/logs")
async def query_logs(
    state: StateDep,
    _operator: OperatorDep,
    limit: int = Query(default=200, ge=1, le=5000),
    offset: int = Query(default=0, ge=0),
    category: str | None = Query(default=None),
    level: str | None = Query(default=None),
    search: str | None = Query(default=None),
    agent_id: str | None = Query(default=None),
    connection_id: str | None = Query(default=None),
    profile_id: str | None = Query(default=None),
    since: datetime | None = Query(default=None),
) -> dict[str, Any]:
    return state.audit.query(
        limit=limit,
        offset=offset,
        category=category,
        level=level,
        search=search,
        agent_id=agent_id,
        connection_id=connection_id,
        profile_id=profile_id,
        since=since,
    )


@router.get("/logs/counts")
async def log_counts(state: StateDep, _operator: OperatorDep, hours: int = 24) -> dict[str, Any]:
    return state.audit.counts(hours=max(1, min(hours, 720)))


@router.get("/logs/export", response_class=PlainTextResponse)
async def export_logs(
    state: StateDep,
    _operator: OperatorDep,
    limit: int = Query(default=5000, ge=1, le=20000),
    category: str | None = Query(default=None),
    level: str | None = Query(default=None),
    search: str | None = Query(default=None),
) -> PlainTextResponse:
    text = state.audit.export_text(limit=limit, category=category, level=level, search=search)
    filename = f"servermind-audit-{datetime.now().strftime('%Y%m%d-%H%M%S')}.log"
    return PlainTextResponse(
        text,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
