"""Per-table retention and cold archival (DAT-05, DAT-11)."""

from __future__ import annotations

import gzip
import hashlib
import json
import logging
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import DateTime, func, inspect

from servermind.core.config import Paths
from servermind.core.errors import NotFoundError, RetentionError, ValidationError
from servermind.db.models import (
    ArchiveBundle,
    AuditEvent,
    CommandRecord,
    DeploymentRun,
    DomainEvent,
    RetentionPolicy,
    RetentionRun,
    ServerMetric,
    TraceSpan,
    WorkflowExecution,
)
from servermind.db.session import session_scope

logger = logging.getLogger(__name__)

# table -> (model, timestamp column, default days)
RETENTION_TABLES: dict[str, tuple[Any, str, int]] = {
    "audit_events": (AuditEvent, "ts", 365),
    "trace_spans": (TraceSpan, "start_at", 14),
    "domain_events": (DomainEvent, "created_at", 30),
    "command_records": (CommandRecord, "created_at", 90),
    "server_metrics": (ServerMetric, "ts", 7),
    "workflow_executions": (WorkflowExecution, "completed_at", 30),
    "deployment_runs": (DeploymentRun, "created_at", 90),
}


def _aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _stamp() -> str:
    return datetime.now(UTC).strftime("%Y%m%d-%H%M%S")


