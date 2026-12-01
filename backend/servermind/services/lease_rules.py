"""Pure lease scheduling rules: TTL classes, quotas, windows, and capabilities.

Keeping these rules free of database state makes them easy to test and lets the
lease service, MCP tools, and console share one interpretation of policy.
"""

from __future__ import annotations

import fnmatch
import re
from datetime import UTC, datetime, time, timedelta, timezone
from typing import Any

from servermind.core.errors import (
    LeaseCapabilityError,
    LeaseQuotaError,
    ValidationError,
)

LEASE_CAPABILITIES: tuple[str, ...] = (
    "commands",
    "files",
    "deploy",
    "terminal",
    "observe",
)

DEFAULT_CAPABILITIES: tuple[str, ...] = LEASE_CAPABILITIES
SHARED_READ_CAPABILITIES: tuple[str, ...] = ("files", "observe")

MUTATING_CAPABILITIES = {"commands", "deploy", "terminal"}

WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")

_TIME_RE = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)$")
_OFFSET_RE = re.compile(r"^([+-])(0\d|1\d|2[0-3]):([0-5]\d)$")


def _aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    return _aware(value).astimezone(UTC).isoformat()


def tzinfo_for(name: str | None) -> timezone | None:
    """Return a fixed-offset timezone; local time uses the host offset."""
    value = (name or "local").strip()
    if value.lower() in {"local", "system", ""}:
        return None
    if value.lower() == "utc":
        return UTC
    match = _OFFSET_RE.match(value)
    if not match:
        raise ValidationError(
            "timezone must be 'local', 'UTC', or a fixed offset like +02:00",
            details={"timezone": value},
        )
    sign, hours, minutes = match.groups()
    delta = timedelta(hours=int(hours), minutes=int(minutes))
    return timezone(-delta if sign == "-" else delta)


def _minutes(value: str) -> int:
    match = _TIME_RE.match(value)
    if not match:
        raise ValidationError("window times must be HH:MM", details={"value": value})
    return int(match.group(1)) * 60 + int(match.group(2))


def _matches(window: dict[str, Any], alias: str, server_class: str, now: datetime) -> bool:
    days = window.get("days") or list(WEEKDAYS)
    tz = tzinfo_for(window.get("timezone"))
    local = now.astimezone(tz) if tz is not None else now.astimezone()
    if WEEKDAYS[local.weekday()] not in days:
        return False
    servers = [str(item) for item in (window.get("servers") or []) if str(item)]
    if servers and not any(fnmatch.fnmatch(alias, pattern) for pattern in servers):
        return False
    classes = [str(item) for item in (window.get("classes") or []) if str(item)]
    if classes and server_class not in classes:
        return False
    start = _minutes(str(window.get("start") or "00:00"))
    end = _minutes(str(window.get("end") or "23:59"))
    minute = local.hour * 60 + local.minute
    if start == end:
        return True
    if start < end:
        return start <= minute < end
    # Overnight window, for example 22:00-06:00.
    return minute >= start or minute < end


