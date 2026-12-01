"""Deployment targets, releases, runs, approvals, schedules, rollouts, and hooks."""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, Query, Request

from servermind.api.deps import OperatorDep, StateDep

router = APIRouter(prefix="/deployments", tags=["deployments"])


# ---------------------------------------------------------------------------
# Overview and presets
# ---------------------------------------------------------------------------


@router.get("/overview")
async def deployment_overview(state: StateDep, _operator: OperatorDep) -> dict[str, Any]:
    return state.deployments.overview()


@router.get("/presets")
async def deployment_presets(state: StateDep, _operator: OperatorDep) -> list[dict[str, Any]]:
    return state.deployments.presets()


# ---------------------------------------------------------------------------
# Targets
# ---------------------------------------------------------------------------


@router.get("/targets")
async def list_targets(
    state: StateDep,
    _operator: OperatorDep,
    include_archived: bool = Query(default=False),
    environment: str | None = Query(default=None),
) -> list[dict[str, Any]]:
    return state.deployments.list_targets(
        include_archived=include_archived, environment=environment
    )


@router.post("/targets", status_code=201)
async def create_target(
    state: StateDep, _operator: OperatorDep, payload: dict[str, Any]
) -> dict[str, Any]:
    return await asyncio.to_thread(state.deployments.create_target, payload)


@router.get("/targets/{target_id}")
async def get_target(
    state: StateDep, _operator: OperatorDep, target_id: str
) -> dict[str, Any]:
    return state.deployments.get_target(target_id)


@router.put("/targets/{target_id}")
async def update_target(
    state: StateDep,
    _operator: OperatorDep,
    target_id: str,
    payload: dict[str, Any],
) -> dict[str, Any]:
    return await asyncio.to_thread(state.deployments.update_target, target_id, payload)


@router.delete("/targets/{target_id}")
async def archive_target(
    state: StateDep,
    _operator: OperatorDep,
    target_id: str,
    confirm: bool = Query(default=False),
) -> dict[str, Any]:
    return await asyncio.to_thread(
        state.deployments.archive_target, target_id, confirm=confirm
    )


@router.post("/targets/{target_id}/test")
async def test_target(
    state: StateDep, _operator: OperatorDep, target_id: str
) -> dict[str, Any]:
    return await asyncio.to_thread(state.deployments.test_target, target_id)


@router.post("/targets/{target_id}/freeze")
async def freeze_target(
    state: StateDep,
    _operator: OperatorDep,
    target_id: str,
    payload: dict[str, Any],
) -> dict[str, Any]:
    from datetime import datetime

    until = payload.get("until")
    return await asyncio.to_thread(
        state.deployments.set_freeze,
        target_id,
        frozen=bool(payload.get("frozen", True)),
        until=datetime.fromisoformat(str(until)) if until else None,
        reason=payload.get("reason"),
        channel=payload.get("channel"),
    )


@router.post("/targets/{target_id}/pin")
async def pin_target(
    state: StateDep,
    _operator: OperatorDep,
    target_id: str,
    payload: dict[str, Any],
) -> dict[str, Any]:
    return await asyncio.to_thread(
        state.deployments.pin_release,
        target_id,
        release_id=payload.get("release_id") or None,
        channel=payload.get("channel"),
    )


@router.get("/targets/{target_id}/drift")
async def target_drift(
    state: StateDep, _operator: OperatorDep, target_id: str
) -> dict[str, Any]:
    return await asyncio.to_thread(state.deployments.check_drift, target_id)


@router.post("/targets/{target_id}/rollback")
async def rollback_target(
    state: StateDep,
    _operator: OperatorDep,
    target_id: str,
    payload: dict[str, Any],
) -> dict[str, Any]:
    return await asyncio.to_thread(
        state.deployments.rollback,
        target_id,
        release_id=payload.get("release_id"),
        channel=payload.get("channel"),
        force=bool(payload.get("force", False)),
    )


@router.post("/targets/{target_id}/prune")
async def prune_target(
    state: StateDep, _operator: OperatorDep, target_id: str
) -> dict[str, Any]:
    return await asyncio.to_thread(state.deployments.prune_target, target_id)


@router.post("/targets/{target_id}/rotate-secrets")
async def rotate_target_secrets(
    state: StateDep,
    _operator: OperatorDep,
    target_id: str,
    payload: dict[str, Any],
) -> dict[str, Any]:
    keys = payload.get("keys") or {}
    if not isinstance(keys, dict):
        keys = {str(item.get("name")): str(item.get("value")) for item in keys if item}
    return await asyncio.to_thread(
        state.deployments.rotate_secrets,
        target_id,
        keys={str(key): str(value) for key, value in keys.items()},
        reload=bool(payload.get("reload", True)),
    )


# ---------------------------------------------------------------------------
# Channels
# ---------------------------------------------------------------------------


