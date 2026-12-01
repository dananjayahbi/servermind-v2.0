"""Request-scoped agent context for MCP resources.

FastMCP treats any resource function parameter as a URI template parameter, so
resources cannot declare ``Context`` directly. The auth middleware stores the
authenticated agent here instead, which keeps resources static and readable.
"""

from __future__ import annotations

from contextvars import ContextVar, Token
from typing import Any

_CURRENT_AGENT: ContextVar[Any | None] = ContextVar("servermind_current_agent", default=None)


def set_current_agent(agent: Any) -> Token:
    return _CURRENT_AGENT.set(agent)


def reset_current_agent(token: Token) -> None:
    _CURRENT_AGENT.reset(token)


def current_agent() -> Any | None:
    return _CURRENT_AGENT.get()
