"""Human-in-the-loop approvals for risky agent actions."""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from typing import Any

from servermind.core.errors import (
    ApprovalExpiredError,
    ApprovalNotFoundError,
    ApprovalRejectedError,
    ApprovalRequiredError,
    ApprovalUsedError,
    ValidationError,
)
from servermind.core.events import EVENT, EventBroker
from servermind.db.models import Agent, ApprovalRequest, ApprovalVote
from servermind.db.session import session_scope
from servermind.services.audit import AuditService

logger = logging.getLogger(__name__)

DEFAULT_TTL_SECONDS = 900


def _iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC).isoformat()


class ApprovalService:
    def __init__(self, *, broker: EventBroker, audit: AuditService) -> None:
        self.broker = broker
        self.audit = audit

    def _public(self, row: ApprovalRequest) -> dict[str, Any]:
        return {
            "id": row.id,
            "agent_id": row.agent_id,
            "action": row.action,
            "summary": row.summary,
            "payload": row.payload or {},
            "status": row.status,
            "risk_level": row.risk_level,
            "risk_score": row.risk_score,
            "required_approvals": row.required_approvals,
            "expires_at": _iso(row.expires_at),
            "created_at": _iso(row.created_at),
            "resolved_at": _iso(row.resolved_at),
            "resolved_by": row.resolved_by,
            "resolution_note": row.resolution_note,
            "used_at": _iso(row.used_at),
        }

    def request(
        self,
        agent: Agent,
        *,
        action: str,
        summary: str,
        payload: dict[str, Any] | None = None,
        risk_level: str = "medium",
        risk_score: int = 0,
        required_approvals: int = 1,
        ttl_seconds: int = DEFAULT_TTL_SECONDS,
        auto_approve: bool = False,
        elicited: bool | None = None,
    ) -> dict[str, Any]:
        action = (action or "").strip()
        if not action:
            raise ValidationError("action is required")
        ttl = max(30, min(int(ttl_seconds), 86400))
        now = datetime.now(UTC)
        auto = auto_approve or (agent.approval_mode or "review").lower() == "auto" or "approvals:auto" in (
            agent.scopes or []
        )
        if elicited is True:
            status = "APPROVED"
            resolved_by = "mcp-client"
            resolution_note = "Approved by the MCP client user"
        elif elicited is False:
            status = "REJECTED"
            resolved_by = "mcp-client"
            resolution_note = "Rejected by the MCP client user"
        elif auto:
            status = "AUTO_APPROVED"
            resolved_by = "policy"
            resolution_note = "Auto-approved by agent policy"
        else:
            status = "PENDING"
            resolved_by = None
            resolution_note = None
        with session_scope() as db:
            row = ApprovalRequest(
                agent_id=agent.id,
                action=action[:80],
                summary=(summary or "")[:4000],
                payload=payload or {},
                status=status,
                risk_level=risk_level,
                risk_score=max(0, min(int(risk_score), 100)),
                required_approvals=max(1, min(int(required_approvals), 10)),
                expires_at=now + timedelta(seconds=ttl),
                resolved_at=now if status != "PENDING" else None,
                resolved_by=resolved_by,
                resolution_note=resolution_note,
            )
            db.add(row)
            db.flush()
            data = self._public(row)
        self.audit.emit(
            category="SECURITY",
            level="INFO" if status != "PENDING" else "WARNING",
            action="approval.requested",
            message=(
                f"Agent '{agent.name}' approval for '{action}' is {status.lower()}"
            ),
            actor_type="AGENT",
            actor_id=agent.id,
            actor_name=agent.name,
            agent_id=agent.id,
            payload={
                "approval_id": data["id"],
                "risk": risk_level,
                "status": status,
                "source": "mcp-client" if elicited is not None else "policy",
            },
        )
        self.broker.publish(EVENT["APPROVAL"], {"action": "requested", "approval": data})
        return data

    def get(self, approval_id: str, *, agent: Agent | None = None) -> dict[str, Any]:
        with session_scope() as db:
            row = db.get(ApprovalRequest, approval_id)
            if row is None or (agent is not None and row.agent_id != agent.id):
                raise ApprovalNotFoundError(
                    "Approval request not found", details={"approval_id": approval_id}
                )
            return self._public(row)

    def list(
        self, *, status: str | None = None, agent_id: str | None = None, limit: int = 100
    ) -> list[dict[str, Any]]:
        with session_scope() as db:
            q = db.query(ApprovalRequest)
            if status:
                q = q.filter(ApprovalRequest.status == status.upper())
            if agent_id:
                q = q.filter(ApprovalRequest.agent_id == agent_id)
            rows = q.order_by(ApprovalRequest.created_at.desc()).limit(max(1, min(limit, 500))).all()
            return [self._public(row) for row in rows]

    def resolve(
        self,
        approval_id: str,
        *,
        approved: bool,
        actor: str = "operator",
        note: str | None = None,
    ) -> dict[str, Any]:
        now = datetime.now(UTC)
        with session_scope() as db:
            row = db.get(ApprovalRequest, approval_id)
            if row is None:
                raise ApprovalNotFoundError(
                    "Approval request not found", details={"approval_id": approval_id}
                )
            if row.status != "PENDING":
                return self._public(row)
            if row.expires_at.replace(tzinfo=UTC) < now:
                row.status = "EXPIRED"
                row.resolved_at = now
                data = self._public(row)
            else:
                if approved and int(row.required_approvals or 1) > 1:
                    existing = (
                        db.query(ApprovalVote)
                        .filter(
                            ApprovalVote.approval_id == approval_id,
                            ApprovalVote.voter == actor,
                        )
                        .first()
                    )
                    if existing is None:
                        db.add(
                            ApprovalVote(
                                approval_id=approval_id,
                                voter=actor[:120],
                                decision="APPROVE",
                                note=(note or "")[:4000] or None,
                            )
                        )
                        db.flush()
                    votes = (
                        db.query(ApprovalVote)
                        .filter(
                            ApprovalVote.approval_id == approval_id,
                            ApprovalVote.decision == "APPROVE",
                        )
                        .count()
                    )
                    if votes < int(row.required_approvals):
                        row.resolution_note = (
                            f"{votes}/{row.required_approvals} approvals; waiting for quorum"
                        )
                        data = self._public(row)
                        self.broker.publish(
                            EVENT["APPROVAL"],
                            {"action": "vote", "approval": data, "votes": votes},
                        )
                        return data
                row.status = "APPROVED" if approved else "REJECTED"
                row.resolved_at = now
                row.resolved_by = actor
                row.resolution_note = (note or "")[:4000] or None
                data = self._public(row)
        self.audit.emit(
            category="SECURITY",
            level="INFO" if approved else "WARNING",
            action="approval.approved" if approved else "approval.rejected",
            message=f"Approval '{approval_id}' {data['status'].lower()} by {actor}",
            actor_type="OPERATOR",
            actor_name=actor,
            agent_id=data["agent_id"],
            payload={"approval_id": approval_id, "note": note},
        )
        self.broker.publish(EVENT["APPROVAL"], {"action": "resolved", "approval": data})
        return data

    def consume(
        self,
        agent: Agent,
        approval_id: str | None,
        *,
        action: str,
        expected: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if not approval_id:
            raise ApprovalNotFoundError("approval_id is required for this action")
        now = datetime.now(UTC)
        with session_scope() as db:
            row = db.get(ApprovalRequest, approval_id)
            if row is None or row.agent_id != agent.id:
                raise ApprovalNotFoundError(
                    "Approval request not found", details={"approval_id": approval_id}
                )
            if row.status == "REJECTED":
                raise ApprovalRejectedError(
                    "The operator rejected this approval request",
                    details={"approval_id": approval_id, "note": row.resolution_note},
                )
            if row.status == "USED" or row.used_at is not None:
                raise ApprovalUsedError("This approval was already used")
            if row.status == "PENDING":
                if row.expires_at.replace(tzinfo=UTC) < now:
                    row.status = "EXPIRED"
                    db.flush()
                    raise ApprovalExpiredError("The approval request expired")
                raise ApprovalRequiredError(
                    "The approval is still pending operator review",
                    details={"approval_id": approval_id, "status": "PENDING"},
                )
            if row.status not in {"APPROVED", "AUTO_APPROVED"}:
                raise ApprovalExpiredError(
                    f"Approval is not usable (status: {row.status})",
                    details={"approval_id": approval_id},
                )
            if row.expires_at.replace(tzinfo=UTC) < now:
                row.status = "EXPIRED"
                db.flush()
                raise ApprovalExpiredError("The approval request expired")
            if action and row.action != action:
                raise ApprovalRejectedError(
                    "This approval was issued for a different action",
                    details={"approval_id": approval_id, "approved_action": row.action},
                )
            payload = row.payload or {}
            for key, value in (expected or {}).items():
                if key in payload and payload.get(key) != value:
                    raise ApprovalRejectedError(
                        "This approval was issued for different arguments",
                        details={
                            "approval_id": approval_id,
                            "argument": key,
                            "remediation": "Request a fresh approval for the exact action.",
                        },
                    )
            row.status = "USED"
            row.used_at = now
            db.flush()
            data = self._public(row)
        self.audit.emit(
            category="SECURITY",
            level="INFO",
            action="approval.consumed",
            message=f"Approval '{approval_id}' consumed for '{action}'",
            actor_type="AGENT",
            actor_id=agent.id,
            actor_name=agent.name,
            agent_id=agent.id,
            payload={"approval_id": approval_id, "action": action},
        )
        return data

    def sweep_expired(self) -> int:
        now = datetime.now(UTC)
        with session_scope() as db:
            rows = (
                db.query(ApprovalRequest)
                .filter(
                    ApprovalRequest.status == "PENDING",
                    ApprovalRequest.expires_at < now,
                )
                .all()
            )
            for row in rows:
                row.status = "EXPIRED"
                row.resolved_at = now
            return len(rows)

    def counts(self) -> dict[str, int]:
        with session_scope() as db:
            result: dict[str, int] = {}
            for status in ("PENDING", "APPROVED", "AUTO_APPROVED", "REJECTED", "EXPIRED", "USED"):
                result[status.lower()] = (
                    db.query(ApprovalRequest).filter(ApprovalRequest.status == status).count()
                )
            return result
