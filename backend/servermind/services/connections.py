"""Operator-managed connections (workflow sessions, terminal sessions, tests)."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from servermind.core.errors import NotFoundError, ValidationError
from servermind.core.events import EVENT, EventBroker
from servermind.services.audit import AuditService
from servermind.services.profiles import ProfileService
from servermind.ssh.connection import test_connection
from servermind.ssh.runtime import SSHRuntime

logger = logging.getLogger(__name__)


class ConnectionService:
    def __init__(
        self,
        *,
        runtime: SSHRuntime,
        profiles: ProfileService,
        broker: EventBroker,
        audit: AuditService,
        known_hosts_path,
    ) -> None:
        self.runtime = runtime
        self.profiles = profiles
        self.broker = broker
        self.audit = audit
        self.known_hosts_path = known_hosts_path

    def list(self) -> list[dict[str, Any]]:
        return self.runtime.list_public()

    def get(self, connection_id: str) -> dict[str, Any]:
        connection = self.runtime.get(connection_id)
        if connection is None:
            raise NotFoundError("Connection not found", details={"connection_id": connection_id})
        return connection.public()

    def create(
        self,
        *,
        profile_id: str,
        kind: str = "workflow",
        actor_name: str = "operator",
    ) -> dict[str, Any]:
        if kind not in {"workflow", "terminal", "operator"}:
            raise ValidationError("kind must be workflow, terminal, or operator")
        profile = self.profiles.resolve_connection_profile(profile_id)
        connection = self.runtime.create(profile, kind=kind, auto_start=True)
        self.audit.emit(
            category="CONNECTION",
            level="INFO",
            action="connection.created",
            message=f"Opened {kind} connection to '{profile.display_name}'",
            actor_type="OPERATOR",
            actor_name=actor_name,
            profile_id=profile_id,
            connection_id=connection.id,
        )
        self.broker.publish(
            EVENT["CONNECTION"], {"action": "created", "connection": connection.public()}
        )
        return connection.public()

    def disconnect(self, connection_id: str, *, actor_name: str = "operator") -> None:
        connection = self.runtime.get(connection_id)
        if connection is None:
            raise NotFoundError("Connection not found", details={"connection_id": connection_id})
        public = connection.public()
        self.runtime.disconnect(connection_id, remove=True)
        self.audit.emit(
            category="CONNECTION",
            level="INFO",
            action="connection.closed",
            message=f"Closed connection to '{public['display_name']}'",
            actor_type="OPERATOR",
            actor_name=actor_name,
            profile_id=public.get("profile_id"),
            connection_id=connection_id,
        )
        self.broker.publish(
            EVENT["CONNECTION"], {"action": "closed", "connection_id": connection_id}
        )

    def reconnect(self, connection_id: str) -> dict[str, Any]:
        connection = self.runtime.get(connection_id)
        if connection is None:
            raise NotFoundError("Connection not found", details={"connection_id": connection_id})
        connection.disconnect()
        connection.start()
        return connection.public()

    async def test(self, profile_id: str) -> dict[str, Any]:
        profile = self.profiles.resolve_connection_profile(profile_id)
        try:
            result = await asyncio.to_thread(test_connection, profile, self.known_hosts_path)
            self.audit.emit(
                category="CONNECTION",
                level="INFO",
                action="connection.tested",
                message=f"Connection test succeeded for '{profile.display_name}'",
                actor_type="OPERATOR",
                actor_name="operator",
                profile_id=profile_id,
                payload={"remote_version": result.get("remote_version")},
            )
            return {**result, "profile_id": profile_id}
        except Exception as exc:
            self.audit.emit(
                category="CONNECTION",
                level="ERROR",
                action="connection.test_failed",
                message=f"Connection test failed for '{profile.display_name}': {exc}",
                actor_type="OPERATOR",
                actor_name="operator",
                profile_id=profile_id,
            )
            raise
