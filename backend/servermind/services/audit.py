"""Durable audit log with in-memory ring, file rotation, and live events."""

from __future__ import annotations

import json
import logging
import queue
import threading
from collections import deque
from datetime import UTC, datetime, timedelta
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any
from uuid import uuid4

from sqlalchemy import func

from servermind.core.events import EVENT, EventBroker
from servermind.core.security import redact
from servermind.db.models import AuditEvent
from servermind.db.session import session_scope

logger = logging.getLogger(__name__)


def _iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC).isoformat()


class AuditItem:
    __slots__ = (
        "action",
        "actor_id",
        "actor_name",
        "actor_type",
        "agent_id",
        "category",
        "connection_id",
        "correlation_id",
        "id",
        "lease_id",
        "level",
        "message",
        "payload",
        "profile_id",
        "published_server_id",
        "ts",
    )

    def __init__(
        self,
        *,
        category: str,
        level: str,
        action: str,
        message: str,
        actor_type: str = "SYSTEM",
        actor_id: str | None = None,
        actor_name: str | None = None,
        profile_id: str | None = None,
        published_server_id: str | None = None,
        connection_id: str | None = None,
        lease_id: str | None = None,
        agent_id: str | None = None,
        correlation_id: str | None = None,
        payload: dict[str, Any] | None = None,
    ) -> None:
        self.id = str(uuid4())
        self.ts = datetime.now(UTC)
        self.category = category
        self.level = level.upper()
        self.actor_type = actor_type
        self.actor_id = actor_id
        self.actor_name = actor_name
        self.action = action
        self.message = redact(message)
        self.profile_id = profile_id
        self.published_server_id = published_server_id
        self.connection_id = connection_id
        self.lease_id = lease_id
        self.agent_id = agent_id
        self.correlation_id = correlation_id
        self.payload = redact(payload) if payload else None

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "timestamp": _iso(self.ts),
            "category": self.category,
            "level": self.level,
            "actor_type": self.actor_type,
            "actor_id": self.actor_id,
            "actor_name": self.actor_name,
            "action": self.action,
            "message": self.message,
            "profile_id": self.profile_id,
            "published_server_id": self.published_server_id,
            "connection_id": self.connection_id,
            "lease_id": self.lease_id,
            "agent_id": self.agent_id,
            "correlation_id": self.correlation_id,
            "payload": self.payload,
        }

    def to_row(self) -> AuditEvent:
        return AuditEvent(
            id=self.id,
            ts=self.ts,
            category=self.category,
            level=self.level,
            actor_type=self.actor_type,
            actor_id=self.actor_id,
            actor_name=self.actor_name,
            action=self.action,
            message=self.message,
            profile_id=self.profile_id,
            published_server_id=self.published_server_id,
            connection_id=self.connection_id,
            lease_id=self.lease_id,
            agent_id=self.agent_id,
            correlation_id=self.correlation_id,
            payload=self.payload,
        )


