"""Operator file browser, editor, and diff endpoints (UIX-04)."""

from __future__ import annotations

import asyncio
import difflib
from typing import Any

from fastapi import APIRouter, Query

from servermind.api.deps import OperatorDep, StateDep
from servermind.core.errors import ValidationError

router = APIRouter(prefix="/files", tags=["files"])


@router.get("/{connection_id}/list")
async def list_files(
    state: StateDep,
    _operator: OperatorDep,
    connection_id: str,
    path: str = Query(default="."),
    limit: int = Query(default=200, ge=1, le=1000),
) -> dict[str, Any]:
    connection = state.runtime.require(connection_id)
    return await asyncio.to_thread(lambda: connection.sftp_list(path, limit=limit))


@router.get("/{connection_id}/read")
async def read_file(
    state: StateDep,
    _operator: OperatorDep,
    connection_id: str,
    path: str = Query(..., min_length=1),
    max_bytes: int = Query(default=262144, ge=1024, le=4_000_000),
) -> dict[str, Any]:
    connection = state.runtime.require(connection_id)
    return await asyncio.to_thread(connection.sftp_read, path, max_bytes=max_bytes)


@router.put("/{connection_id}/write")
async def write_file(
    state: StateDep,
    _operator: OperatorDep,
    connection_id: str,
    payload: dict[str, Any],
) -> dict[str, Any]:
    path = str(payload.get("path") or "").strip()
    if not path:
        raise ValidationError("path is required")
    content = str(payload.get("content") or "")
    connection = state.runtime.require(connection_id)
    result = await asyncio.to_thread(connection.sftp_write, path, content)
    state.audit.emit(
        category="FILE",
        level="WARNING",
        action="file.written",
        message=f"Operator wrote {path}",
        actor_type="OPERATOR",
        actor_name="operator",
        connection_id=connection_id,
        payload={"path": path, "bytes": result.get("bytes")},
    )
    return result


@router.post("/{connection_id}/diff")
async def diff_file(
    state: StateDep,
    _operator: OperatorDep,
    connection_id: str,
    payload: dict[str, Any],
) -> dict[str, Any]:
    path = str(payload.get("path") or "").strip()
    if not path:
        raise ValidationError("path is required")
    proposed = str(payload.get("content") or "")
    connection = state.runtime.require(connection_id)
    current = await asyncio.to_thread(connection.sftp_read, path)
    original = str(current.get("content") or "")
    diff = list(
        difflib.unified_diff(
            original.splitlines(),
            proposed.splitlines(),
            fromfile=f"current:{path}",
            tofile=f"proposed:{path}",
            lineterm="",
        )
    )
    return {
        "path": path,
        "changed": original != proposed,
        "lines_added": sum(1 for line in diff if line.startswith("+") and not line.startswith("+++")),
        "lines_removed": sum(1 for line in diff if line.startswith("-") and not line.startswith("---")),
        "diff": "\n".join(diff),
        "encoding": current.get("encoding", "utf-8"),
    }
