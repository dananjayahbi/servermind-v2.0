"""Data platform API: backups, recovery, retention, outbox, keys, workspaces."""

from __future__ import annotations

import asyncio
import shutil
import tempfile
from pathlib import Path
from typing import Any

from fastapi import APIRouter, File, Query, UploadFile
from fastapi.responses import FileResponse

from servermind.api.deps import OperatorDep, StateDep
from servermind.core.errors import ValidationError

router = APIRouter(prefix="/data", tags=["data"])


# ---------------------------------------------------------------------------
# Overview, schema, tables
# ---------------------------------------------------------------------------


@router.get("/overview")
async def data_overview(state: StateDep, _operator: OperatorDep) -> dict[str, Any]:
    return state.data.overview()


@router.get("/database")
async def database_info(state: StateDep, _operator: OperatorDep) -> dict[str, Any]:
    from servermind.db.session import database_info as info

    return info()


@router.get("/compatibility")
async def schema_compatibility(state: StateDep, _operator: OperatorDep) -> dict[str, Any]:
    return state.data.compatibility()


@router.get("/migrations")
async def migrations(state: StateDep, _operator: OperatorDep) -> dict[str, Any]:
    return state.data.migrations()


@router.get("/tables")
async def table_stats(state: StateDep, _operator: OperatorDep) -> list[dict[str, Any]]:
    return await asyncio.to_thread(state.data.table_stats)


@router.post("/vacuum")
async def vacuum(state: StateDep, _operator: OperatorDep) -> dict[str, Any]:
    return await asyncio.to_thread(state.data.vacuum)


# ---------------------------------------------------------------------------
# Backups
# ---------------------------------------------------------------------------


@router.get("/backups")
async def list_backups(
    state: StateDep,
    _operator: OperatorDep,
    limit: int = Query(default=50, ge=1, le=200),
) -> list[dict[str, Any]]:
    return state.data.backups.list_backups(limit=limit)


@router.post("/backups", status_code=201)
async def create_backup(
    state: StateDep, _operator: OperatorDep, payload: dict[str, Any]
) -> dict[str, Any]:
    return await asyncio.to_thread(
        state.data.backups.create_backup,
        kind=str(payload.get("kind") or "manual"),
        note=payload.get("note"),
        verify=payload.get("verify"),
    )


@router.get("/backups/{backup_id}")
async def get_backup(
    state: StateDep, _operator: OperatorDep, backup_id: str
) -> dict[str, Any]:
    return state.data.get_backup(backup_id)


@router.get("/backups/{backup_id}/download")
async def download_backup(
    state: StateDep, _operator: OperatorDep, backup_id: str
) -> FileResponse:
    record = state.data.get_backup(backup_id)
    path = state.paths.backups / record["filename"]
    if not path.exists():
        raise ValidationError("Backup file is missing")
    return FileResponse(path, filename=record["filename"])


@router.post("/backups/{backup_id}/verify")
async def verify_backup(
    state: StateDep, _operator: OperatorDep, backup_id: str
) -> dict[str, Any]:
    return await asyncio.to_thread(state.data.backups.verify, backup_id)


