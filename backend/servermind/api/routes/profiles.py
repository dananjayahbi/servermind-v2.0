"""Server profile CRUD and key upload."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, File, UploadFile
from pydantic import BaseModel, ConfigDict, Field

from servermind.api.deps import OperatorDep, StateDep
from servermind.core.errors import UploadError

router = APIRouter(tags=["profiles"])


class ProfileCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    display_name: str = Field(min_length=1, max_length=80)
    hostname: str = Field(min_length=1, max_length=255)
    port: int = Field(default=22, ge=1, le=65535)
    username: str = Field(min_length=1, max_length=80)
    auth_method: Literal["ppk", "password", "certificate"] = "ppk"
    ppk_file_path: str | None = None
    password: str | None = None
    sudo_password: str | None = None
    passphrase: str | None = None
    keepalive_transport_interval: int = Field(default=30, ge=5, le=3600)
    keepalive_app_interval: int = Field(default=60, ge=5, le=3600)
    connection_timeout: int = Field(default=30, ge=5, le=120)
    max_reconnect_attempts: int | None = Field(default=None, ge=0)
    reconnect_base_delay: int = Field(default=5, ge=1, le=120)
    notes: str | None = None
    color: str = "teal"
    tags: list[str] = []
    server_class: str = "unclassified"
    environment: str = "dev"
    bastion_profile_id: str | None = None
    credential_expires_at: str | None = None
    credential_rotated_at: str | None = None
    certificate_path: str | None = None
    certificate_expires_at: str | None = None
    agent_forwarding: str = "disabled"
    maintenance_mode: bool = False
    maintenance_until: str | None = None
    maintenance_note: str | None = None
    blueprint_id: str | None = None
    sort_order: int = 0


class ProfileUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    display_name: str | None = None
    hostname: str | None = None
    port: int | None = Field(default=None, ge=1, le=65535)
    username: str | None = None
    auth_method: Literal["ppk", "password", "certificate"] | None = None
    ppk_file_path: str | None = None
    password: str | None = None
    sudo_password: str | None = None
    passphrase: str | None = None
    keepalive_transport_interval: int | None = Field(default=None, ge=5, le=3600)
    keepalive_app_interval: int | None = Field(default=None, ge=5, le=3600)
    connection_timeout: int | None = Field(default=None, ge=5, le=120)
    max_reconnect_attempts: int | None = Field(default=None, ge=0)
    reconnect_base_delay: int | None = Field(default=None, ge=1, le=120)
    notes: str | None = None
    color: str | None = None
    tags: list[str] | None = None
    server_class: str | None = None
    environment: str | None = None
    bastion_profile_id: str | None = None
    credential_expires_at: str | None = None
    credential_rotated_at: str | None = None
    certificate_path: str | None = None
    certificate_expires_at: str | None = None
    agent_forwarding: str | None = None
    maintenance_mode: bool | None = None
    maintenance_until: str | None = None
    maintenance_note: str | None = None
    blueprint_id: str | None = None
    sort_order: int | None = None


class ReorderRequest(BaseModel):
    ids: list[str]


@router.get("/profiles")
async def list_profiles(state: StateDep, _operator: OperatorDep) -> list[dict[str, Any]]:
    return state.profiles.list()


@router.put("/profiles/reorder")
async def reorder_profiles(
    payload: ReorderRequest, state: StateDep, _operator: OperatorDep
) -> list[dict[str, Any]]:
    return state.profiles.reorder(payload.ids)


@router.get("/profiles/{profile_id}")
async def get_profile(profile_id: str, state: StateDep, _operator: OperatorDep) -> dict[str, Any]:
    profile = state.profiles.get(profile_id)
    return state.profiles.to_public(profile)


@router.post("/profiles", status_code=201)
async def create_profile(
    payload: ProfileCreate, state: StateDep, _operator: OperatorDep
) -> dict[str, Any]:
    return state.profiles.create(payload.model_dump())


@router.put("/profiles/{profile_id}")
async def update_profile(
    profile_id: str, payload: ProfileUpdate, state: StateDep, _operator: OperatorDep
) -> dict[str, Any]:
    return state.profiles.update(profile_id, payload.model_dump(exclude_unset=True))


@router.delete("/profiles/{profile_id}", status_code=204)
async def delete_profile(profile_id: str, state: StateDep, _operator: OperatorDep) -> None:
    state.profiles.delete(profile_id)


@router.post("/profiles/{profile_id}/duplicate", status_code=201)
async def duplicate_profile(
    profile_id: str, state: StateDep, _operator: OperatorDep
) -> dict[str, Any]:
    return state.profiles.duplicate(profile_id)


@router.post("/profiles/{profile_id}/test")
async def test_profile(profile_id: str, state: StateDep, _operator: OperatorDep) -> dict[str, Any]:
    return await state.connections.test(profile_id)


@router.post("/profiles/upload-key")
async def upload_key(
    state: StateDep,
    _operator: OperatorDep,
    file: UploadFile = File(...),
) -> dict[str, Any]:
    content = await file.read()
    if len(content) > 2 * 1024 * 1024:
        raise UploadError("Key files must be smaller than 2 MiB")
    path = state.profiles.save_key_file(file.filename or "key.ppk", content)
    state.audit.emit(
        category="CONFIG",
        level="INFO",
        action="key.uploaded",
        message=f"Stored key file '{file.filename}'",
        actor_type="OPERATOR",
        actor_name="operator",
        payload={"size": len(content)},
    )
    return {"path": path, "filename": file.filename, "size": len(content)}
