"""Integration webhooks (DEV-11)."""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Request

from servermind.api.deps import OperatorDep, StateDep
from servermind.core.errors import ValidationError

router = APIRouter(prefix="/integrations", tags=["integrations"])


@router.get("")
async def list_integrations(state: StateDep, _operator: OperatorDep) -> list[dict[str, Any]]:
    return state.integrations.list()


@router.get("/deliveries")
async def integration_deliveries(
    state: StateDep,
    _operator: OperatorDep,
    integration_id: str | None = None,
    limit: int = 100,
) -> list[dict[str, Any]]:
    return state.integrations.deliveries(limit=limit, integration_id=integration_id)


@router.get("/github")
async def github_status(state: StateDep, _operator: OperatorDep) -> dict[str, Any]:
    return state.github.status()


@router.post("/github/token")
async def github_token(
    state: StateDep, _operator: OperatorDep, payload: dict[str, Any]
) -> dict[str, Any]:
    installation_id = str(payload.get("installation_id") or "").strip()
    if not installation_id:
        raise ValidationError("installation_id is required")
    import asyncio

    return await asyncio.to_thread(state.github.installation_token, installation_id)


@router.post("/github/webhook")
async def github_webhook(request: Request, state: StateDep) -> dict[str, Any]:
    body = await request.body()
    try:
        payload = json.loads(body or b"{}")
    except ValueError as exc:
        raise ValidationError("GitHub webhook body is not valid JSON") from exc
    headers = {key.lower(): value for key, value in request.headers.items()}
    return await state.github.handle(headers, body, payload)


@router.post("/gitlab/webhook")
async def gitlab_webhook(request: Request, state: StateDep) -> dict[str, Any]:
    import asyncio

    body = await request.body()
    payload = json.loads(body or b"{}")
    headers = {key.lower(): value for key, value in request.headers.items()}
    return await asyncio.to_thread(state.integrations.repo_webhook, "gitlab", headers, body, payload)


@router.post("/bitbucket/webhook")
async def bitbucket_webhook(request: Request, state: StateDep) -> dict[str, Any]:
    import asyncio

    body = await request.body()
    payload = json.loads(body or b"{}")
    headers = {key.lower(): value for key, value in request.headers.items()}
    return await asyncio.to_thread(state.integrations.repo_webhook, "bitbucket", headers, body, payload)


@router.get("/{integration_id}")
async def get_integration(
    state: StateDep, _operator: OperatorDep, integration_id: str
) -> dict[str, Any]:
    return state.integrations.get(integration_id)


@router.put("/{integration_id}")
async def update_integration(
    state: StateDep,
    _operator: OperatorDep,
    integration_id: str,
    payload: dict[str, Any],
) -> dict[str, Any]:
    return state.integrations.update(integration_id, payload)


@router.post("/{integration_id}/test")
async def test_integration(
    state: StateDep, _operator: OperatorDep, integration_id: str
) -> dict[str, Any]:
    import asyncio

    return await asyncio.to_thread(state.integrations.test, integration_id)


@router.post("/{integration_id}/send")
async def send_integration(
    state: StateDep,
    _operator: OperatorDep,
    integration_id: str,
    payload: dict[str, Any],
) -> dict[str, Any]:
    import asyncio

    return await asyncio.to_thread(
        state.integrations.send,
        integration_id,
        message=str(payload.get("message") or "ServerMind notification"),
        severity=str(payload.get("severity") or "info"),
        payload=payload,
    )


@router.post("/{integration_id}/action")
async def integration_action(
    state: StateDep,
    _operator: OperatorDep,
    integration_id: str,
    payload: dict[str, Any],
) -> dict[str, Any]:
    import asyncio

    action = str(payload.get("action") or "").strip()
    if not action:
        raise ValidationError("action is required")
    return await asyncio.to_thread(
        state.integrations.action,
        integration_id,
        action,
        payload.get("payload") or {},
    )
