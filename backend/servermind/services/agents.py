"""Agent identity, API keys, and per-key rate limiting."""

from __future__ import annotations

import logging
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
from servermind.mcp.catalog import (
    ALL_SCOPES,
    DEFAULT_PROFILE,
    PROFILES,
    SCOPE_DESCRIPTIONS,
    TOOL_SPECS,
)

logger = logging.getLogger(__name__)

DEFAULT_SCOPES = list(PROFILES[DEFAULT_PROFILE].scopes)
APPROVAL_MODES = {"review", "auto"}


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
        # Wired by AppState after the tunnel service exists.
        self.tunnels: Any | None = None
        # Agent presence and usage counters are coalesced so every authenticated
        # request does not have to commit a write (SQLite serializes writers).
        self._usage_lock = threading.Lock()
        self._usage: dict[str, dict[str, Any]] = {}

    def _note_usage(self, agent_id: str, *, ip: str | None) -> None:
        with self._usage_lock:
            entry = self._usage.setdefault(
                agent_id, {"last_seen_at": None, "last_used_ip": ip, "requests": 0}
            )
            entry["last_seen_at"] = utcnow()
            entry["last_used_ip"] = ip
            entry["requests"] += 1

    def flush_usage(self) -> int:
        """Persist coalesced presence and usage counters."""
        with self._usage_lock:
            pending = self._usage
            self._usage = {}
        if not pending:
            return 0
        with session_scope() as db:
            for agent_id, entry in pending.items():
                agent = db.get(Agent, agent_id)
                if agent is None:
                    continue
                if entry.get("last_seen_at") is not None:
                    agent.last_seen_at = entry["last_seen_at"]
                if entry.get("last_used_ip") is not None:
                    agent.last_used_ip = entry["last_used_ip"]
                agent.request_count = int(agent.request_count or 0) + int(entry["requests"])
        return len(pending)

    def _stop_tunnels(self, agent_id: str) -> int:
        if self.tunnels is None:
            return 0
        try:
            return int(self.tunnels.stop_for_agent(agent_id))
        except Exception:
            logger.debug("Could not stop tunnels for agent %s", agent_id, exc_info=True)
            return 0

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
            "profile": agent.profile or DEFAULT_PROFILE,
            "approval_mode": agent.approval_mode or "review",
            "instructions": agent.instructions or "",
            "rate_limit_per_minute": agent.rate_limit_per_minute,
            "max_concurrent_calls": agent.max_concurrent_calls
            or int(self._setting_default("agent_concurrency_default", 4)),
            "max_output_bytes": agent.max_output_bytes,
            "tool_allowlist": list(agent.tool_allowlist or []),
            "argument_policies": dict(agent.argument_policies or {}),
            "team": agent.team or "",
            "max_active_leases": agent.max_active_leases,
            "max_queued_leases": agent.max_queued_leases,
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

    @staticmethod
    def _setting_default(key: str, fallback: Any) -> Any:
        try:
            from servermind.services.settings import get_settings_service

            return get_settings_service().get(key, fallback)
        except Exception:
            return fallback

    @staticmethod
    def _validate(
        *,
        scopes: list[str],
        profile: str,
        approval_mode: str,
        tool_allowlist: list[str],
        argument_policies: dict[str, Any],
    ) -> None:
        if profile not in PROFILES:
            raise ValidationError(f"Unknown agent profile: {profile}")
        unknown = set(scopes) - ALL_SCOPES
        if unknown:
            raise ValidationError(f"Unknown scopes: {', '.join(sorted(unknown))}")
        if approval_mode not in APPROVAL_MODES:
            raise ValidationError("approval_mode must be 'review' or 'auto'")
        unknown_tools = set(tool_allowlist) - set(TOOL_SPECS)
        if unknown_tools:
            raise ValidationError(
                f"Unknown tools in allowlist: {', '.join(sorted(unknown_tools))}"
            )
        if not isinstance(argument_policies, dict):
            raise ValidationError("argument_policies must be an object")

    def scope_reference(self) -> dict[str, Any]:
        return {
            "scopes": SCOPE_DESCRIPTIONS,
            "profiles": {
                name: {
                    "label": profile.label,
                    "description": profile.description,
                    "scopes": list(profile.scopes),
                }
                for name, profile in PROFILES.items()
            },
        }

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
        profile: str = DEFAULT_PROFILE,
        approval_mode: str = "review",
        instructions: str | None = None,
        rate_limit_per_minute: int | None = None,
        max_concurrent_calls: int | None = None,
        max_output_bytes: int | None = None,
        tool_allowlist: list[str] | None = None,
        argument_policies: dict[str, Any] | None = None,
        team: str | None = None,
        max_active_leases: int | None = None,
        max_queued_leases: int | None = None,
    ) -> dict[str, Any]:
        name = name.strip()
        if not name:
            raise ValidationError("Agent name is required")
        resolved_profile = profile if profile in PROFILES else DEFAULT_PROFILE
        scopes = list(scopes) if scopes is not None else list(PROFILES[resolved_profile].scopes)
        tool_allowlist = tool_allowlist or []
        argument_policies = argument_policies or {}
        self._validate(
            scopes=scopes,
            profile=resolved_profile,
            approval_mode=approval_mode,
            tool_allowlist=tool_allowlist,
            argument_policies=argument_policies,
        )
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
                profile=resolved_profile,
                approval_mode=approval_mode,
                instructions=instructions,
                rate_limit_per_minute=rate_limit_per_minute,
                max_concurrent_calls=max_concurrent_calls or 4,
                max_output_bytes=max_output_bytes,
                tool_allowlist=tool_allowlist,
                argument_policies=argument_policies,
                team=(team or "").strip()[:80] or None,
                max_active_leases=max_active_leases or None,
                max_queued_leases=max_queued_leases or None,
                expires_at=(utcnow() + timedelta(days=expires_in_days))
                if expires_in_days
                else None,
            )
            db.add(agent)
            db.flush()
            data = self.public(agent)
        data["api_key"] = raw_key
        return data

    def update(self, agent_id: str, fields: dict[str, Any]) -> dict[str, Any]:
        allowed = {
            "description",
            "scopes",
            "profile",
            "approval_mode",
            "instructions",
            "rate_limit_per_minute",
            "max_concurrent_calls",
            "max_output_bytes",
            "tool_allowlist",
            "argument_policies",
            "team",
            "max_active_leases",
            "max_queued_leases",
        }
        unknown = set(fields) - allowed
        if unknown:
            raise ValidationError(f"Unknown agent fields: {', '.join(sorted(unknown))}")
        with session_scope() as db:
            agent = db.get(Agent, agent_id)
            if agent is None:
                raise NotFoundError("Agent not found", details={"agent_id": agent_id})
            resolved_profile = fields.get("profile", agent.profile or DEFAULT_PROFILE)
            scopes = list(fields.get("scopes", agent.scopes or []))
            if "profile" in fields and "scopes" not in fields:
                scopes = list(PROFILES.get(resolved_profile, PROFILES[DEFAULT_PROFILE]).scopes)
            approval_mode = fields.get("approval_mode", agent.approval_mode or "review")
            tool_allowlist = list(fields.get("tool_allowlist", agent.tool_allowlist or []))
            argument_policies = dict(
                fields.get("argument_policies", agent.argument_policies or {})
            )
            self._validate(
                scopes=scopes,
                profile=resolved_profile,
                approval_mode=approval_mode,
                tool_allowlist=tool_allowlist,
                argument_policies=argument_policies,
            )
            agent.profile = resolved_profile
            agent.scopes = scopes
            agent.approval_mode = approval_mode
            agent.tool_allowlist = tool_allowlist
            agent.argument_policies = argument_policies
            for key in (
                "description",
                "instructions",
                "rate_limit_per_minute",
                "max_output_bytes",
                "max_active_leases",
                "max_queued_leases",
            ):
                if key in fields:
                    setattr(agent, key, fields[key])
            if "team" in fields:
                agent.team = (fields["team"] or "").strip()[:80] or None
            if "max_concurrent_calls" in fields:
                agent.max_concurrent_calls = fields["max_concurrent_calls"] or 4
            db.flush()
            return self.public(agent)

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
            db.flush()
            result = {"agent_id": agent_id, "revoked_leases": [lease.id for lease in leases]}
        self._stop_tunnels(agent_id)
        return result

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
            effective_limit = int(agent.rate_limit_per_minute or rate_limit)
            self.limiter.check(agent.id, effective_limit)
            now = utcnow()
            agent.last_seen_at = now
            agent.last_used_ip = ip
            agent.request_count += 1
            self._note_usage(agent.id, ip=ip)
            db.expunge(agent)
            return agent
