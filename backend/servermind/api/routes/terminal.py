"""Terminal command endpoint for the operator console."""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field

from servermind.api.deps import OperatorDep, StateDep

router = APIRouter(tags=["terminal"])


class TerminalInput(BaseModel):
    input: str = Field(min_length=1)
    timeout_sec: int = Field(default=60, ge=1, le=600)
    shell_kind: str = "agent"


@router.post("/connections/{connection_id}/terminal")
async def terminal_input(
    connection_id: str,
    payload: TerminalInput,
    state: StateDep,
    _operator: OperatorDep,
) -> dict[str, Any]:
    connection = state.runtime.require(connection_id)
    output, status = await asyncio.to_thread(
        connection.terminal_send, payload.input, payload.timeout_sec
    )
    return {"connection_id": connection_id, "status": status, "output": output}
