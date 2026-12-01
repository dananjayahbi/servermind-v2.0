"""Agent access requests. Agents may ask; only the operator may approve."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy.exc import IntegrityError

from servermind.core.errors import ConflictError, NotFoundError, ValidationError
from servermind.core.events import EVENT, EventBroker
from servermind.db.models import AccessRequest, Agent, ServerProfile
from servermind.db.session import session_scope
from servermind.services.audit import AuditService
from servermind.services.published import PublishedService


def _iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC).isoformat()


class AccessRequestService:
    def __init__(
        self, *, published: PublishedService, broker: EventBroker, audit: AuditService
    ) -> None:
        self.published = published
        self.broker = broker
        self.audit = audit

    def to_public(self, row: AccessRequest) -> dict[str, Any]:
        profile = row.profile
        agent = row.agent
        return {
            "id": row.id,
            "status": row.status,
            "agent_id": row.agent_id,
            "agent_name": agent.name if agent else None,
            "profile_id": row.profile_id,
            "profile_name": profile.display_name if profile else None,
            "hostname": profile.hostname if profile else None,
            "username": profile.username if profile else None,
            "reason": row.reason,
            "requested_ttl": row.requested_ttl,
            "created_at": _iso(row.created_at),
            "resolved_at": _iso(row.resolved_at),
            "resolved_by": row.resolved_by,
            "resolution_note": row.resolution_note,
            "published_server_id": row.published_server_id,
        }

    def list(
        self, *, status: str | None = None, agent_id: str | None = None
    ) -> list[dict[str, Any]]:
        with session_scope() as db:
            q = db.query(AccessRequest)
            if status:
                q = q.filter(AccessRequest.status == status.upper())
            if agent_id:
                q = q.filter(AccessRequest.agent_id == agent_id)
            rows = q.order_by(AccessRequest.created_at.desc()).limit(200).all()
            return [self.to_public(row) for row in rows]

    def request(
        self,
        agent: Agent,
        *,
        profile_id: str,
        reason: str = "",
        requested_ttl: int = 900,
    ) -> dict[str, Any]:
        if not reason.strip():
            raise ValidationError("A short reason is required so the operator can decide")
        with session_scope() as db:
            profile = db.get(ServerProfile, profile_id)
            if profile is None:
                raise NotFoundError("Server profile not found", details={"profile_id": profile_id})
            try:
                row = AccessRequest(
                    agent_id=agent.id,
                    profile_id=profile_id,
                    reason=reason.strip()[:2000],
                    requested_ttl=max(10, min(86400, int(requested_ttl))),
                )
                db.add(row)
                db.flush()
            except IntegrityError as exc:
                raise ConflictError("You already have a pending request for this profile") from exc
            data = self.to_public(row)
        self.audit.emit(
            category="ACCESS",
            level="INFO",
            action="access.requested",
            message=f"Agent '{agent.name}' requested access to '{data['profile_name']}'",
            actor_type="AGENT",
            actor_id=agent.id,
            actor_name=agent.name,
            agent_id=agent.id,
            profile_id=profile_id,
            payload={"reason": reason[:500], "requested_ttl": requested_ttl},
        )
        self.broker.publish(EVENT["ACCESS"], {"action": "requested", "request": data})
        return data

    def approve(
        self,
        request_id: str,
        *,
        actor_name: str = "operator",
        alias: str | None = None,
        note: str | None = None,
    ) -> dict[str, Any]:
        with session_scope() as db:
            row = db.get(AccessRequest, request_id)
            if row is None:
                raise NotFoundError("Access request not found", details={"request_id": request_id})
            if row.status != "PENDING":
                raise ConflictError(f"Request is already {row.status.lower()}")
            profile_id = row.profile_id
            agent_id = row.agent_id
            requested_ttl = row.requested_ttl
            agent_name = row.agent.name if row.agent else "agent"

        published = self.published.publish(
            profile_id=profile_id,
            alias=alias,
            description=f"Published for {agent_name}",
            auto_start=True,
            actor_name=actor_name,
        )
        with session_scope() as db:
            row = db.get(AccessRequest, request_id)
            row.status = "APPROVED"
            row.resolved_at = datetime.now(UTC)
            row.resolved_by = actor_name
            row.resolution_note = note
            row.published_server_id = published["id"]
            data = self.to_public(row)
        self.audit.emit(
            category="ACCESS",
            level="INFO",
            action="access.approved",
            message=f"Access approved for '{data['agent_name']}' on '{data['profile_name']}'",
            actor_type="OPERATOR",
            actor_name=actor_name,
            agent_id=agent_id,
            profile_id=profile_id,
            published_server_id=published["id"],
            payload={"request_id": request_id, "requested_ttl": requested_ttl},
        )
        self.broker.publish(EVENT["ACCESS"], {"action": "approved", "request": data})
        return data

    def reject(
        self,
        request_id: str,
        *,
        actor_name: str = "operator",
        note: str | None = None,
    ) -> dict[str, Any]:
        with session_scope() as db:
            row = db.get(AccessRequest, request_id)
            if row is None:
                raise NotFoundError("Access request not found", details={"request_id": request_id})
            if row.status != "PENDING":
                raise ConflictError(f"Request is already {row.status.lower()}")
            row.status = "REJECTED"
            row.resolved_at = datetime.now(UTC)
            row.resolved_by = actor_name
            row.resolution_note = note
            data = self.to_public(row)
        self.audit.emit(
            category="ACCESS",
            level="INFO",
            action="access.rejected",
            message=f"Access request rejected: {data['profile_name']}",
            actor_type="OPERATOR",
            actor_name=actor_name,
            agent_id=data["agent_id"],
            profile_id=data["profile_id"],
            payload={"request_id": request_id, "note": note},
        )
        self.broker.publish(EVENT["ACCESS"], {"action": "rejected", "request": data})
        return data

    def counts(self) -> dict[str, int]:
        with session_scope() as db:
            pending = db.query(AccessRequest).filter(AccessRequest.status == "PENDING").count()
            approved = db.query(AccessRequest).filter(AccessRequest.status == "APPROVED").count()
            rejected = db.query(AccessRequest).filter(AccessRequest.status == "REJECTED").count()
        return {"pending": pending, "approved": approved, "rejected": rejected}
