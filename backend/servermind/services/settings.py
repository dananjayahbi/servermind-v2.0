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
}

_NUMERIC_BOUNDS: dict[str, tuple[int, int]] = {
    "default_command_timeout_sec": (1, 86400),
    "max_output_bytes": (1024, 256 * 1024 * 1024),
    "log_buffer_size": (100, 100000),
    "log_retention_days": (1, 3650),
    "lease_default_ttl_sec": (30, 86400),
    "lease_min_ttl_sec": (10, 3600),
    "lease_max_ttl_sec": (60, 604800),
    "agent_rate_limit_per_minute": (10, 100000),
    "metrics_retention_days": (1, 365),
    "workflow_retention_days": (1, 3650),
    "artifact_retention_days": (1, 3650),
    "keepalive_transport_sec": (5, 3600),
    "keepalive_app_sec": (5, 3600),
    "max_parallel_workflows": (1, 64),
    "max_parallel_workflows_per_workflow": (1, 16),
}

_SENSITIVE_KEYS: set[str] = set()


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