def evaluate_schedule(
    settings: Any,
    *,
    alias: str,
    server_class: str,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Evaluate safe hours and blackout windows.

    The feature is disabled until the operator configures at least one window.
    """
    now = _aware(now) or datetime.now(UTC)
    safe = list(settings.get("lease_safe_windows", []) or [])
    blackout = list(settings.get("lease_blackout_windows", []) or [])
    matched_safe = [
        window.get("name") for window in safe if _matches(window, alias, server_class, now)
    ]
    matched_blackout = [
        window.get("name") for window in blackout if _matches(window, alias, server_class, now)
    ]
    safe_ok = True if not safe else bool(matched_safe)
    blackout_ok = not bool(matched_blackout)
    configured = bool(safe or blackout)
    return {
        "configured": configured,
        "safe_configured": bool(safe),
        "blackout_configured": bool(blackout),
        "allowed": safe_ok and blackout_ok,
        "within_safe_window": safe_ok,
        "in_blackout": bool(matched_blackout),
        "matched_safe": matched_safe,
        "matched_blackout": matched_blackout,
        "checked_at": now.isoformat(),
    }


def resolve_ttl(
    settings: Any,
    *,
    server_class: str,
    requested: int | None,
    mode: str = "EXCLUSIVE",
    break_glass: bool = False,
) -> dict[str, Any]:
    minimum = int(settings.get("lease_min_ttl_sec", 60))
    maximum = int(settings.get("lease_max_ttl_sec", 86400))
    default = int(settings.get("lease_default_ttl_sec", 900))
    source = "global"
    classes = settings.get("lease_ttl_classes", {}) or {}
    entry = classes.get(server_class)
    if isinstance(entry, dict):
        minimum = int(entry.get("min", minimum))
        default = int(entry.get("default", default))
        maximum = int(entry.get("max", maximum))
        source = f"class:{server_class}"
    if mode == "SHARED_READ":
        maximum = min(maximum, int(settings.get("lease_shared_read_max_ttl_sec", 21600)))
        source = f"{source}+shared_read"
    if break_glass:
        maximum = min(maximum, int(settings.get("lease_break_glass_max_ttl_sec", 3600)))
        source = f"{source}+break_glass"
    maximum = max(minimum, maximum)
    value = int(requested if requested is not None else default)
    clamped = max(minimum, min(maximum, value))
    return {
        "ttl_seconds": clamped,
        "default_ttl_sec": default,
        "min_ttl_sec": minimum,
        "max_ttl_sec": maximum,
        "server_class": server_class,
        "source": source,
        "clamped": clamped != value,
    }


def _quota_value(value: Any) -> int | None:
    try:
        number = int(value or 0)
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


def resolve_quota(settings: Any, agent: Any) -> dict[str, Any]:
    """Combine agent, role, and team quotas. Zero or blank means unlimited."""

    def pick(source: dict[str, Any] | None, key: str) -> int | None:
        if not isinstance(source, dict):
            return None
        return _quota_value(source.get(key))

    active_candidates: list[tuple[str, int]] = []
    queued_candidates: list[tuple[str, int]] = []

    def consider(label: str, source: dict[str, Any] | None) -> None:
        active = pick(source, "active")
        queued = pick(source, "queued")
        if active is not None:
            active_candidates.append((label, active))
        if queued is not None:
            queued_candidates.append((label, queued))

    consider(
        "default",
        {
            "active": settings.get("lease_quota_default_active", 0),
            "queued": settings.get("lease_quota_default_queued", 0),
        },
    )
    profile = getattr(agent, "profile", None) or "operator"
    consider(
        f"profile:{profile}",
        (settings.get("lease_quota_profiles", {}) or {}).get(profile),
    )
    team = getattr(agent, "team", None)
    if team:
        consider(
            f"team:{team}",
            (settings.get("lease_quota_teams", {}) or {}).get(team),
        )
    consider(
        "agent",
        {
            "active": getattr(agent, "max_active_leases", None),
            "queued": getattr(agent, "max_queued_leases", None),
        },
    )
    active_limit = min((value for _, value in active_candidates), default=None)
    queued_limit = min((value for _, value in queued_candidates), default=None)
    return {
        "max_active": active_limit,
        "max_queued": queued_limit,
        "active_sources": {label: value for label, value in active_candidates},
        "queued_sources": {label: value for label, value in queued_candidates},
        "unlimited": active_limit is None and queued_limit is None,
    }


def assert_quota(
    *,
    quota: dict[str, Any],
    active_count: int,
    queued_count: int,
    queueing: bool = False,
    break_glass: bool = False,
    ignore_break_glass: bool = True,
) -> None:
    if break_glass and ignore_break_glass:
        return
    limit = quota.get("max_queued") if queueing else quota.get("max_active")
    used = queued_count if queueing else active_count
    if limit is not None and used >= int(limit):
        kind = "queued lease" if queueing else "active lease"
        raise LeaseQuotaError(
            f"The {kind} quota for this agent is exhausted ({used}/{limit})",
            details={
                "kind": "queued" if queueing else "active",
                "used": used,
                "limit": limit,
                "sources": quota.get(
                    "queued_sources" if queueing else "active_sources", {}
                ),
                "remediation": "Release a lease or ask the operator for a higher quota.",
            },
        )


def allowed_capabilities(agent: Any) -> list[str]:
    scopes = set(getattr(agent, "scopes", []) or [])
    allowed: set[str] = set()
    if scopes & {"servers:read", "stats:read", "logs:read", "files:read"}:
        allowed.add("observe")
    if "commands:execute" in scopes:
        allowed.add("commands")
    if "files:read" in scopes or "files:upload" in scopes:
        allowed.add("files")
    if scopes & {"services:manage", "files:upload", "tunnels:manage"}:
        allowed.add("deploy")
    if "terminal:input" in scopes:
        allowed.add("terminal")
    return [name for name in LEASE_CAPABILITIES if name in allowed]


def normalize_capabilities(
    requested: list[str] | tuple[str, ...] | None,
    *,
    agent: Any,
    mode: str,
) -> list[str]:
    allowed = allowed_capabilities(agent)
    if mode == "SHARED_READ":
        allowed = [name for name in allowed if name in SHARED_READ_CAPABILITIES]
    if requested is None:
        return list(allowed)
    cleaned = [str(item).strip().lower() for item in requested if str(item).strip()]
    unknown = sorted(set(cleaned) - set(LEASE_CAPABILITIES))
    if unknown:
        raise ValidationError(
            f"Unknown lease capabilities: {', '.join(unknown)}",
            details={"capabilities": list(LEASE_CAPABILITIES)},
        )
    denied = sorted(set(cleaned) - set(allowed))
    if denied:
        raise LeaseCapabilityError(
            f"The agent cannot request lease capabilities: {', '.join(denied)}",
            details={"denied": denied, "allowed": allowed},
        )
    if mode == "SHARED_READ":
        denied = sorted(set(cleaned) - set(SHARED_READ_CAPABILITIES))
        if denied:
            raise LeaseCapabilityError(
                "Shared read-only leases can only observe and read files",
                details={"denied": denied, "allowed": list(SHARED_READ_CAPABILITIES)},
            )
    if not cleaned:
        cleaned = list(allowed)
    return [name for name in LEASE_CAPABILITIES if name in cleaned]


def normalize_intent(intent: dict[str, Any] | None) -> dict[str, Any]:
    if intent is None:
        return {}
    if not isinstance(intent, dict):
        raise ValidationError("intent must be an object")
    allowed = {"task", "ticket", "expected_duration_sec", "requester", "tags"}
    unknown = set(intent) - allowed
    if unknown:
        raise ValidationError(
            f"Unknown intent fields: {', '.join(sorted(unknown))}",
            details={"allowed": sorted(allowed)},
        )
    cleaned: dict[str, Any] = {}
    for key in ("task", "ticket", "requester"):
        if intent.get(key) is not None:
            cleaned[key] = str(intent[key]).strip()[:2000]
    if intent.get("tags") is not None:
        cleaned["tags"] = [str(tag).strip()[:40] for tag in intent.get("tags") or []][:20]
    if intent.get("expected_duration_sec") is not None:
        try:
            value = int(intent["expected_duration_sec"])
        except (TypeError, ValueError) as exc:
            raise ValidationError("expected_duration_sec must be a number") from exc
        cleaned["expected_duration_sec"] = max(0, min(value, 604800))
    return cleaned


def parse_timestamp(value: Any, *, field: str) -> datetime:
    if isinstance(value, datetime):
        parsed = value
    else:
        text = str(value or "").strip()
        if not text:
            raise ValidationError(f"{field} is required")
        try:
            parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValidationError(f"{field} must be an ISO-8601 timestamp") from exc
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def as_time(value: str) -> time:
    minutes = _minutes(value)
    return time(hour=minutes // 60, minute=minutes % 60)
