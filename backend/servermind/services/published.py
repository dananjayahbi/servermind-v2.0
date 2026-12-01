"""Operator-published servers: the only path by which agents see a live target."""

from __future__ import annotations

import logging
import threading
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from servermind.core.errors import (
    ConflictError,
    NotFoundError,
    PublishedServerNotFoundError,
)
from servermind.core.events import EVENT, EventBroker
from servermind.db.models import (
    Lease,
    LeaseQueue,
    PublishedServer,
    ServerMetric,
    ServerProfile,
)
from servermind.db.session import session_scope
from servermind.services.audit import AuditService
from servermind.services.profiles import ProfileService
from servermind.services.settings import SettingsService
from servermind.ssh.runtime import SSHConnection, SSHRuntime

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
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value


class PublishedService:
    def __init__(
        self,
        *,
        profiles: ProfileService,
        runtime: SSHRuntime,
        broker: EventBroker,
        audit: AuditService,
        settings: SettingsService,
    ) -> None:
        self.profiles = profiles
        self.runtime = runtime
        self.broker = broker
        self.audit = audit
        self.settings = settings
        self.fleet = None
        self._lock = threading.RLock()
        runtime.add_state_listener(self._on_connection_state)

    # ------------------------------------------------------------------
    # Queries
    # ------------------------------------------------------------------
    def _latest_metric(self, db, published_id: str) -> ServerMetric | None:
        return (
            db.query(ServerMetric)
            .filter(ServerMetric.published_server_id == published_id)
            .order_by(ServerMetric.ts.desc())
            .first()
        )

    def to_public(self, row: PublishedServer, db=None) -> dict[str, Any]:
        profile = row.profile
        active_lease = None
        shared_leases: list[dict[str, Any]] = []
        queue_length = 0
        if db is not None:
            active_rows = (
                db.query(Lease)
                .filter(Lease.published_server_id == row.id, Lease.status == "ACTIVE")
                .all()
            )
            exclusive = next(
                (lease for lease in active_rows if (lease.mode or "EXCLUSIVE") == "EXCLUSIVE"),
                None,
            )
            for lease in active_rows:
                if (lease.mode or "EXCLUSIVE") == "SHARED_READ":
                    shared_leases.append(
                        {
                            "id": lease.id,
                            "agent_id": lease.agent_id,
                            "agent_name": lease.agent.name if lease.agent else None,
                            "expires_at": _iso(lease.expires_at),
                        }
                    )
            chosen = exclusive or (active_rows[0] if active_rows else None)
            if chosen is not None:
                active_lease = {
                    "id": chosen.id,
                    "agent_id": chosen.agent_id,
                    "agent_name": chosen.agent.name if chosen.agent else None,
                    "expires_at": _iso(chosen.expires_at),
                    "ttl_seconds": chosen.ttl_seconds,
                    "mode": chosen.mode or "EXCLUSIVE",
                    "priority": chosen.priority,
                    "capabilities": list(chosen.capabilities or []),
                    "intent": dict(chosen.intent or {}),
                    "is_break_glass": bool(chosen.is_break_glass),
                    "preemptible": bool(chosen.preemptible),
                }
            queue_length = (
                db.query(LeaseQueue)
                .filter(
                    LeaseQueue.published_server_id == row.id,
                    LeaseQueue.status == "WAITING",
                )
                .count()
            )
        metric = self._latest_metric(db, row.id) if db is not None else None
        return {
            "id": row.id,
            "profile_id": row.profile_id,
            "alias": row.alias,
            "description": row.description,
            "status": row.status,
            "connection_id": row.connection_id,
            "auto_start": row.auto_start,
            "last_error": row.last_error,
            "last_connected_at": _iso(row.last_connected_at),
            "created_at": _iso(row.created_at),
            "updated_at": _iso(row.updated_at),
            "profile": {
                "display_name": profile.display_name if profile else None,
                "hostname": profile.hostname if profile else None,
                "port": profile.port if profile else None,
                "username": profile.username if profile else None,
                "color": profile.color if profile else "teal",
                "server_class": getattr(profile, "server_class", None) if profile else None,
                "environment": getattr(profile, "environment", "dev") if profile else None,
                "tags": list(profile.tags or []) if profile else [],
                "bastion_profile_id": getattr(profile, "bastion_profile_id", None) if profile else None,
                "credential_expires_at": _iso(getattr(profile, "credential_expires_at", None)) if profile else None,
                "certificate_expires_at": _iso(getattr(profile, "certificate_expires_at", None)) if profile else None,
                "agent_forwarding": getattr(profile, "agent_forwarding", "disabled") if profile else "disabled",
            },
            "maintenance": bool(
                getattr(profile, "maintenance_mode", False)
                and (
                    getattr(profile, "maintenance_until", None) is None
                    or (_aware(getattr(profile, "maintenance_until", None)) or datetime.now(UTC))
                    > datetime.now(UTC)
                )
            )
            if profile
            else False,
            "maintenance_until": _iso(getattr(profile, "maintenance_until", None)) if profile else None,
            "maintenance_note": getattr(profile, "maintenance_note", None) if profile else None,
            "active_lease": active_lease,
            "shared_leases": shared_leases,
            "queue_length": int(queue_length),
            "metrics": (
                {
                    "cpu_percent": metric.cpu_percent,
                    "mem_percent": metric.mem_percent,
                    "disk_percent": metric.disk_percent,
                    "load_1": metric.load_1,
                    "ts": _iso(metric.ts),
                }
                if metric
                else None
            ),
        }

    def list(self) -> list[dict[str, Any]]:
        with session_scope() as db:
            rows = db.query(PublishedServer).order_by(PublishedServer.created_at.desc()).all()
            return [self.to_public(row, db) for row in rows]

    def list_available(self) -> list[dict[str, Any]]:
        return [item for item in self.list() if item["status"] in {"AVAILABLE", "LEASED"}]

    def get(self, published_id_or_alias: str) -> dict[str, Any]:
        with session_scope() as db:
            row = (
                db.query(PublishedServer)
                .filter(
                    (PublishedServer.id == published_id_or_alias)
                    | (PublishedServer.alias == published_id_or_alias)
                )
                .first()
            )
            if row is None:
                raise PublishedServerNotFoundError(
                    f"Published server not found: {published_id_or_alias}",
                    details={"server": published_id_or_alias},
                )
            return self.to_public(row, db)

    def _row(self, published_id: str, db) -> PublishedServer | None:
        return db.get(PublishedServer, published_id)

    # ------------------------------------------------------------------
    # Publishing
    # ------------------------------------------------------------------
    def publish(
        self,
        *,
        profile_id: str,
        alias: str | None = None,
        description: str | None = None,
        auto_start: bool = True,
        published_id: str | None = None,
        actor_name: str = "operator",
    ) -> dict[str, Any]:
        alias = (alias or "").strip()
        with session_scope() as db:
            profile = db.get(ServerProfile, profile_id)
            if profile is None:
                raise NotFoundError("Server profile not found", details={"profile_id": profile_id})
            if not alias:
                base = profile.display_name.lower()
                base = "".join(ch if ch.isalnum() else "-" for ch in base).strip("-") or "server"
                alias = base
                suffix = 1
                while db.query(PublishedServer).filter(PublishedServer.alias == alias).count():
                    suffix += 1
                    alias = f"{base}-{suffix}"
            if db.query(PublishedServer).filter(PublishedServer.alias == alias).count():
                raise ConflictError(f"A published server with alias '{alias}' already exists")
            row = PublishedServer(
                id=published_id or str(uuid4()),
                profile_id=profile_id,
                alias=alias[:80],
                description=description,
                status="CONNECTING",
                connection_id=str(uuid4()),
                auto_start=auto_start,
                created_by=actor_name,
            )
            db.add(row)
            db.flush()
            data = self.to_public(row, db)

        connection_profile = self.profiles.resolve_connection_profile(profile_id)
        self.runtime.create(
            connection_profile,
            kind="published",
            connection_id=data["connection_id"],
            auto_start=auto_start,
        )
        self.audit.emit(
            category="CONNECTION",
            level="INFO",
            action="server.published",
            message=f"Published '{alias}' for agent access",
            actor_type="OPERATOR",
            actor_name=actor_name,
            profile_id=profile_id,
            published_server_id=data["id"],
            connection_id=data["connection_id"],
            payload={"alias": alias},
        )
        self.broker.publish(EVENT["PUBLISHED"], {"action": "published", "server": data})
        self._check_address(profile_id)
        return data

    def unpublish(
        self, published_id: str, *, actor_name: str = "operator", reason: str = "unpublished"
    ) -> None:
        with session_scope() as db:
            row = db.get(PublishedServer, published_id)
            if row is None:
                raise PublishedServerNotFoundError("Published server not found")
            connection_id = row.connection_id
            alias = row.alias
            now = datetime.now(UTC)
            leases = (
                db.query(Lease)
                .filter(Lease.published_server_id == published_id, Lease.status == "ACTIVE")
                .all()
            )
            lease_ids = [lease.id for lease in leases]
            for lease in leases:
                lease.status = "REVOKED"
                lease.released_at = now
                lease.release_reason = reason
            db.delete(row)
        self.runtime.disconnect(connection_id, remove=True)
        self.audit.emit(
            category="CONNECTION",
            level="INFO",
            action="server.unpublished",
            message=f"Unpublished '{alias}'",
            actor_type="OPERATOR",
            actor_name=actor_name,
            published_server_id=published_id,
            connection_id=connection_id,
            payload={"revoked_leases": lease_ids, "reason": reason},
        )
        self.broker.publish(
            EVENT["PUBLISHED"],
            {"action": "unpublished", "server_id": published_id, "revoked_leases": lease_ids},
        )
        for lease_id in lease_ids:
            self.broker.publish(
                EVENT["LEASE"], {"action": "revoked", "lease_id": lease_id, "reason": reason}
            )

    def reconnect(self, published_id: str) -> dict[str, Any]:
        with session_scope() as db:
            row = db.get(PublishedServer, published_id)
            if row is None:
                raise PublishedServerNotFoundError("Published server not found")
            connection = self.runtime.get(row.connection_id)
            if connection is not None:
                connection.disconnect()
            connection_profile = self.profiles.resolve_connection_profile(row.profile_id)
            new_connection = self.runtime.create(
                connection_profile,
                kind="published",
                connection_id=row.connection_id,
                auto_start=True,
            )
            new_connection.start()
            row.status = "CONNECTING"
            row.last_error = None
            profile_id = row.profile_id
            db.flush()
            data = self.to_public(row, db)
        self._check_address(profile_id)
        return data

    def _check_address(self, profile_id: str) -> None:
        if self.fleet is None:
            return
        try:
            self.fleet.check_address(profile_id, actor="system")
        except Exception:
            logger.debug("Address check failed for %s", profile_id, exc_info=True)

    # ------------------------------------------------------------------
    # State mirroring
    # ------------------------------------------------------------------
    def _on_connection_state(self, connection: SSHConnection) -> None:
        if connection.kind != "published":
            return
        try:
            self.sync_connection_state(connection)
        except Exception:
            logger.exception("Failed to mirror published state for %s", connection.id)

    def sync_connection_state(self, connection: SSHConnection) -> None:
        with session_scope() as db:
            row = (
                db.query(PublishedServer)
                .filter(PublishedServer.connection_id == connection.id)
                .first()
            )
            if row is None:
                return
            active = (
                db.query(Lease)
                .filter(Lease.published_server_id == row.id, Lease.status == "ACTIVE")
                .count()
            )
            mapping = {
                "CONNECTING": "CONNECTING",
                "CONNECTED": "LEASED" if active else "AVAILABLE",
                "RECONNECTING": "RECONNECTING",
                "FAULT": "FAULT",
                "DISCONNECTED": "OFFLINE",
            }
            new_status = mapping.get(connection.state, "OFFLINE")
            changed = row.status != new_status
            row.status = new_status
            row.last_error = connection.error
            if connection.state == "CONNECTED" and connection.connected_at:
                row.last_connected_at = datetime.now(UTC)
            data = self.to_public(row, db)
            profile_id = row.profile_id
        details = getattr(connection, "error_details", None) or {}
        if connection.state == "FAULT" and details.get("presented") and self.fleet is not None:
            try:
                self.fleet.note_host_key_mismatch(profile_id, details)
            except Exception:
                logger.debug("Host key mismatch record failed", exc_info=True)
        if connection.state == "CONNECTED" and self.fleet is not None:
            try:
                client = getattr(connection, "client", None)
                transport = client.get_transport() if client is not None else None
                key = transport.get_remote_server_key() if transport else None
                if key is not None:
                    from servermind.ssh.connection import fingerprint as _fingerprint

                    self.fleet.record_host_key_for_profile(
                        profile_id,
                        _fingerprint(key),
                        key.get_name(),
                        actor="system",
                    )
            except Exception:
                logger.debug("Host key pin failed", exc_info=True)
        if changed:
            self.broker.publish(EVENT["PUBLISHED"], {"action": "state", "server": data})

    def refresh_status(self, published_id: str) -> None:
        with session_scope() as db:
            row = db.get(PublishedServer, published_id)
            if row is None:
                return
            connection = self.runtime.get(row.connection_id)
            if connection is None:
                row.status = "OFFLINE"
            else:
                active = (
                    db.query(Lease)
                    .filter(Lease.published_server_id == published_id, Lease.status == "ACTIVE")
                    .count()
                )
                if connection.state == "CONNECTED":
                    row.status = "LEASED" if active else "AVAILABLE"
                elif connection.state == "CONNECTING":
                    row.status = "CONNECTING"
                elif connection.state == "RECONNECTING":
                    row.status = "RECONNECTING"
                elif connection.state == "FAULT":
                    row.status = "FAULT"
                else:
                    row.status = "OFFLINE"
            data = self.to_public(row, db)
        self.broker.publish(EVENT["PUBLISHED"], {"action": "state", "server": data})

    def reconcile_startup(self) -> None:
        """Expire leases from the previous process and re-publish desired servers."""
        now = datetime.now(UTC)
        with session_scope() as db:
            leases = db.query(Lease).filter(Lease.status == "ACTIVE").all()
            for lease in leases:
                lease.status = "EXPIRED"
                lease.released_at = now
                lease.release_reason = "backend_restarted"
            rows = db.query(PublishedServer).all()
            for row in rows:
                row.status = "OFFLINE"
            auto_rows = [
                (row.id, row.profile_id, row.alias, row.connection_id)
                for row in rows
                if row.auto_start
            ]
        if leases:
            self.audit.emit(
                category="LEASE",
                level="WARNING",
                action="leases.expired_on_restart",
                message=f"Expired {len(leases)} active lease(s) after restart",
                actor_type="SYSTEM",
                payload={"lease_ids": [lease.id for lease in leases]},
            )
        if not self.settings.get("auto_start_published_servers", True):
            return
        for published_id, profile_id, alias, connection_id in auto_rows:
            try:
                connection_profile = self.profiles.resolve_connection_profile(profile_id)
                self.runtime.create(
                    connection_profile,
                    kind="published",
                    connection_id=connection_id,
                    auto_start=True,
                )
                self.audit.emit(
                    category="CONNECTION",
                    level="INFO",
                    action="server.autostart",
                    message=f"Reconnecting published server '{alias}' after restart",
                    actor_type="SYSTEM",
                    published_server_id=published_id,
                    connection_id=connection_id,
                )
            except Exception as exc:
                logger.warning("Could not auto-start %s: %s", alias, exc)
                with session_scope() as db:
                    row = db.get(PublishedServer, published_id)
                    if row:
                        row.status = "FAULT"
                        row.last_error = str(exc)

    def stats(self) -> dict[str, Any]:
        with session_scope() as db:
            total = db.query(PublishedServer).count()
            available = (
                db.query(PublishedServer).filter(PublishedServer.status == "AVAILABLE").count()
            )
            leased = db.query(PublishedServer).filter(PublishedServer.status == "LEASED").count()
            fault = db.query(PublishedServer).filter(PublishedServer.status == "FAULT").count()
            profiles = db.query(ServerProfile).count()
        return {
            "total": total,
            "available": available,
            "leased": leased,
            "fault": fault,
            "profiles": profiles,
        }
