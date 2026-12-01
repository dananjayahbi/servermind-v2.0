"""Artifact storage and SFTP uploads with progress tracking."""

from __future__ import annotations

import hashlib
import logging
import re
import shutil
import threading
import time
from contextlib import suppress
from pathlib import Path
from typing import Any
from uuid import uuid4

from servermind.core.errors import (
    NotFoundError,
    ServerUnavailableError,
    UploadError,
    ValidationError,
)
from servermind.core.events import EVENT, EventBroker
from servermind.db.models import UploadArtifact
from servermind.db.session import session_scope
from servermind.services.audit import AuditService
from servermind.services.leases import LeaseService
from servermind.services.settings import SettingsService
from servermind.ssh.runtime import SSHRuntime

logger = logging.getLogger(__name__)

MAX_ARTIFACT_BYTES = 2 * 1024 * 1024 * 1024


class UploadService:
    def __init__(
        self,
        *,
        artifacts_dir: Path,
        data_dir: Path,
        runtime: SSHRuntime,
        leases: LeaseService,
        broker: EventBroker,
        audit: AuditService,
        settings: SettingsService,
    ) -> None:
        self.artifacts_dir = artifacts_dir
        self.data_dir = data_dir
        self.artifacts_dir.mkdir(parents=True, exist_ok=True)
        self.runtime = runtime
        self.leases = leases
        self.broker = broker
        self.audit = audit
        self.settings = settings
        self._progress: dict[str, dict[str, Any]] = {}
        self._lock = threading.Lock()

    # ------------------------------------------------------------------
    # Artifacts
    # ------------------------------------------------------------------
    def _public_artifact(self, row: UploadArtifact) -> dict[str, Any]:
        return {
            "id": row.id,
            "filename": row.filename,
            "stored_name": row.stored_name,
            "size_bytes": row.size_bytes,
            "sha256": row.sha256,
            "created_at": row.created_at.isoformat(),
            "exists": (self.artifacts_dir / row.stored_name).exists(),
        }

    def list_artifacts(self) -> list[dict[str, Any]]:
        with session_scope() as db:
            rows = db.query(UploadArtifact).order_by(UploadArtifact.created_at.desc()).all()
            return [self._public_artifact(row) for row in rows]

    def register_artifact(
        self,
        *,
        filename: str,
        stored_name: str,
        size_bytes: int,
        sha256: str,
    ) -> dict[str, Any]:
        with session_scope() as db:
            row = UploadArtifact(
                filename=filename[:255],
                stored_name=stored_name,
                size_bytes=size_bytes,
                sha256=sha256,
            )
            db.add(row)
            db.flush()
            return self._public_artifact(row)

    def store_artifact_file(self, *, filename: str, path: Path) -> dict[str, Any]:
        """Move a finished local file into the artifact store and register it."""
        if not path.is_file():
            raise UploadError(f"Artifact file not found: {path}")
        size = path.stat().st_size
        if size > MAX_ARTIFACT_BYTES:
            raise ValidationError("Artifact exceeds the 2 GiB limit")
        safe = re.sub(r"[^A-Za-z0-9._-]", "_", Path(filename).name) or "artifact"
        stored_name = f"{uuid4().hex}_{safe}"
        target = self.artifacts_dir / stored_name
        try:
            shutil.move(str(path), str(target))
        except OSError:
            shutil.copy2(path, target)
            with suppress(OSError):
                path.unlink()
        digest = hashlib.sha256()
        with target.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
        with session_scope() as db:
            row = UploadArtifact(
                filename=filename[:255],
                stored_name=stored_name,
                size_bytes=size,
                sha256=digest.hexdigest(),
            )
            db.add(row)
            db.flush()
            data = self._public_artifact(row)
        self.audit.emit(
            category="CONFIG",
            level="INFO",
            action="artifact.created",
            message=f"Stored artifact '{filename}' ({size} bytes)",
            actor_type="OPERATOR",
            actor_name="operator",
            payload={"artifact_id": data["id"], "sha256": digest.hexdigest()},
        )
        return data

    def create_artifact(self, filename: str, content: bytes) -> dict[str, Any]:
        if len(content) > MAX_ARTIFACT_BYTES:
            raise ValidationError("Artifact exceeds the 2 GiB limit")
        safe = re.sub(r"[^A-Za-z0-9._-]", "_", Path(filename).name) or "artifact"
        stored_name = f"{uuid4().hex}_{safe}"
        target = self.artifacts_dir / stored_name
        target.write_bytes(content)
        digest = hashlib.sha256(content).hexdigest()
        with session_scope() as db:
            row = UploadArtifact(
                filename=filename[:255],
                stored_name=stored_name,
                size_bytes=len(content),
                sha256=digest,
            )
            db.add(row)
            db.flush()
            data = self._public_artifact(row)
        self.audit.emit(
            category="CONFIG",
            level="INFO",
            action="artifact.created",
            message=f"Stored artifact '{filename}' ({len(content)} bytes)",
            actor_type="OPERATOR",
            actor_name="operator",
            payload={"artifact_id": data["id"], "sha256": digest},
        )
        return data

    def get_artifact(self, artifact_id: str) -> tuple[UploadArtifact, Path]:
        with session_scope() as db:
            row = db.get(UploadArtifact, artifact_id)
            if row is None:
                raise NotFoundError("Artifact not found", details={"artifact_id": artifact_id})
            path = self.artifacts_dir / row.stored_name
            if not path.exists():
                raise NotFoundError(
                    "Artifact file is missing from disk",
                    details={"artifact_id": artifact_id},
                )
            db.expunge(row)
            return row, path

    def delete_artifact(self, artifact_id: str) -> None:
        with session_scope() as db:
            row = db.get(UploadArtifact, artifact_id)
            if row is None:
                raise NotFoundError("Artifact not found", details={"artifact_id": artifact_id})
            path = self.artifacts_dir / row.stored_name
            db.delete(row)
        try:
            path.unlink(missing_ok=True)
        except OSError:
            logger.warning("Could not remove artifact file %s", path)

    # ------------------------------------------------------------------
    # Progress
    # ------------------------------------------------------------------
    def _set_progress(self, upload_id: str, data: dict[str, Any]) -> None:
        if not upload_id:
            return
        with self._lock:
            self._progress[upload_id] = data
        self.broker.publish(EVENT["UPLOAD"], {"upload_id": upload_id, **data})

    def get_progress(self, upload_id: str) -> dict[str, Any]:
        with self._lock:
            data = self._progress.get(upload_id)
        if data is None:
            raise NotFoundError("Upload progress not found or already cleaned up")
        return data

    def _cleanup_later(self, upload_id: str, delay: float = 120.0) -> None:
        if not upload_id:
            return

        def _clean() -> None:
            time.sleep(delay)
            with self._lock:
                self._progress.pop(upload_id, None)

        threading.Thread(target=_clean, daemon=True).start()

    def _validate_local_file(self, local_path: str) -> Path:
        path = Path(local_path).expanduser()
        if not path.is_absolute():
            raise ValidationError("local_path must be an absolute path")
        if not path.exists() or not path.is_file():
            raise UploadError(f"Local file not found: {path}")
        return path

    def _upload(
        self,
        *,
        connection_id: str,
        local_path: str,
        remote_path: str,
        upload_id: str,
        actor_type: str,
        actor_name: str,
        agent_id: str | None = None,
        lease_id: str | None = None,
        progress_callback: Any | None = None,
    ) -> dict[str, Any]:
        path = self._validate_local_file(local_path)
        if not remote_path.strip():
            raise ValidationError("remote_path is required")
        size = path.stat().st_size
        started = time.monotonic()
        self._set_progress(
            upload_id,
            {
                "bytes_sent": 0,
                "total_bytes": size,
                "throughput_kbps": 0.0,
                "done": False,
                "filename": path.name,
                "remote_path": remote_path,
            },
        )

        def callback(sent: int, total: int) -> None:
            elapsed = time.monotonic() - started
            self._set_progress(
                upload_id,
                {
                    "bytes_sent": sent,
                    "total_bytes": total,
                    "throughput_kbps": round(sent / 1024 / elapsed, 1) if elapsed > 0 else 0.0,
                    "done": False,
                    "filename": path.name,
                    "remote_path": remote_path,
                },
            )
            if progress_callback is not None:
                try:
                    progress_callback(sent, total)
                except Exception:
                    logger.debug("Upload progress callback failed", exc_info=True)

        connection = self.runtime.require(connection_id)
        if connection.state != "CONNECTED":
            raise ServerUnavailableError(
                f"Connection is not available (state: {connection.state})",
                details={"connection_id": connection_id, "state": connection.state},
            )
        result = connection.upload(str(path), remote_path, progress_callback=callback)
        if not result.success:
            self._set_progress(
                upload_id,
                {
                    "bytes_sent": 0,
                    "total_bytes": size,
                    "throughput_kbps": 0.0,
                    "done": True,
                    "error": result.error,
                },
            )
            raise UploadError(result.error or "SFTP upload failed")
        self._set_progress(
            upload_id,
            {
                "bytes_sent": result.bytes_transferred,
                "total_bytes": size,
                "throughput_kbps": result.throughput_kbps,
                "done": True,
                "filename": path.name,
                "remote_path": result.remote_path,
            },
        )
        self._cleanup_later(upload_id)
        data = result.to_dict()
        self.audit.emit(
            category="COMMAND",
            level="INFO",
            action="file.uploaded",
            message=f"Uploaded {path.name} ({size} bytes) to {result.remote_path}",
            actor_type=actor_type,
            actor_id=agent_id,
            actor_name=actor_name,
            agent_id=agent_id,
            lease_id=lease_id,
            connection_id=connection_id,
            payload={
                "bytes": result.bytes_transferred,
                "remote_path": result.remote_path,
                "elapsed_seconds": data["elapsed_seconds"],
            },
        )
        return data

    def upload_operator(
        self,
        *,
        connection_id: str,
        local_path: str,
        remote_path: str,
        upload_id: str = "",
    ) -> dict[str, Any]:
        return self._upload(
            connection_id=connection_id,
            local_path=local_path,
            remote_path=remote_path,
            upload_id=upload_id or str(uuid4()),
            actor_type="OPERATOR",
            actor_name="operator",
        )

    def upload_agent(
        self,
        *,
        agent,
        lease_id: str,
        local_path: str,
        remote_path: str,
        upload_id: str = "",
        progress_callback: Any | None = None,
    ) -> dict[str, Any]:
        path = Path(local_path).expanduser().resolve()
        if not self.settings.is_upload_path_allowed(path):
            raise ValidationError(
                "This local path is outside the allowed upload roots",
                details={"local_path": str(path)},
            )
        lease = self.leases.require(agent, lease_id)
        return self._upload(
            connection_id=lease["connection_id"],
            local_path=str(path),
            remote_path=remote_path,
            upload_id=upload_id or str(uuid4()),
            actor_type="AGENT",
            actor_name=agent.name,
            agent_id=agent.id,
            lease_id=lease_id,
            progress_callback=progress_callback,
        )

    def upload_artifact_to_connection(
        self,
        *,
        artifact_id: str,
        connection_id: str,
        remote_path: str,
        upload_id: str = "",
    ) -> dict[str, Any]:
        _row, path = self.get_artifact(artifact_id)
        return self.upload_operator(
            connection_id=connection_id,
            local_path=str(path),
            remote_path=remote_path,
            upload_id=upload_id,
        )

    def counts(self) -> dict[str, int]:
        with session_scope() as db:
            total = db.query(UploadArtifact).count()
        return {"artifacts": total}