def _checksum(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _serialize(row: Any) -> dict[str, Any]:
    model = type(row)
    data: dict[str, Any] = {}
    for column in inspect(model).columns:
        value = getattr(row, column.key)
        if isinstance(value, datetime):
            value = value.isoformat()
        data[column.key] = value
    return data


def _deserialize(model: Any, data: dict[str, Any]) -> Any:
    columns = {column.key: column for column in inspect(model).columns}
    cleaned: dict[str, Any] = {}
    for key, value in data.items():
        column = columns.get(key)
        if column is None:
            continue
        if isinstance(value, str) and isinstance(column.type, DateTime):
            try:
                value = datetime.fromisoformat(value.replace("Z", "+00:00"))
            except ValueError:
                value = None
        cleaned[key] = value
    return model(**cleaned)


class RetentionService:
    def __init__(
        self,
        *,
        paths: Paths,
        settings: Any,
        audit: Any | None = None,
        broker: Any | None = None,
    ) -> None:
        self.paths = paths
        self.settings = settings
        self.audit = audit
        self.broker = broker
        self.paths.archives.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------
    # Policies
    # ------------------------------------------------------------------
    def ensure_defaults(self) -> int:
        created = 0
        with session_scope() as db:
            existing = {row.table_name for row in db.query(RetentionPolicy).all()}
            for table, (_model, _column, days) in RETENTION_TABLES.items():
                if table in existing:
                    continue
                db.add(
                    RetentionPolicy(
                        table_name=table,
                        enabled=True,
                        retention_days=days,
                        archive_before_delete=True,
                    )
                )
                created += 1
        return created

    def list_policies(self) -> list[dict[str, Any]]:
        self.ensure_defaults()
        with session_scope() as db:
            policies = {
                row.table_name: row for row in db.query(RetentionPolicy).all()
            }
            results: list[dict[str, Any]] = []
            for table, (model, column_name, default_days) in RETENTION_TABLES.items():
                policy = policies.get(table)
                column = getattr(model, column_name)
                total = db.query(func.count()).select_from(model).scalar() or 0
                oldest = db.query(func.min(column)).scalar()
                results.append(
                    {
                        "table_name": table,
                        "enabled": bool(policy.enabled) if policy else True,
                        "retention_days": int(policy.retention_days)
                        if policy
                        else default_days,
                        "max_rows": policy.max_rows if policy else None,
                        "archive_before_delete": bool(policy.archive_before_delete)
                        if policy
                        else True,
                        "rows": int(total),
                        "oldest": _aware(oldest).isoformat() if oldest else None,
                        "last_run_at": _aware(policy.last_run_at).isoformat()
                        if policy and policy.last_run_at
                        else None,
                        "last_deleted": int(policy.last_deleted) if policy else 0,
                        "last_archived": int(policy.last_archived) if policy else 0,
                    }
                )
            return results

    def update_policy(self, table: str, data: dict[str, Any]) -> dict[str, Any]:
        if table not in RETENTION_TABLES:
            raise ValidationError(f"Unknown retention table: {table}")
        self.ensure_defaults()
        with session_scope() as db:
            row = db.get(RetentionPolicy, table)
            if row is None:
                raise NotFoundError("Retention policy not found")
            if "retention_days" in data:
                days = int(data["retention_days"])
                if not 1 <= days <= 3650:
                    raise ValidationError("retention_days must be between 1 and 3650")
                row.retention_days = days
            if "max_rows" in data:
                value = data.get("max_rows")
                row.max_rows = None if value in (None, "", 0, "0") else max(1, int(value))
            if "enabled" in data:
                row.enabled = bool(data["enabled"])
            if "archive_before_delete" in data:
                row.archive_before_delete = bool(data["archive_before_delete"])
            db.flush()
        return next(item for item in self.list_policies() if item["table_name"] == table)

    # ------------------------------------------------------------------
    # Runs
    # ------------------------------------------------------------------
    def run(
        self,
        *,
        table: str | None = None,
        dry_run: bool = False,
        actor: str = "operator",
    ) -> dict[str, Any]:
        self.ensure_defaults()
        if table and table not in RETENTION_TABLES:
            raise ValidationError(f"Unknown retention table: {table}")
        tables = [table] if table else list(RETENTION_TABLES)
        results: list[dict[str, Any]] = []
        for name in tables:
            policy_data = next(item for item in self.list_policies() if item["table_name"] == name)
            if not policy_data["enabled"]:
                results.append({**policy_data, "skipped": "disabled", "deleted": 0})
                continue
            results.append(self._run_table(name, policy_data, dry_run=dry_run, actor=actor))
        summary = {
            "dry_run": dry_run,
            "tables": results,
            "deleted": sum(int(item.get("deleted", 0)) for item in results),
            "archived": sum(int(item.get("archived", 0)) for item in results),
        }
        if not dry_run and self.audit:
            self.audit.emit(
                category="DATA",
                level="INFO",
                action="retention.run",
                message=f"Retention deleted {summary['deleted']} row(s)",
                actor_type="OPERATOR",
                actor_name=actor,
                payload={"deleted": summary["deleted"], "archived": summary["archived"]},
            )
        return summary

    def list_runs(self, limit: int = 50) -> list[dict[str, Any]]:
        with session_scope() as db:
            rows = (
                db.query(RetentionRun)
                .order_by(RetentionRun.started_at.desc())
                .limit(min(200, max(1, limit)))
                .all()
            )
            return [
                {
                    "id": row.id,
                    "table_name": row.table_name,
                    "mode": row.mode,
                    "deleted": row.deleted,
                    "archived": row.archived,
                    "status": row.status,
                    "started_at": _aware(row.started_at).isoformat()
                    if row.started_at
                    else None,
                    "finished_at": _aware(row.finished_at).isoformat()
                    if row.finished_at
                    else None,
                    "details": row.details or {},
                }
                for row in rows
            ]

    def _run_table(
        self,
        table: str,
        policy: dict[str, Any],
        *,
        dry_run: bool,
        actor: str,
    ) -> dict[str, Any]:
        model, column_name, _days = RETENTION_TABLES[table]
        column = getattr(model, column_name)
        cutoff = datetime.now(UTC) - timedelta(days=int(policy["retention_days"]))
        started = datetime.now(UTC)
        deleted = 0
        archived = 0
        archive_id: str | None = None
        details: dict[str, Any] = {"cutoff": cutoff.isoformat()}
        try:
            with session_scope() as db:
                query = db.query(model).filter(column.isnot(None), column < cutoff)
                count = query.count()
                details["candidates"] = count
                max_rows = policy.get("max_rows")
                if max_rows:
                    total = db.query(func.count()).select_from(model).scalar() or 0
                    excess = max(0, int(total) - int(max_rows))
                    details["over_max_rows"] = excess
                    if excess and count < excess:
                        rows = (
                            db.query(model)
                            .filter(column.isnot(None))
                            .order_by(column.asc())
                            .limit(excess)
                            .all()
                        )
                        count = len(rows)
                    else:
                        rows = query.order_by(column.asc()).all()
                else:
                    rows = query.order_by(column.asc()).all()
                if rows and policy.get("archive_before_delete") and not dry_run:
                    archive = self._archive_rows(table, model, rows, cutoff)
                    archive_id = archive["id"]
                    archived = int(archive["row_count"])
                if not dry_run and rows:
                    if table == "audit_events" and self.audit:
                        deleted = int(self.audit.purge_older_than(int(policy["retention_days"])))
                    else:
                        ids = [row.id for row in rows if hasattr(row, "id")]
                        if ids:
                            deleted = int(
                                db.query(model)
                                .filter(model.id.in_(ids))
                                .delete(synchronize_session=False)
                            )
                details["archive_id"] = archive_id
            finished = datetime.now(UTC)
            if not dry_run:
                with session_scope() as db:
                    row = db.get(RetentionPolicy, table)
                    if row is not None:
                        row.last_run_at = finished
                        row.last_deleted = deleted
                        row.last_archived = archived
                    db.add(
                        RetentionRun(
                            table_name=table,
                            mode="dry_run" if dry_run else "apply",
                            deleted=deleted,
                            archived=archived,
                            status="SUCCEEDED",
                            started_at=started,
                            finished_at=finished,
                            details=details,
                        )
                    )
            return {
                **policy,
                "deleted": deleted,
                "archived": archived,
                "candidates": details.get("candidates", 0),
                "archive_id": archive_id,
                "status": "SUCCEEDED",
            }
        except Exception as exc:
            logger.exception("Retention failed for %s", table)
            if not dry_run:
                with session_scope() as db:
                    db.add(
                        RetentionRun(
                            table_name=table,
                            mode="apply",
                            deleted=0,
                            archived=0,
                            status="FAILED",
                            started_at=started,
                            finished_at=datetime.now(UTC),
                            details={**details, "error": str(exc)},
                        )
                    )
            if isinstance(exc, (NotFoundError, ValidationError, RetentionError)):
                raise
            raise RetentionError(
                f"Retention failed for {table}", details={"table": table, "error": str(exc)}
            ) from exc

    # ------------------------------------------------------------------
    # Archives
    # ------------------------------------------------------------------
    def archive_table(
        self,
        table: str,
        *,
        before: str | None = None,
        delete_after: bool = False,
        actor: str = "operator",
    ) -> dict[str, Any]:
        if table not in RETENTION_TABLES:
            raise ValidationError(f"Unknown retention table: {table}")
        model, column_name, days = RETENTION_TABLES[table]
        if before:
            try:
                cutoff = datetime.fromisoformat(before.replace("Z", "+00:00"))
            except ValueError as exc:
                raise ValidationError("before must be an ISO-8601 timestamp") from exc
            if cutoff.tzinfo is None:
                cutoff = cutoff.replace(tzinfo=UTC)
        else:
            cutoff = datetime.now(UTC) - timedelta(days=days)
        with session_scope() as db:
            rows = (
                db.query(model)
                .filter(getattr(model, column_name).isnot(None))
                .filter(getattr(model, column_name) < cutoff)
                .order_by(getattr(model, column_name).asc())
                .all()
            )
            if not rows:
                return {"archived": 0, "deleted": 0, "table_name": table}
            archive = self._archive_rows(table, model, rows, cutoff)
            deleted = 0
            if delete_after:
                ids = [row.id for row in rows if hasattr(row, "id")]
                if ids:
                    if table == "audit_events" and self.audit:
                        deleted = int(self.audit.purge_older_than(days))
                    else:
                        deleted = int(
                            db.query(model)
                            .filter(model.id.in_(ids))
                            .delete(synchronize_session=False)
                        )
        if self.audit:
            self.audit.emit(
                category="DATA",
                level="INFO",
                action="archive.created",
                message=f"Archived {len(rows)} row(s) from {table}",
                actor_type="OPERATOR",
                actor_name=actor,
                payload={"archive_id": archive["id"], "deleted": deleted},
            )
        return {**archive, "deleted": deleted}

    def _archive_rows(
        self,
        table: str,
        model: Any,
        rows: list[Any],
        cutoff: datetime,
    ) -> dict[str, Any]:
        filename = f"{table}-{_stamp()}-{hashlib.sha256(str(cutoff).encode()).hexdigest()[:6]}.jsonl.gz"
        path = self.paths.archives / filename
        with gzip.open(path, "wt", encoding="utf-8") as handle:
            for row in rows:
                handle.write(json.dumps(_serialize(row), default=str) + "\n")
        checksum = _checksum(path)
        with session_scope() as db:
            row = ArchiveBundle(
                table_name=table,
                filename=filename,
                format="jsonl.gz",
                row_count=len(rows),
                size_bytes=path.stat().st_size,
                checksum=checksum,
                cutoff=cutoff,
                status="SEALED",
            )
            db.add(row)
            db.flush()
            return {
                "id": row.id,
                "filename": filename,
                "table_name": table,
                "row_count": len(rows),
                "size_bytes": row.size_bytes,
                "checksum": checksum,
            }

    def list_archives(self, limit: int = 50) -> list[dict[str, Any]]:
        with session_scope() as db:
            rows = (
                db.query(ArchiveBundle)
                .order_by(ArchiveBundle.created_at.desc())
                .limit(min(200, max(1, limit)))
                .all()
            )
            return [self._archive_public(row) for row in rows]

    def restore_archive(self, archive_id: str, *, actor: str = "operator") -> dict[str, Any]:
        with session_scope() as db:
            archive = db.get(ArchiveBundle, archive_id)
            if archive is None:
                raise NotFoundError("Archive not found")
            if archive.table_name not in RETENTION_TABLES:
                raise ValidationError("Archive table is not restorable")
            filename = archive.filename
            checksum = archive.checksum
            table = archive.table_name
        path = self.paths.archives / filename
        if not path.exists():
            raise NotFoundError("Archive file is missing")
        if _checksum(path) != checksum:
            raise RetentionError("Archive checksum does not match its manifest")
        model, _column, _days = RETENTION_TABLES[table]
        restored = 0
        with gzip.open(path, "rt", encoding="utf-8") as handle:
            for line in handle:
                if not line.strip():
                    continue
                data = json.loads(line)
                row = _deserialize(model, data)
                with session_scope() as db:
                    db.merge(row)
                restored += 1
        with session_scope() as db:
            archive = db.get(ArchiveBundle, archive_id)
            if archive is not None:
                archive.restored_at = datetime.now(UTC)
        if self.audit:
            self.audit.emit(
                category="DATA",
                level="INFO",
                action="archive.restored",
                message=f"Restored {restored} row(s) into {table}",
                actor_type="OPERATOR",
                actor_name=actor,
                payload={"archive_id": archive_id, "restored": restored},
            )
        return {"restored": restored, "table_name": table, "archive_id": archive_id}

    def prune_archives(self, days: int = 365) -> int:
        cutoff = datetime.now(UTC) - timedelta(days=max(1, days))
        removed = 0
        with session_scope() as db:
            rows = (
                db.query(ArchiveBundle)
                .filter(ArchiveBundle.created_at < cutoff)
                .all()
            )
            for row in rows:
                try:
                    (self.paths.archives / row.filename).unlink(missing_ok=True)
                except OSError:
                    pass
                db.delete(row)
                removed += 1
        return removed

    def _archive_public(self, row: ArchiveBundle) -> dict[str, Any]:
        return {
            "id": row.id,
            "table_name": row.table_name,
            "filename": row.filename,
            "format": row.format,
            "row_count": row.row_count,
            "size_bytes": row.size_bytes,
            "checksum": row.checksum,
            "cutoff": _aware(row.cutoff).isoformat() if row.cutoff else None,
            "status": row.status,
            "restored_at": _aware(row.restored_at).isoformat()
            if row.restored_at
            else None,
            "note": row.note,
            "created_at": _aware(row.created_at).isoformat() if row.created_at else None,
        }
