"""FastAPI dependencies: operator auth, agent auth, app state."""

from __future__ import annotations

import hmac
from typing import Annotated

from fastapi import Depends, Header, Request

from servermind.app_state import AppState
from servermind.core.errors import ForbiddenError, UnauthorizedError
from servermind.db.models import Agent


def get_state(request: Request) -> AppState:
    return request.app.state.servermind


StateDep = Annotated[AppState, Depends(get_state)]


def client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "127.0.0.1"


def require_operator(
    request: Request,
    authorization: Annotated[str | None, Header()] = None,
    x_servermind_token: Annotated[str | None, Header()] = None,
) -> str:
    state: AppState = request.app.state.servermind
    token = (authorization or "").removeprefix("Bearer ").strip() or (
        x_servermind_token or ""
    ).strip()
    if not token or not hmac.compare_digest(token, state.operator_token):
        raise UnauthorizedError("A valid operator token is required")
    return "operator"


OperatorDep = Annotated[str, Depends(require_operator)]


def _bearer(authorization: str | None) -> str | None:
    if not authorization:
        return None
    value = authorization.strip()
    if value.lower().startswith("bearer "):
        return value[7:].strip()
    return value


def require_agent(
    request: Request,
    state: StateDep,
    authorization: Annotated[str | None, Header()] = None,
) -> Agent:
    token = _bearer(authorization)
    rate_limit = int(state.settings.get("agent_rate_limit_per_minute", 600))
    return state.agents.authenticate(token, ip=client_ip(request), rate_limit=rate_limit)


AgentDep = Annotated[Agent, Depends(require_agent)]


def require_operator_or_agent(
    request: Request,
    state: StateDep,
    authorization: Annotated[str | None, Header()] = None,
    x_servermind_token: Annotated[str | None, Header()] = None,
) -> str:
    token = (x_servermind_token or _bearer(authorization) or "").strip()
    if token and hmac.compare_digest(token, state.operator_token):
        return "operator"
    try:
        require_agent(request, state, authorization)
        return "agent"
    except Exception as exc:
        raise ForbiddenError("Valid operator or agent credentials are required") from exc
