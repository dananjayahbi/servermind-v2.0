"""Persisted application settings with validation and defaults."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from servermind.core.errors import ValidationError
from servermind.db.models import AppSetting
from servermind.db.session import session_scope

DEFAULT_SETTINGS: dict[str, Any] = {
    "default_command_timeout_sec": 300,
    "max_output_bytes": 4 * 1024 * 1024,
    "log_buffer_size": 5000,
    "log_retention_days": 30,
    "audit_to_file": True,
    "lease_default_ttl_sec": 900,
    "lease_min_ttl_sec": 60,
    "lease_max_ttl_sec": 86400,
    "lease_grace_sec": 30,
    "lease_dead_agent_sec": 300,
    "lease_queue_enabled": True,
    "lease_queue_default_priority": 50,
    "lease_queue_wait_ttl_sec": 3600,
    "lease_queue_estimate_sec": 900,
    "lease_fair_share_enabled": True,
    "lease_fair_share_window_sec": 86400,
    "lease_preemption_enabled": True,
    "lease_reservation_lead_sec": 120,
    "lease_max_reservation_days": 30,
    "lease_shared_read_max_ttl_sec": 21600,
    "lease_break_glass_max_ttl_sec": 3600,
    "lease_break_glass_requires_approval": False,
    "lease_break_glass_ignores_quota": True,
    "lease_ttl_classes": {},
    "lease_quota_default_active": 0,
    "lease_quota_default_queued": 0,
    "lease_quota_profiles": {},
    "lease_quota_teams": {},
    "lease_safe_windows": [],
    "lease_blackout_windows": [],
    "lease_analytics_window_days": 30,
    "agent_rate_limit_per_minute": 600,
    "metrics_retention_days": 7,
    "workflow_retention_days": 30,
    "artifact_retention_days": 30,
    "allow_agent_local_upload": True,
    "agent_upload_roots": [
        str(Path.home()),
        str(Path(tempfile.gettempdir())),
    ],
    "auto_start_published_servers": True,
    "theme": "light",
    "mcp_enabled": True,
    "keepalive_transport_sec": 30,
    "keepalive_app_sec": 60,
    "max_parallel_workflows": 8,
    "max_parallel_workflows_per_workflow": 4,
    "approval_risk_threshold": 60,
    "approval_ttl_sec": 900,
    "agent_concurrency_default": 4,
    "agent_output_default_bytes": 1_000_000,
    "agent_max_tunnels_per_agent": 4,
    "agent_tunnel_allowed_ports": [],
    "agent_command_deny_patterns": [],
    "service_allowlist": [],
    "service_use_sudo": True,
    "mcp_idempotency_ttl_sec": 86400,
    "file_read_max_bytes": 262144,
}

_NUMERIC_BOUNDS: dict[str, tuple[int, int]] = {
    "default_command_timeout_sec": (1, 86400),
    "max_output_bytes": (1024, 256 * 1024 * 1024),
    "log_buffer_size": (100, 100000),
    "log_retention_days": (1, 3650),
    "lease_default_ttl_sec": (30, 86400),
    "lease_min_ttl_sec": (10, 3600),
    "lease_max_ttl_sec": (60, 604800),
    "lease_grace_sec": (0, 900),
    "lease_dead_agent_sec": (0, 86400),
    "lease_queue_default_priority": (0, 100),
    "lease_queue_wait_ttl_sec": (60, 604800),
    "lease_queue_estimate_sec": (30, 86400),
    "lease_fair_share_window_sec": (60, 604800),
    "lease_reservation_lead_sec": (0, 86400),
    "lease_max_reservation_days": (1, 365),
    "lease_shared_read_max_ttl_sec": (60, 604800),
    "lease_break_glass_max_ttl_sec": (60, 86400),
    "lease_quota_default_active": (0, 10000),
    "lease_quota_default_queued": (0, 10000),
    "lease_analytics_window_days": (1, 365),
    "agent_rate_limit_per_minute": (10, 100000),
    "metrics_retention_days": (1, 365),
    "workflow_retention_days": (1, 3650),
    "artifact_retention_days": (1, 3650),
    "keepalive_transport_sec": (5, 3600),
    "keepalive_app_sec": (5, 3600),
    "max_parallel_workflows": (1, 64),
    "max_parallel_workflows_per_workflow": (1, 16),
    "approval_risk_threshold": (0, 100),
    "approval_ttl_sec": (30, 86400),
    "agent_concurrency_default": (1, 64),
    "agent_output_default_bytes": (1024, 256 * 1024 * 1024),
    "agent_max_tunnels_per_agent": (0, 64),
    "mcp_idempotency_ttl_sec": (60, 604800),
    "file_read_max_bytes": (1024, 16 * 1024 * 1024),
}

_SENSITIVE_KEYS: set[str] = set()

_WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
_TIME_RE = __import__("re").compile(r"^([01]?\d|2[0-3]):([0-5]\d)$")


def _validate_windows(key: str, value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        raise ValidationError(f"{key} must be a list")
    cleaned: list[dict[str, Any]] = []
    for index, item in enumerate(value):
        if not isinstance(item, dict):
            raise ValidationError(f"{key}[{index}] must be an object")
        start = str(item.get("start") or "").strip()
        end = str(item.get("end") or "").strip()
        if not _TIME_RE.match(start) or not _TIME_RE.match(end):
            raise ValidationError(f"{key}[{index}] start and end must be HH:MM")
        days = [str(day).lower()[:3] for day in (item.get("days") or _WEEKDAYS)]
        if not days or any(day not in _WEEKDAYS for day in days):
            raise ValidationError(f"{key}[{index}] days must be mon..sun")
        timezone_name = str(item.get("timezone") or "local").strip()
        if timezone_name.lower() not in {"local", "system", "utc"} and not __import__("re").match(
            r"^[+-](0\d|1\d|2[0-3]):[0-5]\d$", timezone_name
        ):
            raise ValidationError(
                f"{key}[{index}] timezone must be 'local', 'UTC', or an offset like +02:00"
            )
        servers = [str(entry).strip() for entry in (item.get("servers") or []) if str(entry).strip()]
        classes = [str(entry).strip() for entry in (item.get("classes") or []) if str(entry).strip()]
        cleaned.append(
            {
                "name": str(item.get("name") or f"window-{index + 1}")[:80],
                "days": sorted(set(days), key=_WEEKDAYS.index),
                "start": start,
                "end": end,
                "timezone": timezone_name,
                "servers": servers,
                "classes": classes,
            }
        )
    return cleaned


def _validate_ttl_classes(value: Any) -> dict[str, dict[str, int]]:
    if not isinstance(value, dict):
        raise ValidationError("lease_ttl_classes must be an object")
    cleaned: dict[str, dict[str, int]] = {}
    for raw_name, entry in value.items():
        name = str(raw_name).strip()[:32]
        if not name:
            continue
        if not isinstance(entry, dict):
            raise ValidationError(f"lease_ttl_classes.{name} must be an object")
        try:
            minimum = int(entry.get("min", DEFAULT_SETTINGS["lease_min_ttl_sec"]))
            default = int(entry.get("default", DEFAULT_SETTINGS["lease_default_ttl_sec"]))
            maximum = int(entry.get("max", DEFAULT_SETTINGS["lease_max_ttl_sec"]))
        except (TypeError, ValueError) as exc:
            raise ValidationError(f"lease_ttl_classes.{name} values must be numbers") from exc
        if not (1 <= minimum <= default <= maximum <= 604800):
            raise ValidationError(
                f"lease_ttl_classes.{name} must satisfy 1 <= min <= default <= max <= 604800"
            )
        cleaned[name] = {"min": minimum, "default": default, "max": maximum}
    return cleaned


def _validate_quota_map(key: str, value: Any) -> dict[str, dict[str, int]]:
    if not isinstance(value, dict):
        raise ValidationError(f"{key} must be an object")
    cleaned: dict[str, dict[str, int]] = {}
    for raw_name, entry in value.items():
        name = str(raw_name).strip()[:80]
        if not name:
            continue
        if not isinstance(entry, dict):
            raise ValidationError(f"{key}.{name} must be an object")
        try:
            active = max(0, int(entry.get("active", 0)))
            queued = max(0, int(entry.get("queued", 0)))
        except (TypeError, ValueError) as exc:
            raise ValidationError(f"{key}.{name} values must be numbers") from exc
        cleaned[name] = {"active": active, "queued": queued}
    return cleaned


def ensure_default_settings() -> None:
    with session_scope() as db:
        existing = {row.key for row in db.query(AppSetting).all()}
        for key, value in DEFAULT_SETTINGS.items():
            if key not in existing:
                db.add(AppSetting(key=key, value=value))


def _row_value(row: AppSetting) -> Any:
    return row.value


class SettingsService:
    def __init__(
        self,
        broker: Any | None = None,
        audit: Any | None = None,
        *,
        data_root: Path | None = None,
    ) -> None:
        self.broker = broker
        self.audit = audit
        self.data_root = data_root or Path(os.environ.get("SERVERMIND_HOME", str(Path.home())))

    def get_all(self, db: Session | None = None) -> dict[str, Any]:
        if db is not None:
            values = dict(DEFAULT_SETTINGS)
            for row in db.query(AppSetting).all():
                values[row.key] = _row_value(row)
            return values
        with session_scope() as session:
            values = dict(DEFAULT_SETTINGS)
            for row in session.query(AppSetting).all():
                values[row.key] = _row_value(row)
            return values

    def get(self, key: str, default: Any = None) -> Any:
        return self.get_all().get(key, default)

    def public(self) -> dict[str, Any]:
        return self.get_all()

    def update(self, updates: dict[str, Any], *, actor: str = "operator") -> dict[str, Any]:
        cleaned: dict[str, Any] = {}
        for key, value in updates.items():
            if key not in DEFAULT_SETTINGS:
                raise ValidationError(f"Unknown setting: {key}", details={"key": key})
            if key in _NUMERIC_BOUNDS:
                try:
                    number = int(value)
                except (TypeError, ValueError) as exc:
                    raise ValidationError(f"{key} must be a number") from exc
                low, high = _NUMERIC_BOUNDS[key]
                if not (low <= number <= high):
                    raise ValidationError(
                        f"{key} must be between {low} and {high}",
                        details={"key": key, "min": low, "max": high},
                    )
                value = number
            if key == "agent_upload_roots":
                if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
                    raise ValidationError("agent_upload_roots must be a list of paths")
                value = [str(Path(v).expanduser()) for v in value if v.strip()]
            if key == "agent_tunnel_allowed_ports":
                if not isinstance(value, list):
                    raise ValidationError("agent_tunnel_allowed_ports must be a list")
                ports: list[int] = []
                for item in value:
                    try:
                        port = int(item)
                    except (TypeError, ValueError) as exc:
                        raise ValidationError("Tunnel ports must be numbers") from exc
                    if not 1 <= port <= 65535:
                        raise ValidationError("Tunnel ports must be between 1 and 65535")
                    ports.append(port)
                value = sorted(set(ports))
            if key in {"agent_command_deny_patterns", "service_allowlist"}:
                if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
                    raise ValidationError(f"{key} must be a list of strings")
                value = [item.strip() for item in value if item.strip()]
            if key == "service_use_sudo" and not isinstance(value, bool):
                raise ValidationError("service_use_sudo must be a boolean")
            if key in {
                "lease_queue_enabled",
                "lease_fair_share_enabled",
                "lease_preemption_enabled",
                "lease_break_glass_requires_approval",
                "lease_break_glass_ignores_quota",
            } and not isinstance(value, bool):
                raise ValidationError(f"{key} must be a boolean")
            if key in {"lease_safe_windows", "lease_blackout_windows"}:
                value = _validate_windows(key, value)
            if key == "lease_ttl_classes":
                value = _validate_ttl_classes(value)
            if key in {"lease_quota_profiles", "lease_quota_teams"}:
                value = _validate_quota_map(key, value)
            if key == "theme" and value != "light":
                raise ValidationError("ServerMind v2.0 is light theme only")
            if key == "lease_max_ttl_sec":
                current = self.get_all()
                if int(value) < int(current.get("lease_min_ttl_sec", 10)):
                    raise ValidationError("lease_max_ttl_sec must be >= lease_min_ttl_sec")
            cleaned[key] = value

        with session_scope() as db:
            for key, value in cleaned.items():
                row = db.get(AppSetting, key)
                if row is None:
                    db.add(AppSetting(key=key, value=value))
                else:
                    row.value = value
        if self.broker:
            self.broker.publish("config.changed", {"settings": self.public()})
        if self.audit:
            self.audit.emit(
                category="CONFIG",
                level="INFO",
                action="settings.updated",
                message=f"Updated {len(cleaned)} application setting(s)",
                actor_type="OPERATOR",
                actor_name=actor,
                payload={"keys": sorted(cleaned)},
            )
        return self.public()

    def reset(self, *, actor: str = "operator") -> dict[str, Any]:
        with session_scope() as db:
            for row in db.query(AppSetting).all():
                db.delete(row)
            for key, value in DEFAULT_SETTINGS.items():
                db.add(AppSetting(key=key, value=value))
        if self.broker:
            self.broker.publish("config.changed", {"settings": self.public()})
        if self.audit:
            self.audit.emit(
                category="CONFIG",
                level="INFO",
                action="settings.reset",
                message="Application settings reset to defaults",
                actor_type="OPERATOR",
                actor_name=actor,
            )
        return self.public()

    def resolve_upload_roots(self) -> list[Path]:
        roots: list[Path] = []
        for raw in self.get("agent_upload_roots", []):
            path = Path(raw).expanduser().resolve()
            if path.exists():
                roots.append(path)
        return roots

    def is_upload_path_allowed(self, path: Path) -> bool:
        if not self.get("allow_agent_local_upload", True):
            return False
        try:
            resolved = path.expanduser().resolve()
        except OSError:
            return False
        for root in self.resolve_upload_roots():
            try:
                resolved.relative_to(root)
                return True
            except ValueError:
                continue
        # The app's own data directory is always allowed for artifacts.
        try:
            resolved.relative_to(self.data_root.resolve())
            return True
        except (ValueError, OSError):
            return False


_settings_service: SettingsService | None = None


def get_settings_service() -> SettingsService:
    global _settings_service
    if _settings_service is None:
        _settings_service = SettingsService()
    return _settings_service


def set_settings_service(service: SettingsService) -> None:
    global _settings_service
    _settings_service = service
