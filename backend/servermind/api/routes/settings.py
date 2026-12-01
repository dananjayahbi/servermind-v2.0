"""Application settings."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict

from servermind.api.deps import OperatorDep, StateDep

router = APIRouter(tags=["settings"])


class SettingsUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    default_command_timeout_sec: int | None = None
    max_output_bytes: int | None = None
    log_buffer_size: int | None = None
    log_retention_days: int | None = None
    audit_to_file: bool | None = None
    lease_default_ttl_sec: int | None = None
    lease_min_ttl_sec: int | None = None
    lease_max_ttl_sec: int | None = None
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
