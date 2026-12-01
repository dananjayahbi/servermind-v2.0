"""Grounded AI-native operator endpoints (AIN-01..AIN-16)."""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, Query

from servermind.api.deps import OperatorDep, StateDep
from servermind.core.errors import ValidationError

router = APIRouter(prefix="/ai", tags=["ai"])


@router.get("/overview")
async def ai_overview(state: StateDep, _operator: OperatorDep) -> dict[str, Any]:
    decisions = state.ai.decisions(limit=10)
    return {
        "enabled": bool(state.settings.get("ai_enabled", True)),
        "autonomy": state.ai.autonomy,
        "autonomy_levels": ["suggest", "approve", "execute", "self_heal"],
        "self_heal_policies": len(state.settings.get("ai_self_heal_policies", []) or []),
        "recent_decisions": decisions,
    }


@router.get("/decisions")
async def decisions(
    state: StateDep,
    _operator: OperatorDep,
    limit: int = Query(default=50, ge=1, le=200),
    kind: str | None = Query(default=None),
) -> list[dict[str, Any]]:
    return state.ai.decisions(limit=limit, kind=kind)


@router.get("/decisions/{decision_id}")
async def decision(
    state: StateDep, _operator: OperatorDep, decision_id: str
) -> dict[str, Any]:
    return state.ai.decision(decision_id)


@router.post("/workflows/draft")
async def draft_workflow(
    state: StateDep, _operator: OperatorDep, payload: dict[str, Any]
) -> dict[str, Any]:
    prompt = str(payload.get("prompt") or "").strip()
    if not prompt:
        raise ValidationError("prompt is required")
    return await asyncio.to_thread(
        state.ai.draft_workflow,
        prompt,
        target=payload.get("target"),
        save=bool(payload.get("save", False)),
    )


@router.post("/explain")
async def explain_command(
    state: StateDep, _operator: OperatorDep, payload: dict[str, Any]
) -> dict[str, Any]:
    command = str(payload.get("command") or "").strip()
    if not command:
        raise ValidationError("command is required")
    return await asyncio.to_thread(state.ai.explain_command, command)


@router.get("/triage")
async def triage(
    state: StateDep,
    _operator: OperatorDep,
    hours: int = Query(default=24, ge=1, le=720),
) -> dict[str, Any]:
    return await asyncio.to_thread(state.ai.triage_incident, hours=hours)


@router.get("/anomalies")
async def anomalies(
    state: StateDep,
    _operator: OperatorDep,
    hours: int = Query(default=24, ge=1, le=720),
) -> dict[str, Any]:
    return await asyncio.to_thread(state.ai.log_anomalies, hours=hours)


@router.get("/runbooks/suggest")
async def suggest_runbooks(
    state: StateDep,
    _operator: OperatorDep,
    profile_id: str | None = Query(default=None),
) -> dict[str, Any]:
    return await asyncio.to_thread(state.ai.suggest_runbooks, profile_id=profile_id)


@router.get("/self-heal")
async def self_heal(
    state: StateDep,
    _operator: OperatorDep,
    hours: int = Query(default=1, ge=1, le=168),
) -> dict[str, Any]:
    return await asyncio.to_thread(state.ai.self_heal, hours=hours)


@router.get("/autonomy")
async def autonomy(state: StateDep, _operator: OperatorDep) -> dict[str, Any]:
    return {
        "level": state.ai.autonomy,
        "levels": ["suggest", "approve", "execute", "self_heal"],
        "policies": state.settings.get("ai_self_heal_policies", []),
    }


@router.put("/autonomy")
async def set_autonomy(
    state: StateDep, _operator: OperatorDep, payload: dict[str, Any]
) -> dict[str, Any]:
    updates: dict[str, Any] = {}
    if "level" in payload:
        updates["ai_autonomy_level"] = payload["level"]
    if "policies" in payload:
        updates["ai_self_heal_policies"] = payload["policies"]
    if updates:
        state.settings.update(updates)
    return await autonomy(state, _operator)


@router.get("/memory/{published_server_id}")
async def get_memory(
    state: StateDep,
    _operator: OperatorDep,
    published_server_id: str,
    agent_id: str | None = Query(default=None),
    namespace: str = Query(default="default"),
) -> dict[str, Any]:
    return state.ai.get_memory(
        published_server_id=published_server_id,
        agent_id=agent_id,
        namespace=namespace,
    )


@router.put("/memory/{published_server_id}")
async def set_memory(
    state: StateDep,
    _operator: OperatorDep,
    published_server_id: str,
    payload: dict[str, Any],
) -> dict[str, Any]:
    return state.ai.set_memory(
        published_server_id=published_server_id,
        key=str(payload.get("key") or ""),
        value=payload.get("value") or {},
        agent_id=payload.get("agent_id"),
        namespace=str(payload.get("namespace") or "default"),
        updated_by="operator",
    )


@router.get("/search")
async def search(
    state: StateDep,
    _operator: OperatorDep,
    q: str = Query(..., min_length=1),
    limit: int = Query(default=20, ge=1, le=50),
) -> dict[str, Any]:
    return state.ai.search(q, limit=limit)


@router.get("/deploy-risk")
async def deploy_risk(
    state: StateDep,
    _operator: OperatorDep,
    release_id: str = Query(..., min_length=1),
    target_id: str = Query(..., min_length=1),
) -> dict[str, Any]:
    return await asyncio.to_thread(
        state.ai.deploy_risk, release_id=release_id, target_id=target_id
    )


@router.get("/change-impact/{profile_id}")
async def change_impact(
    state: StateDep, _operator: OperatorDep, profile_id: str
) -> dict[str, Any]:
    return await asyncio.to_thread(state.ai.change_impact, profile_id)


@router.get("/release-notes/{release_id}")
async def release_notes(
    state: StateDep, _operator: OperatorDep, release_id: str
) -> dict[str, Any]:
    return await asyncio.to_thread(state.ai.release_notes, release_id)


@router.get("/postmortem")
async def postmortem(
    state: StateDep,
    _operator: OperatorDep,
    correlation_id: str | None = Query(default=None),
    hours: int = Query(default=24, ge=1, le=720),
) -> dict[str, Any]:
    return await asyncio.to_thread(
        state.ai.postmortem, correlation_id=correlation_id, hours=hours
    )


@router.get("/evals/run")
async def run_evals(state: StateDep, _operator: OperatorDep) -> dict[str, Any]:
    return await asyncio.to_thread(state.ai.run_eval_suite)


@router.get("/regression")
async def regression(state: StateDep, _operator: OperatorDep) -> dict[str, Any]:
    return await asyncio.to_thread(state.ai.contract_regression)
