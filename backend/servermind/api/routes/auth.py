"""Loopback bootstrap and identity endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Request

from servermind.api.deps import OperatorDep, StateDep
from servermind.core.errors import ForbiddenError
from servermind.core.security import is_loopback_host

router = APIRouter(tags=["auth"])


@router.get("/auth/session")
async def session_bootstrap(request: Request, state: StateDep) -> dict:
    """Return the operator token to a same-origin console on this machine.

    The token is already available to any process running as the same OS user
    through runtime.json. Exposing it over loopback with origin checks lets the
    static console bootstrap without a login screen, while cross-site requests
    cannot read the response because CORS is restricted.
    """
    if request.headers.get("sec-fetch-site") == "cross-site":
        raise ForbiddenError("Cross-site bootstrap is not allowed")
    host = request.client.host if request.client else ""
    if host not in {"127.0.0.1", "::1", "localhost", "testclient"}:
        raise ForbiddenError("The console can only bootstrap from loopback")
    host_header = request.headers.get("host", "")
    hostname = host_header.split(":")[0].strip("[]")
    if hostname not in {
        "127.0.0.1",
        "localhost",
        "::1",
        "testclient",
        "testserver",
    } and not is_loopback_host(hostname):
        raise ForbiddenError("Invalid host")
    return {
        "status": "ok",
        "token": state.operator_token,
        "port": state.config.port,
        "host": state.config.host,
        "url": f"http://{state.config.host}:{state.config.port}",
        "ws_url": f"ws://{state.config.host}:{state.config.port}/ws/events",
        "mcp_url": f"http://{state.config.host}:{state.config.port}/mcp",
        "version": __import__("servermind").__version__,
        "theme": "light",
    }


@router.get("/auth/me")
async def me(_operator: OperatorDep, state: StateDep) -> dict:
    return {
        "actor": "operator",
        "role": "owner",
        "data_dir": str(state.paths.root),
        "version": __import__("servermind").__version__,
    }
