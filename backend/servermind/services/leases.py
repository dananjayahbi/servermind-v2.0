"""Exclusive, shared, queued, reserved, and bundled leases.

The lease service is the single authority for who may act on a published server.
It owns scheduling (FIFO/priority/fair-share queues), reservations, atomic
bundles, preemption, quotas, safe windows, capabilities, and analytics.
"""

from __future__ import annotations

import logging
import threading
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from servermind.core.errors import (
    ForbiddenError,
    LeaseBlackoutError,
    LeaseBundleError,
    LeaseCapabilityError,
    LeaseExpiredError,
    LeaseNotFoundError,
    LeaseNotOwnedError,
    LeaseQuotaError,
    LeaseRequiredError,
    LeaseReservationError,
    NotFoundError,
    QueueEntryNotFoundError,
    ServerBusyError,
    ServerMaintenanceError,
    ServerPoolEmptyError,
    ServerPoolNotFoundError,
    ServerUnavailableError,
    ValidationError,
)
from servermind.core.events import EVENT, EventBroker
from servermind.db.models import (
    Agent,
    Lease,
    LeaseBundle,
    LeaseQueue,
    LeaseReservation,
    PublishedServer,
    ServerPool,
)
from servermind.db.session import session_scope
from servermind.services.audit import AuditService
from servermind.services.lease_rules import (
    assert_quota,
    evaluate_schedule,
    iso,
    normalize_capabilities,
    normalize_intent,
    parse_timestamp,
    resolve_quota,
    resolve_ttl,
)
from servermind.services.published import PublishedService
from servermind.services.settings import SettingsService
from servermind.ssh.runtime import SSHRuntime

logger = logging.getLogger(__name__)

MODES = {"EXCLUSIVE", "SHARED_READ"}
QUEUE_STATUSES = {"WAITING", "GRANTED", "CANCELLED", "EXPIRED"}
RESERVATION_STATUSES = {"SCHEDULED", "ACTIVE", "WAITING", "COMPLETED", "CANCELLED", "EXPIRED"}


def _aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=UTC)


