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
    # Fleet management (FLT-01..FLT-21)
    "fleet_enabled": True,
    "fleet_default_environment": "dev",
    "fleet_import_max_rows": 500,
    "fleet_discovery_max_hosts": 1024,
    "fleet_discovery_timeout_ms": 800,
    "fleet_discovery_ports": [22],
    "fleet_discovery_private_only": True,
    "fleet_preflight_timeout_sec": 20,
    "fleet_credential_warn_days": 14,
    "fleet_certificate_warn_days": 7,
    "fleet_certificate_default_ttl_sec": 3600,
    "fleet_ssh_ca_key_path": "",
    "fleet_session_recording": True,
    "fleet_session_recording_max_entries": 2000,
    "fleet_agent_forwarding_allowed": False,
    "fleet_blueprint_apply_requires_approval": True,
    "fleet_metrics_enabled": True,
    "fleet_metrics_interval_sec": 300,
    "fleet_address_check_interval_sec": 3600,
    "fleet_alerts_enabled": True,
    "fleet_runbook_max_chars": 20000,
    "fleet_environment_guards": {
        "prod": {"require_approval": True, "allowed_profiles": [], "blocked_actions": []},
        "staging": {"require_approval": False, "allowed_profiles": [], "blocked_actions": []},
        "dev": {"require_approval": False, "allowed_profiles": [], "blocked_actions": []},
        "lab": {"require_approval": False, "allowed_profiles": [], "blocked_actions": []},
    },
    "workflow_max_parallel_nodes": 4,
    "workflow_max_duration_sec": 0,
    "workflow_concurrency_default": 4,
    "workflow_smtp_host": "",
    "workflow_smtp_port": 587,
    "workflow_smtp_user": "",
    "workflow_smtp_password_secret": "",
    "workflow_smtp_from": "servermind@localhost",
    "workflow_smtp_tls": True,
    # Observability (OBS-01..OBS-16)
    "observability_enabled": True,
    "observability_trace_sample_rate": 1.0,
    "observability_trace_retention_days": 14,
    "observability_max_spans_per_trace": 500,
    "prometheus_enabled": True,
    "prometheus_namespace": "servermind",
    "alert_delivery_timeout_sec": 15,
    "slo_default_window_days": 30,
    "anomaly_sigma_threshold": 3.0,
    "anomaly_min_samples": 8,
    "cost_rate_per_minute": 0.01,
    "cost_workflow_run": 0.0,
    "cost_currency": "USD",
    "forecast_horizon_days": 7,
    "forecast_window_days": 30,
    "forecast_min_points": 12,
    "log_tail_max_lines": 500,
    "siem_export_format": "jsonl",
    "audit_chain_enabled": True,
    # Deployment and release engineering (DEP-01..DEP-24)
    "deployment_enabled": True,
    "deployment_build_root": "",
    "deployment_default_retention": 5,
    "deployment_lock_ttl_sec": 1800,
    "deployment_health_timeout_sec": 15,
    "deployment_health_retries": 6,
    "deployment_health_interval_sec": 5,
    "deployment_artifact_max_bytes": 536870912,
    "deployment_secret_scan_enabled": True,
    "deployment_build_cache_enabled": True,
    "deployment_notify_on_start": True,
    "deployment_notify_on_failure": True,
    "deployment_schedule_timezone": "local",
    "deployment_agent_execute_default": False,
    "deployment_signature_algorithm": "hmac-sha256",
    "deployment_smoke_timeout_sec": 60,
    "deployment_allow_force_rollback": False,
    # Data and persistence (DAT-01..DAT-12)
    "backup_enabled": True,
    "backup_schedule_hours": 24,
    "backup_retention_count": 20,
    "backup_verify_after_create": True,
    "wal_archive_enabled": True,
    "wal_archive_interval_sec": 900,
    "wal_base_interval_sec": 900,
    "wal_archive_retention_count": 50,
    "retention_enabled": True,
    "retention_default_days": 90,
    "archive_retention_days": 365,
    "outbox_enabled": True,
    "outbox_max_attempts": 8,
    "outbox_retention_days": 30,
    "analytics_replica_url": "",
    "analytics_replica_enabled": True,
    "key_rotation_reminder_days": 180,
    "schema_compatibility_check": True,
    "data_require_confirm_restore": True,
    # Developer platform (DEV-01..DEV-16)
    "plugins_enabled": True,
    "plugin_modules": [],
    "plugin_allow_entry_points": False,
    "github_enabled": False,
    "github_app_id": "",
    "github_webhook_secret_secret": "",
    "github_private_key_secret": "",
    "github_workflow_map": {},
    # Integrations (INT-01..INT-18)
    "integrations_enabled": True,
    "integration_configs": {},
    "integration_delivery_timeout_sec": 20,
    # AI-native capabilities (AIN-01..AIN-16)
    "ai_enabled": True,
    "ai_autonomy_level": "suggest",
    "ai_self_heal_policies": [],
    "ai_max_evidence": 20,
    "ai_eval_retention_days": 30,
    "ai_chat_ops_enabled": True,
    # Scale and performance (SCL-01..SCL-12)
    "queue_backend": "database",
    "worker_threads": 4,
    "worker_poll_sec": 1.0,
    "job_max_attempts": 3,
    "cache_ttl_sec": 5,
    "admission_max_queue": 500,
    "admission_wait_sec": 10,
    "output_memory_limit_bytes": 1048576,
    "output_spill_dir": "",
    "event_batch_ms": 50,
    "partition_months": 12,
    "load_test_max_concurrency": 100,
    # Reliability (REL-01..REL-12)
    "reliability_breaker_failures": 5,
    "reliability_breaker_cooldown_sec": 60,
    "reliability_synthetic_interval_sec": 300,
    "reliability_restore_drill_hours": 168,
    "reliability_auto_resume": False,
    "error_budget_alert_percent": 20,
    # Ecosystem and adoption (ECO-01..ECO-10)
    "ecosystem_demo_enabled": True,
    "ecosystem_registry_enabled": True,
    "ecosystem_plugin_install_enabled": False,
    "ecosystem_import_max_profiles": 500,
    "ecosystem_docs_dir": "",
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
    "fleet_import_max_rows": (1, 5000),
    "fleet_discovery_max_hosts": (1, 65536),
    "fleet_discovery_timeout_ms": (100, 30000),
    "fleet_preflight_timeout_sec": (3, 120),
    "fleet_credential_warn_days": (0, 365),
    "fleet_certificate_warn_days": (0, 365),
    "fleet_certificate_default_ttl_sec": (60, 604800),
    "fleet_session_recording_max_entries": (10, 100000),
    "fleet_metrics_interval_sec": (60, 86400),
    "fleet_address_check_interval_sec": (60, 604800),
    "fleet_runbook_max_chars": (100, 1_000_000),
    "workflow_max_parallel_nodes": (1, 64),
    "workflow_max_duration_sec": (0, 604800),
    "workflow_concurrency_default": (1, 64),
    "workflow_smtp_port": (1, 65535),
    "observability_trace_sample_rate": (0, 1),
    "observability_trace_retention_days": (1, 365),
    "observability_max_spans_per_trace": (10, 5000),
    "alert_delivery_timeout_sec": (3, 120),
    "slo_default_window_days": (1, 365),
    "anomaly_sigma_threshold": (1, 10),
    "anomaly_min_samples": (3, 1000),
    "cost_rate_per_minute": (0, 1000),
    "cost_workflow_run": (0, 1000),
    "forecast_horizon_days": (1, 365),
    "forecast_window_days": (1, 365),
    "forecast_min_points": (3, 5000),
    "log_tail_max_lines": (1, 10000),
    "deployment_default_retention": (1, 100),
    "deployment_lock_ttl_sec": (60, 86400),
    "deployment_health_timeout_sec": (1, 300),
    "deployment_health_retries": (0, 60),
    "deployment_health_interval_sec": (1, 120),
    "deployment_artifact_max_bytes": (1024, 4 * 1024 * 1024 * 1024),
    "deployment_smoke_timeout_sec": (1, 3600),
    "backup_schedule_hours": (1, 720),
    "backup_retention_count": (1, 500),
    "wal_archive_interval_sec": (60, 86400),
    "wal_base_interval_sec": (60, 604800),
    "wal_archive_retention_count": (1, 5000),
    "retention_default_days": (1, 3650),
    "archive_retention_days": (1, 3650),
    "outbox_max_attempts": (1, 100),
    "outbox_retention_days": (1, 3650),
    "key_rotation_reminder_days": (30, 3650),
    "integration_delivery_timeout_sec": (3, 120),
    "ai_max_evidence": (1, 100),
    "ai_eval_retention_days": (1, 3650),
    "worker_threads": (1, 64),
    "worker_poll_sec": (0.1, 60),
    "job_max_attempts": (1, 20),
    "cache_ttl_sec": (0, 300),
    "admission_max_queue": (1, 100000),
    "admission_wait_sec": (0, 300),
    "output_memory_limit_bytes": (1024, 256 * 1024 * 1024),
    "event_batch_ms": (0, 5000),
    "partition_months": (1, 120),
    "load_test_max_concurrency": (1, 1000),
    "reliability_breaker_failures": (1, 100),
    "reliability_breaker_cooldown_sec": (5, 3600),
    "reliability_synthetic_interval_sec": (10, 86400),
    "reliability_restore_drill_hours": (1, 8760),
    "error_budget_alert_percent": (1, 100),
    "ecosystem_import_max_profiles": (1, 5000),
}

