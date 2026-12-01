"""Transactional domain-event outbox (DAT-02)."""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import time
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
from sqlalchemy import func

from servermind.core.errors import NotFoundError, ValidationError
from servermind.db.models import DomainEvent, EventSubscription, WebhookDelivery
from servermind.db.session import session_scope

logger = logging.getLogger(__name__)

PERSISTED_EVENTS = {
    "access.changed",
    "agent.changed",
    "config.changed",
    "deployment.changed",
    "federation.changed",
    "fleet.changed",
    "lease.changed",
    "lease.queue",
    "lease.reservation",
    "published.changed",
    "workflow.changed",
}


def _aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def sign_webhook(secret: str, body: bytes, timestamp: str) -> str:
    """HMAC-SHA256 over ``timestamp.body`` for replay-resistant delivery."""
    return hmac.new(
        secret.encode("utf-8"), f"{timestamp}.".encode("ascii") + body, hashlib.sha256
    ).hexdigest()


class EventStore:
    """Append-only outbox with at-least-once webhook delivery.

    Events are queued by the in-process broker and flushed in batches. The
    append path is the same table used by explicit ``append`` calls, so replay
    and delivery semantics are identical for both sources.
    """

    def __init__(
        self,
        *,
        box: Any | None = None,
        audit: Any | None = None,
        broker: Any | None = None,
        max_attempts: int = 8,
        delivery_timeout: int = 15,
    ) -> None:
        self.box = box
        self.audit = audit
        self.broker = broker
        self.max_attempts = max(1, max_attempts)
        self.delivery_timeout = max(3, delivery_timeout)

    # ------------------------------------------------------------------
    # Append and query
    # ------------------------------------------------------------------
    def append(
        self,
        event_type: str,
        payload: dict[str, Any],
        *,
        aggregate_type: str | None = None,
        aggregate_id: str | None = None,
        idempotency_key: str | None = None,
        correlation_id: str | None = None,
        db: Any | None = None,
    ) -> dict[str, Any] | None:
        event_type = str(event_type or "").strip()
        if not event_type:
            raise ValidationError("event_type is required")
        safe_payload = json.loads(json.dumps(payload or {}, default=str))
        row = DomainEvent(
            event_type=event_type,
            aggregate_type=aggregate_type,
            aggregate_id=aggregate_id,
            payload=safe_payload,
            idempotency_key=idempotency_key,
            correlation_id=correlation_id,
            status="PENDING",
            available_at=datetime.now(UTC),
        )
        if db is not None:
            db.add(row)
            db.flush()
            return self._public(row)
        try:
            with session_scope() as session:
                session.add(row)
                session.flush()
                return self._public(row)
        except Exception:
            if idempotency_key:
                with session_scope() as session:
                    existing = (
                        session.query(DomainEvent)
                        .filter(DomainEvent.idempotency_key == idempotency_key)
                        .first()
                    )
                    if existing is not None:
                        return self._public(existing)
            logger.debug("Could not append domain event %s", event_type, exc_info=True)
            return None

    def record_broker_event(self, event: Any) -> None:
        if getattr(event, "type", None) not in PERSISTED_EVENTS:
            return
        payload = getattr(event, "payload", {}) or {}
        aggregate_id = (
            payload.get("id")
            or payload.get("lease_id")
            or payload.get("agent_id")
            or payload.get("target_id")
            or payload.get("execution_id")
        )
        self.append(
            event.type,
            payload,
            aggregate_type=event.type.split(".", 1)[0],
            aggregate_id=str(aggregate_id) if aggregate_id else None,
            correlation_id=payload.get("correlation_id"),
        )

    def list_events(
        self,
        *,
        status: str | None = None,
        event_type: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        with session_scope() as db:
            query = db.query(DomainEvent)
            if status:
                query = query.filter(DomainEvent.status == status.upper())
            if event_type:
                query = query.filter(DomainEvent.event_type == event_type)
            rows = (
                query.order_by(DomainEvent.created_at.desc())
                .offset(max(0, offset))
                .limit(min(500, max(1, limit)))
                .all()
            )
            return [self._public(row) for row in rows]

    def get(self, event_id: str) -> dict[str, Any]:
        with session_scope() as db:
            row = db.get(DomainEvent, event_id)
            if row is None:
                raise NotFoundError("Event not found", details={"event_id": event_id})
            return self._public(row, full=True)

    def stats(self) -> dict[str, Any]:
        with session_scope() as db:
            rows = (
                db.query(DomainEvent.status, func.count(DomainEvent.id))
                .group_by(DomainEvent.status)
                .all()
            )
            status = {str(key): int(count) for key, count in rows}
            oldest = (
                db.query(func.min(DomainEvent.created_at))
                .filter(DomainEvent.status.in_(["PENDING", "FAILED"]))
                .scalar()
            )
            types = (
                db.query(DomainEvent.event_type, func.count(DomainEvent.id))
                .group_by(DomainEvent.event_type)
                .order_by(func.count(DomainEvent.id).desc())
                .limit(12)
                .all()
            )
            subscriptions = db.query(EventSubscription).count()
        return {
            "pending": status.get("PENDING", 0),
            "failed": status.get("FAILED", 0),
            "delivered": status.get("DELIVERED", 0),
            "dead": status.get("DEAD", 0),
            "total": sum(status.values()),
            "subscriptions": subscriptions,
            "oldest_pending_at": _aware(oldest).isoformat() if oldest else None,
            "top_types": [{"event_type": key, "count": count} for key, count in types],
        }

    # ------------------------------------------------------------------
    # Subscriptions
    # ------------------------------------------------------------------
    def list_subscriptions(self) -> list[dict[str, Any]]:
        with session_scope() as db:
            rows = db.query(EventSubscription).order_by(EventSubscription.name.asc()).all()
            return [self._subscription_public(row) for row in rows]

    def create_subscription(self, data: dict[str, Any]) -> dict[str, Any]:
        name = str(data.get("name") or "").strip()[:120]
        url = str(data.get("url") or "").strip()
        if not name:
            raise ValidationError("Subscription name is required")
        if not url.startswith(("http://", "https://")):
            raise ValidationError("Subscription URL must start with http:// or https://")
        event_types = [
            str(item).strip()
            for item in (data.get("event_types") or [])
            if str(item).strip()
        ]
        secret = str(data.get("secret") or "").strip()
        with session_scope() as db:
            if db.query(EventSubscription).filter(EventSubscription.name == name).first():
                raise ValidationError("A subscription with that name already exists")
            row = EventSubscription(
                name=name,
                url=url,
                event_types=sorted(set(event_types)),
                secret_enc=self.box.encrypt(secret) if self.box and secret else None,
                enabled=bool(data.get("enabled", True)),
            )
            db.add(row)
            db.flush()
            result = self._subscription_public(row)
        if self.audit:
            self.audit.emit(
                category="DATA",
                level="INFO",
                action="outbox.subscription.created",
                message=f"Created outbox subscription '{name}'",
                actor_type="OPERATOR",
                payload={"subscription_id": result["id"], "event_types": event_types},
            )
        return result

    def update_subscription(self, subscription_id: str, data: dict[str, Any]) -> dict[str, Any]:
        with session_scope() as db:
            row = db.get(EventSubscription, subscription_id)
            if row is None:
                raise NotFoundError("Subscription not found")
            if "name" in data:
                name = str(data.get("name") or "").strip()[:120]
                if not name:
                    raise ValidationError("Subscription name is required")
                row.name = name
            if "url" in data:
                url = str(data.get("url") or "").strip()
                if not url.startswith(("http://", "https://")):
                    raise ValidationError("Subscription URL must start with http:// or https://")
                row.url = url
            if "event_types" in data:
                row.event_types = sorted(
                    {
                        str(item).strip()
                        for item in (data.get("event_types") or [])
                        if str(item).strip()
                    }
                )
            if "enabled" in data:
                row.enabled = bool(data["enabled"])
            if "secret" in data and self.box:
                secret = str(data.get("secret") or "").strip()
                row.secret_enc = self.box.encrypt(secret) if secret else None
            db.flush()
            return self._subscription_public(row)

    def delete_subscription(self, subscription_id: str) -> dict[str, Any]:
        with session_scope() as db:
            row = db.get(EventSubscription, subscription_id)
            if row is None:
                raise NotFoundError("Subscription not found")
            db.delete(row)
        return {"deleted": True, "subscription_id": subscription_id}

    # ------------------------------------------------------------------
    # Delivery and replay
    # ------------------------------------------------------------------
    def dispatch_pending(self, *, limit: int = 50) -> dict[str, Any]:
        now = datetime.now(UTC)
        delivered = failed = skipped = 0
        with session_scope() as db:
            subscriptions = (
                db.query(EventSubscription).filter(EventSubscription.enabled.is_(True)).all()
            )
            events = (
                db.query(DomainEvent)
                .filter(
                    DomainEvent.status.in_(["PENDING", "FAILED"]),
                    DomainEvent.available_at <= now,
                )
                .order_by(DomainEvent.created_at.asc())
                .limit(min(200, max(1, limit)))
                .all()
            )
            targets = [self._subscription_target(row) for row in subscriptions]
            for event in events:
                matching = [
                    target
                    for target in targets
                    if not target["event_types"] or event.event_type in target["event_types"]
                ]
                if not matching:
                    event.status = "DELIVERED"
                    event.delivered_at = now
                    event.last_error = None
                    skipped += 1
                    continue
                errors: list[str] = []
                for target in matching:
                    outcome = self._deliver(target, event)
                    db.add(
                        WebhookDelivery(
                            event_id=event.id,
                            subscription_id=target.get("id"),
                            subscription_name=target.get("name"),
                            url=target.get("url") or "",
                            status="DELIVERED" if outcome.get("ok") else "FAILED",
                            attempt=event.attempts + 1,
                            response_status=outcome.get("response_status"),
                            duration_ms=int(outcome.get("duration_ms") or 0),
                            error=outcome.get("error"),
                        )
                    )
                    if not outcome.get("ok"):
                        errors.append(f"{target['name']}: {outcome.get('error')}")
                if errors:
                    event.attempts += 1
                    event.last_error = "; ".join(errors)[:2000]
                    if event.attempts >= self.max_attempts:
                        event.status = "DEAD"
                    else:
                        event.status = "FAILED"
                    event.available_at = now + timedelta(
                        seconds=min(3600, 15 * (2 ** min(event.attempts, 8)))
                    )
                    failed += 1
                else:
                    event.status = "DELIVERED"
                    event.delivered_at = now
                    event.last_error = None
                    delivered += 1
            stats = {"delivered": delivered, "failed": failed, "skipped": skipped}
        return stats

    def replay(
        self,
        *,
        event_ids: list[str] | None = None,
        status: str | None = None,
        event_type: str | None = None,
        limit: int = 200,
    ) -> dict[str, Any]:
        with session_scope() as db:
            query = db.query(DomainEvent)
            if event_ids:
                query = query.filter(DomainEvent.id.in_(event_ids))
            else:
                query = query.filter(
                    DomainEvent.status.in_(
                        ["DELIVERED", "FAILED", "DEAD"]
                        if not status
                        else [status.upper()]
                    )
                )
                if event_type:
                    query = query.filter(DomainEvent.event_type == event_type)
            rows = query.order_by(DomainEvent.created_at.asc()).limit(min(1000, limit)).all()
            for row in rows:
                row.status = "PENDING"
                row.attempts = 0
                row.available_at = datetime.now(UTC)
                row.delivered_at = None
                row.last_error = None
        if self.audit:
            self.audit.emit(
                category="DATA",
                level="INFO",
                action="outbox.replayed",
                message=f"Replayed {len(rows)} event(s)",
                actor_type="OPERATOR",
                payload={"count": len(rows)},
            )
        return {"replayed": len(rows)}

    def retry(self, event_id: str) -> dict[str, Any]:
        with session_scope() as db:
            row = db.get(DomainEvent, event_id)
            if row is None:
                raise NotFoundError("Event not found")
            row.status = "PENDING"
            row.attempts = 0
            row.available_at = datetime.now(UTC)
            row.delivered_at = None
            row.last_error = None
            db.flush()
            return self._public(row, full=True)

    def list_deliveries(
        self,
        *,
        event_id: str | None = None,
        status: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        with session_scope() as db:
            query = db.query(WebhookDelivery)
            if event_id:
                query = query.filter(WebhookDelivery.event_id == event_id)
            if status:
                query = query.filter(WebhookDelivery.status == status.upper())
            rows = (
                query.order_by(WebhookDelivery.created_at.desc())
                .limit(min(500, max(1, limit)))
                .all()
            )
            return [self._delivery_public(row) for row in rows]

    def replay_delivery(self, delivery_id: str) -> dict[str, Any]:
        with session_scope() as db:
            delivery = db.get(WebhookDelivery, delivery_id)
            if delivery is None:
                raise NotFoundError("Webhook delivery not found")
            event = db.get(DomainEvent, delivery.event_id)
            if event is None:
                raise NotFoundError("The event for this delivery no longer exists")
            event.status = "PENDING"
            event.attempts = 0
            event.available_at = datetime.now(UTC)
            event.delivered_at = None
            event.last_error = None
            db.flush()
            return self._public(event, full=True)

    def prune(self, days: int = 30) -> int:
        cutoff = datetime.now(UTC) - timedelta(days=max(1, days))
        with session_scope() as db:
            return int(
                db.query(DomainEvent)
                .filter(
                    DomainEvent.created_at < cutoff,
                    DomainEvent.status.in_(["DELIVERED", "DEAD"]),
                )
                .delete(synchronize_session=False)
            )

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------
    def _deliver(self, target: dict[str, Any], event: DomainEvent) -> dict[str, Any]:
        body = json.dumps(
            {
                "id": event.id,
                "event_type": event.event_type,
                "aggregate_type": event.aggregate_type,
                "aggregate_id": event.aggregate_id,
                "payload": event.payload,
                "created_at": (_aware(event.created_at) or datetime.now(UTC)).isoformat(),
            },
            separators=(",", ":"),
            default=str,
        ).encode("utf-8")
        timestamp = str(int(time.time()))
        headers = {
            "Content-Type": "application/json",
            "User-Agent": "ServerMind-Outbox/2.0",
            "X-ServerMind-Event": event.event_type,
            "X-ServerMind-Delivery": event.id,
            "X-ServerMind-Timestamp": timestamp,
        }
        if target.get("secret"):
            digest = sign_webhook(target["secret"], body, timestamp)
            headers["X-ServerMind-Signature"] = f"sha256={digest}"
        started = time.monotonic()
        try:
            with httpx.Client(timeout=self.delivery_timeout, follow_redirects=False) as client:
                response = client.post(target["url"], content=body, headers=headers)
                duration = int((time.monotonic() - started) * 1000)
                response.raise_for_status()
                return {
                    "ok": True,
                    "error": None,
                    "response_status": response.status_code,
                    "duration_ms": duration,
                }
        except Exception as exc:
            logger.info("Outbox delivery to %s failed: %s", target["name"], exc)
            return {
                "ok": False,
                "error": str(exc),
                "response_status": getattr(getattr(exc, "response", None), "status_code", None),
                "duration_ms": int((time.monotonic() - started) * 1000),
            }

    def _subscription_target(self, row: EventSubscription) -> dict[str, Any]:
        return {
            "id": row.id,
            "name": row.name,
            "url": row.url,
            "event_types": row.event_types or [],
            "secret": self.box.decrypt(row.secret_enc) if self.box else None,
        }

    def _subscription_public(self, row: EventSubscription) -> dict[str, Any]:
        return {
            "id": row.id,
            "name": row.name,
            "url": row.url,
            "event_types": row.event_types or [],
            "has_secret": bool(row.secret_enc),
            "enabled": row.enabled,
            "last_delivery_at": _aware(row.last_delivery_at).isoformat()
            if row.last_delivery_at
            else None,
            "last_status": row.last_status,
            "last_error": row.last_error,
            "created_at": _aware(row.created_at).isoformat() if row.created_at else None,
        }

    def _delivery_public(self, row: WebhookDelivery) -> dict[str, Any]:
        return {
            "id": row.id,
            "event_id": row.event_id,
            "subscription_id": row.subscription_id,
            "subscription_name": row.subscription_name,
            "url": row.url,
            "status": row.status,
            "attempt": row.attempt,
            "response_status": row.response_status,
            "duration_ms": row.duration_ms,
            "error": row.error,
            "created_at": _aware(row.created_at).isoformat() if row.created_at else None,
        }

    def _public(self, row: DomainEvent, *, full: bool = False) -> dict[str, Any]:
        data = {
            "id": row.id,
            "event_type": row.event_type,
            "aggregate_type": row.aggregate_type,
            "aggregate_id": row.aggregate_id,
            "status": row.status,
            "attempts": row.attempts,
            "available_at": _aware(row.available_at).isoformat()
            if row.available_at
            else None,
            "delivered_at": _aware(row.delivered_at).isoformat()
            if row.delivered_at
            else None,
            "last_error": row.last_error,
            "correlation_id": row.correlation_id,
            "created_at": _aware(row.created_at).isoformat() if row.created_at else None,
        }
        if full:
            data["payload"] = row.payload or {}
            data["idempotency_key"] = row.idempotency_key
        return data


def hook_broker(broker: Any, store: EventStore) -> None:
    """Attach the outbox sink to the in-process broker when supported."""
    setter = getattr(broker, "set_persister", None)
    if callable(setter):
        setter(store.record_broker_event)