class LeaseService:
    def __init__(
        self,
        *,
        published: PublishedService,
        runtime: SSHRuntime,
        broker: EventBroker,
        audit: AuditService,
        settings: SettingsService,
    ) -> None:
        self.published = published
        self.runtime = runtime
        self.broker = broker
        self.audit = audit
        self.settings = settings
        # Wired by AppState after tunnel service construction to avoid a cycle.
        self.tunnels: Any | None = None
        self._queue_lock = threading.RLock()

    def _stop_tunnels(self, lease_id: str) -> None:
        if self.tunnels is None:
            return
        try:
            self.tunnels.stop_for_lease(lease_id)
        except Exception:
            logger.debug("Could not stop tunnels for lease %s", lease_id, exc_info=True)

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    def _grace(self) -> int:
        return int(self.settings.get("lease_grace_sec", 30))

    def _priority(self, value: int | None) -> int:
        default = int(self.settings.get("lease_queue_default_priority", 50))
        try:
            return max(0, min(int(value if value is not None else default), 100))
        except (TypeError, ValueError):
            return default

    def _mode(self, value: str | None) -> str:
        mode = str(value or "EXCLUSIVE").upper()
        if mode not in MODES:
            raise ValidationError("mode must be EXCLUSIVE or SHARED_READ")
        return mode

    def _deadline(self, lease: Lease) -> datetime:
        expires = _aware(lease.expires_at) or datetime.now(UTC)
        return expires + timedelta(seconds=int(lease.grace_seconds or 0))

    def _is_expired(self, lease: Lease, now: datetime) -> bool:
        return self._deadline(lease) <= now

    def _server_class(self, published: PublishedServer) -> str:
        profile = published.profile
        return str(getattr(profile, "server_class", None) or "unclassified")

    def to_public(self, lease: Lease, db: Session) -> dict[str, Any]:
        server = lease.published_server or db.get(PublishedServer, lease.published_server_id)
        agent = lease.agent or db.get(Agent, lease.agent_id)
        profile = server.profile if server else None
        return {
            "id": lease.id,
            "status": lease.status,
            "mode": lease.mode or "EXCLUSIVE",
            "priority": lease.priority,
            "preemptible": bool(lease.preemptible),
            "capabilities": list(lease.capabilities or []),
            "intent": dict(lease.intent or {}),
            "bundle_id": lease.bundle_id,
            "reservation_id": lease.reservation_id,
            "pool_id": lease.pool_id,
            "is_break_glass": bool(lease.is_break_glass),
            "justification": lease.justification,
            "preempted_by": lease.preempted_by,
            "checkpoint": dict(lease.checkpoint or {}),
            "published_server_id": lease.published_server_id,
            "server_alias": server.alias if server else None,
            "server_status": server.status if server else None,
            "server_class": getattr(profile, "server_class", None) if profile else None,
            "server_display_name": profile.display_name if profile else None,
            "hostname": profile.hostname if profile else None,
            "username": profile.username if profile else None,
            "agent_id": lease.agent_id,
            "agent_name": agent.name if agent else None,
            "ttl_seconds": lease.ttl_seconds,
            "grace_seconds": lease.grace_seconds,
            "issued_at": iso(lease.issued_at),
            "expires_at": iso(lease.expires_at),
            "deadline": iso(self._deadline(lease)),
            "heartbeat_at": iso(lease.heartbeat_at),
            "last_renewed_at": iso(lease.last_renewed_at),
            "released_at": iso(lease.released_at),
            "release_reason": lease.release_reason,
            "created_at": iso(lease.created_at),
            "updated_at": iso(lease.updated_at),
        }

    def _queue_public(self, row: LeaseQueue, db: Session) -> dict[str, Any]:
        agent = row.agent or db.get(Agent, row.agent_id)
        server = row.published_server or (
            db.get(PublishedServer, row.published_server_id) if row.published_server_id else None
        )
        pool = row.pool or (db.get(ServerPool, row.pool_id) if row.pool_id else None)
        return {
            "id": row.id,
            "status": row.status,
            "agent_id": row.agent_id,
            "agent_name": agent.name if agent else None,
            "published_server_id": row.published_server_id,
            "server_alias": server.alias if server else None,
            "pool_id": row.pool_id,
            "pool_name": pool.name if pool else None,
            "priority": row.priority,
            "mode": row.mode,
            "requested_ttl_seconds": row.requested_ttl_seconds,
            "requested_capabilities": list(row.requested_capabilities or []),
            "intent": dict(row.intent or {}),
            "preemptible": bool(row.preemptible),
            "is_break_glass": bool(row.is_break_glass),
            "justification": row.justification,
            "created_at": iso(row.created_at),
            "expires_at": iso(row.expires_at),
            "granted_at": iso(row.granted_at),
            "granted_lease_id": row.granted_lease_id,
            "meta": dict(row.meta or {}),
        }

    def _reservation_public(self, row: LeaseReservation, db: Session) -> dict[str, Any]:
        server = db.get(PublishedServer, row.published_server_id)
        agent = row.agent_id and db.get(Agent, row.agent_id)
        return {
            "id": row.id,
            "status": row.status,
            "published_server_id": row.published_server_id,
            "server_alias": server.alias if server else None,
            "agent_id": row.agent_id,
            "agent_name": agent.name if agent else None,
            "priority": row.priority,
            "mode": row.mode,
            "capabilities": list(row.capabilities or []),
            "intent": dict(row.intent or {}),
            "justification": row.justification,
            "starts_at": iso(row.starts_at),
            "ends_at": iso(row.ends_at),
            "activated_at": iso(row.activated_at),
            "cancelled_at": iso(row.cancelled_at),
            "lease_id": row.lease_id,
            "created_at": iso(row.created_at),
        }

    def pool_public(self, pool: ServerPool, db: Session) -> dict[str, Any]:
        members = []
        for server_id in pool.member_ids or []:
            server = db.get(PublishedServer, server_id)
            if server is None:
                continue
            active = (
                db.query(Lease)
                .filter(
                    Lease.published_server_id == server.id,
                    Lease.status == "ACTIVE",
                    Lease.mode == "EXCLUSIVE",
                )
                .count()
            )
            members.append(
                {
                    "published_server_id": server.id,
                    "alias": server.alias,
                    "status": server.status,
                    "active": bool(active),
                    "server_class": getattr(server.profile, "server_class", None),
                    "tags": list(server.profile.tags or []) if server.profile else [],
                }
            )
        return {
            "id": pool.id,
            "name": pool.name,
            "description": pool.description,
            "enabled": bool(pool.enabled),
            "max_slots": pool.max_slots,
            "member_ids": list(pool.member_ids or []),
            "members": members,
            "active_slots": sum(1 for member in members if member["active"]),
            "created_at": iso(pool.created_at),
            "updated_at": iso(pool.updated_at),
        }

    def _server(self, db: Session, server: str) -> PublishedServer:
        row = (
            db.query(PublishedServer)
            .filter((PublishedServer.id == server) | (PublishedServer.alias == server))
            .first()
        )
        if row is None:
            raise NotFoundError("Published server not found", details={"server": server})
        return row

    def _pool(self, db: Session, name: str) -> ServerPool:
        row = (
            db.query(ServerPool)
            .filter((ServerPool.id == name) | (ServerPool.name == name))
            .first()
        )
        if row is None:
            raise ServerPoolNotFoundError(
                "Server pool not found", details={"pool": name}
            )
        return row

    def _pool_capacity(self, db: Session, pool: ServerPool) -> tuple[int, int]:
        member_ids = list(pool.member_ids or [])
        if not member_ids:
            raise ServerPoolEmptyError(
                "The server pool has no members", details={"pool": pool.name}
            )
        active = (
            db.query(Lease)
            .filter(
                Lease.published_server_id.in_(member_ids),
                Lease.status == "ACTIVE",
                Lease.mode == "EXCLUSIVE",
            )
            .count()
        )
        slots = int(pool.max_slots) if pool.max_slots is not None else len(member_ids)
        return active, max(0, slots)

    def _server_ready(self, published: PublishedServer) -> None:
        connection = self.runtime.get(published.connection_id)
        if (
            published.status not in {"AVAILABLE", "LEASED"}
            or connection is None
            or connection.state != "CONNECTED"
        ):
            raise ServerUnavailableError(
                f"Server '{published.alias}' is not available",
                details={
                    "server": published.alias,
                    "status": published.status,
                    "state": connection.state if connection else "MISSING",
                },
            )

    def _active_exclusive(self, db: Session, server_id: str) -> Lease | None:
        return (
            db.query(Lease)
            .filter(
                Lease.published_server_id == server_id,
                Lease.status == "ACTIVE",
                Lease.mode == "EXCLUSIVE",
            )
            .first()
        )

    def _active_same(self, db: Session, server_id: str, agent_id: str, mode: str) -> Lease | None:
        return (
            db.query(Lease)
            .filter(
                Lease.published_server_id == server_id,
                Lease.status == "ACTIVE",
                Lease.mode == mode,
                Lease.agent_id == agent_id,
            )
            .first()
        )

    def _active_counts(self, db: Session, agent_id: str) -> tuple[int, int]:
        active = (
            db.query(Lease)
            .filter(Lease.agent_id == agent_id, Lease.status == "ACTIVE")
            .count()
        )
        queued = (
            db.query(LeaseQueue)
            .filter(LeaseQueue.agent_id == agent_id, LeaseQueue.status == "WAITING")
            .count()
        )
        return int(active), int(queued)

    def _assert_quota(
        self, db: Session, agent: Agent, *, queueing: bool = False, break_glass: bool = False
    ) -> dict[str, Any]:
        quota = resolve_quota(self.settings, agent)
        active, queued = self._active_counts(db, agent.id)
        assert_quota(
            quota=quota,
            active_count=active,
            queued_count=queued,
            queueing=queueing,
            break_glass=break_glass,
            ignore_break_glass=bool(
                self.settings.get("lease_break_glass_ignores_quota", True)
            ),
        )
        return quota

    def _assert_schedule(
        self,
        published: PublishedServer,
        *,
        now: datetime,
        break_glass: bool,
    ) -> dict[str, Any]:
        schedule = evaluate_schedule(
            self.settings,
            alias=published.alias,
            server_class=self._server_class(published),
            now=now,
        )
        if schedule["configured"] and not schedule["allowed"] and not break_glass:
            raise LeaseBlackoutError(
                f"'{published.alias}' is outside the configured safe hours",
                details={
                    "server": published.alias,
                    "server_class": schedule.get("server_class"),
                    "matched_blackout": schedule.get("matched_blackout"),
                    "safe_configured": schedule.get("safe_configured"),
                    "remediation": (
                        "Retry inside a safe window, or use a justified break-glass "
                        "lease if your key is permitted."
                    ),
                },
            )
        return schedule

    def _assert_capabilities(self, lease: Lease, capabilities: list[str]) -> None:
        available = set(lease.capabilities or [])
        missing = sorted(set(capabilities) - available)
        if missing:
            raise LeaseCapabilityError(
                "This lease does not carry the required capability",
                details={
                    "lease_id": lease.id,
                    "missing": missing,
                    "capabilities": sorted(available),
                },
            )

    def _validate_break_glass(
        self, *, break_glass: bool, justification: str | None
    ) -> str | None:
        if not break_glass:
            return None
        text = (justification or "").strip()
        if len(text) < 20:
            raise ValidationError(
                "Break-glass leases require a justification of at least 20 characters",
                details={"field": "justification", "minimum_length": 20},
            )
        return text[:4000]

    def _renew_locked(
        self,
        db: Session,
        lease: Lease,
        ttl: int,
        agent: Agent,
        *,
        intent: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        now = datetime.now(UTC)
        lease.ttl_seconds = ttl
        lease.expires_at = now + timedelta(seconds=ttl)
        lease.heartbeat_at = now
        lease.last_renewed_at = now
        if intent:
            lease.intent = intent
        db.flush()
        published = lease.published_server or db.get(PublishedServer, lease.published_server_id)
        return self._result(db, lease, published, agent)

    def _result(
        self, db: Session, lease: Lease, published: PublishedServer, agent: Agent
    ) -> dict[str, Any]:
        data = self.to_public(lease, db)
        data["connection_id"] = published.connection_id
        data["server_alias"] = published.alias
        data["agent_name"] = agent.name
        return data

    def _create_locked(
        self,
        db: Session,
        *,
        published: PublishedServer,
        agent: Agent,
        ttl: int,
        mode: str,
        priority: int,
        preemptible: bool,
        capabilities: list[str],
        intent: dict[str, Any],
        bundle_id: str | None = None,
        reservation_id: str | None = None,
        pool_id: str | None = None,
        is_break_glass: bool = False,
        justification: str | None = None,
        now: datetime | None = None,
    ) -> Lease:
        now = now or datetime.now(UTC)
        lease = Lease(
            published_server_id=published.id,
            agent_id=agent.id,
            status="ACTIVE",
            mode=mode,
            priority=priority,
            preemptible=preemptible,
            capabilities=capabilities,
            intent=intent,
            bundle_id=bundle_id,
            reservation_id=reservation_id,
            pool_id=pool_id,
            is_break_glass=is_break_glass,
            justification=justification,
            ttl_seconds=ttl,
            issued_at=now,
            expires_at=now + timedelta(seconds=ttl),
            heartbeat_at=now,
            grace_seconds=self._grace(),
            last_renewed_at=now,
            meta={"agent_name": agent.name},
        )
        db.add(lease)
        try:
            db.flush()
        except IntegrityError as exc:
            raise ServerBusyError(
                f"Server '{published.alias}' was claimed by another agent",
                details={"server": published.alias},
            ) from exc
        published.status = "LEASED"
        return lease

    def _enqueue_locked(
        self,
        db: Session,
        *,
        agent: Agent,
        published: PublishedServer | None,
        pool: ServerPool | None,
        mode: str,
        priority: int,
        ttl_seconds: int | None,
        capabilities: list[str],
        intent: dict[str, Any],
        preemptible: bool,
        is_break_glass: bool,
        justification: str | None,
        wait_seconds: int | None = None,
        meta: dict[str, Any] | None = None,
        now: datetime | None = None,
    ) -> LeaseQueue:
        now = now or datetime.now(UTC)
        ttl_wait = int(
            wait_seconds
            if wait_seconds is not None
            else self.settings.get("lease_queue_wait_ttl_sec", 3600)
        )
        ttl_wait = max(30, min(ttl_wait, 604800))
        entry = LeaseQueue(
            published_server_id=published.id if published else None,
            pool_id=pool.id if pool else None,
            agent_id=agent.id,
            status="WAITING",
            priority=priority,
            mode=mode,
            requested_ttl_seconds=ttl_seconds,
            requested_capabilities=capabilities,
            intent=intent,
            preemptible=preemptible,
            is_break_glass=is_break_glass,
            justification=justification,
            expires_at=now + timedelta(seconds=ttl_wait),
            meta=meta or {},
        )
        db.add(entry)
        try:
            db.flush()
        except IntegrityError:
            db.rollback()
            existing = (
                db.query(LeaseQueue)
                .filter(
                    LeaseQueue.agent_id == agent.id,
                    LeaseQueue.status == "WAITING",
                    (
                        LeaseQueue.published_server_id == published.id
                        if published
                        else LeaseQueue.pool_id == pool.id
                    ),
                )
                .first()
            )
            if existing is None:
                raise
            return existing
        return entry

    def _queue_grants(self, db: Session, window_seconds: int) -> dict[str, int]:
        since = datetime.now(UTC) - timedelta(seconds=max(60, window_seconds))
        rows = (
            db.query(Lease.agent_id)
            .filter(Lease.issued_at >= since)
            .all()
        )
        counts: dict[str, int] = {}
        for (agent_id,) in rows:
            counts[agent_id] = counts.get(agent_id, 0) + 1
        return counts

    def _queue_ordered(
        self, db: Session, *, published_id: str | None = None, pool_id: str | None = None
    ) -> list[LeaseQueue]:
        now = datetime.now(UTC)
        q = db.query(LeaseQueue).filter(LeaseQueue.status == "WAITING")
        if published_id:
            q = q.filter(LeaseQueue.published_server_id == published_id)
        elif pool_id:
            q = q.filter(LeaseQueue.pool_id == pool_id)
        rows = [row for row in q.all() if _aware(row.expires_at) > now]
        fair = bool(self.settings.get("lease_fair_share_enabled", True))
        grants = (
            self._queue_grants(
                db, int(self.settings.get("lease_fair_share_window_sec", 86400))
            )
            if fair
            else {}
        )

        def key(row: LeaseQueue) -> tuple[int, int, datetime]:
            created = _aware(row.created_at) or now
            return (-int(row.priority), int(grants.get(row.agent_id, 0)), created)

        rows.sort(key=key)
        return rows

    def queue_position(
        self, db: Session, entry: LeaseQueue, *, published_id: str | None = None, pool_id: str | None = None
    ) -> int:
        rows = self._queue_ordered(db, published_id=published_id, pool_id=pool_id)
        for index, row in enumerate(rows, start=1):
            if row.id == entry.id:
                return index
        return 0

    def _average_hold_seconds(self, db: Session) -> int:
        since = datetime.now(UTC) - timedelta(days=7)
        rows = (
            db.query(Lease)
            .filter(Lease.issued_at >= since, Lease.released_at.isnot(None))
            .order_by(Lease.released_at.desc())
            .limit(200)
            .all()
        )
        durations = [
            int((_aware(row.released_at) - _aware(row.issued_at)).total_seconds())
            for row in rows
            if row.released_at and row.issued_at
        ]
        durations = [value for value in durations if value > 0]
        if not durations:
            return int(self.settings.get("lease_queue_estimate_sec", 900))
        return max(30, int(sum(durations) / len(durations)))

    def _queue_estimate(
        self, db: Session, *, published_id: str | None = None, pool_id: str | None = None
    ) -> dict[str, Any]:
        rows = self._queue_ordered(db, published_id=published_id, pool_id=pool_id)
        average = self._average_hold_seconds(db)
        remaining = 0
        if published_id:
            active = self._active_exclusive(db, published_id)
            if active is not None:
                expires = _aware(active.expires_at) or datetime.now(UTC)
                remaining = max(0, int((expires - datetime.now(UTC)).total_seconds()))
        positions = []
        for index, row in enumerate(rows, start=1):
            wait = remaining + index * average if index > 1 else remaining + average
            positions.append(
                {
                    "queue_id": row.id,
                    "agent_id": row.agent_id,
                    "position": index,
                    "estimated_wait_sec": int(min(wait, 604800)),
                }
            )
        return {
            "length": len(rows),
            "average_hold_sec": average,
            "current_remaining_sec": remaining,
            "positions": positions,
        }

    def _queue_result(self, db: Session, entry: LeaseQueue) -> dict[str, Any]:
        published_id = entry.published_server_id
        pool_id = entry.pool_id
        estimate = self._queue_estimate(db, published_id=published_id, pool_id=pool_id)
        position = self.queue_position(
            db, entry, published_id=published_id, pool_id=pool_id
        )
        detail = self._queue_public(entry, db)
        wait = next(
            (item["estimated_wait_sec"] for item in estimate["positions"] if item["queue_id"] == entry.id),
            None,
        )
        return {
            **detail,
            "queued": True,
            "position": position,
            "queue_length": estimate["length"],
            "estimated_wait_sec": wait,
        }

    # ------------------------------------------------------------------
    # Operator-facing queries
    # ------------------------------------------------------------------
    def list(
        self, *, status: str | None = None, agent_id: str | None = None
    ) -> list[dict[str, Any]]:
        with session_scope() as db:
            q = db.query(Lease)
            if status:
                q = q.filter(Lease.status == status)
            if agent_id:
                q = q.filter(Lease.agent_id == agent_id)
            rows = q.order_by(Lease.created_at.desc()).limit(500).all()
            return [self.to_public(row, db) for row in rows]

    def get(self, lease_id: str) -> dict[str, Any]:
        with session_scope() as db:
            lease = db.get(Lease, lease_id)
            if lease is None:
                raise LeaseNotFoundError("Lease not found", details={"lease_id": lease_id})
            return self.to_public(lease, db)

    def list_queue(
        self,
        *,
        status: str | None = "WAITING",
        agent_id: str | None = None,
        published_id: str | None = None,
        pool_id: str | None = None,
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        with session_scope() as db:
            q = db.query(LeaseQueue)
            if status:
                q = q.filter(LeaseQueue.status == status.upper())
            if agent_id:
                q = q.filter(LeaseQueue.agent_id == agent_id)
            if published_id:
                q = q.filter(LeaseQueue.published_server_id == published_id)
            if pool_id:
                q = q.filter(LeaseQueue.pool_id == pool_id)
            rows = q.order_by(LeaseQueue.created_at.desc()).limit(max(1, min(limit, 1000))).all()
            if status and status.upper() == "WAITING":
                ordered = self._queue_ordered(db, published_id=published_id, pool_id=pool_id)
                positions = {row.id: index for index, row in enumerate(ordered, start=1)}
            else:
                positions = {}
            estimate = self._queue_estimate(db, published_id=published_id, pool_id=pool_id)
            averages = {
                item["queue_id"]: item["estimated_wait_sec"]
                for item in estimate["positions"]
            }
            result = []
            for row in rows:
                data = self._queue_public(row, db)
                if row.id in positions:
                    data["position"] = positions[row.id]
                    data["estimated_wait_sec"] = averages.get(row.id)
                result.append(data)
            return result

    def list_reservations(
        self,
        *,
        status: str | None = None,
        agent_id: str | None = None,
        published_id: str | None = None,
    ) -> list[dict[str, Any]]:
        with session_scope() as db:
            q = db.query(LeaseReservation)
            if status:
                q = q.filter(LeaseReservation.status == status.upper())
            if agent_id:
                q = q.filter(LeaseReservation.agent_id == agent_id)
            if published_id:
                q = q.filter(LeaseReservation.published_server_id == published_id)
            rows = q.order_by(LeaseReservation.starts_at.asc()).limit(500).all()
            return [self._reservation_public(row, db) for row in rows]

    def list_pools(self) -> list[dict[str, Any]]:
        with session_scope() as db:
            rows = db.query(ServerPool).order_by(ServerPool.name.asc()).all()
            return [self.pool_public(row, db) for row in rows]

    def create_pool(
        self,
        *,
        name: str,
        description: str | None = None,
        member_ids: list[str] | None = None,
        max_slots: int | None = None,
        enabled: bool = True,
    ) -> dict[str, Any]:
        clean = str(name or "").strip()
        if not clean:
            raise ValidationError("A pool name is required")
        members = self._validate_pool_members(member_ids or [])
        with session_scope() as db:
            if db.query(ServerPool).filter(ServerPool.name == clean).count():
                raise ValidationError(f"A server pool named '{clean}' already exists")
            row = ServerPool(
                name=clean[:80],
                description=description,
                member_ids=members,
                max_slots=max_slots,
                enabled=bool(enabled),
            )
            db.add(row)
            db.flush()
            result = self.pool_public(row, db)
        self.audit.emit(
            category="CONFIG",
            level="INFO",
            action="pool.created",
            message=f"Created server pool '{clean}'",
            actor_type="OPERATOR",
            actor_name="operator",
            payload={"pool_id": result["id"], "members": len(members)},
        )
        self.broker.publish(EVENT["POOL"], {"action": "created", "pool": result})
        return result

    def update_pool(self, pool_id: str, fields: dict[str, Any]) -> dict[str, Any]:
        members = (
            self._validate_pool_members(fields.get("member_ids") or [])
            if "member_ids" in fields
            else None
        )
        with session_scope() as db:
            row = db.get(ServerPool, pool_id)
            if row is None:
                raise ServerPoolNotFoundError(
                    "Server pool not found", details={"pool_id": pool_id}
                )
            if fields.get("name"):
                name = str(fields["name"]).strip()[:80]
                clash = (
                    db.query(ServerPool)
                    .filter(ServerPool.name == name, ServerPool.id != pool_id)
                    .count()
                )
                if clash:
                    raise ValidationError(f"A server pool named '{name}' already exists")
                row.name = name
            if "description" in fields:
                row.description = fields["description"]
            if members is not None:
                row.member_ids = members
            if "max_slots" in fields:
                row.max_slots = fields["max_slots"]
            if "enabled" in fields:
                row.enabled = bool(fields["enabled"])
            db.flush()
            result = self.pool_public(row, db)
        self.broker.publish(EVENT["POOL"], {"action": "updated", "pool": result})
        return result

    def delete_pool(self, pool_id: str) -> None:
        with session_scope() as db:
            row = db.get(ServerPool, pool_id)
            if row is None:
                raise ServerPoolNotFoundError(
                    "Server pool not found", details={"pool_id": pool_id}
                )
            db.query(LeaseQueue).filter(LeaseQueue.pool_id == pool_id).delete(
                synchronize_session=False
            )
            db.delete(row)
        self.broker.publish(EVENT["POOL"], {"action": "deleted", "pool_id": pool_id})

    def _validate_pool_members(self, member_ids: list[str]) -> list[str]:
        cleaned: list[str] = []
        with session_scope() as db:
            for server_id in member_ids:
                server = (
                    db.query(PublishedServer)
                    .filter(
                        (PublishedServer.id == str(server_id))
                        | (PublishedServer.alias == str(server_id))
                    )
                    .first()
                )
                if server is None:
                    raise NotFoundError(
                        "Published server not found", details={"server": server_id}
                    )
                if server.id not in cleaned:
                    cleaned.append(server.id)
        return cleaned

    def scheduling_snapshot(self, agent_id: str | None = None) -> dict[str, Any]:
        """Queue, reservation, pool, and shared-read facts for every server."""
        with session_scope() as db:
            now = datetime.now(UTC)
            snapshot: dict[str, Any] = {}
            average = self._average_hold_seconds(db)
            for server in db.query(PublishedServer).all():
                ordered = self._queue_ordered(db, published_id=server.id)
                active = self._active_exclusive(db, server.id)
                remaining = 0
                if active is not None:
                    expires = _aware(active.expires_at) or now
                    remaining = max(0, int((expires - now).total_seconds()))
                my_position = None
                my_wait = None
                for index, row in enumerate(ordered, start=1):
                    if agent_id and row.agent_id == agent_id:
                        my_position = index
                        wait = remaining + index * average
                        my_wait = int(min(wait, 604800))
                upcoming = (
                    db.query(LeaseReservation)
                    .filter(
                        LeaseReservation.published_server_id == server.id,
                        LeaseReservation.status.in_(["SCHEDULED", "ACTIVE", "WAITING"]),
                        LeaseReservation.ends_at > now,
                    )
                    .order_by(LeaseReservation.starts_at.asc())
                    .first()
                )
                shared = (
                    db.query(Lease)
                    .filter(
                        Lease.published_server_id == server.id,
                        Lease.status == "ACTIVE",
                        Lease.mode == "SHARED_READ",
                    )
                    .count()
                )
                snapshot[server.id] = {
                    "queue_length": len(ordered),
                    "my_position": my_position,
                    "my_estimated_wait_sec": my_wait,
                    "estimated_wait_sec": (
                        0 if not active and not ordered else int(remaining + average)
                    ),
                    "shared_reader_count": int(shared),
                    "next_reservation": (
                        {
                            **self._reservation_public(upcoming, db),
                            "mine": bool(agent_id and upcoming.agent_id == agent_id),
                        }
                        if upcoming
                        else None
                    ),
                }
            return snapshot

    # ------------------------------------------------------------------
    # Claim / renew / release
    # ------------------------------------------------------------------
    def claim(
        self,
        agent: Agent,
        *,
        server: str,
        ttl_seconds: int | None = None,
        mode: str = "EXCLUSIVE",
        capabilities: list[str] | None = None,
        priority: int | None = None,
        preemptible: bool = True,
        intent: dict[str, Any] | None = None,
        break_glass: bool = False,
        justification: str | None = None,
        wait: bool = False,
        wait_seconds: int | None = None,
        preempt: bool = True,
        affinity_tags: list[str] | None = None,
        anti_affinity_tags: list[str] | None = None,
        pool: str | None = None,
        reservation_id: str | None = None,
    ) -> dict[str, Any]:
        mode = self._mode(mode)
        resolved_priority = self._priority(priority)
        cleaned_intent = normalize_intent(intent)
        clean_justification = self._validate_break_glass(
            break_glass=break_glass, justification=justification
        )
        clean_caps = normalize_capabilities(capabilities, agent=agent, mode=mode)
        now = datetime.now(UTC)
        preempted: dict[str, Any] | None = None
        queued: dict[str, Any] | None = None
        pool_row: ServerPool | None = None
        published: PublishedServer | None = None
        lease_result: dict[str, Any] | None = None

        try:
            with session_scope() as db:
                published, pool_row = self._resolve_target(
                    db,
                    server=server,
                    pool=pool,
                    affinity_tags=affinity_tags or [],
                    anti_affinity_tags=anti_affinity_tags or [],
                )
                if published is None and pool_row is not None:
                    if not wait or not self.settings.get("lease_queue_enabled", True):
                        raise ServerBusyError(
                            f"Server pool '{pool_row.name}' has no free slot",
                            details={"pool": pool_row.name, "remediation": "Retry with wait=true."},
                        )
                    quota = self._assert_quota(db, agent, queueing=True, break_glass=break_glass)
                    entry = self._enqueue_locked(
                        db,
                        agent=agent,
                        published=None,
                        pool=pool_row,
                        mode=mode,
                        priority=resolved_priority,
                        ttl_seconds=ttl_seconds,
                        capabilities=clean_caps,
                        intent=cleaned_intent,
                        preemptible=preemptible,
                        is_break_glass=break_glass,
                        justification=clean_justification,
                        wait_seconds=wait_seconds,
                    )
                    queued = self._queue_result(db, entry)
                    queued["quota"] = quota
                else:
                    assert published is not None
                    lease_result, preempted, queued = self._claim_locked(
                        db,
                        agent=agent,
                        published=published,
                        pool=pool_row,
                        ttl_seconds=ttl_seconds,
                        mode=mode,
                        capabilities=clean_caps,
                        priority=resolved_priority,
                        preemptible=preemptible,
                        intent=cleaned_intent,
                        break_glass=break_glass,
                        justification=clean_justification,
                        wait=wait,
                        wait_seconds=wait_seconds,
                        preempt=preempt,
                        reservation_id=reservation_id,
                        now=now,
                    )
        except IntegrityError as exc:
            raise ServerBusyError("Server was claimed by another agent") from exc

        if queued is not None:
            self.audit.emit(
                category="LEASE",
                level="INFO",
                action="queue.joined",
                message=(
                    f"Agent '{agent.name}' joined the queue for "
                    f"'{queued.get('server_alias') or queued.get('pool_name')}'"
                ),
                actor_type="AGENT",
                actor_id=agent.id,
                actor_name=agent.name,
                agent_id=agent.id,
                payload={
                    "queue_id": queued["id"],
                    "priority": resolved_priority,
                    "position": queued.get("position"),
                },
            )
            self.broker.publish(EVENT["QUEUE"], {"action": "joined", "entry": queued})
            return {
                **queued,
                "message": "The server is busy. You are queued; renew your lease when it is granted.",
            }

        assert lease_result is not None and published is not None
        if preempted is not None:
            self.audit.emit(
                category="LEASE",
                level="WARNING",
                action="lease.preempted",
                message=(
                    f"Agent '{agent.name}' preempted a lease on '{published.alias}'"
                ),
                actor_type="AGENT",
                actor_id=agent.id,
                actor_name=agent.name,
                agent_id=agent.id,
                lease_id=preempted["lease_id"],
                published_server_id=published.id,
                payload={
                    "preempted_agent_id": preempted["agent_id"],
                    "new_lease_id": lease_result["id"],
                    "priority": resolved_priority,
                },
            )
            self._stop_tunnels(preempted["lease_id"])
            self.broker.publish(
                EVENT["LEASE"], {"action": "preempted", "lease_id": preempted["lease_id"]}
            )
            lease_result["preempted_lease_id"] = preempted["lease_id"]
            lease_result["resume_checkpoint"] = preempted.get("checkpoint")
        self.audit.emit(
            category="LEASE",
            level="INFO",
            action="lease.claimed",
            message=(
                f"Agent '{agent.name}' claimed '{published.alias}' ({mode.lower()}, "
                f"{lease_result['ttl_seconds']}s)"
            ),
            actor_type="AGENT",
            actor_id=agent.id,
            actor_name=agent.name,
            agent_id=agent.id,
            lease_id=lease_result["id"],
            published_server_id=published.id,
            connection_id=lease_result["connection_id"],
            payload={
                "ttl_seconds": lease_result["ttl_seconds"],
                "mode": mode,
                "priority": resolved_priority,
                "capabilities": clean_caps,
                "break_glass": break_glass,
            },
        )
        self.broker.publish(EVENT["LEASE"], {"action": "claimed", "lease": lease_result})
        self.published.refresh_status(published.id)
        return lease_result

    def _resolve_target(
        self,
        db: Session,
        *,
        server: str,
        pool: str | None,
        affinity_tags: list[str],
        anti_affinity_tags: list[str],
    ) -> tuple[PublishedServer | None, ServerPool | None]:
        pool_row: ServerPool | None = None
        if pool:
            pool_row = self._pool(db, pool)
        elif str(server).startswith("pool:"):
            pool_row = self._pool(db, str(server)[5:])
        if pool_row is not None:
            return self._select_pool_member(db, pool_row, affinity_tags, anti_affinity_tags), pool_row
        published = (
            db.query(PublishedServer)
            .filter((PublishedServer.id == server) | (PublishedServer.alias == server))
            .first()
        )
        if published is not None:
            return published, None
        candidate_pool = (
            db.query(ServerPool)
            .filter((ServerPool.id == server) | (ServerPool.name == server))
            .first()
        )
        if candidate_pool is not None:
            return (
                self._select_pool_member(
                    db, candidate_pool, affinity_tags, anti_affinity_tags
                ),
                candidate_pool,
            )
        raise NotFoundError("Published server not found", details={"server": server})

    def _select_pool_member(
        self,
        db: Session,
        pool: ServerPool,
        affinity_tags: list[str],
        anti_affinity_tags: list[str],
    ) -> PublishedServer | None:
        if not pool.enabled:
            raise ServerPoolEmptyError(
                "The server pool is disabled", details={"pool": pool.name}
            )
        active_slots, capacity = self._pool_capacity(db, pool)
        if capacity and active_slots >= capacity:
            return None
        members: list[PublishedServer] = []
        for server_id in pool.member_ids or []:
            server = db.get(PublishedServer, server_id)
            if server is None:
                continue
            tags = set(server.profile.tags or []) if server.profile else set()
            if anti_affinity_tags and tags & set(anti_affinity_tags):
                continue
            members.append(server)
        if not members:
            raise ServerPoolEmptyError(
                "The server pool has no eligible members", details={"pool": pool.name}
            )
        preferred = [
            server
            for server in members
            if not affinity_tags or set(affinity_tags) & set(server.profile.tags or [])
        ]
        candidates = preferred or members

        def load(server: PublishedServer) -> int:
            return (
                db.query(Lease)
                .filter(
                    Lease.published_server_id == server.id,
                    Lease.status == "ACTIVE",
                )
                .count()
            )

        candidates.sort(key=lambda item: (load(item), item.alias))
        for server in candidates:
            if self._active_exclusive(db, server.id) is None:
                return server
        return None

    def _claim_locked(
        self,
        db: Session,
        *,
        agent: Agent,
        published: PublishedServer,
        pool: ServerPool | None,
        ttl_seconds: int | None,
        mode: str,
        capabilities: list[str],
        priority: int,
        preemptible: bool,
        intent: dict[str, Any],
        break_glass: bool,
        justification: str | None,
        wait: bool,
        wait_seconds: int | None,
        preempt: bool,
        reservation_id: str | None,
        now: datetime,
    ) -> tuple[dict[str, Any] | None, dict[str, Any] | None, dict[str, Any] | None]:
        self._server_ready(published)
        if not break_glass:
            profile = getattr(published, "profile", None)
            until = getattr(profile, "maintenance_until", None) if profile else None
            if until is not None and until.tzinfo is None:
                until = until.replace(tzinfo=UTC)
            in_maintenance = bool(
                profile is not None
                and getattr(profile, "maintenance_mode", False)
                and (until is None or until > now)
            )
            if in_maintenance:
                raise ServerMaintenanceError(
                    f"Server '{published.alias}' is in maintenance mode",
                    details={
                        "server": published.alias,
                        "profile_id": published.profile_id,
                        "maintenance_until": until.isoformat() if until else None,
                        "note": getattr(profile, "maintenance_note", None),
                        "remediation": "Retry after the maintenance window ends.",
                    },
                )
        ttl_info = resolve_ttl(
            self.settings,
            server_class=self._server_class(published),
            requested=ttl_seconds,
            mode=mode,
            break_glass=break_glass,
        )
        self._assert_schedule(published, now=now, break_glass=break_glass)
        if pool is not None:
            active_slots, capacity = self._pool_capacity(db, pool)
            if capacity and active_slots >= capacity:
                if wait and self.settings.get("lease_queue_enabled", True):
                    self._assert_quota(db, agent, queueing=True, break_glass=break_glass)
                    entry = self._enqueue_locked(
                        db,
                        agent=agent,
                        published=None,
                        pool=pool,
                        mode=mode,
                        priority=priority,
                        ttl_seconds=ttl_seconds,
                        capabilities=capabilities,
                        intent=intent,
                        preemptible=preemptible,
                        is_break_glass=break_glass,
                        justification=justification,
                        wait_seconds=wait_seconds,
                    )
                    return None, None, self._queue_result(db, entry)
                raise ServerBusyError(
                    f"Server pool '{pool.name}' has no free slot",
                    details={"pool": pool.name},
                )
        active = self._active_exclusive(db, published.id)
        if active is not None and self._is_expired(active, now):
            self._expire_locked(db, active, "ttl_expired")
            db.flush()
            active = None
        if active is not None:
            if active.agent_id == agent.id:
                result = self._renew_locked(db, active, ttl_info["ttl_seconds"], agent, intent=intent)
                result["ttl_policy"] = ttl_info
                return result, None, None
            if mode == "SHARED_READ":
                existing = self._active_same(db, published.id, agent.id, "SHARED_READ")
                if existing is not None:
                    result = self._renew_locked(
                        db, existing, ttl_info["ttl_seconds"], agent, intent=intent
                    )
                    result["ttl_policy"] = ttl_info
                    return result, None, None
                self._assert_quota(db, agent, break_glass=break_glass)
                lease = self._create_locked(
                    db,
                    published=published,
                    agent=agent,
                    ttl=ttl_info["ttl_seconds"],
                    mode="SHARED_READ",
                    priority=priority,
                    preemptible=preemptible,
                    capabilities=capabilities,
                    intent=intent,
                    pool_id=pool.id if pool else None,
                    now=now,
                )
                result = self._result(db, lease, published, agent)
                result["ttl_policy"] = ttl_info
                return result, None, None
            if (
                preempt
                and self.settings.get("lease_preemption_enabled", True)
                and active.preemptible
                and priority > int(active.priority or 0)
            ):
                self._assert_quota(db, agent, break_glass=break_glass)
                info = self._preempt_locked(
                    db, active, agent=agent, priority=priority, now=now
                )
                lease = self._create_locked(
                    db,
                    published=published,
                    agent=agent,
                    ttl=ttl_info["ttl_seconds"],
                    mode=mode,
                    priority=priority,
                    preemptible=preemptible,
                    capabilities=capabilities,
                    intent=intent,
                    pool_id=pool.id if pool else None,
                    is_break_glass=break_glass,
                    justification=justification,
                    now=now,
                )
                result = self._result(db, lease, published, agent)
                result["ttl_policy"] = ttl_info
                return result, info, None
            if wait and self.settings.get("lease_queue_enabled", True):
                self._assert_quota(db, agent, queueing=True, break_glass=break_glass)
                entry = self._enqueue_locked(
                    db,
                    agent=agent,
                    published=published,
                    pool=None,
                    mode=mode,
                    priority=priority,
                    ttl_seconds=ttl_seconds,
                    capabilities=capabilities,
                    intent=intent,
                    preemptible=preemptible,
                    is_break_glass=break_glass,
                    justification=justification,
                    wait_seconds=wait_seconds,
                )
                return None, None, self._queue_result(db, entry)
            estimate = self._queue_estimate(db, published_id=published.id)
            raise ServerBusyError(
                f"Server '{published.alias}' is leased by another agent",
                details={
                    "server": published.alias,
                    "expires_at": iso(active.expires_at),
                    "queue_length": estimate["length"],
                    "estimated_wait_sec": estimate["positions"][0]["estimated_wait_sec"]
                    if estimate["positions"]
                    else estimate["current_remaining_sec"],
                    "remediation": "Retry with wait=true to join the scheduled queue.",
                },
            )
        if mode != "SHARED_READ":
            reservation = self._blocking_reservation(db, published.id, agent.id, priority, now)
            if reservation is not None and not break_glass:
                raise LeaseReservationError(
                    f"'{published.alias}' is reserved for another agent",
                    details={
                        "server": published.alias,
                        "reservation_id": reservation.id,
                        "starts_at": iso(reservation.starts_at),
                        "ends_at": iso(reservation.ends_at),
                    },
                )
        self._assert_quota(db, agent, break_glass=break_glass)
        lease = self._create_locked(
            db,
            published=published,
            agent=agent,
            ttl=ttl_info["ttl_seconds"],
            mode=mode,
            priority=priority,
            preemptible=preemptible,
            capabilities=capabilities,
            intent=intent,
            reservation_id=reservation_id,
            pool_id=pool.id if pool else None,
            is_break_glass=break_glass,
            justification=justification,
            now=now,
        )
        result = self._result(db, lease, published, agent)
        result["ttl_policy"] = ttl_info
        return result, None, None

    def _blocking_reservation(
        self, db: Session, server_id: str, agent_id: str, priority: int, now: datetime
    ) -> LeaseReservation | None:
        lead = int(self.settings.get("lease_reservation_lead_sec", 120))
        horizon = now + timedelta(seconds=max(0, lead))
        return (
            db.query(LeaseReservation)
            .filter(
                LeaseReservation.published_server_id == server_id,
                LeaseReservation.status.in_(["SCHEDULED", "WAITING"]),
                LeaseReservation.agent_id != agent_id,
                LeaseReservation.starts_at <= horizon,
                LeaseReservation.ends_at > now,
                LeaseReservation.priority > priority,
            )
            .order_by(LeaseReservation.starts_at.asc())
            .first()
        )

    def _preempt_locked(
        self, db: Session, active: Lease, *, agent: Agent, priority: int, now: datetime
    ) -> dict[str, Any]:
        active.status = "PREEMPTED"
        active.released_at = now
        active.release_reason = f"preempted_by:{agent.name}"
        checkpoint = {
            "at": now.isoformat(),
            "lease_id": active.id,
            "published_server_id": active.published_server_id,
            "intent": dict(active.intent or {}),
            "agent_id": active.agent_id,
            "note": "Created automatically when this lease was preempted.",
        }
        active.checkpoint = checkpoint
        active.preempted_by = agent.id
        victim = db.get(Agent, active.agent_id)
        wait_ttl = int(self.settings.get("lease_queue_wait_ttl_sec", 3600))
        already_waiting = (
            db.query(LeaseQueue)
            .filter(
                LeaseQueue.published_server_id == active.published_server_id,
                LeaseQueue.agent_id == active.agent_id,
                LeaseQueue.status == "WAITING",
            )
            .first()
        )
        if already_waiting is None:
            db.add(
                LeaseQueue(
                    published_server_id=active.published_server_id,
                    agent_id=active.agent_id,
                    status="WAITING",
                    priority=int(active.priority or priority),
                    mode=active.mode,
                    requested_ttl_seconds=active.ttl_seconds,
                    requested_capabilities=list(active.capabilities or []),
                    intent=dict(active.intent or {}),
                    preemptible=bool(active.preemptible),
                    is_break_glass=bool(active.is_break_glass),
                    justification=active.justification,
                    expires_at=now + timedelta(seconds=max(30, wait_ttl)),
                    meta={
                        "resume": True,
                        "checkpoint": checkpoint,
                        "preempted_by": agent.id,
                        "victim_name": victim.name if victim else None,
                    },
                )
            )
            db.flush()
        return {
            "lease_id": active.id,
            "agent_id": active.agent_id,
            "checkpoint": checkpoint,
        }

    def _expire_locked(self, db: Session, lease: Lease, reason: str) -> None:
        lease.status = "EXPIRED"
        lease.released_at = datetime.now(UTC)
        lease.release_reason = reason

    def renew(
        self,
        agent: Agent,
        lease_id: str,
        ttl_seconds: int | None = None,
        *,
        intent: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        with session_scope() as db:
            lease = db.get(Lease, lease_id)
            if lease is None:
                raise LeaseNotFoundError("Lease not found", details={"lease_id": lease_id})
            if lease.agent_id != agent.id:
                raise LeaseNotOwnedError("This lease belongs to another agent")
            if lease.status != "ACTIVE":
                raise LeaseExpiredError(f"Lease is not active (status: {lease.status})")
            now = datetime.now(UTC)
            if self._is_expired(lease, now):
                self._expire_locked(db, lease, "ttl_expired")
                db.commit()
                raise LeaseExpiredError("Lease has expired")
            published = lease.published_server or db.get(PublishedServer, lease.published_server_id)
            ttl_info = resolve_ttl(
                self.settings,
                server_class=self._server_class(published),
                requested=ttl_seconds,
                mode=lease.mode,
                break_glass=bool(lease.is_break_glass),
            )
            result = self._renew_locked(
                db,
                lease,
                ttl_info["ttl_seconds"],
                agent,
                intent=normalize_intent(intent) or None,
            )
            result["ttl_policy"] = ttl_info
        self.audit.emit(
            category="LEASE",
            level="DEBUG",
            action="lease.renewed",
            message=f"Lease renewed for {result['ttl_seconds']}s",
            actor_type="AGENT",
            actor_id=agent.id,
            actor_name=agent.name,
            agent_id=agent.id,
            lease_id=lease_id,
            published_server_id=result["published_server_id"],
            payload={"ttl_seconds": result["ttl_seconds"]},
        )
        return result

    def heartbeat(
        self, agent: Agent, lease_id: str, ttl_seconds: int | None = None
    ) -> dict[str, Any]:
        result = self.renew(agent, lease_id, ttl_seconds)
        self.audit.emit(
            category="LEASE",
            level="DEBUG",
            action="lease.heartbeat",
            message="Lease heartbeat received",
            actor_type="AGENT",
            actor_id=agent.id,
            actor_name=agent.name,
            agent_id=agent.id,
            lease_id=lease_id,
            payload={"deadline": result.get("deadline")},
        )
        return result

    def release(
        self, agent: Agent, lease_id: str, *, reason: str = "released_by_agent"
    ) -> dict[str, Any]:
        published_id: str | None = None
        pool_id: str | None = None
        with session_scope() as db:
            lease = db.get(Lease, lease_id)
            if lease is None:
                raise LeaseNotFoundError("Lease not found", details={"lease_id": lease_id})
            if lease.agent_id != agent.id:
                raise LeaseNotOwnedError("This lease belongs to another agent")
            if lease.status != "ACTIVE":
                return self.to_public(lease, db)
            lease.status = "RELEASED"
            lease.released_at = datetime.now(UTC)
            lease.release_reason = reason
            published_id = lease.published_server_id
            pool_id = lease.pool_id
            result = self.to_public(lease, db)
        self.audit.emit(
            category="LEASE",
            level="INFO",
            action="lease.released",
            message=f"Agent '{agent.name}' released a lease",
            actor_type="AGENT",
            actor_id=agent.id,
            actor_name=agent.name,
            agent_id=agent.id,
            lease_id=lease_id,
            published_server_id=published_id,
        )
        self.broker.publish(EVENT["LEASE"], {"action": "released", "lease": result})
        if published_id:
            self.published.refresh_status(published_id)
        self._stop_tunnels(lease_id)
        self._grant_next(published_id=published_id, pool_id=pool_id)
        return result

    def revoke(
        self, lease_id: str, *, actor_name: str = "operator", reason: str = "revoked_by_operator"
    ) -> dict[str, Any]:
        published_id: str | None = None
        pool_id: str | None = None
        agent_id: str | None = None
        with session_scope() as db:
            lease = db.get(Lease, lease_id)
            if lease is None:
                raise LeaseNotFoundError("Lease not found", details={"lease_id": lease_id})
            published_id = lease.published_server_id
            pool_id = lease.pool_id
            agent_id = lease.agent_id
            if lease.status == "ACTIVE":
                lease.status = "REVOKED"
                lease.released_at = datetime.now(UTC)
                lease.release_reason = reason
            result = self.to_public(lease, db)
        self.audit.emit(
            category="LEASE",
            level="WARNING",
            action="lease.revoked",
            message=f"Lease revoked by {actor_name}",
            actor_type="OPERATOR",
            actor_name=actor_name,
            agent_id=agent_id,
            lease_id=lease_id,
            published_server_id=published_id,
            payload={"reason": reason},
        )
        self.broker.publish(EVENT["LEASE"], {"action": "revoked", "lease": result})
        if published_id:
            self.published.refresh_status(published_id)
        self._stop_tunnels(lease_id)
        self._grant_next(published_id=published_id, pool_id=pool_id)
        return result

    def preempt(
        self,
        lease_id: str,
        *,
        by_agent: Agent | None = None,
        actor_name: str = "operator",
        reason: str = "preempted_by_operator",
        priority: int | None = None,
    ) -> dict[str, Any]:
        with session_scope() as db:
            lease = db.get(Lease, lease_id)
            if lease is None:
                raise LeaseNotFoundError("Lease not found", details={"lease_id": lease_id})
            if lease.status != "ACTIVE":
                raise LeaseExpiredError(f"Lease is not active (status: {lease.status})")
            now = datetime.now(UTC)
            checkpoint = {
                "at": now.isoformat(),
                "lease_id": lease.id,
                "intent": dict(lease.intent or {}),
                "agent_id": lease.agent_id,
                "note": "Checkpoint captured before preemption.",
            }
            lease.status = "PREEMPTED"
            lease.released_at = now
            lease.release_reason = reason
            lease.checkpoint = checkpoint
            lease.preempted_by = by_agent.id if by_agent else None
            published_id = lease.published_server_id
            agent_id = lease.agent_id
            wait_ttl = int(self.settings.get("lease_queue_wait_ttl_sec", 3600))
            already_waiting = (
                db.query(LeaseQueue)
                .filter(
                    LeaseQueue.published_server_id == lease.published_server_id,
                    LeaseQueue.agent_id == lease.agent_id,
                    LeaseQueue.status == "WAITING",
                )
                .first()
            )
            if already_waiting is None:
                db.add(
                    LeaseQueue(
                        published_server_id=lease.published_server_id,
                        agent_id=lease.agent_id,
                        status="WAITING",
                        priority=int(lease.priority or 50),
                        mode=lease.mode,
                        requested_ttl_seconds=lease.ttl_seconds,
                        requested_capabilities=list(lease.capabilities or []),
                        intent=dict(lease.intent or {}),
                        preemptible=bool(lease.preemptible),
                        is_break_glass=bool(lease.is_break_glass),
                        justification=lease.justification,
                        expires_at=now + timedelta(seconds=max(30, wait_ttl)),
                        meta={"resume": True, "checkpoint": checkpoint, "actor": actor_name},
                    )
                )
                db.flush()
            result = self.to_public(lease, db)
        self.audit.emit(
            category="LEASE",
            level="WARNING",
            action="lease.preempted",
            message=f"Lease preempted by {actor_name}",
            actor_type="AGENT" if by_agent else "OPERATOR",
            actor_id=by_agent.id if by_agent else None,
            actor_name=by_agent.name if by_agent else actor_name,
            agent_id=agent_id,
            lease_id=lease_id,
            published_server_id=published_id,
            payload={"reason": reason, "priority": priority, "checkpoint": checkpoint},
        )
        self.broker.publish(EVENT["LEASE"], {"action": "preempted", "lease": result})
        if published_id:
            self.published.refresh_status(published_id)
        self._stop_tunnels(lease_id)
        return result

    def transfer(
        self,
        lease_id: str,
        *,
        to_agent: str,
        actor_name: str = "operator",
        reason: str = "handoff",
        note: str | None = None,
    ) -> dict[str, Any]:
        with session_scope() as db:
            lease = db.get(Lease, lease_id)
            if lease is None:
                raise LeaseNotFoundError("Lease not found", details={"lease_id": lease_id})
            if lease.status != "ACTIVE":
                raise LeaseExpiredError(f"Lease is not active (status: {lease.status})")
            target = (
                db.query(Agent)
                .filter((Agent.id == to_agent) | (Agent.name == to_agent))
                .first()
            )
            if target is None:
                raise NotFoundError("Target agent not found", details={"agent": to_agent})
            if target.status != "ACTIVE":
                raise ForbiddenError("The target agent is not active")
            if target.id == lease.agent_id:
                raise ValidationError("The lease already belongs to that agent")
            previous = db.get(Agent, lease.agent_id)
            now = datetime.now(UTC)
            handoff = {
                "at": now.isoformat(),
                "from_agent_id": lease.agent_id,
                "from_agent_name": previous.name if previous else None,
                "to_agent_id": target.id,
                "to_agent_name": target.name,
                "reason": reason,
                "note": note,
                "actor": actor_name,
                "checkpoint": dict(lease.checkpoint or {}),
            }
            meta = dict(lease.meta or {})
            meta.setdefault("handoffs", []).append(handoff)
            lease.meta = meta
            lease.agent_id = target.id
            lease.heartbeat_at = now
            lease.expires_at = now + timedelta(seconds=lease.ttl_seconds)
            lease.last_renewed_at = now
            published = lease.published_server or db.get(
                PublishedServer, lease.published_server_id
            )
            result = self._result(db, lease, published, target)
            result["handoff"] = handoff
            published_id = lease.published_server_id
        self.audit.emit(
            category="LEASE",
            level="WARNING",
            action="lease.handoff",
            message=f"Lease handed off to '{handoff['to_agent_name']}'",
            actor_type="OPERATOR",
            actor_name=actor_name,
            agent_id=target.id,
            lease_id=lease_id,
            published_server_id=published_id,
            payload=handoff,
        )
        self._stop_tunnels(lease_id)
        self.broker.publish(EVENT["LEASE"], {"action": "handoff", "lease": result})
        return result

    # ------------------------------------------------------------------
    # Queue operations
    # ------------------------------------------------------------------
    def join_queue(
        self,
        agent: Agent,
        *,
        server: str,
        priority: int | None = None,
        ttl_seconds: int | None = None,
        mode: str = "EXCLUSIVE",
        capabilities: list[str] | None = None,
        intent: dict[str, Any] | None = None,
        preemptible: bool = True,
        break_glass: bool = False,
        justification: str | None = None,
        wait_seconds: int | None = None,
        pool: str | None = None,
    ) -> dict[str, Any]:
        mode = self._mode(mode)
        if not self.settings.get("lease_queue_enabled", True):
            raise ValidationError("The lease queue is disabled by the operator")
        cleaned_intent = normalize_intent(intent)
        clean_justification = self._validate_break_glass(
            break_glass=break_glass, justification=justification
        )
        clean_caps = normalize_capabilities(capabilities, agent=agent, mode=mode)
        with session_scope() as db:
            published, pool_row = self._resolve_target(
                db, server=server, pool=pool, affinity_tags=[], anti_affinity_tags=[]
            )
            self._assert_quota(db, agent, queueing=True, break_glass=break_glass)
            if published is not None:
                active = self._active_exclusive(db, published.id)
                if active is None:
                    raise ValidationError(
                        "This server is available; claim it directly instead of queueing",
                        details={"server": published.alias},
                    )
                if active.agent_id == agent.id:
                    raise ValidationError(
                        "You already hold this server; renew or release the lease instead",
                        details={"server": published.alias, "lease_id": active.id},
                    )
            if published is None and pool_row is not None:
                free = self._select_pool_member(db, pool_row, [], [])
                if free is not None:
                    raise ValidationError(
                        "This pool has a free slot; claim it directly instead of queueing",
                        details={"pool": pool_row.name, "server": free.alias},
                    )
            if published is not None:
                self._assert_schedule(
                    published, now=datetime.now(UTC), break_glass=break_glass
                )
            entry = self._enqueue_locked(
                db,
                agent=agent,
                published=published,
                pool=pool_row if published is None else None,
                mode=mode,
                priority=self._priority(priority),
                ttl_seconds=ttl_seconds,
                capabilities=clean_caps,
                intent=cleaned_intent,
                preemptible=preemptible,
                is_break_glass=break_glass,
                justification=clean_justification,
                wait_seconds=wait_seconds,
            )
            result = self._queue_result(db, entry)
        self.audit.emit(
            category="LEASE",
            level="INFO",
            action="queue.joined",
            message=f"Agent '{agent.name}' joined the queue",
            actor_type="AGENT",
            actor_id=agent.id,
            actor_name=agent.name,
            agent_id=agent.id,
            payload={"queue_id": result["id"], "priority": result["priority"]},
        )
        self.broker.publish(EVENT["QUEUE"], {"action": "joined", "entry": result})
        return result

    def cancel_queue_entry(self, agent: Agent, entry_id: str) -> dict[str, Any]:
        with session_scope() as db:
            entry = db.get(LeaseQueue, entry_id)
            if entry is None:
                raise QueueEntryNotFoundError(
                    "Queue entry not found", details={"queue_id": entry_id}
                )
            if entry.agent_id != agent.id:
                raise ForbiddenError("This queue entry belongs to another agent")
            if entry.status != "WAITING":
                return self._queue_public(entry, db)
            entry.status = "CANCELLED"
            result = self._queue_public(entry, db)
        self.broker.publish(EVENT["QUEUE"], {"action": "cancelled", "entry": result})
        return result

    def _grant_next(self, *, published_id: str | None = None, pool_id: str | None = None) -> None:
        if not (published_id or pool_id):
            return
        with self._queue_lock:
            for _ in range(1):
                try:
                    granted = self._grant_one(published_id=published_id, pool_id=pool_id)
                except Exception:
                    logger.debug("Queue grant failed", exc_info=True)
                    return
                if granted is None:
                    return

    def _grant_one(
        self, *, published_id: str | None = None, pool_id: str | None = None
    ) -> dict[str, Any] | None:
        with session_scope() as db:
            rows = self._queue_ordered(db, published_id=published_id, pool_id=pool_id)
            if not rows:
                return None
            candidates = []
            for row in rows:
                agent = row.agent or db.get(Agent, row.agent_id)
                if agent is None or agent.status != "ACTIVE":
                    row.status = "CANCELLED"
                    continue
                server_ref = (
                    row.published_server.alias
                    if row.published_server is not None
                    else f"pool:{row.pool.name}" if row.pool is not None else None
                )
                if not server_ref:
                    row.status = "CANCELLED"
                    continue
                candidates.append((row, agent, server_ref))
        for row, agent, server_ref in candidates:
            try:
                result = self.claim(
                    agent,
                    server=server_ref,
                    ttl_seconds=row.requested_ttl_seconds,
                    mode=row.mode,
                    capabilities=list(row.requested_capabilities or []),
                    priority=row.priority,
                    preemptible=row.preemptible,
                    intent=dict(row.intent or {}),
                    break_glass=row.is_break_glass,
                    justification=row.justification,
                    wait=False,
                    preempt=False,
                )
            except Exception as exc:
                logger.debug("Queue candidate %s not granted: %s", row.id, exc)
                continue
            if result.get("queued"):
                continue
            with session_scope() as db:
                entry = db.get(LeaseQueue, row.id)
                if entry is None or entry.status != "WAITING":
                    continue
                entry.status = "GRANTED"
                entry.granted_at = datetime.now(UTC)
                entry.granted_lease_id = result["id"]
                public = self._queue_public(entry, db)
            self.audit.emit(
                category="LEASE",
                level="INFO",
                action="queue.granted",
                message=f"Queue entry granted to '{public.get('agent_name')}'",
                actor_type="SYSTEM",
                agent_id=public["agent_id"],
                lease_id=result["id"],
                payload={"queue_id": public["id"], "priority": public["priority"]},
            )
            self.broker.publish(EVENT["QUEUE"], {"action": "granted", "entry": public})
            return result
        return None

    # ------------------------------------------------------------------
    # Bundles
    # ------------------------------------------------------------------
    def claim_bundle(
        self,
        agent: Agent,
        *,
        servers: list[str],
        ttl_seconds: int | None = None,
        mode: str = "EXCLUSIVE",
        capabilities: list[str] | None = None,
        priority: int | None = None,
        intent: dict[str, Any] | None = None,
        label: str | None = None,
    ) -> dict[str, Any]:
        mode = self._mode(mode)
        clean = [str(item).strip() for item in servers if str(item).strip()]
        if not clean:
            raise ValidationError("servers must contain at least one published server")
        if len(clean) > 20:
            raise ValidationError("A bundle can contain at most 20 servers")
        if len(set(clean)) != len(clean):
            raise ValidationError("A bundle cannot contain duplicate servers")
        clean_intent = normalize_intent(intent)
        clean_caps = normalize_capabilities(capabilities, agent=agent, mode=mode)
        resolved_priority = self._priority(priority)
        now = datetime.now(UTC)
        with session_scope() as db:
            self._assert_quota(db, agent)
            active, _ = self._active_counts(db, agent.id)
            quota = resolve_quota(self.settings, agent)
            if quota.get("max_active") is not None and active + len(clean) > int(
                quota["max_active"]
            ):
                raise LeaseQuotaError(
                    "This bundle would exceed the active lease quota",
                    details={"active": active, "requested": len(clean), "limit": quota["max_active"]},
                )
            targets: list[tuple[PublishedServer, int]] = []
            seen: set[str] = set()
            for name in clean:
                published = self._server(db, name)
                if published.id in seen:
                    continue
                seen.add(published.id)
                self._server_ready(published)
                self._assert_schedule(published, now=now, break_glass=False)
                profile = getattr(published, "profile", None)
                until = getattr(profile, "maintenance_until", None) if profile else None
                if until is not None and until.tzinfo is None:
                    until = until.replace(tzinfo=UTC)
                if profile is not None and getattr(profile, "maintenance_mode", False) and (
                    until is None or until > now
                ):
                    raise LeaseBundleError(
                        f"Server '{published.alias}' is in maintenance mode",
                        details={"server": published.alias},
                    )
                ttl_info = resolve_ttl(
                    self.settings,
                    server_class=self._server_class(published),
                    requested=ttl_seconds,
                    mode=mode,
                )
                current = self._active_exclusive(db, published.id)
                if current is not None and current.agent_id != agent.id:
                    raise LeaseBundleError(
                        f"Server '{published.alias}' is leased by another agent",
                        details={"server": published.alias, "lease_id": current.id},
                    )
                reservation = self._blocking_reservation(
                    db, published.id, agent.id, resolved_priority, now
                )
                if reservation is not None:
                    raise LeaseBundleError(
                        f"Server '{published.alias}' is reserved for another agent",
                        details={
                            "server": published.alias,
                            "reservation_id": reservation.id,
                            "starts_at": iso(reservation.starts_at),
                        },
                    )
                targets.append((published, ttl_info["ttl_seconds"]))
            bundle = LeaseBundle(
                agent_id=agent.id,
                label=(label or "")[:160] or None,
                status="ACTIVE",
                server_ids=[published.id for published, _ in targets],
                lease_ids=[],
                options={
                    "mode": mode,
                    "capabilities": clean_caps,
                    "priority": resolved_priority,
                    "intent": clean_intent,
                    "ttl_seconds": ttl_seconds,
                },
            )
            db.add(bundle)
            db.flush()
            created: list[Lease] = []
            try:
                for published, ttl in targets:
                    current = self._active_exclusive(db, published.id)
                    if current is not None:
                        if current.agent_id != agent.id:
                            raise LeaseBundleError(
                                f"Server '{published.alias}' was claimed by another agent",
                                details={"server": published.alias},
                            )
                        created.append(current)
                        continue
                    lease = self._create_locked(
                        db,
                        published=published,
                        agent=agent,
                        ttl=ttl,
                        mode=mode,
                        priority=resolved_priority,
                        preemptible=True,
                        capabilities=clean_caps,
                        intent=clean_intent,
                        bundle_id=bundle.id,
                        now=now,
                    )
                    created.append(lease)
                bundle.lease_ids = [lease.id for lease in created]
                db.flush()
                result = {
                    "bundle_id": bundle.id,
                    "status": "ACTIVE",
                    "label": bundle.label,
                    "leases": [
                        self._result(db, lease, lease.published_server, agent)
                        for lease in created
                    ],
                    "server_count": len(created),
                }
            except Exception:
                raise
        self.audit.emit(
            category="LEASE",
            level="INFO",
            action="lease.bundle_claimed",
            message=f"Agent '{agent.name}' claimed a bundle of {len(targets)} servers",
            actor_type="AGENT",
            actor_id=agent.id,
            actor_name=agent.name,
            agent_id=agent.id,
            payload={"bundle_id": result["bundle_id"], "servers": clean},
        )
        self.broker.publish(EVENT["BUNDLE"], {"action": "claimed", "bundle": result})
        for lease in result["leases"]:
            self.published.refresh_status(lease["published_server_id"])
        return result

    def release_bundle(self, agent: Agent, bundle_id: str) -> dict[str, Any]:
        with session_scope() as db:
            bundle = db.get(LeaseBundle, bundle_id)
            if bundle is None:
                raise NotFoundError("Lease bundle not found", details={"bundle_id": bundle_id})
            if bundle.agent_id != agent.id:
                raise ForbiddenError("This bundle belongs to another agent")
            leases = (
                db.query(Lease)
                .filter(Lease.bundle_id == bundle_id, Lease.status == "ACTIVE")
                .all()
            )
            lease_ids = [lease.id for lease in leases]
        released = [self.release(agent, lease_id, reason="bundle_released") for lease_id in lease_ids]
        with session_scope() as db:
            bundle = db.get(LeaseBundle, bundle_id)
            if bundle is not None:
                bundle.status = "RELEASED"
                bundle.completed_at = datetime.now(UTC)
                result = {"bundle_id": bundle_id, "status": "RELEASED", "leases": released}
            else:
                result = {"bundle_id": bundle_id, "status": "RELEASED", "leases": released}
        self.broker.publish(EVENT["BUNDLE"], {"action": "released", "bundle_id": bundle_id})
        return result

    # ------------------------------------------------------------------
    # Reservations
    # ------------------------------------------------------------------
    def reserve(
        self,
        agent: Agent,
        *,
        server: str,
        starts_at: Any,
        ends_at: Any,
        priority: int | None = None,
        mode: str = "EXCLUSIVE",
        capabilities: list[str] | None = None,
        intent: dict[str, Any] | None = None,
        justification: str | None = None,
    ) -> dict[str, Any]:
        mode = self._mode(mode)
        start = parse_timestamp(starts_at, field="starts_at")
        end = parse_timestamp(ends_at, field="ends_at")
        now = datetime.now(UTC)
        if end <= start:
            raise ValidationError("ends_at must be after starts_at")
        max_days = int(self.settings.get("lease_max_reservation_days", 30))
        if end - start > timedelta(days=max_days):
            raise ValidationError(f"Reservations are limited to {max_days} days")
        if end <= now:
            raise ValidationError("The reservation window is already over")
        clean_caps = normalize_capabilities(capabilities, agent=agent, mode=mode)
        clean_intent = normalize_intent(intent)
        resolved_priority = self._priority(priority)
        with session_scope() as db:
            published = self._server(db, server)
            quota = resolve_quota(self.settings, agent)
            upcoming = (
                db.query(LeaseReservation)
                .filter(
                    LeaseReservation.agent_id == agent.id,
                    LeaseReservation.status.in_(["SCHEDULED", "ACTIVE", "WAITING"]),
                )
                .count()
            )
            if quota.get("max_queued") is not None and upcoming >= int(quota["max_queued"]):
                raise LeaseQuotaError(
                    "The reservation quota for this agent is exhausted",
                    details={"used": upcoming, "limit": quota["max_queued"]},
                )
            row = LeaseReservation(
                published_server_id=published.id,
                agent_id=agent.id,
                status="SCHEDULED",
                priority=resolved_priority,
                mode=mode,
                capabilities=clean_caps,
                intent=clean_intent,
                justification=(justification or None),
                starts_at=start,
                ends_at=end,
                meta={"created_by": agent.name},
            )
            db.add(row)
            db.flush()
            result = self._reservation_public(row, db)
        self.audit.emit(
            category="LEASE",
            level="INFO",
            action="reservation.created",
            message=f"Agent '{agent.name}' reserved '{result['server_alias']}'",
            actor_type="AGENT",
            actor_id=agent.id,
            actor_name=agent.name,
            agent_id=agent.id,
            published_server_id=result["published_server_id"],
            payload={"reservation_id": result["id"], "starts_at": result["starts_at"]},
        )
        self.broker.publish(EVENT["RESERVATION"], {"action": "created", "reservation": result})
        return result

    def cancel_reservation(self, agent: Agent | None, reservation_id: str) -> dict[str, Any]:
        with session_scope() as db:
            row = db.get(LeaseReservation, reservation_id)
            if row is None:
                raise NotFoundError(
                    "Reservation not found", details={"reservation_id": reservation_id}
                )
            if agent is not None and row.agent_id != agent.id:
                raise ForbiddenError("This reservation belongs to another agent")
            if row.status in {"CANCELLED", "COMPLETED", "EXPIRED"}:
                return self._reservation_public(row, db)
            row.status = "CANCELLED"
            row.cancelled_at = datetime.now(UTC)
            result = self._reservation_public(row, db)
        self.broker.publish(
            EVENT["RESERVATION"], {"action": "cancelled", "reservation": result}
        )
        return result

    def _activate_reservations(self) -> list[dict[str, Any]]:
        now = datetime.now(UTC)
        activated: list[dict[str, Any]] = []
        with session_scope() as db:
            due = (
                db.query(LeaseReservation)
                .filter(
                    LeaseReservation.status.in_(["SCHEDULED", "WAITING"]),
                    LeaseReservation.starts_at <= now,
                    LeaseReservation.ends_at > now,
                )
                .order_by(LeaseReservation.priority.desc(), LeaseReservation.starts_at.asc())
                .all()
            )
            due_rows = [
                {
                    "id": row.id,
                    "agent_id": row.agent_id,
                    "published_server_id": row.published_server_id,
                    "priority": row.priority,
                    "mode": row.mode,
                    "capabilities": list(row.capabilities or []),
                    "intent": dict(row.intent or {}),
                    "starts_at": row.starts_at,
                    "ends_at": row.ends_at,
                }
                for row in due
            ]
            ended = (
                db.query(LeaseReservation)
                .filter(
                    LeaseReservation.status.in_(["SCHEDULED", "WAITING"]),
                    LeaseReservation.ends_at <= now,
                )
                .all()
            )
            for row in ended:
                row.status = "EXPIRED"
            active_ended = (
                db.query(LeaseReservation)
                .filter(
                    LeaseReservation.status == "ACTIVE",
                    LeaseReservation.ends_at <= now,
                )
                .all()
            )
            freed: list[tuple[str, str | None]] = []
            for row in active_ended:
                row.status = "COMPLETED"
                if row.lease_id:
                    lease = db.get(Lease, row.lease_id)
                    if lease is not None and lease.status == "ACTIVE":
                        lease.status = "RELEASED"
                        lease.released_at = now
                        lease.release_reason = "reservation_ended"
                        freed.append((lease.published_server_id, lease.pool_id))
        for item in due_rows:
            with session_scope() as db:
                agent = db.get(Agent, item["agent_id"])
                if agent is None or agent.status != "ACTIVE":
                    row = db.get(LeaseReservation, item["id"])
                    if row is not None:
                        row.status = "CANCELLED"
                    continue
                published = db.get(PublishedServer, item["published_server_id"])
                if published is None:
                    row = db.get(LeaseReservation, item["id"])
                    if row is not None:
                        row.status = "CANCELLED"
                    continue
                server_ref = published.alias
            remaining = max(
                60,
                min(
                    int((_aware(item["ends_at"]) - now).total_seconds()),
                    int(self.settings.get("lease_max_ttl_sec", 86400)),
                ),
            )
            try:
                result = self.claim(
                    agent,
                    server=server_ref,
                    ttl_seconds=remaining,
                    mode=item["mode"],
                    capabilities=item["capabilities"],
                    priority=item["priority"],
                    intent=item["intent"],
                    wait=False,
                    preempt=True,
                    reservation_id=item["id"],
                )
            except Exception as exc:
                logger.debug("Reservation %s not activated yet: %s", item["id"], exc)
                with session_scope() as db:
                    row = db.get(LeaseReservation, item["id"])
                    if row is not None and row.status == "SCHEDULED":
                        row.status = "WAITING"
                continue
            with session_scope() as db:
                row = db.get(LeaseReservation, item["id"])
                if row is not None:
                    row.status = "ACTIVE"
                    row.activated_at = datetime.now(UTC)
                    row.lease_id = result.get("id")
                    public = self._reservation_public(row, db)
                else:
                    public = {"id": item["id"], "status": "ACTIVE"}
            activated.append(public)
            self.broker.publish(
                EVENT["RESERVATION"], {"action": "activated", "reservation": public}
            )
        for published_id, _pool_id in freed:
            self._grant_next(published_id=published_id)
        return activated

    # ------------------------------------------------------------------
    # Authorization
    # ------------------------------------------------------------------
    def require(
        self,
        agent: Agent | None,
        lease_id: str | None,
        *,
        extend: bool = True,
        capability: str | None = None,
    ) -> dict[str, Any]:
        if agent is None:
            raise LeaseRequiredError("An agent key is required for this operation")
        if not lease_id:
            raise LeaseRequiredError("lease_id is required")
        with session_scope() as db:
            lease = db.get(Lease, lease_id)
            if lease is None:
                raise LeaseNotFoundError("Lease not found", details={"lease_id": lease_id})
            if lease.agent_id != agent.id:
                raise LeaseNotOwnedError("This lease belongs to another agent")
            if lease.status != "ACTIVE":
                raise LeaseExpiredError(f"Lease is not active (status: {lease.status})")
            now = datetime.now(UTC)
            if self._is_expired(lease, now):
                self._expire_locked(db, lease, "ttl_expired")
                db.commit()
                raise LeaseExpiredError("Lease has expired", details={"lease_id": lease_id})
            if lease.reservation_id:
                reservation = db.get(LeaseReservation, lease.reservation_id)
                if (
                    reservation is not None
                    and reservation.status == "ACTIVE"
                    and _aware(reservation.ends_at) <= now
                ):
                    self._expire_locked(db, lease, "reservation_ended")
                    db.commit()
                    raise LeaseExpiredError(
                        "The reservation window has ended", details={"lease_id": lease_id}
                    )
            if capability:
                self._assert_capabilities(lease, [capability])
            published = db.get(PublishedServer, lease.published_server_id)
            if published is None:
                raise LeaseExpiredError("The leased server no longer exists")
            if extend:
                ttl = int(lease.ttl_seconds)
                if lease.reservation_id:
                    reservation = db.get(LeaseReservation, lease.reservation_id)
                    if reservation is not None:
                        ttl = max(
                            1,
                            min(
                                ttl,
                                int((_aware(reservation.ends_at) - now).total_seconds()),
                            ),
                        )
                lease.expires_at = now + timedelta(seconds=ttl)
                lease.heartbeat_at = now
                lease.last_renewed_at = now
            result = self.to_public(lease, db)
            result["connection_id"] = published.connection_id
            result["published_server_id"] = published.id
            result["server_alias"] = published.alias
            result["connection_state"] = (
                self.runtime.get(published.connection_id).state
                if self.runtime.get(published.connection_id)
                else "MISSING"
            )
            result["server_status"] = published.status
            return result

    def assert_schedule(self, lease: dict[str, Any]) -> dict[str, Any]:
        if lease.get("is_break_glass"):
            return {"configured": False, "allowed": True, "bypassed": "break_glass"}
        alias = str(lease.get("server_alias") or "")
        server_class = str(lease.get("server_class") or "unclassified")
        schedule = evaluate_schedule(
            self.settings, alias=alias, server_class=server_class
        )
        if schedule["configured"] and not schedule["allowed"]:
            raise LeaseBlackoutError(
                f"'{alias}' is outside the configured safe hours",
                details={
                    "server": alias,
                    "matched_blackout": schedule.get("matched_blackout"),
                    "remediation": (
                        "Wait for the next safe window or use a justified break-glass lease."
                    ),
                },
            )
        return schedule

    def assert_capability(self, lease: dict[str, Any], capability: str) -> None:
        if capability not in (lease.get("capabilities") or []):
            raise LeaseCapabilityError(
                "This lease does not carry the required capability",
                details={
                    "lease_id": lease.get("id"),
                    "missing": [capability],
                    "capabilities": list(lease.get("capabilities") or []),
                },
            )

    # ------------------------------------------------------------------
    # Housekeeping
    # ------------------------------------------------------------------
    def sweep_expired(self) -> int:
        now = datetime.now(UTC)
        expired: list[tuple[str, str, str, str | None, str | None]] = []
        with session_scope() as db:
            rows = db.query(Lease).filter(Lease.status == "ACTIVE").all()
            for lease in rows:
                if not self._is_expired(lease, now):
                    continue
                self._expire_locked(db, lease, "ttl_expired")
                expired.append(
                    (lease.id, lease.published_server_id, lease.agent_id, lease.pool_id, lease.reservation_id)
                )
        for lease_id, published_id, agent_id, pool_id, reservation_id in expired:
            self.audit.emit(
                category="LEASE",
                level="WARNING",
                action="lease.expired",
                message="Lease expired by TTL",
                actor_type="SYSTEM",
                agent_id=agent_id,
                lease_id=lease_id,
                published_server_id=published_id,
            )
            self.broker.publish(EVENT["LEASE"], {"action": "expired", "lease_id": lease_id})
            self.published.refresh_status(published_id)
            self._stop_tunnels(lease_id)
            self._grant_next(published_id=published_id, pool_id=pool_id)
            if reservation_id:
                with session_scope() as db:
                    row = db.get(LeaseReservation, reservation_id)
                    if row is not None and row.status == "ACTIVE":
                        row.status = "COMPLETED"
        return len(expired)

    def sweep_scheduling(self) -> dict[str, int]:
        """Reclaim dead agents, expire queue waits, and activate reservations."""
        now = datetime.now(UTC)
        dead_leases = 0
        dead_seconds = int(self.settings.get("lease_dead_agent_sec", 300))
        if dead_seconds > 0:
            cutoff = now - timedelta(seconds=dead_seconds)
            reclaimed: list[tuple[str, str, str, str | None]] = []
            with session_scope() as db:
                rows = (
                    db.query(Lease)
                    .filter(Lease.status == "ACTIVE", Lease.heartbeat_at < cutoff)
                    .all()
                )
                dead_agents = {lease.agent_id for lease in rows}
                for agent_id in dead_agents:
                    agent_leases = (
                        db.query(Lease)
                        .filter(Lease.agent_id == agent_id, Lease.status == "ACTIVE")
                        .all()
                    )
                    checkpoint = {
                        "at": now.isoformat(),
                        "reason": "agent_dead",
                        "leases": [lease.id for lease in agent_leases],
                    }
                    for lease in agent_leases:
                        lease.status = "EXPIRED"
                        lease.released_at = now
                        lease.release_reason = "agent_dead"
                        lease.checkpoint = checkpoint
                        reclaimed.append(
                            (lease.id, lease.published_server_id, agent_id, lease.pool_id)
                        )
                        dead_leases += 1
            for lease_id, published_id, agent_id, pool_id in reclaimed:
                self.audit.emit(
                    category="LEASE",
                    level="WARNING",
                    action="lease.dead_agent_reclaimed",
                    message="Lease reclaimed because the agent stopped heartbeating",
                    actor_type="SYSTEM",
                    agent_id=agent_id,
                    lease_id=lease_id,
                    published_server_id=published_id,
                    payload={"dead_agent_sec": dead_seconds},
                )
                self.broker.publish(
                    EVENT["LEASE"], {"action": "dead_agent", "lease_id": lease_id}
                )
                self.published.refresh_status(published_id)
                self._stop_tunnels(lease_id)
                self._grant_next(published_id=published_id, pool_id=pool_id)

        queue_expired = 0
        with session_scope() as db:
            rows = (
                db.query(LeaseQueue)
                .filter(LeaseQueue.status == "WAITING", LeaseQueue.expires_at <= now)
                .all()
            )
            for row in rows:
                row.status = "EXPIRED"
                queue_expired += 1
        if queue_expired:
            self.broker.publish(
                EVENT["QUEUE"], {"action": "expired", "count": queue_expired}
            )

        activated = self._activate_reservations()
        return {
            "dead_leases": dead_leases,
            "queue_expired": queue_expired,
            "reservations_activated": len(activated),
        }

    def reconcile_startup(self) -> None:
        with session_scope() as db:
            now = datetime.now(UTC)
            for row in (
                db.query(LeaseQueue).filter(LeaseQueue.status == "WAITING").all()
            ):
                row.status = "CANCELLED"
                row.meta = {**dict(row.meta or {}), "reason": "backend_restarted"}
            for row in (
                db.query(LeaseReservation)
                .filter(LeaseReservation.status.in_(["ACTIVE", "WAITING"]))
                .all()
            ):
                row.status = "SCHEDULED" if _aware(row.ends_at) > now else "EXPIRED"
                row.lease_id = None

    def counts(self) -> dict[str, int]:
        with session_scope() as db:
            active = db.query(Lease).filter(Lease.status == "ACTIVE").count()
            expired = db.query(Lease).filter(Lease.status == "EXPIRED").count()
            revoked = db.query(Lease).filter(Lease.status == "REVOKED").count()
            released = db.query(Lease).filter(Lease.status == "RELEASED").count()
            preempted = db.query(Lease).filter(Lease.status == "PREEMPTED").count()
            waiting = (
                db.query(LeaseQueue).filter(LeaseQueue.status == "WAITING").count()
            )
            reservations = (
                db.query(LeaseReservation)
                .filter(LeaseReservation.status.in_(["SCHEDULED", "ACTIVE", "WAITING"]))
                .count()
            )
        return {
            "active": active,
            "expired": expired,
            "revoked": revoked,
            "released": released,
            "preempted": preempted,
            "waiting": waiting,
            "reservations": reservations,
        }

    # ------------------------------------------------------------------
    # Analytics
    # ------------------------------------------------------------------
    def analytics(self, *, days: int | None = None) -> dict[str, Any]:
        window_days = int(
            days
            if days is not None
            else self.settings.get("lease_analytics_window_days", 30)
        )
        window_days = max(1, min(window_days, 365))
        now = datetime.now(UTC)
        since = now - timedelta(days=window_days)
        with session_scope() as db:
            leases = (
                db.query(Lease)
                .filter((Lease.issued_at >= since) | (Lease.status == "ACTIVE"))
                .all()
            )
            queue_rows = (
                db.query(LeaseQueue).filter(LeaseQueue.created_at >= since).all()
            )
            reservations = (
                db.query(LeaseReservation)
                .filter(LeaseReservation.created_at >= since)
                .all()
            )
            servers = {row.id: row for row in db.query(PublishedServer).all()}
            agents = {row.id: row for row in db.query(Agent).all()}
            active_now = db.query(Lease).filter(Lease.status == "ACTIVE").count()
            waiting_now = (
                db.query(LeaseQueue).filter(LeaseQueue.status == "WAITING").count()
            )

        total_minutes = window_days * 24 * 60
        heatmap: dict[tuple[int, int], dict[str, int]] = {}
        server_minutes: dict[str, int] = {}
        agent_counts: dict[str, int] = {}
        status_counts: dict[str, int] = {}
        hold_values: list[int] = []
        preemptions = 0
        break_glass = 0
        shared_read = 0
        for lease in leases:
            status_counts[lease.status] = status_counts.get(lease.status, 0) + 1
            agent_counts[lease.agent_id] = agent_counts.get(lease.agent_id, 0) + 1
            if lease.status == "PREEMPTED":
                preemptions += 1
            if lease.is_break_glass:
                break_glass += 1
            if lease.mode == "SHARED_READ":
                shared_read += 1
            issued = _aware(lease.issued_at) or since
            released = _aware(lease.released_at) or now
            start = max(issued, since)
            end = min(released, now)
            if end <= start:
                continue
            seconds = int((end - start).total_seconds())
            hold_values.append(seconds)
            key = (start.weekday(), start.hour)
            bucket = heatmap.setdefault(key, {"minutes": 0, "leases": 0})
            bucket["minutes"] += max(1, seconds // 60)
            bucket["leases"] += 1
            server_minutes[lease.published_server_id] = (
                server_minutes.get(lease.published_server_id, 0) + max(1, seconds // 60)
            )

        waits: list[int] = []
        daily: dict[str, dict[str, int]] = {}
        for row in queue_rows:
            day = (_aware(row.created_at) or now).strftime("%Y-%m-%d")
            bucket = daily.setdefault(
                day, {"joined": 0, "granted": 0, "wait_seconds": 0, "waits": 0}
            )
            bucket["joined"] += 1
            if row.granted_at:
                bucket["granted"] += 1
                wait = max(
                    0,
                    int((_aware(row.granted_at) - _aware(row.created_at)).total_seconds()),
                )
                waits.append(wait)
                bucket["wait_seconds"] += wait
                bucket["waits"] += 1
        for lease in leases:
            day = (_aware(lease.issued_at) or now).strftime("%Y-%m-%d")
            daily.setdefault(day, {"joined": 0, "granted": 0, "wait_seconds": 0, "waits": 0})
            daily[day]["leases"] = daily[day].get("leases", 0) + 1

        utilization = []
        for server_id, minutes in server_minutes.items():
            server = servers.get(server_id)
            utilization.append(
                {
                    "published_server_id": server_id,
                    "alias": server.alias if server else "deleted server",
                    "utilization_percent": round(min(100.0, minutes / total_minutes * 100), 1),
                    "leased_minutes": minutes,
                }
            )
        utilization.sort(key=lambda item: item["utilization_percent"], reverse=True)

        contention = {key: 0 for key in servers}
        for row in queue_rows:
            if row.published_server_id in contention:
                contention[row.published_server_id] += 1

        top_agents = [
            {
                "agent_id": agent_id,
                "agent_name": agents[agent_id].name if agent_id in agents else "unknown",
                "leases": count,
            }
            for agent_id, count in sorted(agent_counts.items(), key=lambda item: item[1], reverse=True)[:10]
        ]

        return {
            "window_days": window_days,
            "generated_at": now.isoformat(),
            "summary": {
                "leases": len(leases),
                "active_now": active_now,
                "waiting_now": waiting_now,
                "reservations": len(reservations),
                "avg_hold_sec": round(sum(hold_values) / len(hold_values), 1)
                if hold_values
                else 0.0,
                "avg_wait_sec": round(sum(waits) / len(waits), 1) if waits else 0.0,
                "longest_wait_sec": max(waits) if waits else 0,
                "preemptions": preemptions,
                "break_glass_leases": break_glass,
                "shared_read_leases": shared_read,
                "utilization_percent": round(
                    min(
                        100.0,
                        sum(item["utilization_percent"] for item in utilization)
                        / max(1, len(utilization)),
                    ),
                    1,
                ),
            },
            "status_counts": status_counts,
            "heatmap": [
                {"day": day, "hour": hour, **values}
                for (day, hour), values in sorted(heatmap.items())
            ],
            "daily": [
                {"day": day, **values}
                for day, values in sorted(daily.items())
            ],
            "utilization": utilization,
            "contention": [
                {
                    "published_server_id": server_id,
                    "alias": servers[server_id].alias,
                    "queue_joins": count,
                    "active": servers[server_id].status == "LEASED",
                }
                for server_id, count in contention.items()
            ],
            "top_agents": top_agents,
        }
