"""Data platform facade: database info, migrations, replica, and sweeps."""

from __future__ import annotations

import contextlib
import logging
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import create_engine, func, inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from servermind.core.config import Paths
from servermind.core.errors import NotFoundError, ReplicaError, ValidationError
from servermind.db.models import (
    ArchiveBundle,
    DataBackup,
    KeyRotationJob,
    RetentionRun,
    SchemaMigration,
    ServerProfile,
    WalArchive,
)
from servermind.db.session import (
    MIGRATIONS,
    SCHEMA_VERSION,
    check_schema_compatibility,
    database_info,
    get_engine,
    is_sqlite,
    session_scope,
)
from servermind.services.backup import BackupService
from servermind.services.event_store import EventStore
from servermind.services.key_rotation import KeyRotationService
from servermind.services.retention import RETENTION_TABLES, RetentionService
from servermind.services.workspaces import WorkspaceService

logger = logging.getLogger(__name__)


def _aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


class DataService:
    def __init__(
        self,
        *,
        paths: Paths,
        settings: Any,
        box: Any,
        audit: Any | None = None,
        broker: Any | None = None,
        analytics: Any | None = None,
    ) -> None:
        self.paths = paths
        self.settings = settings
        self.box = box
        self.audit = audit
        self.broker = broker
        self.analytics = analytics
        self.events = EventStore(
            box=box,
            audit=audit,
            broker=broker,
            max_attempts=int(settings.get("outbox_max_attempts", 8)),
            delivery_timeout=int(settings.get("alert_delivery_timeout_sec", 15)),
        )
        self.backups = BackupService(
            paths=paths, settings=settings, audit=audit, broker=broker
        )
        self.retention = RetentionService(
            paths=paths, settings=settings, audit=audit, broker=broker
        )
        self.keys = KeyRotationService(box=box, audit=audit, broker=broker)
        self.workspaces = WorkspaceService(
            paths=paths, box=box, audit=audit, broker=broker
        )
        self._replica_engine: Engine | None = None
        self._replica_factory: sessionmaker[Session] | None = None
        self._replica_url: str | None = None
        self._last_retention: datetime | None = None

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------
    def ensure_defaults(self) -> dict[str, Any]:
        created = self.retention.ensure_defaults()
        self.keys.sync_key_records()
        if self.broker is not None:
            setter = getattr(self.broker, "set_persister", None)
            if callable(setter):
                setter(self.events.record_broker_event)
        return {"retention_policies": created}

    def sweep(self) -> dict[str, Any]:
        summary: dict[str, Any] = {"outbox": 0, "backups": 0, "wal": 0, "retention": 0}
        try:
            outbox = self.events.dispatch_pending()
            summary["outbox"] = outbox.get("delivered", 0) + outbox.get("failed", 0)
        except Exception:
            logger.exception("Outbox dispatch failed")
        try:
            backup_summary = self.backups.sweep()
            summary["backups"] = backup_summary.get("backups", 0)
            summary["wal"] = backup_summary.get("wal", 0)
        except Exception:
            logger.exception("Backup sweep failed")
        if self.settings.get("retention_enabled", True):
            now = datetime.now(UTC)
            if self._last_retention is None or now - self._last_retention >= timedelta(hours=24):
                self._last_retention = now
                try:
                    result = self.retention.run(actor="scheduler")
                    summary["retention"] = int(result.get("deleted", 0))
                except Exception:
                    logger.exception("Retention sweep failed")
        try:
            self.events.prune(int(self.settings.get("outbox_retention_days", 30)))
            self.retention.prune_archives(int(self.settings.get("archive_retention_days", 365)))
        except Exception:
            logger.debug("Data prune failed", exc_info=True)
        return summary

    # ------------------------------------------------------------------
    # Overview and schema
    # ------------------------------------------------------------------
    def overview(self) -> dict[str, Any]:
        compatibility = check_schema_compatibility()
        with session_scope() as db:
            migrations = db.query(SchemaMigration).count()
            wal = db.query(WalArchive).count()
            archives = db.query(ArchiveBundle).count()
            retention_runs = db.query(RetentionRun).count()
            rotations = db.query(KeyRotationJob).count()
            profiles = db.query(ServerProfile).count()
        workspaces = self.workspaces.list_workspaces()
        backup_stats = self._backup_totals()
        return {
            "database": database_info(),
            "schema": {
                **compatibility,
                "migrations_recorded": migrations,
                "migration_registry": len(MIGRATIONS),
            },
            "backups": backup_stats,
            "wal": {
                "archives": wal,
                "enabled": bool(self.settings.get("wal_archive_enabled", True)),
            },
            "archives": archives,
            "retention_runs": retention_runs,
            "rotations": rotations,
            "events": self.events.stats(),
            "workspaces": {
                "count": len(workspaces),
                "active": next((item["name"] for item in workspaces if item["active"]), None),
                "pending": next(
                    (item["name"] for item in workspaces if item["restart_required"]), None
                ),
            },
            "replica": self.replica_status(),
            "profiles": profiles,
            "generated_at": datetime.now(UTC).isoformat(),
        }

    def migrations(self) -> dict[str, Any]:
        with session_scope() as db:
            rows = (
                db.query(SchemaMigration)
                .order_by(SchemaMigration.version.asc())
                .all()
            )
            applied = [
                {
                    "version": row.version,
                    "name": row.name,
                    "description": row.description,
                    "rollback_notes": row.rollback_notes,
                    "checksum": row.checksum,
                    "duration_ms": row.duration_ms,
                    "applied_at": _aware(row.applied_at).isoformat()
                    if row.applied_at
                    else None,
                }
                for row in rows
            ]
        applied_versions = {item["version"] for item in applied}
        pending = [
            {
                "version": version,
                "name": meta["name"],
                "description": meta["description"],
                "rollback_notes": meta["rollback_notes"],
            }
            for version, meta in sorted(MIGRATIONS.items())
            if version not in applied_versions and version <= SCHEMA_VERSION
        ]
        return {
            "schema_version": SCHEMA_VERSION,
            "compatibility": check_schema_compatibility(),
            "applied": applied,
            "pending": pending,
            "registry": [
                {"version": version, **meta}
                for version, meta in sorted(MIGRATIONS.items())
            ],
        }

    def compatibility(self) -> dict[str, Any]:
        info = check_schema_compatibility()
        info["database"] = database_info()
        return info

    def table_stats(self) -> list[dict[str, Any]]:
        engine = get_engine()
        inspector = inspect(engine)
        results: list[dict[str, Any]] = []
        with engine.connect() as conn:
            for table in sorted(inspector.get_table_names()):
                if table.startswith("sqlite_"):
                    continue
                try:
                    count = conn.execute(text(f'SELECT count(*) FROM "{table}"')).scalar_one()
                except Exception:
                    count = 0
                results.append({"table": table, "rows": int(count)})
        results.sort(key=lambda item: item["rows"], reverse=True)
        return results

    def vacuum(self) -> dict[str, Any]:
        if not is_sqlite():
            raise ValidationError("VACUUM is only available for the SQLite backend")
        before = self.paths.db.stat().st_size if self.paths.db.exists() else 0
        with get_engine().connect().execution_options(
            isolation_level="AUTOCOMMIT"
        ) as conn:
            conn.execute(text("VACUUM"))
        after = self.paths.db.stat().st_size if self.paths.db.exists() else 0
        if self.audit:
            self.audit.emit(
                category="DATA",
                level="INFO",
                action="database.vacuumed",
                message="Compacted the SQLite database",
                actor_type="OPERATOR",
                payload={"before": before, "after": after},
            )
        return {"vacuumed": True, "before_bytes": before, "after_bytes": after}

    # ------------------------------------------------------------------
    # Read replica (DAT-10)
    # ------------------------------------------------------------------
    def _replica_target(self) -> str:
        if not self.settings.get("analytics_replica_enabled", True):
            return ""
        return str(self.settings.get("analytics_replica_url", "") or "").strip()

    def replica_status(self) -> dict[str, Any]:
        url = self._replica_target()
        if not url:
            return {
                "configured": False,
                "enabled": False,
                "url": None,
                "reachable": False,
                "engine": "primary",
            }
        info: dict[str, Any] = {
            "configured": True,
            "enabled": True,
            "url": self._redact(url),
            "engine": "replica",
            "reachable": False,
        }
        try:
            engine = self._replica()
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            info["reachable"] = True
            info["dialect"] = engine.dialect.name
            if engine.dialect.name == "sqlite":
                path = self._sqlite_path(url)
                if path and path.exists():
                    info["refreshed_at"] = datetime.fromtimestamp(
                        path.stat().st_mtime, tz=UTC
                    ).isoformat()
                    info["size_bytes"] = path.stat().st_size
            with engine.connect() as conn:
                try:
                    info["leased_servers"] = int(
                        conn.execute(
                            text(
                                "SELECT count(*) FROM published_servers "
                                "WHERE status IN ('AVAILABLE','LEASED')"
                            )
                        ).scalar_one()
                    )
                except Exception:
                    info["leased_servers"] = None
        except Exception as exc:
            info["error"] = str(exc)
        return info

    def refresh_replica(self, *, actor: str = "operator") -> dict[str, Any]:
        url = self._replica_target()
        if not url:
            raise ReplicaError("Set analytics_replica_url before refreshing a replica")
        path = self._sqlite_path(url)
        if not path:
            raise ReplicaError("Replica refresh is supported for SQLite replica paths")
        if not is_sqlite():
            raise ReplicaError("Replica refresh copies the local SQLite primary")
        path.parent.mkdir(parents=True, exist_ok=True)
        source = sqlite3.connect(self.paths.db)
        try:
            destination = sqlite3.connect(path)
            try:
                source.backup(destination)
            finally:
                destination.close()
        finally:
            source.close()
        self._replica_engine = None
        self._replica_factory = None
        self._replica_url = None
        if self.audit:
            self.audit.emit(
                category="DATA",
                level="INFO",
                action="replica.refreshed",
                message="Refreshed the analytics read replica",
                actor_type="OPERATOR",
                actor_name=actor,
                payload={"path": str(path), "size_bytes": path.stat().st_size},
            )
        return self.replica_status()

    def test_replica(self) -> dict[str, Any]:
        status = self.replica_status()
        if not status.get("configured"):
            raise ReplicaError("No analytics replica is configured")
        if not status.get("reachable"):
            raise ReplicaError(
                "The analytics replica is not reachable",
                details={"error": status.get("error")},
            )
        return status

    def _sqlite_path(self, url: str) -> Path | None:
        if not url.startswith("sqlite"):
            return None
        raw = url.split("///", 1)[-1].split("?", 1)[0]
        if raw in {"", ":memory:"}:
            return None
        return Path(raw)

    def _replica(self) -> Engine:
        url = self._replica_target()
        if self._replica_engine is not None and self._replica_url == url:
            return self._replica_engine
        if self._replica_engine is not None:
            self._replica_engine.dispose()
        if url.startswith("sqlite"):
            path = self._sqlite_path(url)
            if path is not None and not path.exists():
                raise ReplicaError(
                    "The SQLite replica file does not exist; refresh it once first",
                    details={"path": str(path)},
                )
            engine = create_engine(
                f"sqlite+pysqlite:///{path.as_posix() if path else ':memory:'}",
                future=True,
                connect_args={"check_same_thread": False},
            )
        else:
            normalized = url
            if normalized.startswith("postgres://"):
                normalized = normalized.replace("postgres://", "postgresql+psycopg://", 1)
            elif normalized.startswith("postgresql://"):
                normalized = normalized.replace("postgresql://", "postgresql+psycopg://", 1)
            engine = create_engine(normalized, future=True, pool_pre_ping=True)
        self._replica_engine = engine
        self._replica_url = url
        self._replica_factory = sessionmaker(
            bind=engine, autoflush=False, expire_on_commit=False
        )
        return engine

    @contextlib.contextmanager
    def analytics_scope(self):
        """Yield a read-only session, preferring the replica when healthy."""
        if self._replica_target():
            try:
                engine = self._replica()
                factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
                session = factory()
                try:
                    yield session
                finally:
                    session.rollback()
                    session.close()
                return
            except Exception as exc:
                logger.warning("Replica unavailable, using primary: %s", exc)
        with session_scope() as session:
            yield session

    def attach_analytics(self, analytics: Any) -> None:
        self.analytics = analytics
        if analytics is not None and hasattr(analytics, "read_scope"):
            analytics.read_scope = self.analytics_scope

    def _redact(self, url: str) -> str:
        if "@" in url and "://" in url:
            scheme, rest = url.split("://", 1)
            credentials, host = rest.split("@", 1)
            user = credentials.split(":", 1)[0]
            return f"{scheme}://{user}:***@{host}"
        return url

    def _backup_totals(self) -> dict[str, Any]:
        with session_scope() as db:
            total = db.query(func.count(DataBackup.id)).scalar() or 0
            verified = (
                db.query(func.count(DataBackup.id))
                .filter(DataBackup.status == "VERIFIED")
                .scalar()
                or 0
            )
            latest = (
                db.query(DataBackup)
                .order_by(DataBackup.created_at.desc())
                .first()
            )
            size = db.query(func.coalesce(func.sum(DataBackup.size_bytes), 0)).scalar() or 0
        return {
            "total": int(total),
            "verified": int(verified),
            "size_bytes": int(size),
            "latest": self.backups.public_record(latest) if latest else None,
            "schedule_hours": int(self.settings.get("backup_schedule_hours", 24)),
            "enabled": bool(self.settings.get("backup_enabled", True)),
        }

    # ------------------------------------------------------------------
    # Convenience wrappers used by the API
    # ------------------------------------------------------------------
    def get_backup(self, backup_id: str) -> dict[str, Any]:
        return self.backups.get(backup_id)

    def delete_backup(self, backup_id: str) -> dict[str, Any]:
        return self.backups.delete(backup_id)

    def get_workspace(self, workspace_id: str) -> dict[str, Any]:
        for item in self.workspaces.list_workspaces():
            if item["id"] == workspace_id:
                return item
        raise NotFoundError("Workspace not found")

    def retention_tables(self) -> list[str]:
        return list(RETENTION_TABLES)