_SENSITIVE_KEYS: set[str] = set()

_FLOAT_SETTINGS = {
    "observability_trace_sample_rate",
    "anomaly_sigma_threshold",
    "cost_rate_per_minute",
    "cost_workflow_run",
}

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
                low, high = _NUMERIC_BOUNDS[key]
                if key in _FLOAT_SETTINGS:
                    try:
                        number = float(value)
                    except (TypeError, ValueError) as exc:
                        raise ValidationError(f"{key} must be a number") from exc
                else:
                    try:
                        number = int(value)
                    except (TypeError, ValueError) as exc:
                        raise ValidationError(f"{key} must be a number") from exc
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
                "fleet_enabled",
                "fleet_discovery_private_only",
                "fleet_session_recording",
                "fleet_agent_forwarding_allowed",
                "fleet_blueprint_apply_requires_approval",
                "fleet_metrics_enabled",
                "fleet_alerts_enabled",
                "workflow_smtp_tls",
                "observability_enabled",
                "prometheus_enabled",
                "audit_chain_enabled",
                "deployment_enabled",
                "deployment_secret_scan_enabled",
                "deployment_build_cache_enabled",
                "deployment_notify_on_start",
                "deployment_notify_on_failure",
                "deployment_agent_execute_default",
                "deployment_allow_force_rollback",
                "backup_enabled",
                "backup_verify_after_create",
                "wal_archive_enabled",
                "retention_enabled",
                "outbox_enabled",
                "analytics_replica_enabled",
                "schema_compatibility_check",
                "data_require_confirm_restore",
                "plugins_enabled",
                "plugin_allow_entry_points",
                "github_enabled",
                "integrations_enabled",
                "ai_enabled",
                "ai_chat_ops_enabled",
                "reliability_auto_resume",
                "ecosystem_demo_enabled",
                "ecosystem_registry_enabled",
                "ecosystem_plugin_install_enabled",
            } and not isinstance(value, bool):
                raise ValidationError(f"{key} must be a boolean")
            if key == "fleet_discovery_ports":
                if not isinstance(value, list):
                    raise ValidationError("fleet_discovery_ports must be a list")
                ports: list[int] = []
                for item in value:
                    try:
                        port = int(item)
                    except (TypeError, ValueError) as exc:
                        raise ValidationError("Discovery ports must be numbers") from exc
                    if not 1 <= port <= 65535:
                        raise ValidationError("Discovery ports must be between 1 and 65535")
                    ports.append(port)
                value = sorted(set(ports))
            if key == "fleet_default_environment":
                environment = str(value or "dev").lower()
                if environment not in {"prod", "staging", "dev", "lab"}:
                    raise ValidationError("fleet_default_environment must be prod, staging, dev, or lab")
                value = environment
            if key == "fleet_environment_guards":
                if not isinstance(value, dict):
                    raise ValidationError("fleet_environment_guards must be an object")
                guards: dict[str, dict[str, Any]] = {}
                for env, entry in value.items():
                    name = str(env).strip().lower()
                    if name not in {"prod", "staging", "dev", "lab"}:
                        raise ValidationError("Environment guard keys must be prod, staging, dev, or lab")
                    if not isinstance(entry, dict):
                        raise ValidationError(f"fleet_environment_guards.{name} must be an object")
                    guards[name] = {
                        "require_approval": bool(entry.get("require_approval", False)),
                        "allowed_profiles": [
                            str(item) for item in entry.get("allowed_profiles", []) if str(item)
                        ],
                        "blocked_actions": [
                            str(item).lower()
                            for item in entry.get("blocked_actions", [])
                            if str(item)
                        ],
                    }
                value = guards
            if key in {"fleet_ssh_ca_key_path"}:
                value = str(value or "").strip()
            if key == "prometheus_namespace":
                value = "".join(
                    char for char in str(value or "servermind").lower() if char.isalnum() or char == "_"
                )[:32] or "servermind"
                if value[0].isdigit():
                    value = f"sm_{value}"[:32]
            if key == "cost_currency":
                value = str(value or "USD").strip().upper()[:8] or "USD"
            if key == "siem_export_format":
                value = str(value or "jsonl").strip().lower()
                if value not in {"jsonl", "cef", "syslog"}:
                    raise ValidationError("siem_export_format must be jsonl, cef, or syslog")
            if key == "deployment_build_root":
                value = str(value or "").strip()
            if key == "plugin_modules":
                if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
                    raise ValidationError("plugin_modules must be a list of module names")
                value = [item.strip() for item in value if item.strip()]
            if key in {"github_app_id", "github_webhook_secret_secret", "github_private_key_secret"}:
                value = str(value or "").strip()
            if key == "github_workflow_map":
                if not isinstance(value, dict):
                    raise ValidationError("github_workflow_map must be an object")
                cleaned_map: dict[str, Any] = {}
                for repo, entry in value.items():
                    cleaned_map[str(repo).strip()] = entry
                value = cleaned_map
            if key == "queue_backend":
                value = str(value or "database").strip().lower()
                if value not in {"database", "inprocess", "redis"}:
                    raise ValidationError("queue_backend must be database, inprocess, or redis")
            if key == "output_spill_dir":
                value = str(value or "").strip()
            if key == "ai_autonomy_level":
                value = str(value or "suggest").strip().lower()
                if value not in {"suggest", "approve", "execute", "self_heal"}:
                    raise ValidationError(
                        "ai_autonomy_level must be suggest, approve, execute, or self_heal"
                    )
            if key == "ai_self_heal_policies":
                if not isinstance(value, list):
                    raise ValidationError("ai_self_heal_policies must be a list")
                cleaned_policies: list[dict[str, Any]] = []
                for index, entry in enumerate(value):
                    if not isinstance(entry, dict):
                        raise ValidationError(
                            f"ai_self_heal_policies[{index}] must be an object"
                        )
                    level = str(entry.get("autonomy") or "suggest").lower()
                    if level not in {"suggest", "approve", "execute", "self_heal"}:
                        raise ValidationError(
                            f"ai_self_heal_policies[{index}].autonomy is invalid"
                        )
                    cleaned_policies.append(
                        {
                            "id": str(entry.get("id") or f"policy-{index + 1}")[:80],
                            "name": str(entry.get("name") or "Self-heal policy")[:160],
                            "enabled": bool(entry.get("enabled", True)),
                            "autonomy": level,
                            "when": dict(entry.get("when") or {}),
                            "action": dict(entry.get("action") or {}),
                        }
                    )
                value = cleaned_policies
            if key == "integration_configs":
                if not isinstance(value, dict):
                    raise ValidationError("integration_configs must be an object")
                cleaned_integrations: dict[str, Any] = {}
                for integration_id, entry in value.items():
                    name = str(integration_id).strip()[:80]
                    if not name:
                        continue
                    if not isinstance(entry, dict):
                        raise ValidationError(f"integration_configs.{name} must be an object")
                    options = entry.get("options") or {}
                    if not isinstance(options, dict):
                        raise ValidationError(f"integration_configs.{name}.options must be an object")
                    cleaned_integrations[name] = {
                        "enabled": bool(entry.get("enabled", True)),
                        "target": str(entry.get("target") or "").strip(),
                        "secret_name": str(entry.get("secret_name") or "").strip(),
                        "options": {
                            str(option_key): option_value
                            for option_key, option_value in options.items()
                        },
                    }
                value = cleaned_integrations
            if key == "analytics_replica_url":
                value = str(value or "").strip()
                if value and not value.startswith(("sqlite", "postgres", "postgresql")):
                    raise ValidationError(
                        "analytics_replica_url must be a sqlite or postgres URL"
                    )
            if key == "deployment_schedule_timezone":
                value = str(value or "local").strip() or "local"
            if key == "deployment_signature_algorithm":
                value = str(value or "hmac-sha256").strip().lower()
                if value != "hmac-sha256":
                    raise ValidationError("deployment_signature_algorithm must be hmac-sha256")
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
