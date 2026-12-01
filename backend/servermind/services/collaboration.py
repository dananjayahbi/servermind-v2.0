"""Collaboration: comments, handoffs, share links, on-call, reviews (COL-01..COL-10)."""

from __future__ import annotations

import hashlib
import secrets
import threading
from datetime import UTC, datetime, timedelta
from typing import Any

from servermind.core.errors import NotFoundError, ValidationError
from servermind.db.models import (
    ApprovalVote,
    AuditReview,
    CollaborationComment,
    HandoffNote,
    IncidentChannel,
    OnCallSchedule,
    Postmortem,
    PostmortemTemplate,
    ShareLink,
    TeamWorkspace,
)
from servermind.db.session import session_scope


def _aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _iso(value: datetime | None) -> str | None:
    aware = _aware(value)
    return aware.isoformat() if aware else None


class CollaborationService:
    def __init__(self, *, audit: Any | None = None, broker: Any | None = None, ai: Any | None = None) -> None:
        self.audit = audit
        self.broker = broker
        self.ai = ai
        self._presence: dict[str, dict[str, Any]] = {}
        self._presence_lock = threading.Lock()

    # ------------------------------------------------------------------
    # COL-01: comments
    # ------------------------------------------------------------------
    def list_comments(
        self, *, entity_type: str, entity_id: str, include_resolved: bool = True
    ) -> list[dict[str, Any]]:
        with session_scope() as db:
            query = db.query(CollaborationComment).filter(
                CollaborationComment.entity_type == entity_type,
                CollaborationComment.entity_id == entity_id,
            )
            if not include_resolved:
                query = query.filter(CollaborationComment.resolved.is_(False))
            rows = query.order_by(CollaborationComment.created_at.asc()).all()
            return [self._comment_public(row) for row in rows]

    def add_comment(self, data: dict[str, Any], *, author: str = "operator") -> dict[str, Any]:
        entity_type = str(data.get("entity_type") or "").strip()
        entity_id = str(data.get("entity_id") or "").strip()
        body = str(data.get("body") or "").strip()
        if not entity_type or not entity_id or not body:
            raise ValidationError("entity_type, entity_id, and body are required")
        with session_scope() as db:
            row = CollaborationComment(
                entity_type=entity_type[:32],
                entity_id=entity_id[:160],
                author_type=str(data.get("author_type") or "OPERATOR"),
                author_name=author[:120],
                body=body[:8000],
            )
            db.add(row)
            db.flush()
            result = self._comment_public(row)
        self._emit("collab.comment", result)
        return result

    def resolve_comment(self, comment_id: str) -> dict[str, Any]:
        with session_scope() as db:
            row = db.get(CollaborationComment, comment_id)
            if row is None:
                raise NotFoundError("Comment not found")
            row.resolved = not row.resolved
            db.flush()
            return self._comment_public(row)

    def delete_comment(self, comment_id: str) -> dict[str, Any]:
        with session_scope() as db:
            row = db.get(CollaborationComment, comment_id)
            if row is None:
                raise NotFoundError("Comment not found")
            db.delete(row)
        return {"deleted": True, "comment_id": comment_id}

    # ------------------------------------------------------------------
    # COL-02: handoff notes
    # ------------------------------------------------------------------
    def list_handoffs(self, *, status: str | None = None) -> list[dict[str, Any]]:
        with session_scope() as db:
            query = db.query(HandoffNote)
            if status:
                query = query.filter(HandoffNote.status == status.upper())
            rows = query.order_by(HandoffNote.created_at.desc()).limit(200).all()
            return [self._handoff_public(row) for row in rows]

    def create_handoff(self, data: dict[str, Any], *, author: str = "operator") -> dict[str, Any]:
        body = str(data.get("body") or "").strip()
        if not body:
            raise ValidationError("body is required")
        with session_scope() as db:
            row = HandoffNote(
                from_actor=str(data.get("from_actor") or author)[:120],
                to_actor=(str(data.get("to_actor")).strip()[:120] if data.get("to_actor") else None),
                scope_type=str(data.get("scope_type") or "plane")[:24],
                scope_id=(str(data.get("scope_id"))[:160] if data.get("scope_id") else None),
                body=body[:8000],
            )
            db.add(row)
            db.flush()
            result = self._handoff_public(row)
        self._emit("collab.handoff", result)
        return result

    def acknowledge_handoff(self, handoff_id: str, *, actor: str = "operator") -> dict[str, Any]:
        with session_scope() as db:
            row = db.get(HandoffNote, handoff_id)
            if row is None:
                raise NotFoundError("Handoff not found")
            row.status = "ACKNOWLEDGED"
            row.acknowledged_at = datetime.now(UTC)
            if not row.to_actor:
                row.to_actor = actor
            db.flush()
            return self._handoff_public(row)

    # ------------------------------------------------------------------
    # COL-03: presence
    # ------------------------------------------------------------------
    def heartbeat(self, data: dict[str, Any], *, actor: str = "operator") -> dict[str, Any]:
        now = datetime.now(UTC)
        with self._presence_lock:
            self._presence[actor] = {
                "actor": actor,
                "location": str(data.get("location") or "/dashboard")[:240],
                "cursor": data.get("cursor"),
                "last_seen": now.isoformat(),
            }
            return dict(self._presence[actor])

    def presence(self) -> list[dict[str, Any]]:
        cutoff = datetime.now(UTC) - timedelta(seconds=90)
        with self._presence_lock:
            for actor in list(self._presence):
                if datetime.fromisoformat(self._presence[actor]["last_seen"]) < cutoff:
                    self._presence.pop(actor, None)
            return sorted(self._presence.values(), key=lambda item: item["actor"])

    # ------------------------------------------------------------------
    # COL-04: scoped share links
    # ------------------------------------------------------------------
    def list_share_links(self) -> list[dict[str, Any]]:
        with session_scope() as db:
            rows = db.query(ShareLink).order_by(ShareLink.created_at.desc()).limit(200).all()
            return [self._share_public(row) for row in rows]

    def create_share_link(self, data: dict[str, Any], *, actor: str = "operator") -> dict[str, Any]:
        scope_type = str(data.get("scope_type") or "run").strip()
        scope_id = str(data.get("scope_id") or "").strip()
        if not scope_id:
            raise ValidationError("scope_id is required")
        ttl = max(60, min(int(data.get("ttl_seconds") or 86400), 604800))
        token = secrets.token_urlsafe(24)
        with session_scope() as db:
            row = ShareLink(
                token_hash=hashlib.sha256(token.encode()).hexdigest(),
                token_prefix=token[:8],
                scope_type=scope_type[:24],
                scope_id=scope_id[:160],
                permissions=[str(item) for item in (data.get("permissions") or ["read"])],
                expires_at=datetime.now(UTC) + timedelta(seconds=ttl),
                max_uses=max(0, int(data.get("max_uses") or 0)),
                created_by=actor,
            )
            db.add(row)
            db.flush()
            result = self._share_public(row, token=token)
        self._emit("collab.share", {k: v for k, v in result.items() if k != "token"})
        return result

    def resolve_share(self, token: str) -> dict[str, Any]:
        digest = hashlib.sha256(str(token or "").encode()).hexdigest()
        with session_scope() as db:
            row = db.query(ShareLink).filter(ShareLink.token_hash == digest).first()
            if row is None or row.revoked:
                raise NotFoundError("Share link not found")
            if _aware(row.expires_at) and _aware(row.expires_at) < datetime.now(UTC):
                raise ValidationError("Share link has expired")
            if row.max_uses and row.uses >= row.max_uses:
                raise ValidationError("Share link has reached its use limit")
            row.uses += 1
            db.flush()
            return self._share_public(row)

    def revoke_share(self, share_id: str) -> dict[str, Any]:
        with session_scope() as db:
            row = db.get(ShareLink, share_id)
            if row is None:
                raise NotFoundError("Share link not found")
            row.revoked = True
            db.flush()
            return self._share_public(row)

    # ------------------------------------------------------------------
    # COL-05: approval votes
    # ------------------------------------------------------------------
    def approval_votes(self, approval_id: str) -> dict[str, Any]:
        with session_scope() as db:
            rows = (
                db.query(ApprovalVote)
                .filter(ApprovalVote.approval_id == approval_id)
                .order_by(ApprovalVote.created_at.asc())
                .all()
            )
            return {
                "approval_id": approval_id,
                "votes": [
                    {
                        "id": row.id,
                        "voter": row.voter,
                        "decision": row.decision,
                        "note": row.note,
                        "created_at": _iso(row.created_at),
                    }
                    for row in rows
                ],
                "approvals": sum(1 for row in rows if row.decision == "APPROVE"),
                "rejections": sum(1 for row in rows if row.decision == "REJECT"),
            }

    # ------------------------------------------------------------------
    # COL-06: on-call
    # ------------------------------------------------------------------
    def list_schedules(self) -> list[dict[str, Any]]:
        with session_scope() as db:
            rows = db.query(OnCallSchedule).order_by(OnCallSchedule.name).all()
            return [self._schedule_public(row) for row in rows]

    def create_schedule(self, data: dict[str, Any], *, actor: str = "operator") -> dict[str, Any]:
        name = str(data.get("name") or "").strip()
        members = [str(item).strip() for item in (data.get("members") or []) if str(item).strip()]
        if not name or not members:
            raise ValidationError("name and at least one member are required")
        with session_scope() as db:
            if db.query(OnCallSchedule).filter(OnCallSchedule.name == name).first():
                raise ValidationError("A schedule with that name already exists")
            row = OnCallSchedule(
                name=name[:120],
                timezone=str(data.get("timezone") or "UTC")[:60],
                members=members,
                rotation_hours=max(1, min(int(data.get("rotation_hours") or 24), 720)),
                starts_at=datetime.now(UTC),
                escalation=list(data.get("escalation") or []),
                enabled=bool(data.get("enabled", True)),
            )
            db.add(row)
            db.flush()
            result = self._schedule_public(row)
        if self.audit:
            self.audit.emit(
                category="COLLAB",
                level="INFO",
                action="oncall.created",
                message=f"Created on-call schedule '{name}'",
                actor_type="OPERATOR",
                actor_name=actor,
            )
        return result

    def update_schedule(self, schedule_id: str, data: dict[str, Any]) -> dict[str, Any]:
        with session_scope() as db:
            row = db.get(OnCallSchedule, schedule_id)
            if row is None:
                raise NotFoundError("On-call schedule not found")
            if "members" in data:
                row.members = [str(item).strip() for item in data["members"] if str(item).strip()]
            if "rotation_hours" in data:
                row.rotation_hours = max(1, min(int(data["rotation_hours"]), 720))
            if "escalation" in data:
                row.escalation = list(data["escalation"])
            if "enabled" in data:
                row.enabled = bool(data["enabled"])
            db.flush()
            return self._schedule_public(row)

    def delete_schedule(self, schedule_id: str) -> dict[str, Any]:
        with session_scope() as db:
            row = db.get(OnCallSchedule, schedule_id)
            if row is None:
                raise NotFoundError("On-call schedule not found")
            db.delete(row)
        return {"deleted": True, "schedule_id": schedule_id}

    def current_on_call(self, schedule_id: str | None = None) -> list[dict[str, Any]]:
        schedules = self.list_schedules()
        if schedule_id:
            schedules = [item for item in schedules if item["id"] == schedule_id]
        now = datetime.now(UTC)
        results = []
        for schedule in schedules:
            if not schedule["enabled"] or not schedule["members"]:
                continue
            starts = datetime.fromisoformat(schedule["starts_at"])
            elapsed = max(0.0, (now - starts).total_seconds())
            index = int(elapsed // (schedule["rotation_hours"] * 3600)) % len(schedule["members"])
            results.append(
                {
                    "schedule_id": schedule["id"],
                    "name": schedule["name"],
                    "current": schedule["members"][index],
                    "next": schedule["members"][(index + 1) % len(schedule["members"])],
                    "escalation": schedule["escalation"],
                }
            )
        return results

    # ------------------------------------------------------------------
    # COL-07: incident channels
    # ------------------------------------------------------------------
    def list_incidents(self, *, status: str | None = None) -> list[dict[str, Any]]:
        with session_scope() as db:
            query = db.query(IncidentChannel)
            if status:
                query = query.filter(IncidentChannel.status == status.upper())
            rows = query.order_by(IncidentChannel.created_at.desc()).limit(200).all()
            return [self._incident_public(row) for row in rows]

    def create_incident(self, data: dict[str, Any], *, actor: str = "operator") -> dict[str, Any]:
        name = str(data.get("name") or "").strip()
        if not name:
            raise ValidationError("name is required")
        with session_scope() as db:
            row = IncidentChannel(
                name=name[:160],
                linked_type=(str(data.get("linked_type"))[:24] if data.get("linked_type") else None),
                linked_id=(str(data.get("linked_id"))[:160] if data.get("linked_id") else None),
                correlation_id=(str(data.get("correlation_id"))[:64] if data.get("correlation_id") else None),
                summary=(str(data.get("summary"))[:4000] if data.get("summary") else None),
            )
            db.add(row)
            db.flush()
            result = self._incident_public(row)
        self._emit("collab.incident", result)
        return result

    def close_incident(self, incident_id: str, *, note: str | None = None) -> dict[str, Any]:
        with session_scope() as db:
            row = db.get(IncidentChannel, incident_id)
            if row is None:
                raise NotFoundError("Incident channel not found")
            row.status = "CLOSED"
            row.closed_at = datetime.now(UTC)
            if note:
                row.summary = f"{row.summary or ''}\nClosed: {note}".strip()
            db.flush()
            return self._incident_public(row)

    # ------------------------------------------------------------------
    # COL-08: team workspaces
    # ------------------------------------------------------------------
    def list_teams(self) -> list[dict[str, Any]]:
        with session_scope() as db:
            rows = db.query(TeamWorkspace).order_by(TeamWorkspace.name).all()
            return [self._team_public(row) for row in rows]

    def create_team(self, data: dict[str, Any], *, actor: str = "operator") -> dict[str, Any]:
        name = str(data.get("name") or "").strip()
        if not name:
            raise ValidationError("name is required")
        with session_scope() as db:
            if db.query(TeamWorkspace).filter(TeamWorkspace.name == name).first():
                raise ValidationError("A team workspace with that name already exists")
            row = TeamWorkspace(
                name=name[:120],
                description=data.get("description"),
                workspace_id=data.get("workspace_id"),
                members=[str(item).strip() for item in (data.get("members") or []) if str(item).strip()],
                permissions=dict(data.get("permissions") or {}),
            )
            db.add(row)
            db.flush()
            return self._team_public(row)

    def update_team(self, team_id: str, data: dict[str, Any]) -> dict[str, Any]:
        with session_scope() as db:
            row = db.get(TeamWorkspace, team_id)
            if row is None:
                raise NotFoundError("Team workspace not found")
            if "members" in data:
                row.members = [str(item).strip() for item in data["members"] if str(item).strip()]
            if "permissions" in data:
                row.permissions = dict(data["permissions"])
            if "workspace_id" in data:
                row.workspace_id = data.get("workspace_id")
            if "enabled" in data:
                row.enabled = bool(data["enabled"])
            db.flush()
            return self._team_public(row)

    def delete_team(self, team_id: str) -> dict[str, Any]:
        with session_scope() as db:
            row = db.get(TeamWorkspace, team_id)
            if row is None:
                raise NotFoundError("Team workspace not found")
            db.delete(row)
        return {"deleted": True, "team_id": team_id}

    # ------------------------------------------------------------------
    # COL-09: audit review
    # ------------------------------------------------------------------
    def list_reviews(self) -> list[dict[str, Any]]:
        with session_scope() as db:
            rows = db.query(AuditReview).order_by(AuditReview.created_at.desc()).limit(100).all()
            return [self._review_public(row) for row in rows]

    def create_review(self, data: dict[str, Any], *, actor: str = "operator") -> dict[str, Any]:
        name = str(data.get("name") or "").strip()
        if not name:
            raise ValidationError("name is required")
        with session_scope() as db:
            row = AuditReview(
                name=name[:160],
                period_start=data.get("period_start"),
                period_end=data.get("period_end"),
                reviewer=data.get("reviewer"),
                notes=data.get("notes"),
                entry_ids=[str(item) for item in (data.get("entry_ids") or [])],
            )
            db.add(row)
            db.flush()
            return self._review_public(row)

    def sign_off_review(
        self, review_id: str, *, reviewer: str = "operator", notes: str | None = None
    ) -> dict[str, Any]:
        with session_scope() as db:
            row = db.get(AuditReview, review_id)
            if row is None:
                raise NotFoundError("Audit review not found")
            row.status = "SIGNED_OFF"
            row.reviewer = reviewer
            row.signed_off_at = datetime.now(UTC)
            if notes:
                row.notes = notes
            db.flush()
            result = self._review_public(row)
        if self.audit:
            self.audit.emit(
                category="AUDIT",
                level="WARNING",
                action="audit.review.signed_off",
                message=f"Audit review '{result['name']}' signed off",
                actor_type="OPERATOR",
                actor_name=reviewer,
                payload={"review_id": review_id},
            )
        return result

    # ------------------------------------------------------------------
    # COL-10: postmortems
    # ------------------------------------------------------------------
    def list_templates(self) -> list[dict[str, Any]]:
        with session_scope() as db:
            rows = db.query(PostmortemTemplate).order_by(PostmortemTemplate.name).all()
            return [self._template_public(row) for row in rows]

    def create_template(self, data: dict[str, Any]) -> dict[str, Any]:
        name = str(data.get("name") or "").strip()
        if not name:
            raise ValidationError("name is required")
        with session_scope() as db:
            row = PostmortemTemplate(
                name=name[:120],
                description=data.get("description"),
                sections=list(data.get("sections") or []),
            )
            db.add(row)
            db.flush()
            return self._template_public(row)

    def list_postmortems(self) -> list[dict[str, Any]]:
        with session_scope() as db:
            rows = db.query(Postmortem).order_by(Postmortem.created_at.desc()).limit(100).all()
            return [self._postmortem_public(row) for row in rows]

    def create_postmortem(self, data: dict[str, Any], *, actor: str = "operator") -> dict[str, Any]:
        title = str(data.get("title") or "").strip()
        if not title:
            raise ValidationError("title is required")
        content = str(data.get("content") or "")
        if not content and self.ai is not None:
            generated = self.ai.postmortem(
                correlation_id=data.get("correlation_id"),
                hours=int(data.get("hours") or 24),
            )
            content = generated["markdown"]
        with session_scope() as db:
            row = Postmortem(
                title=title[:200],
                template_id=data.get("template_id"),
                correlation_id=data.get("correlation_id"),
                content=content,
            )
            db.add(row)
            db.flush()
            return self._postmortem_public(row)

    def sign_off_postmortem(self, postmortem_id: str, *, actor: str = "operator") -> dict[str, Any]:
        with session_scope() as db:
            row = db.get(Postmortem, postmortem_id)
            if row is None:
                raise NotFoundError("Postmortem not found")
            row.status = "SIGNED_OFF"
            row.signed_off_by = actor
            row.signed_off_at = datetime.now(UTC)
            db.flush()
            return self._postmortem_public(row)

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    def _emit(self, event_type: str, payload: dict[str, Any]) -> None:
        if self.broker:
            self.broker.publish(event_type, payload)

    def _comment_public(self, row: CollaborationComment) -> dict[str, Any]:
        return {
            "id": row.id,
            "entity_type": row.entity_type,
            "entity_id": row.entity_id,
            "author_type": row.author_type,
            "author_name": row.author_name,
            "body": row.body,
            "resolved": row.resolved,
            "created_at": _iso(row.created_at),
        }

    def _handoff_public(self, row: HandoffNote) -> dict[str, Any]:
        return {
            "id": row.id,
            "from_actor": row.from_actor,
            "to_actor": row.to_actor,
            "scope_type": row.scope_type,
            "scope_id": row.scope_id,
            "body": row.body,
            "status": row.status,
            "acknowledged_at": _iso(row.acknowledged_at),
            "created_at": _iso(row.created_at),
        }

    def _share_public(self, row: ShareLink, *, token: str | None = None) -> dict[str, Any]:
        data = {
            "id": row.id,
            "token_prefix": row.token_prefix,
            "scope_type": row.scope_type,
            "scope_id": row.scope_id,
            "permissions": row.permissions or [],
            "expires_at": _iso(row.expires_at),
            "max_uses": row.max_uses,
            "uses": row.uses,
            "revoked": row.revoked,
            "created_by": row.created_by,
            "created_at": _iso(row.created_at),
        }
        if token:
            data["token"] = token
            data["url"] = f"/share?token={token}"
        return data

    def _schedule_public(self, row: OnCallSchedule) -> dict[str, Any]:
        return {
            "id": row.id,
            "name": row.name,
            "timezone": row.timezone,
            "members": row.members or [],
            "rotation_hours": row.rotation_hours,
            "starts_at": _iso(row.starts_at),
            "escalation": row.escalation or [],
            "enabled": row.enabled,
            "created_at": _iso(row.created_at),
        }

    def _incident_public(self, row: IncidentChannel) -> dict[str, Any]:
        return {
            "id": row.id,
            "name": row.name,
            "status": row.status,
            "linked_type": row.linked_type,
            "linked_id": row.linked_id,
            "correlation_id": row.correlation_id,
            "summary": row.summary,
            "closed_at": _iso(row.closed_at),
            "created_at": _iso(row.created_at),
        }

    def _team_public(self, row: TeamWorkspace) -> dict[str, Any]:
        return {
            "id": row.id,
            "name": row.name,
            "description": row.description,
            "workspace_id": row.workspace_id,
            "members": row.members or [],
            "permissions": row.permissions or {},
            "enabled": row.enabled,
            "created_at": _iso(row.created_at),
        }

    def _review_public(self, row: AuditReview) -> dict[str, Any]:
        return {
            "id": row.id,
            "name": row.name,
            "period_start": _iso(row.period_start),
            "period_end": _iso(row.period_end),
            "status": row.status,
            "reviewer": row.reviewer,
            "notes": row.notes,
            "entry_ids": row.entry_ids or [],
            "signed_off_at": _iso(row.signed_off_at),
            "created_at": _iso(row.created_at),
        }

    def _template_public(self, row: PostmortemTemplate) -> dict[str, Any]:
        return {
            "id": row.id,
            "name": row.name,
            "description": row.description,
            "sections": row.sections or [],
            "created_at": _iso(row.created_at),
        }

    def _postmortem_public(self, row: Postmortem) -> dict[str, Any]:
        return {
            "id": row.id,
            "title": row.title,
            "template_id": row.template_id,
            "correlation_id": row.correlation_id,
            "status": row.status,
            "content": row.content,
            "signed_off_by": row.signed_off_by,
            "signed_off_at": _iso(row.signed_off_at),
            "created_at": _iso(row.created_at),
        }