class AuditService:
    def __init__(
        self,
        *,
        broker: EventBroker,
        log_path: Path,
        buffer_size: int = 5000,
        max_file_bytes: int = 10 * 1024 * 1024,
        backup_count: int = 5,
        persist: bool = True,
    ) -> None:
        self.broker = broker
        self.persist = persist
        self._buffer: deque[AuditItem] = deque(maxlen=buffer_size)
        self._buffer_lock = threading.Lock()
        self._queue: queue.Queue[AuditItem | None] = queue.Queue(maxsize=50000)
        self._stop = threading.Event()
        self._writer = threading.Thread(
            target=self._writer_loop, name="servermind-audit", daemon=True
        )
        self._started = False
        self._log_path = log_path
        self._file_logger = self._build_file_logger(log_path, max_file_bytes, backup_count)

    @staticmethod
    def _build_file_logger(path: Path, max_bytes: int, backups: int) -> logging.Logger:
        path.parent.mkdir(parents=True, exist_ok=True)
        audit_logger = logging.getLogger("servermind.audit.file")
        audit_logger.setLevel(logging.INFO)
        audit_logger.propagate = False
        wanted = str(path.resolve())
        existing = [
            handler for handler in audit_logger.handlers if isinstance(handler, RotatingFileHandler)
        ]
        if existing and str(Path(existing[0].baseFilename).resolve()) == wanted:
            return audit_logger
        for handler in list(audit_logger.handlers):
            audit_logger.removeHandler(handler)
            handler.close()
        handler = RotatingFileHandler(
            path, maxBytes=max_bytes, backupCount=backups, encoding="utf-8"
        )
        handler.setFormatter(logging.Formatter("%(message)s"))
        audit_logger.addHandler(handler)
        return audit_logger

    def start(self) -> None:
        if self._started:
            return
        self._started = True
        self._writer.start()
        self.emit(
            category="SYSTEM",
            level="INFO",
            action="app.started",
            message="ServerMind backend started",
            actor_type="SYSTEM",
        )

    def stop(self) -> None:
        if not self._started:
            return
        self.emit(
            category="SYSTEM",
            level="INFO",
            action="app.stopping",
            message="ServerMind backend shutting down",
            actor_type="SYSTEM",
        )
        self._stop.set()
        try:
            self._queue.put_nowait(None)
        except queue.Full:
            pass
        self._writer.join(timeout=8)
        self._started = False
        for handler in list(self._file_logger.handlers):
            handler.flush()

    def emit(
        self,
        *,
        category: str,
        level: str,
        action: str,
        message: str,
        actor_type: str = "SYSTEM",
        actor_id: str | None = None,
        actor_name: str | None = None,
        profile_id: str | None = None,
        published_server_id: str | None = None,
        connection_id: str | None = None,
        lease_id: str | None = None,
        agent_id: str | None = None,
        correlation_id: str | None = None,
        payload: dict[str, Any] | None = None,
    ) -> AuditItem:
        item = AuditItem(
            category=category,
            level=level,
            action=action,
            message=message,
            actor_type=actor_type,
            actor_id=actor_id,
            actor_name=actor_name,
            profile_id=profile_id,
            published_server_id=published_server_id,
            connection_id=connection_id,
            lease_id=lease_id,
            agent_id=agent_id,
            correlation_id=correlation_id,
            payload=payload,
        )
        try:
            self._queue.put_nowait(item)
        except queue.Full:
            logger.error("Audit queue full; dropping entry %s", action)
        return item

    def _writer_loop(self) -> None:
        batch: list[AuditItem] = []
        while not self._stop.is_set():
            try:
                item = self._queue.get(timeout=0.25)
            except queue.Empty:
                if batch:
                    self._flush(batch)
                    batch = []
                continue
            if item is None:
                if batch:
                    self._flush(batch)
                break
            batch.append(item)
            if len(batch) >= 100:
                self._flush(batch)
                batch = []
        if batch:
            self._flush(batch)

    def _flush(self, batch: list[AuditItem]) -> None:
        if self.persist:
            try:
                with session_scope() as db:
                    for item in batch:
                        db.add(item.to_row())
            except Exception:
                logger.exception("Failed to persist %d audit entries", len(batch))
        for item in batch:
            data = item.to_dict()
            with self._buffer_lock:
                self._buffer.append(item)
            try:
                self._file_logger.info(json.dumps(data, ensure_ascii=False, default=str))
            except Exception:
                logger.exception("Failed to write audit file")
            self.broker.publish(EVENT["LOG"], data)

    # ------------------------------------------------------------------
    # Queries
    # ------------------------------------------------------------------
    def recent(self, limit: int = 200) -> list[dict[str, Any]]:
        with self._buffer_lock:
            items = list(self._buffer)[-limit:]
        return [item.to_dict() for item in reversed(items)]

    def query(
        self,
        *,
        limit: int = 200,
        offset: int = 0,
        category: str | None = None,
        level: str | None = None,
        search: str | None = None,
        agent_id: str | None = None,
        connection_id: str | None = None,
        profile_id: str | None = None,
        since: datetime | None = None,
        until: datetime | None = None,
    ) -> dict[str, Any]:
        limit = max(1, min(limit, 5000))
        offset = max(0, offset)
        with session_scope() as db:
            q = db.query(AuditEvent)
            if category:
                q = q.filter(AuditEvent.category == category.upper())
            if level:
                q = q.filter(AuditEvent.level == level.upper())
            if search:
                pattern = f"%{search}%"
                q = q.filter(AuditEvent.message.ilike(pattern) | AuditEvent.action.ilike(pattern))
            if agent_id:
                q = q.filter(AuditEvent.agent_id == agent_id)
            if connection_id:
                q = q.filter(AuditEvent.connection_id == connection_id)
            if profile_id:
                q = q.filter(AuditEvent.profile_id == profile_id)
            if since:
                q = q.filter(AuditEvent.ts >= since)
            if until:
                q = q.filter(AuditEvent.ts <= until)
            total = q.count()
            rows = q.order_by(AuditEvent.ts.desc()).offset(offset).limit(limit).all()
            items = [
                {
                    "id": row.id,
                    "timestamp": _iso(row.ts),
                    "category": row.category,
                    "level": row.level,
                    "actor_type": row.actor_type,
                    "actor_id": row.actor_id,
                    "actor_name": row.actor_name,
                    "action": row.action,
                    "message": row.message,
                    "profile_id": row.profile_id,
                    "published_server_id": row.published_server_id,
                    "connection_id": row.connection_id,
                    "lease_id": row.lease_id,
                    "agent_id": row.agent_id,
                    "correlation_id": row.correlation_id,
                    "payload": row.payload,
                }
                for row in rows
            ]
        return {"items": items, "total": total, "limit": limit, "offset": offset}

    def counts(self, hours: int = 24) -> dict[str, Any]:
        since = datetime.now(UTC) - timedelta(hours=hours)
        with session_scope() as db:
            rows = (
                db.query(AuditEvent.level, func.count(AuditEvent.id))
                .filter(AuditEvent.ts >= since)
                .group_by(AuditEvent.level)
                .all()
            )
            categories = (
                db.query(AuditEvent.category, func.count(AuditEvent.id))
                .filter(AuditEvent.ts >= since)
                .group_by(AuditEvent.category)
                .all()
            )
        return {
            "by_level": {level: count for level, count in rows},
            "by_category": {category: count for category, count in categories},
            "since": _iso(since),
        }

    def export_text(
        self,
        *,
        limit: int = 5000,
        category: str | None = None,
        level: str | None = None,
        search: str | None = None,
    ) -> str:
        data = self.query(limit=limit, category=category, level=level, search=search)
        lines = []
        for item in reversed(data["items"]):
            lines.append(
                f"{item['timestamp']} [{item['level']}] [{item['category']}] "
                f"{item['actor_type']}:{item['actor_name'] or item['actor_id'] or '-'} "
                f"{item['action']} {item['message']}"
            )
        return "\n".join(lines)

    def purge_older_than(self, days: int) -> int:
        cutoff = datetime.now(UTC) - timedelta(days=days)
        with session_scope() as db:
            count = db.query(AuditEvent).filter(AuditEvent.ts < cutoff).delete()
        return int(count)


_audit: AuditService | None = None


def get_audit_service() -> AuditService:
    if _audit is None:
        raise RuntimeError("Audit service is not configured")
    return _audit


def set_audit_service(service: AuditService) -> None:
    global _audit
    _audit = service
