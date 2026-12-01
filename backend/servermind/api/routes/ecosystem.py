"""Ecosystem endpoints: templates, v1 import, demo fleet, docs, registry (ECO-01..ECO-10)."""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, Query
from fastapi.responses import FileResponse

from servermind.api.deps import OperatorDep, StateDep

router = APIRouter(prefix="/ecosystem", tags=["ecosystem"])


@router.get("/overview")
async def overview(state: StateDep, _operator: OperatorDep) -> dict[str, Any]:
    return await asyncio.to_thread(state.ecosystem.overview)


@router.get("/templates")
async def templates(
    state: StateDep,
    _operator: OperatorDep,
    kind: str | None = Query(default=None),
    q: str | None = Query(default=None),
) -> list[dict[str, Any]]:
    return state.ecosystem.templates(kind=kind, query=q)


@router.post("/templates/{template_id:path}/install", status_code=201)
async def install_template(
    state: StateDep,
    _operator: OperatorDep,
    template_id: str,
    payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return await asyncio.to_thread(
        state.ecosystem.install_template, template_id, payload or {}
    )


@router.post("/import/v1/preview")
async def preview_v1(
    state: StateDep, _operator: OperatorDep, payload: dict[str, Any]
) -> dict[str, Any]:
    return await asyncio.to_thread(state.ecosystem.preview_v1_import, payload)


@router.post("/import/v1", status_code=201)
async def import_v1(
    state: StateDep, _operator: OperatorDep, payload: dict[str, Any]
) -> dict[str, Any]:
    config = payload.get("config") or payload
    publish = bool(payload.get("publish", False))
    return await asyncio.to_thread(state.ecosystem.import_v1, config, publish=publish)


@router.get("/demo")
async def demo_status(state: StateDep, _operator: OperatorDep) -> dict[str, Any]:
    return state.ecosystem.demo_status()


@router.post("/demo/start", status_code=201)
async def start_demo(
    state: StateDep, _operator: OperatorDep, payload: dict[str, Any] | None = None
) -> dict[str, Any]:
    hosts = int((payload or {}).get("hosts") or 3)
    return await asyncio.to_thread(state.ecosystem.start_demo, hosts=hosts)


@router.post("/demo/stop")
async def stop_demo(state: StateDep, _operator: OperatorDep) -> dict[str, Any]:
    return await asyncio.to_thread(state.ecosystem.stop_demo)


@router.get("/registry")
async def registry(state: StateDep, _operator: OperatorDep) -> list[dict[str, Any]]:
    return state.ecosystem.registry()


@router.post("/registry", status_code=201)
async def add_registry_entry(
    state: StateDep, _operator: OperatorDep, payload: dict[str, Any]
) -> dict[str, Any]:
    return await asyncio.to_thread(state.ecosystem.add_registry_entry, payload)


@router.delete("/registry/{entry_id}")
async def remove_registry_entry(
    state: StateDep, _operator: OperatorDep, entry_id: str
) -> dict[str, Any]:
    return await asyncio.to_thread(state.ecosystem.remove_registry_entry, entry_id)


@router.post("/registry/{entry_id}/install", status_code=201)
async def install_registry_entry(
    state: StateDep,
    _operator: OperatorDep,
    entry_id: str,
    payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return await asyncio.to_thread(
        state.ecosystem.install_registry_entry, entry_id, payload or {}
    )


@router.get("/walkthroughs")
async def walkthroughs(state: StateDep, _operator: OperatorDep) -> list[dict[str, Any]]:
    return state.ecosystem.walkthroughs()


@router.get("/walkthroughs/{walkthrough_id}/video")
async def walkthrough_video(
    state: StateDep, _operator: OperatorDep, walkthrough_id: str
) -> FileResponse:
    path, media = state.ecosystem.walkthrough_video(walkthrough_id)
    return FileResponse(path, media_type=media)


@router.get("/certification")
async def certification(state: StateDep, _operator: OperatorDep) -> dict[str, Any]:
    return state.ecosystem.certification()


@router.get("/benchmarks")
async def benchmarks(state: StateDep, _operator: OperatorDep) -> dict[str, Any]:
    return state.ecosystem.benchmarks()


@router.get("/docs")
async def docs(state: StateDep, _operator: OperatorDep) -> list[dict[str, Any]]:
    return state.ecosystem.docs_index()


@router.get("/docs/search")
async def search_docs(
    state: StateDep,
    _operator: OperatorDep,
    q: str = Query(min_length=1),
    limit: int = Query(default=20, ge=1, le=50),
) -> list[dict[str, Any]]:
    return state.ecosystem.search_docs(q, limit=limit)


@router.get("/docs/{slug:path}")
async def doc(state: StateDep, _operator: OperatorDep, slug: str) -> dict[str, Any]:
    return state.ecosystem.doc(slug)
