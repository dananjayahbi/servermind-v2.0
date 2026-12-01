"""Agent identity, API keys, and per-key rate limiting."""

from __future__ import annotations

import threading
import time
from collections import deque
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy.orm import Session

from servermind.core.errors import (
    AgentKeyInvalidError,
    AgentRevokedError,
    ConflictError,
    NotFoundError,
    RateLimitError,
    ValidationError,
)
from servermind.core.security import (
    agent_key_prefix,
    generate_agent_key,
    hash_agent_key,
    utcnow,
    verify_agent_key,
)
from servermind.db.models import Agent, Lease
from servermind.db.session import session_scope

DEFAULT_SCOPES = [
    "servers:read",
    "access:request",
    "leases:claim",
    "leases:release",
    "commands:execute",
    "files:upload",
    "logs:read",
    "stats:read",
    "terminal:input",
]
ALL_SCOPES = set(DEFAULT_SCOPES)


class RateLimiter:
    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def check(self, key: str, limit_per_minute: int) -> None:
        now = time.monotonic()
        cutoff = now - 60
        with self._lock:
            bucket = self._hits.setdefault(key, deque())
            while bucket and bucket[0] < cutoff:
                bucket.popleft()
            if len(bucket) >= max(1, limit_per_minute):
                retry_after = max(1, int(60 - (now - bucket[0])))
                raise RateLimitError(
                    "Agent rate limit exceeded",
                    details={
                        "retry_after_seconds": retry_after,
                        "limit_per_minute": limit_per_minute,
                    },
                )
            bucket.append(now)


def _iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC).isoformat()


class AgentService:
    def __init__(self) -> None:
        self.limiter = RateLimiter()

    def public(
        self, agent: Agent, *, include_lease: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        data = {
            "id": agent.id,
            "name": agent.name,
            "description": agent.description,
            "key_prefix": agent.key_prefix,
            "status": agent.status,
            "scopes": agent.scopes or DEFAULT_SCOPES,
            "last_seen_at": _iso(agent.last_seen_at),
            "last_used_ip": agent.last_used_ip,
            "expires_at": _iso(agent.expires_at),
            "request_count": agent.request_count,
            "created_at": _iso(agent.created_at),
            "updated_at": _iso(agent.updated_at),
        }
        if include_lease is not None:
            data["active_lease"] = include_lease
        return data

    def list(self) -> list[dict[str, Any]]:
        with session_scope() as db:
            agents = db.query(Agent).order_by(Agent.created_at.desc()).all()
            active_leases = db.query(Lease).filter(Lease.status == "ACTIVE").all()
            by_agent: dict[str, Lease] = {lease.agent_id: lease for lease in active_leases}
            return [
                self.public(
                    agent,
                    include_lease=(
                        {
                            "id": by_agent[agent.id].id,
                            "published_server_id": by_agent[agent.id].published_server_id,
                            "expires_at": _iso(by_agent[agent.id].expires_at),
                        }
                        if agent.id in by_agent
                        else None
                    ),
                )
                for agent in agents
            ]

    def get(self, agent_id: str, db: Session | None = None) -> Agent:
        if db is not None:
            agent = db.get(Agent, agent_id)
        else:
            with session_scope() as session:
                agent = session.get(Agent, agent_id)
                if agent is not None:
                    session.expunge(agent)
        if agent is None:
            raise NotFoundError("Agent not found", details={"agent_id": agent_id})
        return agent

    def create(
        self,
        *,
        name: str,
        description: str | None = None,
        scopes: list[str] | None = None,
        expires_in_days: int | None = None,
    ) -> dict[str, Any]:
        name = name.strip()
        if not name:
            raise ValidationError("Agent name is required")
        scopes = scopes or DEFAULT_SCOPES
        unknown = set(scopes) - ALL_SCOPES
        if unknown:
            raise ValidationError(f"Unknown scopes: {', '.join(sorted(unknown))}")
        raw_key = generate_agent_key()
        with session_scope() as db:
            if db.query(Agent).filter(Agent.name == name).count():
                raise ConflictError(f"An agent named '{name}' already exists")
            agent = Agent(
                name=name[:80],
                description=description,
                key_prefix=agent_key_prefix(raw_key),
                key_hash=hash_agent_key(raw_key),
                scopes=scopes,
                expires_at=(utcnow() + timedelta(days=expires_in_days))
                if expires_in_days
                else None,
            )
            db.add(agent)
            db.flush()
            data = self.public(agent)
        data["api_key"] = raw_key
        return data

    def rotate(self, agent_id: str) -> dict[str, Any]:
        raw_key = generate_agent_key()
        with session_scope() as db:
            agent = db.get(Agent, agent_id)
            if agent is None:
                raise NotFoundError("Agent not found", details={"agent_id": agent_id})
            agent.key_prefix = agent_key_prefix(raw_key)
            agent.key_hash = hash_agent_key(raw_key)
            db.flush()
            data = self.public(agent)
        data["api_key"] = raw_key
        return data

    def revoke(self, agent_id: str) -> dict[str, Any]:
        from servermind.db.models import Lease

        with session_scope() as db:
            agent = db.get(Agent, agent_id)
            if agent is None:
                raise NotFoundError("Agent not found", details={"agent_id": agent_id})
            agent.status = "REVOKED"
            leases = (
                db.query(Lease).filter(Lease.agent_id == agent_id, Lease.status == "ACTIVE").all()
            )
            for lease in leases:
                lease.status = "REVOKED"
                lease.released_at = utcnow()
                lease.release_reason = "agent_revoked"
            return {"agent_id": agent_id, "revoked_leases": [lease.id for lease in leases]}

    def delete(self, agent_id: str) -> None:
        with session_scope() as db:
            agent = db.get(Agent, agent_id)
            if agent is None:
                raise NotFoundError("Agent not found", details={"agent_id": agent_id})
            if db.query(Lease).filter(Lease.agent_id == agent_id, Lease.status == "ACTIVE").count():
                raise ConflictError("Revoke the agent and release its leases first")
            db.delete(agent)

    def authenticate(
        self, raw_key: str | None, *, ip: str | None = None, rate_limit: int = 600
    ) -> Agent:
        if not raw_key or not raw_key.startswith("smk_"):
            raise AgentKeyInvalidError("A valid ServerMind agent key is required")
        prefix = agent_key_prefix(raw_key)
        with session_scope() as db:
            agent = db.query(Agent).filter(Agent.key_prefix == prefix).first()
            if agent is None or not verify_agent_key(raw_key, agent.key_hash):
                raise AgentKeyInvalidError("Invalid agent key")
            if agent.status != "ACTIVE":
                raise AgentRevokedError("This agent key has been revoked")
            if agent.expires_at and agent.expires_at.replace(tzinfo=UTC) < utcnow():
                raise AgentRevokedError("This agent key has expired")
            self.limiter.check(agent.id, rate_limit)
            agent.last_seen_at = utcnow()
            agent.last_used_ip = ip
            agent.request_count += 1
            db.flush()
            db.expunge(agent)
            return agent