@router.get("/targets/{target_id}/channels")
async def list_channels(
    state: StateDep, _operator: OperatorDep, target_id: str
) -> list[dict[str, Any]]:
    return state.deployments.list_channels(target_id)


@router.post("/targets/{target_id}/channels", status_code=201)
async def create_channel(
    state: StateDep,
    _operator: OperatorDep,
    target_id: str,
    payload: dict[str, Any],
) -> dict[str, Any]:
    return await asyncio.to_thread(state.deployments.create_channel, target_id, payload)


@router.put("/targets/{target_id}/channels/{channel_id}")
async def update_channel(
    state: StateDep,
    _operator: OperatorDep,
    target_id: str,
    channel_id: str,
    payload: dict[str, Any],
) -> dict[str, Any]:
    return await asyncio.to_thread(
        state.deployments.update_channel, target_id, channel_id, payload
    )


@router.delete("/targets/{target_id}/channels/{channel_id}", status_code=204)
async def delete_channel(
    state: StateDep, _operator: OperatorDep, target_id: str, channel_id: str
) -> None:
    await asyncio.to_thread(state.deployments.delete_channel, target_id, channel_id)


# ---------------------------------------------------------------------------
# Releases
# ---------------------------------------------------------------------------


@router.get("/releases")
async def list_releases(
    state: StateDep,
    _operator: OperatorDep,
    target_id: str | None = Query(default=None),
    app_name: str | None = Query(default=None),
    status: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
) -> list[dict[str, Any]]:
    return state.deployments.list_releases(
        target_id=target_id, app_name=app_name, status=status, limit=limit
    )


@router.post("/releases", status_code=201)
async def build_release(
    state: StateDep, _operator: OperatorDep, payload: dict[str, Any]
) -> dict[str, Any]:
    return await asyncio.to_thread(state.deployments.build_release, payload)


@router.get("/releases/diff")
async def diff_releases(
    state: StateDep,
    _operator: OperatorDep,
    left: str = Query(...),
    right: str = Query(...),
) -> dict[str, Any]:
    return state.deployments.diff_releases(left, right)


@router.get("/releases/{release_id}")
async def get_release(
    state: StateDep, _operator: OperatorDep, release_id: str
) -> dict[str, Any]:
    return state.deployments.get_release(release_id)


@router.post("/releases/{release_id}/verify")
async def verify_release(
    state: StateDep, _operator: OperatorDep, release_id: str
) -> dict[str, Any]:
    return await asyncio.to_thread(state.deployments.verify_release, release_id)


@router.get("/releases/{release_id}/migration-plan")
async def release_migration_plan(
    state: StateDep,
    _operator: OperatorDep,
    release_id: str,
    base_release_id: str | None = Query(default=None),
) -> dict[str, Any]:
    return state.deployments.migration_plan(
        release_id, base_release_id=base_release_id
    )


@router.post("/releases/{release_id}/promote")
async def promote_release(
    state: StateDep,
    _operator: OperatorDep,
    release_id: str,
    payload: dict[str, Any],
) -> dict[str, Any]:
    return await asyncio.to_thread(
        state.deployments.promote_release,
        release_id,
        target_id=str(payload.get("target_id") or ""),
        channel=payload.get("channel"),
        source_target_id=payload.get("source_target_id"),
    )


# ---------------------------------------------------------------------------
# Deployment runs
# ---------------------------------------------------------------------------


@router.get("/runs")
async def list_runs(
    state: StateDep,
    _operator: OperatorDep,
    target_id: str | None = Query(default=None),
    status: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
) -> list[dict[str, Any]]:
    return state.deployments.list_runs(
        target_id=target_id, status=status, limit=limit
    )


@router.post("/runs", status_code=201)
async def start_run(
    state: StateDep, _operator: OperatorDep, payload: dict[str, Any]
) -> dict[str, Any]:
    return await asyncio.to_thread(
        state.deployments.start_deployment,
        target_id=str(payload.get("target_id") or ""),
        release_id=str(payload.get("release_id") or ""),
        channel=payload.get("channel"),
        trigger=str(payload.get("trigger") or "console"),
        actor_type="OPERATOR",
        actor_name="operator",
        approval_id=payload.get("approval_id"),
        dry_run=bool(payload.get("dry_run", False)),
        canary=bool(payload.get("canary", False)),
        strategy=payload.get("strategy"),
        notes=payload.get("notes"),
    )


@router.get("/runs/{run_id}")
async def get_run(
    state: StateDep, _operator: OperatorDep, run_id: str
) -> dict[str, Any]:
    return state.deployments.get_run(run_id)


@router.post("/runs/{run_id}/cancel")
async def cancel_run(
    state: StateDep, _operator: OperatorDep, run_id: str
) -> dict[str, Any]:
    return await asyncio.to_thread(state.deployments.cancel_run, run_id)


