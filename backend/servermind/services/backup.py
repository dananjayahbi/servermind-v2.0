"""Backups, verification, restore, and WAL point-in-time recovery (DAT-03/04)."""

from __future__ import annotations

import gzip
import hashlib
import json
import logging
import shutil
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from servermind.core.config import Paths
from servermind.core.errors import BackupError, NotFoundError, RestoreError
from servermind.db.models import DataBackup, WalArchive
from servermind.db.session import (
    SCHEMA_VERSION,
    configure_database,
    get_engine,
    init_database,
    is_sqlite,
    session_scope,
)

logger = logging.getLogger(__name__)


def _aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _stamp() -> str:
    return datetime.now(UTC).strftime("%Y%m%d-%H%M%S")


class BackupService:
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
        self.paths.backups.mkdir(parents=True, exist_ok=True)
        self.paths.wal_archive.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------
    # Backups
    # ------------------------------------------------------------------
    def list_backups(self, limit: int = 50) -> list[dict[str, Any]]:
        with session_scope() as db:
            rows = (
                db.query(DataBackup)
                .order_by(DataBackup.created_at.desc())
                .limit(min(200, max(1, limit)))
                .all()
            )
            return [self._public(row) for row in rows]

    def create_backup(
        self,
        *,
        kind: str = "manual",
        note: str | None = None,
        verify: bool | None = None,
        actor: str = "operator",
    ) -> dict[str, Any]:
        dialect = "sqlite" if is_sqlite() else "postgresql"
        filename = f"servermind-{kind}-{_stamp()}-{hashlib.sha256(str(datetime.now(UTC)).encode()).hexdigest()[:6]}"
        if dialect == "sqlite":
            target = self.paths.backups / f"{filename}.db"
            self._sqlite_snapshot(target)
        else:
            target = self.paths.backups / f"{filename}.json.gz"
            self._logical_snapshot(target)
            filename = f"{filename}.json.gz"
        if dialect == "sqlite":
            filename = f"{filename}.db"
        checksum = _sha256(target)
        with session_scope() as db:
            row = DataBackup(
                filename=filename,
                kind=kind,
                dialect=dialect,
                size_bytes=target.stat().st_size,
                checksum=checksum,
                schema_version=SCHEMA_VERSION,
                status="CREATED",
                note=note,
            )
            db.add(row)
            db.flush()
            backup_id = row.id
        should_verify = (
            self.settings.get("backup_verify_after_create", True) if verify is None else verify
        )
        if should_verify:
            try:
                self.verify(backup_id)
            except Exception as exc:
                logger.warning("Backup verification failed: %s", exc)
        self._prune_backups()
        result = self.get(backup_id)
        if self.audit:
            self.audit.emit(
                category="DATA",
                level="INFO",
                action="backup.created",
                message=f"Created {kind} backup {filename}",
                actor_type="OPERATOR",
                actor_name=actor,
                payload={"backup_id": backup_id, "checksum": checksum},
            )
        if self.broker:
            self.broker.publish("data.backup", {"backup_id": backup_id, "status": result["status"]})
        return result

    def get(self, backup_id: str) -> dict[str, Any]:
        with session_scope() as db:
            row = db.get(DataBackup, backup_id)
            if row is None:
                raise NotFoundError("Backup not found", details={"backup_id": backup_id})
            return self._public(row)

    def verify(self, backup_id: str) -> dict[str, Any]:
        with session_scope() as db:
            row = db.get(DataBackup, backup_id)
            if row is None:
                raise NotFoundError("Backup not found")
            path = self.paths.backups / row.filename
            if not path.exists():
                row.status = "MISSING"
                row.verification = {"ok": False, "error": "file_not_found"}
                row.verified_at = datetime.now(UTC)
                db.flush()
                raise BackupError("Backup file is missing", details={"backup_id": backup_id})
            checksum = _sha256(path)
            verification: dict[str, Any] = {
                "ok": False,
                "checksum_match": checksum == row.checksum,
                "size_match": path.stat().st_size == row.size_bytes,
            }
            try:
                if row.dialect == "sqlite":
                    verification.update(self._verify_sqlite(path))
                else:
                    verification.update(self._verify_logical(path))
            except Exception as exc:
                verification["error"] = str(exc)
            verification["ok"] = bool(
                verification.get("checksum_match")
                and verification.get("size_match")
                and verification.get("integrity")
            )
            row.status = "VERIFIED" if verification["ok"] else "FAILED"
            row.verification = verification
            row.verified_at = datetime.now(UTC)
            db.flush()
            result = self._public(row)
        if self.audit:
            self.audit.emit(
                category="DATA",
                level="INFO" if result["status"] == "VERIFIED" else "WARNING",
                action="backup.verified",
                message=f"Backup verification: {result['status']}",
                actor_type="SYSTEM",
                payload={"backup_id": backup_id, "verification": verification},
            )
        return result

    def delete(self, backup_id: str) -> dict[str, Any]:
        with session_scope() as db:
            row = db.get(DataBackup, backup_id)
            if row is None:
                raise NotFoundError("Backup not found")
            path = self.paths.backups / row.filename
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass
            db.delete(row)
        return {"deleted": True, "backup_id": backup_id}

    def restore(
        self,
        backup_id: str,
        *,
        activate: bool = False,
        actor: str = "operator",
    ) -> dict[str, Any]:
        record = self.verify(backup_id)
        if record["status"] != "VERIFIED":
            raise RestoreError(
                "Backup failed verification; refusing to restore",
                details={"backup_id": backup_id, "verification": record["verification"]},
            )
        with session_scope() as db:
            row = db.get(DataBackup, backup_id)
            if row is None:
                raise NotFoundError("Backup not found")
            filename = row.filename
            dialect = row.dialect
        source = self.paths.backups / filename
        safety = self.create_backup(kind="pre-restore", note="Automatic safety backup")
        if dialect != "sqlite":
            raise RestoreError("Live restore is supported for the SQLite backend only")
        target = (
            self.paths.db
            if activate
            else self.paths.backups / f"restore-{_stamp()}-{source.stem}.db"
        )
        target.parent.mkdir(parents=True, exist_ok=True)
        if activate:
            try:
                get_engine().dispose()
            except Exception:
                pass
            for suffix in ("-wal", "-shm"):
                Path(str(self.paths.db) + suffix).unlink(missing_ok=True)
        shutil.copy2(source, target)
        verification = self._verify_sqlite(target)
        if not verification.get("integrity"):
            raise RestoreError("Restored copy failed integrity verification")
        if activate:
            # Re-open and migrate the restored copy in place.
            configure_database(self.paths.db)
            init_database(self.paths, seed=True)
        if self.audit:
            self.audit.emit(
                category="DATA",
                level="WARNING",
                action="backup.restored",
                message=f"Restored backup {backup_id} ({'active' if activate else 'staging'})",
                actor_type="OPERATOR",
                actor_name=actor,
                payload={"backup_id": backup_id, "safety_backup": safety["id"]},
            )
        return {
            "restored": True,
            "activated": activate,
            "path": str(target),
            "verification": verification,
            "safety_backup": safety,
        }

    # ------------------------------------------------------------------
    # WAL point-in-time recovery
    # ------------------------------------------------------------------
    def list_wal_archives(self, limit: int = 50) -> list[dict[str, Any]]:
        with session_scope() as db:
            rows = (
                db.query(WalArchive)
                .order_by(WalArchive.checkpoint_at.desc())
                .limit(min(500, max(1, limit)))
                .all()
            )
            return [self._wal_public(row) for row in rows]

    def archive_wal(self, *, actor: str = "system", force: bool = False) -> dict[str, Any]:
        if not is_sqlite():
            raise BackupError("WAL archiving is available for the SQLite backend only")
        now = datetime.now(UTC)
        with session_scope() as db:
            latest = (
                db.query(WalArchive)
                .filter(WalArchive.base_filename.isnot(None))
                .order_by(WalArchive.checkpoint_at.desc())
                .first()
            )
        base_interval = int(self.settings.get("wal_base_interval_sec", 900))
        need_base = force or latest is None or (
            _aware(latest.checkpoint_at) or now
        ) < now - timedelta(seconds=max(60, base_interval))
        base_row: WalArchive | None = None
        if need_base:
            base_row = self._create_wal_base()
        with session_scope() as db:
            base = base_row
            if base is None:
                base = (
                    db.query(WalArchive)
                    .filter(WalArchive.base_filename.isnot(None))
                    .order_by(WalArchive.checkpoint_at.desc())
                    .first()
                )
            if base is None:
                raise BackupError("No WAL base snapshot is available")
            sequence = int(
                db.query(__import__("sqlalchemy").func.max(WalArchive.sequence))
                .filter(WalArchive.base_id == base.base_id)
                .scalar()
                or 0
            )
            wal_path = Path(str(self.paths.db) + "-wal")
            filename: str | None = None
            size = 0
            checksum = ""
            if wal_path.exists() and wal_path.stat().st_size > 0:
                filename = f"wal-{_stamp()}-{sequence}.wal"
                destination = self.paths.wal_archive / filename
                shutil.copy2(wal_path, destination)
                size = destination.stat().st_size
                checksum = _sha256(destination)
            row = WalArchive(
                base_id=base.base_id,
                sequence=sequence + 1,
                filename=filename or "",
                base_filename=base.base_filename,
                size_bytes=size,
                checksum=checksum,
                checkpoint_at=now,
            )
            db.add(row)
            db.flush()
            result = self._wal_public(row)
        self._prune_wal()
        if self.audit:
            self.audit.emit(
                category="DATA",
                level="INFO",
                action="wal.archived",
                message="Archived a SQLite WAL recovery point",
                actor_type="SYSTEM" if actor == "system" else "OPERATOR",
                payload=result,
            )
        return result

    def restore_to_point(self, target_iso: str, *, actor: str = "operator") -> dict[str, Any]:
        if not is_sqlite():
            raise RestoreError("Point-in-time recovery is available for the SQLite backend only")
        try:
            target = datetime.fromisoformat(str(target_iso).replace("Z", "+00:00"))
        except ValueError as exc:
            raise RestoreError("target must be an ISO-8601 timestamp") from exc
        if target.tzinfo is None:
            target = target.replace(tzinfo=UTC)
        with session_scope() as db:
            candidates = (
                db.query(WalArchive)
                .filter(
                    WalArchive.base_filename.isnot(None),
                    WalArchive.checkpoint_at <= target,
                )
                .order_by(WalArchive.checkpoint_at.desc())
                .all()
            )
            base = candidates[0] if candidates else None
            if base is None:
                raise RestoreError("No base snapshot exists before the requested point")
            wal = (
                db.query(WalArchive)
                .filter(
                    WalArchive.base_id == base.base_id,
                    WalArchive.filename != "",
                    WalArchive.checkpoint_at <= target,
                )
                .order_by(WalArchive.sequence.desc())
                .first()
            )
            base_filename = base.base_filename
            wal_filename = wal.filename if wal else None
            base_id = base.base_id
        destination = self.paths.backups / f"pitr-{_stamp()}-{base_id}.db"
        shutil.copy2(self.paths.backups / str(base_filename), destination)
        if wal_filename:
            shutil.copy2(
                self.paths.wal_archive / wal_filename,
                Path(str(destination) + "-wal"),
            )
        verification = self._verify_sqlite(destination)
        if verification.get("integrity"):
            # Force SQLite to replay the attached WAL before declaring success.
            connection = sqlite3.connect(destination)
            try:
                connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")
                connection.commit()
            finally:
                connection.close()
            verification = self._verify_sqlite(destination)
        if not verification.get("integrity"):
            raise RestoreError("Point-in-time copy failed integrity verification")
        if self.audit:
            self.audit.emit(
                category="DATA",
                level="WARNING",
                action="wal.pitr_restored",
                message=f"Reconstructed a database at {target.isoformat()}",
                actor_type="OPERATOR",
                actor_name=actor,
                payload={"path": str(destination), "base_id": base_id},
            )
        return {
            "restored": True,
            "path": str(destination),
            "target": target.isoformat(),
            "base_id": base_id,
            "wal": wal_filename,
            "verification": verification,
        }

    def sweep(self) -> dict[str, Any]:
        """Scheduled backups and WAL archives driven by settings."""
        if not self.settings.get("backup_enabled", True):
            return {"backups": 0, "wal": 0}
        created = 0
        interval = max(1, int(self.settings.get("backup_schedule_hours", 24)))
        with session_scope() as db:
            latest = (
                db.query(DataBackup)
                .filter(DataBackup.kind == "scheduled")
                .order_by(DataBackup.created_at.desc())
                .first()
            )
        due = latest is None or (
            _aware(latest.created_at) or datetime.now(UTC)
        ) < datetime.now(UTC) - timedelta(hours=interval)
        if due:
            self.create_backup(kind="scheduled", note="Scheduled backup", actor="scheduler")
            created += 1
        wal_count = 0
        if self.settings.get("wal_archive_enabled", True):
            wal_interval = max(60, int(self.settings.get("wal_archive_interval_sec", 900)))
            with session_scope() as db:
                latest_wal = (
                    db.query(WalArchive).order_by(WalArchive.checkpoint_at.desc()).first()
                )
            wal_due = latest_wal is None or (
                _aware(latest_wal.checkpoint_at) or datetime.now(UTC)
            ) < datetime.now(UTC) - timedelta(seconds=wal_interval)
            if wal_due:
                try:
                    self.archive_wal()
                    wal_count += 1
                except Exception:
                    logger.exception("WAL archive failed")
        return {"backups": created, "wal": wal_count}

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------
    def _sqlite_snapshot(self, target: Path) -> None:
        source = sqlite3.connect(self.paths.db, timeout=30)
        try:
            destination = sqlite3.connect(target)
            try:
                source.backup(destination)
            finally:
                destination.close()
        finally:
            source.close()

    def _logical_snapshot(self, target: Path) -> None:
        from sqlalchemy import inspect

        engine = get_engine()
        payload: dict[str, Any] = {
            "format": "servermind-logical-backup",
            "version": 1,
            "schema_version": SCHEMA_VERSION,
            "created_at": datetime.now(UTC).isoformat(),
            "tables": {},
        }
        inspector = inspect(engine)
        with engine.connect() as conn:
            for table in inspector.get_table_names():
                if table.startswith("sqlite_"):
                    continue
                rows = conn.execute(
                    __import__("sqlalchemy").text(f'SELECT * FROM "{table}"')
                ).mappings()
                payload["tables"][table] = [dict(row) for row in rows]
        with gzip.open(target, "wt", encoding="utf-8") as handle:
            json.dump(payload, handle, default=str)

    def _verify_sqlite(self, path: Path) -> dict[str, Any]:
        # A read-write connection is required so SQLite can replay a WAL file
        # that sits next to a point-in-time copy.
        connection = sqlite3.connect(path)
        try:
            quick = connection.execute("PRAGMA quick_check").fetchone()
            version = connection.execute("PRAGMA user_version").fetchone()[0]
            tables = connection.execute(
                "SELECT count(*) FROM sqlite_master WHERE type='table'"
            ).fetchone()[0]
            integrity = bool(quick and quick[0] == "ok")
            return {
                "integrity": integrity,
                "quick_check": quick[0] if quick else "unknown",
                "schema_version": int(version),
                "tables": int(tables),
                "replayable": 0 < int(version) <= SCHEMA_VERSION,
            }
        finally:
            connection.close()

    def _verify_logical(self, path: Path) -> dict[str, Any]:
        with gzip.open(path, "rt", encoding="utf-8") as handle:
            payload = json.load(handle)
        tables = payload.get("tables") or {}
        return {
            "integrity": payload.get("format") == "servermind-logical-backup",
            "quick_check": "logical",
            "schema_version": int(payload.get("schema_version") or 0),
            "tables": len(tables),
            "rows": sum(len(rows) for rows in tables.values()),
        }

    def _create_wal_base(self) -> WalArchive:
        now = datetime.now(UTC)
        base_id = hashlib.sha256(f"{now.isoformat()}:{self.paths.db}".encode()).hexdigest()[:12]
        filename = f"wal-base-{_stamp()}-{base_id}.db"
        target = self.paths.backups / filename
        self._sqlite_snapshot(target)
        checksum = _sha256(target)
        with session_scope() as db:
            row = WalArchive(
                base_id=base_id,
                sequence=0,
                filename=filename,
                base_filename=filename,
                size_bytes=target.stat().st_size,
                checksum=checksum,
                checkpoint_at=now,
            )
            db.add(row)
            db.flush()
            return row

    def _prune_backups(self) -> None:
        keep = max(1, int(self.settings.get("backup_retention_count", 20)))
        with session_scope() as db:
            rows = (
                db.query(DataBackup)
                .filter(DataBackup.kind != "pre-restore")
                .order_by(DataBackup.created_at.desc())
                .offset(keep)
                .all()
            )
            for row in rows:
                try:
                    (self.paths.backups / row.filename).unlink(missing_ok=True)
                except OSError:
                    pass
                db.delete(row)

    def _prune_wal(self) -> None:
        keep = max(1, int(self.settings.get("wal_archive_retention_count", 50)))
        with session_scope() as db:
            bases = (
                db.query(WalArchive)
                .filter(WalArchive.sequence == 0)
                .order_by(WalArchive.checkpoint_at.desc())
                .limit(keep)
                .all()
            )
            keep_ids = {row.base_id for row in bases if row.base_id}
            rows = (
                db.query(WalArchive)
                .filter(WalArchive.base_id.isnot(None))
                .filter(WalArchive.base_id.notin_(keep_ids))
                .all()
            )
            for row in rows:
                targets: list[tuple[Path, str]] = []
                if row.filename:
                    targets.append((self.paths.wal_archive, row.filename))
                # Only a base row owns the snapshot in the backup directory.
                if row.base_filename and row.sequence == 0:
                    targets.append((self.paths.backups, row.base_filename))
                for directory, name in targets:
                    try:
                        (directory / name).unlink(missing_ok=True)
                    except OSError:
                        pass
                db.delete(row)

    def public_record(self, row: DataBackup) -> dict[str, Any]:
        return self._public(row)

    def _public(self, row: DataBackup) -> dict[str, Any]:
        path = self.paths.backups / row.filename
        return {
            "id": row.id,
            "filename": row.filename,
            "kind": row.kind,
            "dialect": row.dialect,
            "size_bytes": row.size_bytes,
            "checksum": row.checksum,
            "schema_version": row.schema_version,
            "status": row.status,
            "verified_at": _aware(row.verified_at).isoformat() if row.verified_at else None,
            "verification": row.verification or {},
            "note": row.note,
            "exists": path.exists(),
            "created_at": _aware(row.created_at).isoformat() if row.created_at else None,
        }

    def _wal_public(self, row: WalArchive) -> dict[str, Any]:
        return {
            "id": row.id,
            "base_id": row.base_id,
            "sequence": row.sequence,
            "filename": row.filename,
            "base_filename": row.base_filename,
            "size_bytes": row.size_bytes,
            "checksum": row.checksum,
            "is_base": bool(row.base_filename),
            "checkpoint_at": _aware(row.checkpoint_at).isoformat()
            if row.checkpoint_at
            else None,
            "created_at": _aware(row.created_at).isoformat() if row.created_at else None,
        }
