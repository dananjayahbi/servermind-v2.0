"""Artifact storage and operator uploads."""

from __future__ import annotations

import asyncio
import hashlib
import re
from pathlib import Path
from typing import Any
from uuid import uuid4

from fastapi import APIRouter, File, UploadFile
from pydantic import BaseModel

from servermind.api.deps import OperatorDep, StateDep
from servermind.core.errors import ValidationError

router = APIRouter(tags=["uploads"])

MAX_UPLOAD_BYTES = 2 * 1024 * 1024 * 1024


class UploadRequest(BaseModel):
    local_path: str
    remote_path: str
    upload_id: str = ""


class UploadArtifactRequest(BaseModel):
    artifact_id: str
    remote_path: str
    upload_id: str = ""


@router.get("/artifacts")
async def list_artifacts(state: StateDep, _operator: OperatorDep) -> list[dict[str, Any]]:
    return state.uploads.list_artifacts()


@router.post("/artifacts", status_code=201)
async def upload_artifact(
    state: StateDep,
    _operator: OperatorDep,
    file: UploadFile = File(...),
) -> dict[str, Any]:
    safe = re.sub(r"[^A-Za-z0-9._-]", "_", Path(file.filename or "artifact").name) or "artifact"
    stored_name = f"{uuid4().hex}_{safe}"
    target = state.paths.artifacts / stored_name
    digest = hashlib.sha256()
    size = 0
    try:
        with target.open("wb") as handle:
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk:
                    break
                size += len(chunk)
                if size > MAX_UPLOAD_BYTES:
                    raise ValidationError("Artifact exceeds the 2 GiB limit")
                digest.update(chunk)
                handle.write(chunk)
    except Exception:
        target.unlink(missing_ok=True)
        raise
    data = state.uploads.register_artifact(
        filename=file.filename or safe,
        stored_name=stored_name,
        size_bytes=size,
        sha256=digest.hexdigest(),
    )
    state.audit.emit(
        category="CONFIG",
        level="INFO",
        action="artifact.uploaded",
        message=f"Stored artifact '{file.filename}' ({size} bytes)",
        actor_type="OPERATOR",
        actor_name="operator",
        payload={"artifact_id": data["id"], "sha256": data["sha256"]},
    )
    return data


@router.delete("/artifacts/{artifact_id}", status_code=204)
async def delete_artifact(artifact_id: str, state: StateDep, _operator: OperatorDep) -> None:
    state.uploads.delete_artifact(artifact_id)


@router.post("/connections/{connection_id}/upload")
async def upload_local(
    connection_id: str,
    payload: UploadRequest,
    state: StateDep,
    _operator: OperatorDep,
) -> dict[str, Any]:
    return await asyncio.to_thread(
        state.uploads.upload_operator,
        connection_id=connection_id,
        local_path=payload.local_path,
        remote_path=payload.remote_path,
        upload_id=payload.upload_id,
    )


@router.post("/connections/{connection_id}/upload-artifact")
async def upload_artifact_to_connection(
    connection_id: str,
    payload: UploadArtifactRequest,
    state: StateDep,
    _operator: OperatorDep,
) -> dict[str, Any]:
    return await asyncio.to_thread(
        state.uploads.upload_artifact_to_connection,
        artifact_id=payload.artifact_id,
        connection_id=connection_id,
        remote_path=payload.remote_path,
        upload_id=payload.upload_id,
    )


@router.get("/uploads/{upload_id}/progress")
async def upload_progress(
    upload_id: str, state: StateDep, _operator: OperatorDep
) -> dict[str, Any]:
    return state.uploads.get_progress(upload_id)