@router.post("/preview")
async def preview_deployment(
    state: StateDep, _operator: OperatorDep, payload: dict[str, Any]
) -> dict[str, Any]:
    return state.deployments.preview_deployment(
        target_id=str(payload.get("target_id") or ""),
        release_id=str(payload.get("release_id") or ""),
        channel=payload.get("channel"),
    )


# ---------------------------------------------------------------------------
# Approvals, locks, schedules, rollouts
# ---------------------------------------------------------------------------


@router.get("/approvals")
async def list_approvals(
    state: StateDep,
    _operator: OperatorDep,
    status: str | None = Query(default=None),
) -> list[dict[str, Any]]:
    return state.deployments.list_approvals(status=status)


@router.post("/approvals/{approval_id}/approve")
async def approve_deployment(
    state: StateDep,
    _operator: OperatorDep,
    approval_id: str,
    payload: dict[str, Any],
) -> dict[str, Any]:
    return await asyncio.to_thread(
        state.deployments.decide_approval,
        approval_id,
        approved=True,
        note=payload.get("note"),
    )


@router.post("/approvals/{approval_id}/reject")
async def reject_deployment(
    state: StateDep,
    _operator: OperatorDep,
    approval_id: str,
    payload: dict[str, Any],
) -> dict[str, Any]:
    return await asyncio.to_thread(
        state.deployments.decide_approval,
        approval_id,
        approved=False,
        note=payload.get("note"),
    )


@router.get("/locks")
async def list_locks(state: StateDep, _operator: OperatorDep) -> list[dict[str, Any]]:
    return state.deployments.list_locks()


@router.post("/locks/{lock_id}/break")
async def break_lock(
    state: StateDep,
    _operator: OperatorDep,
    lock_id: str,
    payload: dict[str, Any],
) -> dict[str, Any]:
    return await asyncio.to_thread(
        state.deployments.break_lock, lock_id, note=payload.get("note")
    )


@router.get("/schedules")
async def list_schedules(
    state: StateDep, _operator: OperatorDep
) -> list[dict[str, Any]]:
    return state.deployments.list_schedules()


@router.post("/schedules", status_code=201)
async def create_schedule(
    state: StateDep, _operator: OperatorDep, payload: dict[str, Any]
) -> dict[str, Any]:
    return await asyncio.to_thread(state.deployments.create_schedule, payload)


@router.put("/schedules/{schedule_id}")
async def update_schedule(
    state: StateDep,
    _operator: OperatorDep,
    schedule_id: str,
    payload: dict[str, Any],
) -> dict[str, Any]:
    return await asyncio.to_thread(
        state.deployments.update_schedule, schedule_id, payload
    )


@router.delete("/schedules/{schedule_id}", status_code=204)
async def delete_schedule(
    state: StateDep, _operator: OperatorDep, schedule_id: str
) -> None:
    await asyncio.to_thread(state.deployments.delete_schedule, schedule_id)


@router.get("/rollouts")
async def list_rollouts(
    state: StateDep, _operator: OperatorDep
) -> list[dict[str, Any]]:
    return state.deployments.list_rollouts()


@router.post("/rollouts", status_code=201)
async def create_rollout(
    state: StateDep, _operator: OperatorDep, payload: dict[str, Any]
) -> dict[str, Any]:
    return await asyncio.to_thread(state.deployments.create_rollout, payload)


@router.get("/rollouts/{rollout_id}")
async def get_rollout(
    state: StateDep, _operator: OperatorDep, rollout_id: str
) -> dict[str, Any]:
    return state.deployments.get_rollout(rollout_id)


# ---------------------------------------------------------------------------
# Parity, webhooks
# ---------------------------------------------------------------------------


@router.get("/parity")
async def parity_check(
    state: StateDep,
    _operator: OperatorDep,
    source_target_id: str = Query(...),
    target_id: str = Query(...),
) -> dict[str, Any]:
    return state.deployments.parity_check(
        source_target_id=source_target_id, target_id=target_id
    )


@router.get("/webhooks")
async def list_webhooks(
    state: StateDep, _operator: OperatorDep
) -> list[dict[str, Any]]:
    return state.deployments.list_webhooks()


@router.post("/webhooks", status_code=201)
async def create_webhook(
    state: StateDep, _operator: OperatorDep, payload: dict[str, Any]
) -> dict[str, Any]:
    return await asyncio.to_thread(state.deployments.create_webhook, payload)


@router.delete("/webhooks/{webhook_id}", status_code=204)
async def delete_webhook(
    state: StateDep, _operator: OperatorDep, webhook_id: str
) -> None:
    await asyncio.to_thread(state.deployments.delete_webhook, webhook_id)


@router.post("/webhooks/{name}/receive")
async def receive_webhook(
    state: StateDep, name: str, request: Request
) -> dict[str, Any]:
    body = await request.body()
    signature = request.headers.get("x-servermind-signature")
    return await asyncio.to_thread(
        state.deployments.receive_webhook,
        name,
        body=body,
        signature=signature,
    )
