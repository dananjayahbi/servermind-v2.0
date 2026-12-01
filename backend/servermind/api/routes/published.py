"""Published server board (operator-only publishing)."""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field

from servermind.api.deps import OperatorDep, StateDep

router = APIRouter(tags=["published"])


class PublishRequest(BaseModel):
    profile_id: str
    alias: str | None = Field(default=None, max_length=80)
    description: str | None = None
    auto_start: bool = True


@router.get("/servers/published")
async def list_published(state: StateDep, _operator: OperatorDep) -> list[dict[str, Any]]:
    return await asyncio.to_thread(state.published.list)


@router.get("/servers/published/{published_id}")
async def get_published(
    published_id: str, state: StateDep, _operator: OperatorDep
) -> dict[str, Any]:
    return await asyncio.to_thread(state.published.get, published_id)


@router.post("/servers/published", status_code=201)
async def publish_server(
    payload: PublishRequest, state: StateDep, _operator: OperatorDep
) -> dict[str, Any]:
    return state.published.publish(
        profile_id=payload.profile_id,
        alias=payload.alias,
        description=payload.description,
        auto_start=payload.auto_start,
    )


@router.delete("/servers/published/{published_id}", status_code=204)
async def unpublish_server(published_id: str, state: StateDep, _operator: OperatorDep) -> None:
    state.published.unpublish(published_id)


@router.post("/servers/published/{published_id}/reconnect")
async def reconnect_server(
    published_id: str, state: StateDep, _operator: OperatorDep
) -> dict[str, Any]:
    return state.published.reconnect(published_id)
