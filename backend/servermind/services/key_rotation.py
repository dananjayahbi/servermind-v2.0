"""Encryption key rotation and re-encryption jobs (DAT-07)."""

from __future__ import annotations

import logging
import threading
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import inspect

from servermind.core.errors import KeyRotationError
from servermind.db.models import (
    DeploymentWebhook,
    EncryptionKeyRecord,
    EventSubscription,
    KeyRotationJob,
    ServerProfile,
    WorkflowHttpAuth,
    WorkflowSecret,
)
from servermind.db.session import session_scope

logger = logging.getLogger(__name__)

ENCRYPTED_COLUMNS: dict[Any, tuple[str, ...]] = {
    ServerProfile: ("password_enc", "sudo_password_enc", "passphrase_enc"),
    WorkflowSecret: ("value_enc",),
    WorkflowHttpAuth: ("secret_enc",),
    DeploymentWebhook: ("secret_enc",),
    EventSubscription: ("secret_enc",),
}


def _aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


class KeyRotationService:
    def __init__(self, *, box: Any, audit: Any | None = None, broker: Any | None = None) -> None:
        self.box = box
        self.audit = audit
        self.broker = broker
        self._job_lock = threading.Lock()

    # ------------------------------------------------------------------
    # Key ring
    # ------------------------------------------------------------------
    def sync_key_records(self) -> list[dict[str, Any]]:
        keys = self.box.keys_info()
        with session_scope() as db:
            existing = {
                row.fingerprint: row for row in db.query(EncryptionKeyRecord).all()
            }
            now = datetime.now(UTC)
            for entry in keys:
                row = existing.get(entry["id"])
                if row is None:
                    row = EncryptionKeyRecord(
                        fingerprint=entry["id"],
                        status=entry["status"],
                        is_primary=entry["primary"],
                        activated_at=now,
                    )
                    if entry["status"] == "RETIRED":
                        row.retired_at = now
                    db.add(row)
                else:
                    row.status = entry["status"]
                    row.is_primary = entry["primary"]
                    if entry["status"] == "RETIRED" and row.retired_at is None:
                        row.retired_at = now
        return self.status()["keys"]

    def status(self) -> dict[str, Any]:
        with session_scope() as db:
            records = (
                db.query(EncryptionKeyRecord)
                .order_by(EncryptionKeyRecord.created_at.asc())
                .all()
            )
            jobs = (
                db.query(KeyRotationJob)
                .order_by(KeyRotationJob.created_at.desc())
                .limit(10)
                .all()
            )
            keys = [
                {
                    "id": row.fingerprint,
                    "status": row.status,
                    "primary": row.is_primary,
                    "activated_at": _aware(row.activated_at).isoformat()
                    if row.activated_at
                    else None,
                    "retired_at": _aware(row.retired_at).isoformat()
                    if row.retired_at
                    else None,
                }
                for row in records
            ]
            if not keys:
                keys = [
                    {**entry, "activated_at": None, "retired_at": None}
                    for entry in self.box.keys_info()
                ]
            verification = self.verify()
            return {
                "primary": self.box.fingerprint(),
                "keys": keys,
                "key_count": len(keys),
                "jobs": [self._job_public(row) for row in jobs],
                "verification": verification,
                "keyring_path": str(self.box.keyring_path),
            }

    def verify(self) -> dict[str, Any]:
        total = 0
        decryptable = 0
        failures: list[dict[str, Any]] = []
        with session_scope() as db:
            for model, columns in ENCRYPTED_COLUMNS.items():
                for column in inspect(model).columns:
                    if column.key not in columns:
                        continue
                    for row in db.query(model).all():
                        value = getattr(row, column.key)
                        if not value:
                            continue
                        total += 1
                        if self.box.decrypt(value) is not None:
                            decryptable += 1
                        else:
                            failures.append(
                                {
                                    "table": model.__tablename__,
                                    "column": column.key,
                                    "row_id": getattr(row, "id", None),
                                }
                            )
        return {
            "ok": decryptable == total,
            "total": total,
            "decryptable": decryptable,
            "undecryptable": total - decryptable,
            "failures": failures[:50],
        }

    # ------------------------------------------------------------------
    # Rotation
    # ------------------------------------------------------------------
    def start_rotation(
        self,
        *,
        actor: str = "operator",
        reason: str | None = None,
        synchronous: bool = True,
    ) -> dict[str, Any]:
        self.sync_key_records()
        with session_scope() as db:
            job = KeyRotationJob(
                status="PENDING",
                from_fingerprint=self.box.fingerprint(),
                actor=actor,
                details={"reason": reason or ""},
            )
            db.add(job)
            db.flush()
            job_id = job.id
        if synchronous:
            return self._run_rotation(job_id, actor=actor)
        thread = threading.Thread(
            target=self._run_rotation,
            args=(job_id,),
            kwargs={"actor": actor},
            name=f"sm-key-rotation-{job_id[:8]}",
            daemon=True,
        )
        thread.start()
        return self.get_job(job_id)

    def _run_rotation(self, job_id: str, *, actor: str) -> dict[str, Any]:
        with self._job_lock:
            with session_scope() as db:
                job = db.get(KeyRotationJob, job_id)
                if job is None:
                    raise KeyRotationError("Rotation job not found")
                job.status = "RUNNING"
                job.started_at = datetime.now(UTC)
                db.flush()
                previous = job.from_fingerprint
            try:
                rotation = self.box.rotate()
                details: dict[str, Any] = {}
                scanned = reencrypted = failures = 0
                for model, columns in ENCRYPTED_COLUMNS.items():
                    model_stats = {"scanned": 0, "reencrypted": 0, "failed": 0}
                    with session_scope() as db:
                        for row in db.query(model).all():
                            for column in columns:
                                value = getattr(row, column, None)
                                if not value:
                                    continue
                                scanned += 1
                                model_stats["scanned"] += 1
                                plain = self.box.decrypt(value)
                                if plain is None:
                                    failures += 1
                                    model_stats["failed"] += 1
                                    continue
                                setattr(row, column, self.box.encrypt(plain))
                                reencrypted += 1
                                model_stats["reencrypted"] += 1
                    details[model.__tablename__] = model_stats
                with session_scope() as db:
                    job = db.get(KeyRotationJob, job_id)
                    if job is not None:
                        job.status = "SUCCEEDED" if failures == 0 else "PARTIAL"
                        job.to_fingerprint = rotation["current"]
                        job.fields_scanned = scanned
                        job.values_reencrypted = reencrypted
                        job.failures = failures
                        job.completed_at = datetime.now(UTC)
                        job.details = {
                            **(job.details or {}),
                            "tables": details,
                            "previous": previous,
                            "current": rotation["current"],
                        }
                if self.audit:
                    self.audit.emit(
                        category="SECURITY",
                        level="INFO" if failures == 0 else "WARNING",
                        action="encryption.key.rotated",
                        message=(
                            f"Rotated encryption key and re-encrypted {reencrypted} value(s)"
                        ),
                        actor_type="OPERATOR",
                        actor_name=actor,
                        payload={
                            "job_id": job_id,
                            "previous": previous,
                            "current": rotation["current"],
                            "failures": failures,
                        },
                    )
                if self.broker:
                    self.broker.publish(
                        "data.key_rotation",
                        {"job_id": job_id, "reencrypted": reencrypted, "failures": failures},
                    )
            except Exception as exc:
                logger.exception("Key rotation failed")
                with session_scope() as db:
                    job = db.get(KeyRotationJob, job_id)
                    if job is not None:
                        job.status = "FAILED"
                        job.completed_at = datetime.now(UTC)
                        job.details = {**(job.details or {}), "error": str(exc)}
                raise KeyRotationError(
                    "Key rotation failed; the previous key remains in the ring",
                    details={"job_id": job_id, "error": str(exc)},
                ) from exc
        return self.get_job(job_id)

    def get_job(self, job_id: str) -> dict[str, Any]:
        with session_scope() as db:
            row = db.get(KeyRotationJob, job_id)
            if row is None:
                raise KeyRotationError("Rotation job not found")
            return self._job_public(row)

    def _job_public(self, row: KeyRotationJob) -> dict[str, Any]:
        return {
            "id": row.id,
            "status": row.status,
            "from_fingerprint": row.from_fingerprint,
            "to_fingerprint": row.to_fingerprint,
            "fields_scanned": row.fields_scanned,
            "values_reencrypted": row.values_reencrypted,
            "failures": row.failures,
            "details": row.details or {},
            "actor": row.actor,
            "started_at": _aware(row.started_at).isoformat() if row.started_at else None,
            "completed_at": _aware(row.completed_at).isoformat()
            if row.completed_at
            else None,
            "created_at": _aware(row.created_at).isoformat() if row.created_at else None,
        }
