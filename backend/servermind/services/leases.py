"""Exclusive, time-boxed leases that isolate agents from each other."""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from servermind.core.errors import (
    LeaseExpiredError,
    LeaseNotFoundError,
    LeaseNotOwnedError,
    LeaseRequiredError,
    NotFoundError,
    ServerBusyError,
    ServerUnavailableError,
)
from servermind.core.events import EVENT, EventBroker
from servermind.db.models import Agent, Lease, PublishedServer
from servermind.db.session import session_scope
from servermind.services.audit import AuditService
from servermind.services.published import PublishedService
from servermind.services.settings import SettingsService
from servermind.ssh.runtime import SSHRuntime

logger = logging.getLogger(__name__)


def _iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC).isoformat()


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

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    def _ttl(self, requested: int | None) -> int:
        minimum = int(self.settings.get("lease_min_ttl_sec", 60))
        maximum = int(self.settings.get("lease_max_ttl_sec", 86400))
        default = int(self.settings.get("lease_default_ttl_sec", 900))
        value = int(requested if requested is not None else default)
        return max(minimum, min(maximum, value))

    def to_public(self, lease: Lease, db: Session) -> dict[str, Any]:
        server = lease.published_server or db.get(PublishedServer, lease.published_server_id)
        agent = lease.agent or db.get(Agent, lease.agent_id)
        profile = server.profile if server else None
        return {
            "id": lease.id,
            "status": lease.status,
            "published_server_id": lease.published_server_id,
            "server_alias": server.alias if server else None,
            "server_status": server.status if server else None,
            "server_display_name": profile.display_name if profile else None,
            "hostname": profile.hostname if profile else None,
            "username": profile.username if profile else None,
            "agent_id": lease.agent_id,
            "agent_name": agent.name if agent else None,
            "ttl_seconds": lease.ttl_seconds,
            "issued_at": _iso(lease.issued_at),
            "expires_at": _iso(lease.expires_at),
            "last_renewed_at": _iso(lease.last_renewed_at),
            "released_at": _iso(lease.released_at),
            "release_reason": lease.release_reason,
            "created_at": _iso(lease.created_at),
            "updated_at": _iso(lease.updated_at),
        }

    def _expire(self, db: Session, lease: Lease, reason: str) -> None:
        lease.status = "EXPIRED"
        lease.released_at = datetime.now(UTC)
        lease.release_reason = reason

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

    # ------------------------------------------------------------------
    # Agent operations
    # ------------------------------------------------------------------
    def claim(self, agent: Agent, *, server: str, ttl_seconds: int | None = None) -> dict[str, Any]:
        ttl = self._ttl(ttl_seconds)
        now = datetime.now(UTC)
        server_id: str
        try:
            with session_scope() as db:
                published = (
                    db.query(PublishedServer)
                    .filter((PublishedServer.id == server) | (PublishedServer.alias == server))
                    .first()
                )
                if published is None:
                    raise NotFoundError("Published server not found", details={"server": server})
                server_id = published.id

                active = (
                    db.query(Lease)
                    .filter(
                        Lease.published_server_id == published.id,
                        Lease.status == "ACTIVE",
                    )
                    .first()
                )
                if active is not None:
                    if _aware(active.expires_at) and _aware(active.expires_at) <= now:
                        self._expire(db, active, "ttl_expired")
                        db.flush()
                        active = None
                    elif active.agent_id == agent.id:
                        return self._renew_locked(db, active, ttl, agent)
                    else:
                        raise ServerBusyError(
                            f"Server '{published.alias}' is leased by another agent",
                            details={
                                "server": published.alias,
                                "expires_at": _iso(active.expires_at),
                            },
                        )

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

                lease = Lease(
                    published_server_id=published.id,
                    agent_id=agent.id,
                    status="ACTIVE",
                    ttl_seconds=ttl,
                    issued_at=now,
                    expires_at=now + timedelta(seconds=ttl),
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
                result = self._result(db, lease, published, agent)
        except IntegrityError as exc:
            raise ServerBusyError("Server was claimed by another agent") from exc

        self.audit.emit(
            category="LEASE",
            level="INFO",
            action="lease.claimed",
            message=f"Agent '{agent.name}' claimed '{result['server_alias']}' for {ttl}s",
            actor_type="AGENT",
            actor_id=agent.id,
            actor_name=agent.name,
            agent_id=agent.id,
            lease_id=result["id"],
            published_server_id=server_id,
            connection_id=result["connection_id"],
            payload={"ttl_seconds": ttl},
        )
        self.broker.publish(EVENT["LEASE"], {"action": "claimed", "lease": result})
        self.published.refresh_status(server_id)
        return result

    def _result(
        self, db: Session, lease: Lease, published: PublishedServer, agent: Agent
    ) -> dict[str, Any]:
        data = self.to_public(lease, db)
        data["connection_id"] = published.connection_id
        data["server_alias"] = published.alias
        data["agent_name"] = agent.name
        return data

    def _renew_locked(self, db: Session, lease: Lease, ttl: int, agent: Agent) -> dict[str, Any]:
        now = datetime.now(UTC)
        lease.ttl_seconds = ttl
        lease.expires_at = now + timedelta(seconds=ttl)
        lease.last_renewed_at = now
        db.flush()
        published = lease.published_server or db.get(PublishedServer, lease.published_server_id)
        result = self._result(db, lease, published, agent)
        # The caller commits when the session scope exits; publish after that.
        self.broker.publish(EVENT["LEASE"], {"action": "renewed", "lease": result})
        return result

    def renew(self, agent: Agent, lease_id: str, ttl_seconds: int | None = None) -> dict[str, Any]:
        ttl = self._ttl(ttl_seconds)
        with session_scope() as db:
            lease = db.get(Lease, lease_id)
            if lease is None:
                raise LeaseNotFoundError("Lease not found", details={"lease_id": lease_id})
            if lease.agent_id != agent.id:
                raise LeaseNotOwnedError("This lease belongs to another agent")
            if lease.status != "ACTIVE":
                raise LeaseExpiredError(f"Lease is not active (status: {lease.status})")
            if _aware(lease.expires_at) and _aware(lease.expires_at) <= datetime.now(UTC):
                self._expire(db, lease, "ttl_expired")
                db.commit()
                raise LeaseExpiredError("Lease has expired")
            result = self._renew_locked(db, lease, ttl, agent)
        self.audit.emit(
            category="LEASE",
            level="DEBUG",
            action="lease.renewed",
            message=f"Lease renewed for {ttl}s",
            actor_type="AGENT",
            actor_id=agent.id,
            actor_name=agent.name,
            agent_id=agent.id,
            lease_id=lease_id,
            published_server_id=result["published_server_id"],
            payload={"ttl_seconds": ttl},
        )
        return result

    def release(
        self, agent: Agent, lease_id: str, *, reason: str = "released_by_agent"
    ) -> dict[str, Any]:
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
        self.published.refresh_status(published_id)
        return result

    def revoke(
        self, lease_id: str, *, actor_name: str = "operator", reason: str = "revoked_by_operator"
    ) -> dict[str, Any]:
        with session_scope() as db:
            lease = db.get(Lease, lease_id)
            if lease is None:
                raise LeaseNotFoundError("Lease not found", details={"lease_id": lease_id})
            published_id = lease.published_server_id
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
        self.published.refresh_status(published_id)
        return result

    # ------------------------------------------------------------------
    # Authorization
    # ------------------------------------------------------------------
    def require(
        self, agent: Agent | None, lease_id: str | None, *, extend: bool = True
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
            if _aware(lease.expires_at) and _aware(lease.expires_at) <= now:
                self._expire(db, lease, "ttl_expired")
                db.commit()
                raise LeaseExpiredError("Lease has expired", details={"lease_id": lease_id})
            published = db.get(PublishedServer, lease.published_server_id)
            if published is None:
                raise LeaseExpiredError("The leased server no longer exists")
            if extend:
                lease.expires_at = now + timedelta(seconds=lease.ttl_seconds)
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

    # ------------------------------------------------------------------
    # Housekeeping
    # ------------------------------------------------------------------
    def sweep_expired(self) -> int:
        now = datetime.now(UTC)
        expired: list[tuple[str, str, str]] = []
        with session_scope() as db:
            rows = db.query(Lease).filter(Lease.status == "ACTIVE", Lease.expires_at <= now).all()
            for lease in rows:
                lease.status = "EXPIRED"
                lease.released_at = now
                lease.release_reason = "ttl_expired"
                expired.append((lease.id, lease.published_server_id, lease.agent_id))
        for lease_id, published_id, agent_id in expired:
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
        return len(expired)

    def counts(self) -> dict[str, int]:
        with session_scope() as db:
            active = db.query(Lease).filter(Lease.status == "ACTIVE").count()
            expired = db.query(Lease).filter(Lease.status == "EXPIRED").count()
            revoked = db.query(Lease).filter(Lease.status == "REVOKED").count()
            released = db.query(Lease).filter(Lease.status == "RELEASED").count()
        return {"active": active, "expired": expired, "revoked": revoked, "released": released}
