"""Multiple workspaces plus portable export/import (DAT-08, DAT-09)."""

from __future__ import annotations

import base64
import gzip
import hashlib
import json
import logging
import re
import shutil
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import JSON, DateTime, create_engine, inspect
from sqlalchemy.orm import Session

from servermind import __version__
from servermind.core.config import Paths, active_workspace_marker
from servermind.core.errors import (
    NotFoundError,
    TransferError,
    ValidationError,
    WorkspaceActiveError,
    WorkspaceConflictError,
    WorkspaceNotFoundError,
)
from servermind.db.models import Base, DataTransfer
from servermind.db.session import (
    SCHEMA_VERSION,
    _record_migrations,
    get_engine,
    is_sqlite,
    session_scope,
)

logger = logging.getLogger(__name__)

_INTERNAL_TABLES = {
    "schema_migrations",
    "workspace_records",
    "data_transfers",
    "sqlite_sequence",
}


def _aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _stamp() -> str:
    return datetime.now(UTC).strftime("%Y%m%d-%H%M%S")


def _slug(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug[:60] or f"workspace-{hashlib.sha256(value.encode()).hexdigest()[:6]}"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _json_bytes(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, default=str, separators=(",", ":")).encode()


def _dir_size(path: Path) -> int:
    total = 0
    for item in path.rglob("*"):
        try:
            if item.is_file():
                total += item.stat().st_size
        except OSError:
            continue
    return total


class WorkspaceService:
    def __init__(
        self,
        *,
        paths: Paths,
        box: Any | None = None,
        audit: Any | None = None,
        broker: Any | None = None,
    ) -> None:
        self.paths = paths
        self.box = box
        self.audit = audit
        self.broker = broker
        self.registry_path = paths.workspaces / "registry.json"
        self.paths.workspaces.mkdir(parents=True, exist_ok=True)
        self.paths.archives.mkdir(parents=True, exist_ok=True)
        self.paths.transfers.mkdir(parents=True, exist_ok=True)
        self.ensure_default()

    # ------------------------------------------------------------------
    # Registry
    # ------------------------------------------------------------------
    def _read_registry(self) -> list[dict[str, Any]]:
        try:
            payload = json.loads(self.registry_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            payload = {}
        entries = payload.get("workspaces") if isinstance(payload, dict) else None
        if not isinstance(entries, list):
            entries = []
        cleaned: list[dict[str, Any]] = []
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            path = str(entry.get("path") or "").strip()
            if not path:
                continue
            cleaned.append(
                {
                    "id": str(entry.get("id") or _slug(path)),
                    "name": str(entry.get("name") or Path(path).name),
                    "slug": str(entry.get("slug") or _slug(Path(path).name)),
                    "path": path,
                    "description": entry.get("description"),
                    "is_default": bool(entry.get("is_default", False)),
                    "created_at": str(entry.get("created_at") or ""),
                }
            )
        return cleaned

    def _write_registry(self, entries: list[dict[str, Any]]) -> None:
        payload = {"version": 1, "workspaces": entries}
        tmp = self.registry_path.with_suffix(".tmp")
        tmp.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        tmp.replace(self.registry_path)

    def ensure_default(self) -> None:
        entries = self._read_registry()
        base = str(self.paths.base_root.resolve())
        if not any(str(Path(entry["path"]).resolve()) == base for entry in entries):
            entries.insert(
                0,
                {
                    "id": "default",
                    "name": "Default workspace",
                    "slug": "default",
                    "path": base,
                    "description": "The original ServerMind data directory.",
                    "is_default": True,
                    "created_at": datetime.now(UTC).isoformat(),
                },
            )
            self._write_registry(entries)

    def list_workspaces(self) -> list[dict[str, Any]]:
        entries = self._read_registry()
        active = self.paths.root.resolve()
        marker_path = active_workspace_marker(self.paths.base_root)
        try:
            marker = json.loads(marker_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            marker = {}
        results: list[dict[str, Any]] = []
        for entry in entries:
            path = Path(entry["path"]).expanduser()
            try:
                resolved = path.resolve()
            except OSError:
                resolved = path
            results.append(
                {
                    **entry,
                    "active": resolved == active,
                    "exists": resolved.is_dir(),
                    "size_bytes": _dir_size(resolved) if resolved.is_dir() else 0,
                    "db_exists": (resolved / "servermind.db").exists(),
                    "restart_required": bool(marker.get("path"))
                    and Path(str(marker.get("path"))).resolve() != active,
                }
            )
        return results

    def create(
        self,
        *,
        name: str,
        description: str | None = None,
        actor: str = "operator",
    ) -> dict[str, Any]:
        name = str(name or "").strip()[:120]
        if not name:
            raise ValidationError("Workspace name is required")
        entries = self._read_registry()
        slug = _slug(name)
        if any(entry["slug"] == slug for entry in entries):
            raise WorkspaceConflictError("A workspace with that name already exists")
        path = (self.paths.workspaces / slug).resolve()
        if path.exists():
            raise WorkspaceConflictError("The workspace directory already exists")
        for directory in ("logs", "keys", "artifacts", "agent-uploads", "backups", "archives", "wal-archive"):
            (path / directory).mkdir(parents=True, exist_ok=True)
        entry = {
            "id": hashlib.sha256(f"{slug}:{datetime.now(UTC).isoformat()}".encode()).hexdigest()[:16],
            "name": name,
            "slug": slug,
            "path": str(path),
            "description": description,
            "is_default": False,
            "created_at": datetime.now(UTC).isoformat(),
        }
        entries.append(entry)
        self._write_registry(entries)
        (path / "workspace.json").write_text(json.dumps(entry, indent=2), encoding="utf-8")
        if self.audit:
            self.audit.emit(
                category="DATA",
                level="INFO",
                action="workspace.created",
                message=f"Created workspace '{name}'",
                actor_type="OPERATOR",
                actor_name=actor,
                payload={"workspace_id": entry["id"], "path": str(path)},
            )
        return {**entry, "active": False, "exists": True, "size_bytes": 0}

    def update(
        self,
        workspace_id: str,
        data: dict[str, Any],
        *,
        actor: str = "operator",
    ) -> dict[str, Any]:
        entries = self._read_registry()
        target = next((entry for entry in entries if entry["id"] == workspace_id), None)
        if target is None:
            raise WorkspaceNotFoundError("Workspace not found")
        if "name" in data:
            name = str(data.get("name") or "").strip()[:120]
            if not name:
                raise ValidationError("Workspace name is required")
            target["name"] = name
        if "description" in data:
            target["description"] = data.get("description")
        self._write_registry(entries)
        if self.audit:
            self.audit.emit(
                category="DATA",
                level="INFO",
                action="workspace.updated",
                message=f"Updated workspace '{target['name']}'",
                actor_type="OPERATOR",
                actor_name=actor,
                payload={"workspace_id": workspace_id},
            )
        return next(
            item for item in self.list_workspaces() if item["id"] == workspace_id
        )

    def activate(self, workspace_id: str, *, actor: str = "operator") -> dict[str, Any]:
        entries = self._read_registry()
        target = next((entry for entry in entries if entry["id"] == workspace_id), None)
        if target is None:
            raise WorkspaceNotFoundError("Workspace not found")
        path = Path(target["path"]).expanduser()
        if not path.is_dir():
            raise WorkspaceNotFoundError("Workspace directory is missing")
        current = self.paths.root.resolve()
        if path.resolve() == current:
            marker = active_workspace_marker(self.paths.base_root)
            marker.unlink(missing_ok=True)
            if self.audit:
                self.audit.emit(
                    category="DATA",
                    level="INFO",
                    action="workspace.activated",
                    message="Switched to the default workspace",
                    actor_type="OPERATOR",
                    actor_name=actor,
                    payload={"workspace_id": workspace_id},
                )
            return {
                "activated": True,
                "workspace_id": workspace_id,
                "current": str(current),
                "restart_required": False,
            }
        marker = active_workspace_marker(self.paths.base_root)
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_text(
            json.dumps(
                {
                    "id": target["id"],
                    "name": target["name"],
                    "path": str(path.resolve()),
                    "activated_at": datetime.now(UTC).isoformat(),
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        if self.audit:
            self.audit.emit(
                category="DATA",
                level="WARNING",
                action="workspace.activated",
                message=f"Workspace '{target['name']}' will activate on restart",
                actor_type="OPERATOR",
                actor_name=actor,
                payload={"workspace_id": workspace_id, "path": str(path)},
            )
        if self.broker:
            self.broker.publish(
                "data.workspace",
                {"workspace_id": workspace_id, "restart_required": True},
            )
        return {
            "activated": True,
            "workspace_id": workspace_id,
            "current": str(current),
            "path": str(path.resolve()),
            "restart_required": True,
        }

    def delete(
        self,
        workspace_id: str,
        *,
        delete_files: bool = False,
        actor: str = "operator",
    ) -> dict[str, Any]:
        entries = self._read_registry()
        target = next((entry for entry in entries if entry["id"] == workspace_id), None)
        if target is None:
            raise WorkspaceNotFoundError("Workspace not found")
        if target["is_default"]:
            raise WorkspaceActiveError("The default workspace cannot be deleted")
        path = Path(target["path"]).resolve()
        if path == self.paths.root.resolve():
            raise WorkspaceActiveError("The active workspace cannot be deleted")
        marker = active_workspace_marker(self.paths.base_root)
        try:
            pending = json.loads(marker.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pending = {}
        if pending.get("id") == workspace_id:
            raise WorkspaceActiveError("Deactivate the pending workspace before deleting it")
        entries = [entry for entry in entries if entry["id"] != workspace_id]
        self._write_registry(entries)
        if delete_files and path.is_dir():
            shutil.rmtree(path, ignore_errors=True)
        if self.audit:
            self.audit.emit(
                category="DATA",
                level="WARNING",
                action="workspace.deleted",
                message=f"Deleted workspace '{target['name']}'",
                actor_type="OPERATOR",
                actor_name=actor,
                payload={"workspace_id": workspace_id, "delete_files": delete_files},
            )
        return {"deleted": True, "workspace_id": workspace_id, "files_removed": delete_files}

    # ------------------------------------------------------------------
    # Export / import
    # ------------------------------------------------------------------
    def export_workspace(
        self,
        *,
        workspace_id: str | None = None,
        include_keys: bool = False,
        actor: str = "operator",
    ) -> dict[str, Any]:
        entries = self._read_registry()
        target = None
        if workspace_id:
            target = next((entry for entry in entries if entry["id"] == workspace_id), None)
            if target is None:
                raise WorkspaceNotFoundError("Workspace not found")
        workspace_path = Path(target["path"]) if target else self.paths.root
        db_path = workspace_path / "servermind.db"
        if workspace_id and workspace_path.resolve() != self.paths.root.resolve():
            if not db_path.exists():
                raise TransferError("Workspace has no database yet; activate it once first")
            payload = self._dump_sqlite(db_path, target)
        elif is_sqlite():
            payload = self._dump_sqlite(db_path, target or {"name": "Default workspace", "id": "default"})
        else:
            payload = self._dump_engine(target or {"name": "Default workspace", "id": "default"})
        payload["include_keys"] = False
        if include_keys:
            keys: dict[str, str] = {}
            for name in ("secret.key", "secret.keyring.json"):
                candidate = workspace_path / name
                if candidate.exists():
                    keys[name] = base64.b64encode(candidate.read_bytes()).decode("ascii")
            if keys:
                payload["keys"] = keys
                payload["include_keys"] = True
        filename = f"workspace-{target['slug'] if target else 'default'}-{_stamp()}.json.gz"
        path = self.paths.transfers / filename
        with gzip.open(path, "wt", encoding="utf-8") as handle:
            json.dump(payload, handle, default=str)
        checksum = _sha256(path)
        with session_scope() as db:
            row = DataTransfer(
                kind="export",
                workspace_id=target["id"] if target else None,
                filename=filename,
                format="json.gz",
                size_bytes=path.stat().st_size,
                checksum=checksum,
                status="COMPLETED",
                stats={
                    "tables": len(payload.get("tables") or {}),
                    "rows": payload.get("row_count", 0),
                    "include_keys": include_keys,
                },
                note="Workspace export",
            )
            db.add(row)
            db.flush()
            transfer_id = row.id
        if self.audit:
            self.audit.emit(
                category="DATA",
                level="WARNING" if include_keys else "INFO",
                action="workspace.exported",
                message=f"Exported workspace bundle {filename}",
                actor_type="OPERATOR",
                actor_name=actor,
                payload={
                    "transfer_id": transfer_id,
                    "include_keys": include_keys,
                    "checksum": checksum,
                },
            )
        return next(item for item in self.list_transfers() if item["id"] == transfer_id)

    def import_bundle(
        self,
        source: Path,
        *,
        name: str | None = None,
        activate: bool = False,
        actor: str = "operator",
    ) -> dict[str, Any]:
        source = Path(source)
        if not source.exists():
            raise TransferError("Bundle file is missing")
        try:
            with gzip.open(source, "rt", encoding="utf-8") as handle:
                payload = json.load(handle)
        except Exception as exc:
            raise TransferError("Bundle is not a valid ServerMind export") from exc
        if payload.get("format") != "servermind-workspace":
            raise TransferError("Bundle format is not servermind-workspace")
        version = int(payload.get("schema_version") or 0)
        if version > SCHEMA_VERSION:
            raise TransferError(
                "Bundle schema is newer than this application",
                details={"bundle": version, "supported": SCHEMA_VERSION},
            )
        bundle_name = str(name or payload.get("workspace", {}).get("name") or "Imported workspace")
        workspace = self.create(name=bundle_name, description="Imported workspace", actor=actor)
        workspace_path = Path(workspace["path"])
        db_path = workspace_path / "servermind.db"
        if payload.get("keys"):
            for filename, content in payload["keys"].items():
                if filename not in {"secret.key", "secret.keyring.json"}:
                    continue
                (workspace_path / filename).write_bytes(base64.b64decode(content))
        engine = create_engine(f"sqlite+pysqlite:///{db_path.as_posix()}", future=True)
        try:
            Base.metadata.create_all(engine)
            tables = payload.get("tables") or {}
            restored = 0
            with Session(engine) as db:
                for table in Base.metadata.sorted_tables:
                    if table.name in _INTERNAL_TABLES:
                        continue
                    rows = tables.get(table.name) or []
                    if not rows:
                        continue
                    cleaned = [
                        self._clean_row(table, row)
                        for row in rows
                        if isinstance(row, dict)
                    ]
                    if cleaned:
                        db.execute(table.insert(), cleaned)
                        restored += len(cleaned)
                db.commit()
            _record_migrations(engine)
            with Session(engine) as db:
                db.execute(
                    __import__("sqlalchemy").text(f"PRAGMA user_version={SCHEMA_VERSION}")
                )
                db.commit()
        finally:
            engine.dispose()
        checksum = _sha256(source)
        with session_scope() as db:
            row = DataTransfer(
                kind="import",
                workspace_id=workspace["id"],
                filename=source.name,
                format="json.gz",
                size_bytes=source.stat().st_size,
                checksum=checksum,
                status="COMPLETED",
                stats={
                    "rows": restored,
                    "tables": len(payload.get("tables") or {}),
                    "include_keys": bool(payload.get("include_keys")),
                    "bundle_schema": version,
                },
                note="Workspace import",
            )
            db.add(row)
            db.flush()
            transfer = self._transfer_public(row)
        result: dict[str, Any] = {
            "transfer": transfer,
            "workspace": workspace,
            "rows": restored,
            "keys_imported": bool(payload.get("include_keys")),
        }
        if activate:
            result["activation"] = self.activate(workspace["id"], actor=actor)
        if self.audit:
            self.audit.emit(
                category="DATA",
                level="WARNING",
                action="workspace.imported",
                message=f"Imported workspace '{bundle_name}' ({restored} rows)",
                actor_type="OPERATOR",
                actor_name=actor,
                payload={
                    "workspace_id": workspace["id"],
                    "rows": restored,
                    "keys_imported": bool(payload.get("include_keys")),
                },
            )
        return result

    def list_transfers(self, limit: int = 50) -> list[dict[str, Any]]:
        with session_scope() as db:
            rows = (
                db.query(DataTransfer)
                .order_by(DataTransfer.created_at.desc())
                .limit(min(200, max(1, limit)))
                .all()
            )
            return [self._transfer_public(row) for row in rows]

    def delete_transfer(self, transfer_id: str) -> dict[str, Any]:
        with session_scope() as db:
            row = db.get(DataTransfer, transfer_id)
            if row is None:
                raise NotFoundError("Transfer not found")
            try:
                (self.paths.transfers / row.filename).unlink(missing_ok=True)
            except OSError:
                pass
            db.delete(row)
        return {"deleted": True, "transfer_id": transfer_id}

    def import_upload(self, upload_path: Path, *, name: str | None, activate: bool) -> dict[str, Any]:
        destination = self.paths.transfers / f"upload-{_stamp()}-{upload_path.name}"
        shutil.copy2(upload_path, destination)
        return self.import_bundle(destination, name=name, activate=activate)

    # ------------------------------------------------------------------
    # Internal dump helpers
    # ------------------------------------------------------------------
    def _dump_sqlite(self, db_path: Path, workspace: dict[str, Any] | None) -> dict[str, Any]:
        connection = sqlite3.connect(db_path)
        connection.row_factory = sqlite3.Row
        try:
            table_names = [
                row[0]
                for row in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
                )
                if row[0] not in _INTERNAL_TABLES and not row[0].startswith("sqlite_")
            ]
            tables: dict[str, Any] = {}
            row_count = 0
            for table in table_names:
                rows = [dict(row) for row in connection.execute(f'SELECT * FROM "{table}"')]
                tables[table] = rows
                row_count += len(rows)
            version = connection.execute("PRAGMA user_version").fetchone()[0]
        finally:
            connection.close()
        return {
            "format": "servermind-workspace",
            "version": 1,
            "app_version": __version__,
            "schema_version": int(version) or SCHEMA_VERSION,
            "exported_at": datetime.now(UTC).isoformat(),
            "workspace": workspace or {"id": "default", "name": "Default workspace"},
            "tables": tables,
            "row_count": row_count,
            "table_checksums": {
                table: hashlib.sha256(_json_bytes(rows)).hexdigest()
                for table, rows in tables.items()
            },
        }

    def _dump_engine(self, workspace: dict[str, Any]) -> dict[str, Any]:
        engine = get_engine()
        inspector = inspect(engine)
        tables: dict[str, Any] = {}
        row_count = 0
        with engine.connect() as conn:
            for table in inspector.get_table_names():
                if table in _INTERNAL_TABLES or table.startswith("sqlite_"):
                    continue
                rows = [
                    dict(row)
                    for row in conn.execute(
                        __import__("sqlalchemy").text(f'SELECT * FROM "{table}"')
                    ).mappings()
                ]
                tables[table] = rows
                row_count += len(rows)
        return {
            "format": "servermind-workspace",
            "version": 1,
            "app_version": __version__,
            "schema_version": SCHEMA_VERSION,
            "exported_at": datetime.now(UTC).isoformat(),
            "workspace": workspace,
            "tables": tables,
            "row_count": row_count,
            "table_checksums": {
                table: hashlib.sha256(_json_bytes(rows)).hexdigest()
                for table, rows in tables.items()
            },
        }

    def _clean_row(self, table: Any, row: dict[str, Any]) -> dict[str, Any]:
        cleaned: dict[str, Any] = {}
        for column in table.columns:
            if column.key not in row:
                continue
            value = row[column.key]
            if isinstance(value, str) and isinstance(column.type, DateTime):
                try:
                    value = datetime.fromisoformat(value.replace("Z", "+00:00"))
                except ValueError:
                    value = None
            elif isinstance(value, str) and isinstance(column.type, JSON):
                try:
                    value = json.loads(value)
                except ValueError:
                    value = None
            cleaned[column.key] = value
        return cleaned

    def _transfer_public(self, row: DataTransfer) -> dict[str, Any]:
        return {
            "id": row.id,
            "kind": row.kind,
            "workspace_id": row.workspace_id,
            "filename": row.filename,
            "format": row.format,
            "size_bytes": row.size_bytes,
            "checksum": row.checksum,
            "status": row.status,
            "stats": row.stats or {},
            "note": row.note,
            "exists": (self.paths.transfers / row.filename).exists(),
            "created_at": _aware(row.created_at).isoformat() if row.created_at else None,
        }
