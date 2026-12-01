"""Durable audit log with in-memory ring, file rotation, and live events."""

from __future__ import annotations

import hashlib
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
from servermind.core.telemetry import current_correlation_id
from servermind.db.models import AuditAnchor, AuditEvent
from servermind.db.session import session_scope

logger = logging.getLogger(__name__)

GENESIS_HASH = "0" * 64


def _iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC).isoformat()


def _canonical(value: dict[str, Any]) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


def _chain_hash(payload: dict[str, Any], prev_hash: str) -> str:
    body = {**payload, "prev_hash": prev_hash}
    return hashlib.sha256(_canonical(body).encode("utf-8")).hexdigest()


def _row_chain_payload(row: AuditEvent) -> dict[str, Any]:
    return {
        "id": row.id,
        "seq": row.seq,
        "ts": _iso(row.ts),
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
        "entry_hash",
        "id",
        "lease_id",
        "level",
        "message",
        "payload",
        "prev_hash",
        "profile_id",
        "published_server_id",
        "seq",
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
        self.correlation_id = correlation_id or current_correlation_id()
        self.payload = redact(payload) if payload else None
        self.seq: int | None = None
        self.prev_hash: str | None = None
        self.entry_hash: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "seq": self.seq,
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
            "prev_hash": self.prev_hash,
            "entry_hash": self.entry_hash,
        }

    def chain_payload(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "seq": self.seq,
            "ts": _iso(self.ts),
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
            seq=self.seq,
            prev_hash=self.prev_hash,
            entry_hash=self.entry_hash,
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
        self._chain_lock = threading.Lock()
        self._chain_loaded = False
        self._chain_seq = 0
        self._chain_hash = GENESIS_HASH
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

    # ------------------------------------------------------------------
    # Tamper-evident chain (OBS-14)
    # ------------------------------------------------------------------
    def flush(self) -> None:
        """Drain queued entries into the chain, synchronously."""
        batch: list[AuditItem] = []
        while True:
            try:
                item = self._queue.get_nowait()
            except queue.Empty:
                break
            if item is None:
                continue
            batch.append(item)
            if len(batch) >= 200:
                self._flush(batch)
                batch = []
        if batch:
            self._flush(batch)

    def ensure_chain(self) -> None:
        if self._chain_loaded:
            return
        with self._chain_lock:
            if self._chain_loaded:
                return
            with session_scope() as db:
                rows = (
                    db.query(AuditEvent)
                    .order_by(AuditEvent.ts.asc(), AuditEvent.id.asc())
                    .all()
                )
                needs_rebuild = any(
                    row.seq is None or not row.prev_hash or not row.entry_hash
                    for row in rows
                )
                if needs_rebuild:
                    previous = GENESIS_HASH
                    for index, row in enumerate(rows, start=1):
                        row.seq = index
                        row.prev_hash = previous
                        row.entry_hash = _chain_hash(_row_chain_payload(row), previous)
                        previous = row.entry_hash
                    self._chain_seq = len(rows)
                    self._chain_hash = previous
                elif rows:
                    rows.sort(key=lambda row: int(row.seq or 0))
                    head = rows[-1]
                    self._chain_seq = int(head.seq or 0)
                    self._chain_hash = head.entry_hash or GENESIS_HASH
            self._chain_loaded = True

    def chain_head(self) -> dict[str, Any]:
        self.ensure_chain()
        with self._chain_lock:
            return {"seq": self._chain_seq, "entry_hash": self._chain_hash, "algorithm": "sha256"}

    def verify_chain(self, *, limit: int | None = None) -> dict[str, Any]:
        self.ensure_chain()
        with session_scope() as db:
            query = db.query(AuditEvent).order_by(AuditEvent.seq.asc())
            rows = query.limit(limit).all() if limit else query.all()
            anchors = (
                db.query(AuditAnchor).order_by(AuditAnchor.created_at.asc()).all()
            )
            anchor_data = [
                {
                    "id": row.id,
                    "seq": row.seq,
                    "entry_hash": row.entry_hash,
                    "actor": row.actor,
                    "note": row.note,
                    "created_at": _iso(row.created_at),
                }
                for row in anchors
            ]
        previous = GENESIS_HASH
        verified = 0
        broken: dict[str, Any] | None = None
        by_seq: dict[int, str] = {}
        anchor_by_seq = {int(anchor["seq"]): anchor["entry_hash"] for anchor in anchor_data}
        if rows:
            first_seq = int(rows[0].seq or 0)
            if first_seq > 1:
                checkpoint = anchor_by_seq.get(first_seq - 1)
                if checkpoint and checkpoint == rows[0].prev_hash:
                    previous = checkpoint
                else:
                    broken = {
                        "seq": first_seq,
                        "id": rows[0].id,
                        "reason": "missing_retention_checkpoint",
                        "expected": rows[0].prev_hash,
                        "found": checkpoint,
                    }
        for row in rows:
            if broken is not None:
                break
            seq = int(row.seq or 0)
            if seq <= 0:
                broken = {
                    "seq": seq,
                    "id": row.id,
                    "reason": "missing_sequence",
                }
                break
            if row.prev_hash != previous:
                broken = {
                    "seq": seq,
                    "id": row.id,
                    "reason": "previous_hash_mismatch",
                    "expected": previous,
                    "found": row.prev_hash,
                }
                break
            expected = _chain_hash(_row_chain_payload(row), previous)
            if expected != row.entry_hash:
                broken = {
                    "seq": seq,
                    "id": row.id,
                    "reason": "entry_hash_mismatch",
                    "expected": expected,
                    "found": row.entry_hash,
                }
                break
            previous = row.entry_hash or expected
            by_seq[seq] = previous
            verified += 1
        anchor_checks = []
        first_retained = int(rows[0].seq or 0) if rows else 0
        for anchor in anchor_data:
            stored = by_seq.get(int(anchor["seq"]))
            pruned = stored is None and (
                not rows or (first_retained > 1 and int(anchor["seq"]) < first_retained)
            )
            anchor_checks.append(
                {
                    **anchor,
                    "valid": stored is not None and stored == anchor["entry_hash"],
                    "missing": stored is None,
                    "pruned": pruned,
                }
            )
        total = len(rows)
        return {
            "valid": broken is None,
            "verified": verified,
            "total": total,
            "broken": broken,
            "head": {"seq": self._chain_seq, "entry_hash": self._chain_hash},
            "anchors": anchor_checks,
            "algorithm": "sha256",
            "generated_at": _iso(datetime.now(UTC)),
        }

    def anchor_chain(self, *, actor: str = "operator", note: str | None = None) -> dict[str, Any]:
        self.flush()
        head = self.chain_head()
        with session_scope() as db:
            row = AuditAnchor(
                seq=int(head["seq"]),
                entry_hash=str(head["entry_hash"]),
                actor=actor[:120],
                note=(note or "")[:2000] or None,
            )
            db.add(row)
            db.flush()
            result = {
                "id": row.id,
                "seq": row.seq,
                "entry_hash": row.entry_hash,
                "actor": row.actor,
                "note": row.note,
                "created_at": _iso(row.created_at),
            }
        return result

    def list_anchors(self, limit: int = 50) -> list[dict[str, Any]]:
        with session_scope() as db:
            rows = (
                db.query(AuditAnchor)
                .order_by(AuditAnchor.created_at.desc())
                .limit(max(1, min(limit, 500)))
                .all()
            )
            return [
                {
                    "id": row.id,
                    "seq": row.seq,
                    "entry_hash": row.entry_hash,
                    "actor": row.actor,
                    "note": row.note,
                    "created_at": _iso(row.created_at),
                }
                for row in rows
            ]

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
        self.ensure_chain()
        with self._chain_lock:
            for item in batch:
                self._chain_seq += 1
                item.seq = self._chain_seq
                item.prev_hash = self._chain_hash
                item.entry_hash = _chain_hash(item.chain_payload(), self._chain_hash)
                self._chain_hash = item.entry_hash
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
                    "seq": row.seq,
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
                    "prev_hash": row.prev_hash,
                    "entry_hash": row.entry_hash,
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
            # Record the last pruned link so the remaining chain can still be
            # verified from a known checkpoint.
            boundary = (
                db.query(AuditEvent)
                .filter(AuditEvent.ts < cutoff, AuditEvent.seq.isnot(None))
                .order_by(AuditEvent.seq.desc())
                .first()
            )
            if boundary is not None:
                db.add(
                    AuditAnchor(
                        seq=int(boundary.seq or 0),
                        entry_hash=str(boundary.entry_hash or GENESIS_HASH),
                        actor="retention",
                        note=f"Retention checkpoint for {days} day window",
                    )
                )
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
