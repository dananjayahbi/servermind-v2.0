"""Application settings."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict

from servermind.api.deps import OperatorDep, StateDep

router = APIRouter(tags=["settings"])


class SettingsUpdate(BaseModel):
    # The service owns the canonical key set and validation. Keeping extra
    # values allows new settings batches to ship without a second schema.
    model_config = ConfigDict(extra="allow")

    default_command_timeout_sec: int | None = None
    max_output_bytes: int | None = None
    log_buffer_size: int | None = None
    log_retention_days: int | None = None
    audit_to_file: bool | None = None
    lease_default_ttl_sec: int | None = None
    lease_min_ttl_sec: int | None = None
    lease_max_ttl_sec: int | None = None
    lease_grace_sec: int | None = None
    lease_dead_agent_sec: int | None = None
    lease_queue_enabled: bool | None = None
    lease_queue_default_priority: int | None = None
    lease_queue_wait_ttl_sec: int | None = None
    lease_queue_estimate_sec: int | None = None
    lease_fair_share_enabled: bool | None = None
    lease_fair_share_window_sec: int | None = None
    lease_preemption_enabled: bool | None = None
    lease_reservation_lead_sec: int | None = None
    lease_max_reservation_days: int | None = None
    lease_shared_read_max_ttl_sec: int | None = None
    lease_break_glass_max_ttl_sec: int | None = None
    lease_break_glass_requires_approval: bool | None = None
    lease_break_glass_ignores_quota: bool | None = None
    lease_ttl_classes: dict[str, Any] | None = None
    lease_quota_default_active: int | None = None
    lease_quota_default_queued: int | None = None
    lease_quota_profiles: dict[str, Any] | None = None
    lease_quota_teams: dict[str, Any] | None = None
    lease_safe_windows: list[dict[str, Any]] | None = None
    lease_blackout_windows: list[dict[str, Any]] | None = None
    lease_analytics_window_days: int | None = None
    agent_rate_limit_per_minute: int | None = None
    metrics_retention_days: int | None = None
    workflow_retention_days: int | None = None
    artifact_retention_days: int | None = None
    allow_agent_local_upload: bool | None = None
    agent_upload_roots: list[str] | None = None
    auto_start_published_servers: bool | None = None
    theme: str | None = None
    mcp_enabled: bool | None = None
    keepalive_transport_sec: int | None = None
    keepalive_app_sec: int | None = None
    max_parallel_workflows: int | None = None
    max_parallel_workflows_per_workflow: int | None = None
    approval_risk_threshold: int | None = None
    approval_ttl_sec: int | None = None
    agent_concurrency_default: int | None = None
    agent_output_default_bytes: int | None = None
    agent_max_tunnels_per_agent: int | None = None
    agent_tunnel_allowed_ports: list[int] | None = None
    agent_command_deny_patterns: list[str] | None = None
    service_allowlist: list[str] | None = None
    service_use_sudo: bool | None = None
    mcp_idempotency_ttl_sec: int | None = None
    file_read_max_bytes: int | None = None
    backup_enabled: bool | None = None
    backup_schedule_hours: int | None = None
    backup_retention_count: int | None = None
    backup_verify_after_create: bool | None = None
    wal_archive_enabled: bool | None = None
    wal_archive_interval_sec: int | None = None
    wal_base_interval_sec: int | None = None
    wal_archive_retention_count: int | None = None
    retention_enabled: bool | None = None
    retention_default_days: int | None = None
    archive_retention_days: int | None = None
    outbox_enabled: bool | None = None
    outbox_max_attempts: int | None = None
    outbox_retention_days: int | None = None
    analytics_replica_url: str | None = None
    analytics_replica_enabled: bool | None = None
    key_rotation_reminder_days: int | None = None
    schema_compatibility_check: bool | None = None
    data_require_confirm_restore: bool | None = None


def _enrich(state: StateDep) -> dict[str, Any]:
    return {
        **state.settings.public(),
        "app_version": __import__("servermind").__version__,
        "data_dir": str(state.paths.root),
        "mcp_url": f"http://{state.config.host}:{state.config.port}/mcp",
        "port": state.config.port,
    }


@router.get("/settings")
async def get_settings(state: StateDep, _operator: OperatorDep) -> dict[str, Any]:
    return _enrich(state)


@router.put("/settings")
async def update_settings(
    payload: SettingsUpdate, state: StateDep, _operator: OperatorDep
) -> dict[str, Any]:
    updates = payload.model_dump(exclude_unset=True)
    state.settings.update(updates)
    return _enrich(state)


@router.post("/settings/reset")
async def reset_settings(state: StateDep, _operator: OperatorDep) -> dict[str, Any]:
    state.settings.reset()
    return _enrich(state)