@router.post("/backups/{backup_id}/restore")
async def restore_backup(
    state: StateDep,
    _operator: OperatorDep,
    backup_id: str,
    payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    payload = payload or {}
    if state.settings.get("data_require_confirm_restore", True) and not payload.get("confirm"):
        raise ValidationError("Restoring a backup requires explicit confirmation")
    return await asyncio.to_thread(
        state.data.backups.restore,
        backup_id,
        activate=bool(payload.get("activate", False)),
    )


@router.delete("/backups/{backup_id}")
async def delete_backup(
    state: StateDep, _operator: OperatorDep, backup_id: str
) -> dict[str, Any]:
    return await asyncio.to_thread(state.data.backups.delete, backup_id)


# ---------------------------------------------------------------------------
# WAL and point-in-time recovery
# ---------------------------------------------------------------------------


@router.get("/wal")
async def list_wal(
    state: StateDep,
    _operator: OperatorDep,
    limit: int = Query(default=50, ge=1, le=500),
) -> list[dict[str, Any]]:
    return state.data.backups.list_wal_archives(limit=limit)


@router.post("/wal/archive")
async def archive_wal(
    state: StateDep, _operator: OperatorDep, payload: dict[str, Any] | None = None
) -> dict[str, Any]:
    payload = payload or {}
    return await asyncio.to_thread(
        state.data.backups.archive_wal, force=bool(payload.get("force", False))
    )


@router.post("/wal/restore")
async def restore_wal(
    state: StateDep, _operator: OperatorDep, payload: dict[str, Any]
) -> dict[str, Any]:
    target = str(payload.get("target") or "").strip()
    if not target:
        raise ValidationError("target is required")
    if state.settings.get("data_require_confirm_restore", True) and not payload.get("confirm"):
        raise ValidationError("Point-in-time recovery requires explicit confirmation")
    return await asyncio.to_thread(state.data.backups.restore_to_point, target)


# ---------------------------------------------------------------------------
# Retention and cold archives
# ---------------------------------------------------------------------------


@router.get("/retention")
async def list_retention(state: StateDep, _operator: OperatorDep) -> list[dict[str, Any]]:
    return state.data.retention.list_policies()


@router.put("/retention/{table}")
async def update_retention(
    state: StateDep,
    _operator: OperatorDep,
    table: str,
    payload: dict[str, Any],
) -> dict[str, Any]:
    return state.data.retention.update_policy(table, payload)


@router.post("/retention/run")
async def run_retention(
    state: StateDep, _operator: OperatorDep, payload: dict[str, Any] | None = None
) -> dict[str, Any]:
    payload = payload or {}
    return await asyncio.to_thread(
        state.data.retention.run,
        table=payload.get("table"),
        dry_run=bool(payload.get("dry_run", False)),
    )


@router.get("/retention/runs")
async def retention_runs(
    state: StateDep,
    _operator: OperatorDep,
    limit: int = Query(default=50, ge=1, le=200),
) -> list[dict[str, Any]]:
    return state.data.retention.list_runs(limit=limit)


@router.get("/archives")
async def list_archives(
    state: StateDep,
    _operator: OperatorDep,
    limit: int = Query(default=50, ge=1, le=200),
) -> list[dict[str, Any]]:
    return state.data.retention.list_archives(limit=limit)


@router.post("/archives", status_code=201)
async def create_archive(
    state: StateDep, _operator: OperatorDep, payload: dict[str, Any]
) -> dict[str, Any]:
    table = str(payload.get("table") or "").strip()
    if not table:
        raise ValidationError("table is required")
    return await asyncio.to_thread(
        state.data.retention.archive_table,
        table,
        before=payload.get("before"),
        delete_after=bool(payload.get("delete_after", False)),
    )


@router.post("/archives/{archive_id}/restore")
async def restore_archive(
    state: StateDep, _operator: OperatorDep, archive_id: str
) -> dict[str, Any]:
    return await asyncio.to_thread(
        state.data.retention.restore_archive, archive_id
    )


@router.post("/archives/prune")
async def prune_archives(
    state: StateDep, _operator: OperatorDep, payload: dict[str, Any] | None = None
) -> dict[str, Any]:
    payload = payload or {}
    days = int(payload.get("days") or state.settings.get("archive_retention_days", 365))
    return {"removed": await asyncio.to_thread(state.data.retention.prune_archives, days)}


# ---------------------------------------------------------------------------
# Event outbox and subscriptions
# ---------------------------------------------------------------------------


@router.get("/events")
async def list_events(
    state: StateDep,
    _operator: OperatorDep,
    status: str | None = Query(default=None),
    event_type: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> list[dict[str, Any]]:
    return state.data.events.list_events(
        status=status, event_type=event_type, limit=limit, offset=offset
    )


@router.get("/events/stats")
async def event_stats(state: StateDep, _operator: OperatorDep) -> dict[str, Any]:
    return state.data.events.stats()


@router.get("/events/{event_id}")
async def get_event(
    state: StateDep, _operator: OperatorDep, event_id: str
) -> dict[str, Any]:
    return state.data.events.get(event_id)


@router.post("/events", status_code=201)
async def append_event(
    state: StateDep, _operator: OperatorDep, payload: dict[str, Any]
) -> dict[str, Any]:
    event_type = str(payload.get("event_type") or "").strip()
    if not event_type:
        raise ValidationError("event_type is required")
    result = state.data.events.append(
        event_type,
        payload.get("payload") or {},
        aggregate_type=payload.get("aggregate_type"),
        aggregate_id=payload.get("aggregate_id"),
        idempotency_key=payload.get("idempotency_key"),
        correlation_id=payload.get("correlation_id"),
    )
    if result is None:
        raise ValidationError("The event could not be appended")
    return result


@router.post("/events/dispatch")
async def dispatch_events(
    state: StateDep, _operator: OperatorDep, payload: dict[str, Any] | None = None
) -> dict[str, Any]:
    payload = payload or {}
    return await asyncio.to_thread(
        state.data.events.dispatch_pending, limit=int(payload.get("limit", 50))
    )


@router.post("/events/replay")
async def replay_events(
    state: StateDep, _operator: OperatorDep, payload: dict[str, Any] | None = None
) -> dict[str, Any]:
    payload = payload or {}
    return await asyncio.to_thread(
        state.data.events.replay,
        event_ids=payload.get("event_ids"),
        status=payload.get("status"),
        event_type=payload.get("event_type"),
        limit=int(payload.get("limit", 200)),
    )


@router.post("/events/{event_id}/retry")
async def retry_event(
    state: StateDep, _operator: OperatorDep, event_id: str
) -> dict[str, Any]:
    return await asyncio.to_thread(state.data.events.retry, event_id)


@router.get("/deliveries")
async def list_deliveries(
    state: StateDep,
    _operator: OperatorDep,
    event_id: str | None = Query(default=None),
    status: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
) -> list[dict[str, Any]]:
    return state.data.events.list_deliveries(
        event_id=event_id, status=status, limit=limit
    )


@router.post("/deliveries/{delivery_id}/replay")
async def replay_delivery(
    state: StateDep, _operator: OperatorDep, delivery_id: str
) -> dict[str, Any]:
    return await asyncio.to_thread(state.data.events.replay_delivery, delivery_id)


@router.get("/subscriptions")
async def list_subscriptions(state: StateDep, _operator: OperatorDep) -> list[dict[str, Any]]:
    return state.data.events.list_subscriptions()


@router.post("/subscriptions", status_code=201)
async def create_subscription(
    state: StateDep, _operator: OperatorDep, payload: dict[str, Any]
) -> dict[str, Any]:
    return state.data.events.create_subscription(payload)


@router.put("/subscriptions/{subscription_id}")
async def update_subscription(
    state: StateDep,
    _operator: OperatorDep,
    subscription_id: str,
    payload: dict[str, Any],
) -> dict[str, Any]:
    return state.data.events.update_subscription(subscription_id, payload)


@router.delete("/subscriptions/{subscription_id}")
async def delete_subscription(
    state: StateDep, _operator: OperatorDep, subscription_id: str
) -> dict[str, Any]:
    return state.data.events.delete_subscription(subscription_id)


# ---------------------------------------------------------------------------
# Encryption keys
# ---------------------------------------------------------------------------


@router.get("/keys")
async def key_status(state: StateDep, _operator: OperatorDep) -> dict[str, Any]:
    state.data.keys.sync_key_records()
    return state.data.keys.status()


@router.get("/keys/verify")
async def verify_keys(state: StateDep, _operator: OperatorDep) -> dict[str, Any]:
    return state.data.keys.verify()


@router.post("/keys/rotate")
async def rotate_keys(
    state: StateDep, _operator: OperatorDep, payload: dict[str, Any] | None = None
) -> dict[str, Any]:
    payload = payload or {}
    if not payload.get("confirm"):
        raise ValidationError("Key rotation requires explicit confirmation")
    return await asyncio.to_thread(
        state.data.keys.start_rotation,
        reason=payload.get("reason"),
        synchronous=bool(payload.get("synchronous", True)),
    )


# ---------------------------------------------------------------------------
# Workspaces and transfers
# ---------------------------------------------------------------------------


@router.get("/workspaces")
async def list_workspaces(state: StateDep, _operator: OperatorDep) -> list[dict[str, Any]]:
    return state.data.workspaces.list_workspaces()


@router.post("/workspaces", status_code=201)
async def create_workspace(
    state: StateDep, _operator: OperatorDep, payload: dict[str, Any]
) -> dict[str, Any]:
    return state.data.workspaces.create(
        name=str(payload.get("name") or ""),
        description=payload.get("description"),
    )


@router.put("/workspaces/{workspace_id}")
async def update_workspace(
    state: StateDep,
    _operator: OperatorDep,
    workspace_id: str,
    payload: dict[str, Any],
) -> dict[str, Any]:
    return state.data.workspaces.update(workspace_id, payload)


@router.post("/workspaces/{workspace_id}/activate")
async def activate_workspace(
    state: StateDep, _operator: OperatorDep, workspace_id: str
) -> dict[str, Any]:
    return state.data.workspaces.activate(workspace_id)


@router.delete("/workspaces/{workspace_id}")
async def delete_workspace(
    state: StateDep,
    _operator: OperatorDep,
    workspace_id: str,
    delete_files: bool = Query(default=False),
) -> dict[str, Any]:
    return state.data.workspaces.delete(workspace_id, delete_files=delete_files)


@router.post("/workspaces/{workspace_id}/export")
async def export_workspace(
    state: StateDep,
    _operator: OperatorDep,
    workspace_id: str,
    payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    payload = payload or {}
    return await asyncio.to_thread(
        state.data.workspaces.export_workspace,
        workspace_id=workspace_id,
        include_keys=bool(payload.get("include_keys", False)),
    )


@router.post("/workspaces/import", status_code=201)
async def import_workspace(
    state: StateDep,
    _operator: OperatorDep,
    file: UploadFile = File(...),
    name: str | None = Query(default=None),
    activate: bool = Query(default=False),
) -> dict[str, Any]:
    suffix = Path(file.filename or "bundle.json.gz").suffix or ".json.gz"
    temp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as handle:
            shutil.copyfileobj(file.file, handle)
            temp_path = Path(handle.name)
        return await asyncio.to_thread(
            state.data.workspaces.import_bundle,
            temp_path,
            name=name,
            activate=activate,
        )
    finally:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)


@router.get("/transfers")
async def list_transfers(
    state: StateDep,
    _operator: OperatorDep,
    limit: int = Query(default=50, ge=1, le=200),
) -> list[dict[str, Any]]:
    return state.data.workspaces.list_transfers(limit=limit)


@router.get("/transfers/{transfer_id}/download")
async def download_transfer(
    state: StateDep, _operator: OperatorDep, transfer_id: str
) -> FileResponse:
    transfer = next(
        (item for item in state.data.workspaces.list_transfers(limit=200) if item["id"] == transfer_id),
        None,
    )
    if transfer is None:
        raise ValidationError("Transfer not found")
    path = state.paths.transfers / transfer["filename"]
    if not path.exists():
        raise ValidationError("Transfer file is missing")
    return FileResponse(path, filename=transfer["filename"])


@router.delete("/transfers/{transfer_id}")
async def delete_transfer(
    state: StateDep, _operator: OperatorDep, transfer_id: str
) -> dict[str, Any]:
    return state.data.workspaces.delete_transfer(transfer_id)


# ---------------------------------------------------------------------------
# Analytics replica
# ---------------------------------------------------------------------------


@router.get("/replica")
async def replica_status(state: StateDep, _operator: OperatorDep) -> dict[str, Any]:
    return state.data.replica_status()


@router.post("/replica/refresh")
async def refresh_replica(state: StateDep, _operator: OperatorDep) -> dict[str, Any]:
    return await asyncio.to_thread(state.data.refresh_replica)


@router.post("/replica/test")
async def test_replica(state: StateDep, _operator: OperatorDep) -> dict[str, Any]:
    return await asyncio.to_thread(state.data.test_replica)
