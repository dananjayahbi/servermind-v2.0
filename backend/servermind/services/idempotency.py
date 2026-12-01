"""Idempotency for mutating agent operations."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime, timedelta
from typing import Any

from servermind.core.errors import IdempotencyKeyReusedError, ValidationError
from servermind.db.models import IdempotencyRecord
from servermind.db.session import session_scope

DEFAULT_TTL_SECONDS = 86400


def _hash(payload: dict[str, Any]) -> str:
    canonical = json.dumps(payload, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class IdempotencyService:
    def begin(
        self,
        *,
        agent_id: str,
        tool: str,
        key: str | None,
        payload: dict[str, Any],
    ) -> dict[str, Any] | None:
        key = (key or "").strip()
        if not key:
            return None
        if len(key) > 200:
            raise ValidationError("idempotency_key must be 200 characters or fewer")
        request_hash = _hash(payload)
        now = datetime.now(UTC)
        with session_scope() as db:
            row = (
                db.query(IdempotencyRecord)
                .filter(
                    IdempotencyRecord.agent_id == agent_id,
                    IdempotencyRecord.tool == tool,
                    IdempotencyRecord.key == key,
                )
                .first()
            )
            if row is None:
                return None
            if row.expires_at.replace(tzinfo=UTC) < now:
                db.delete(row)
                return None
            if row.request_hash != request_hash:
                raise IdempotencyKeyReusedError(
                    "This idempotency key was already used with different arguments",
                    details={
                        "idempotency_key": key,
                        "tool": tool,
                        "remediation": "Use a new key for a different request.",
                    },
                )
            cached = dict(row.response or {})
        meta = dict(cached.get("_meta") or {})
        meta["idempotent_replay"] = True
        cached["_meta"] = meta
        return cached

    def finish(
        self,
        *,
        agent_id: str,
        tool: str,
        key: str | None,
        payload: dict[str, Any],
        response: dict[str, Any],
        ttl_seconds: int = DEFAULT_TTL_SECONDS,
    ) -> None:
        key = (key or "").strip()
        if not key:
            return
        now = datetime.now(UTC)
        with session_scope() as db:
            existing = (
                db.query(IdempotencyRecord)
                .filter(
                    IdempotencyRecord.agent_id == agent_id,
                    IdempotencyRecord.tool == tool,
                    IdempotencyRecord.key == key,
                )
                .first()
            )
            if existing is not None:
                existing.response = response
                existing.expires_at = now + timedelta(seconds=ttl_seconds)
                return
            db.add(
                IdempotencyRecord(
                    agent_id=agent_id,
                    tool=tool,
                    key=key,
                    request_hash=_hash(payload),
                    response=response,
                    expires_at=now + timedelta(seconds=ttl_seconds),
                )
            )

    def purge_expired(self) -> int:
        now = datetime.now(UTC)
        with session_scope() as db:
            return int(
                db.query(IdempotencyRecord)
                .filter(IdempotencyRecord.expires_at < now)
                .delete(synchronize_session=False)
            )

    def clear_for_agent(self, agent_id: str) -> int:
        with session_scope() as db:
            return int(
                db.query(IdempotencyRecord)
                .filter(IdempotencyRecord.agent_id == agent_id)
                .delete(synchronize_session=False)
            )
