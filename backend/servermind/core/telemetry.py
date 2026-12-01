"""Trace and correlation context shared across HTTP, MCP, SSH, and workflows.

The module owns only in-process context variables and a pluggable span
recorder. The observability service installs the recorder at startup, so the
rest of the codebase can emit spans without importing database models.
"""

from __future__ import annotations

import hashlib
import secrets
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar, Token
from datetime import UTC, datetime
from typing import Any

SpanRecorder = Callable[[dict[str, Any]], None]

_trace_id: ContextVar[str | None] = ContextVar("servermind_trace_id", default=None)
_span_id: ContextVar[str | None] = ContextVar("servermind_span_id", default=None)
_correlation_id: ContextVar[str | None] = ContextVar(
    "servermind_correlation_id", default=None
)
_recorder: SpanRecorder | None = None
_enabled: ContextVar[bool] = ContextVar("servermind_telemetry_enabled", default=True)


def new_trace_id() -> str:
    return secrets.token_hex(16)


def new_span_id() -> str:
    return secrets.token_hex(8)


def trace_id_for(seed: str) -> str:
    """Stable trace id so workflow nodes share one trace across restarts."""
    return hashlib.sha256(str(seed).encode("utf-8")).hexdigest()[:32]


def set_span_recorder(recorder: SpanRecorder | None) -> None:
    global _recorder
    _recorder = recorder


def current_trace_id() -> str | None:
    return _trace_id.get()


def current_span_id() -> str | None:
    return _span_id.get()


def current_correlation_id() -> str | None:
    return _correlation_id.get()


def normalize_trace_id(value: str | None) -> str | None:
    """Accept a W3C traceparent, a 32-hex trace id, or any correlation token."""
    if not value:
        return None
    token = value.strip()
    if token.startswith("00-"):
        parts = token.split("-")
        if len(parts) >= 2 and len(parts[1]) == 32:
            return parts[1].lower()
    if len(token) == 32:
        try:
            int(token, 16)
        except ValueError:
            return None
        return token.lower()
    return None


def traceparent(trace_id: str, span_id: str) -> str:
    return f"00-{trace_id}-{span_id}-01"


def set_correlation_token(value: str | None) -> Token:
    return _correlation_id.set(value)


def reset_correlation_token(token: Token) -> None:
    _correlation_id.reset(token)


@contextmanager
def correlation(value: str | None) -> Iterator[str]:
    """Set a correlation id for the duration of a block."""
    resolved = value or current_correlation_id() or new_trace_id()
    token = set_correlation_token(resolved)
    try:
        yield resolved
    finally:
        reset_correlation_token(token)


@contextmanager
def span(
    name: str,
    *,
    component: str = "app",
    kind: str = "internal",
    trace_id: str | None = None,
    parent_span_id: str | None = None,
    correlation_id: str | None = None,
    actor_type: str = "SYSTEM",
    actor_name: str | None = None,
    agent_id: str | None = None,
    lease_id: str | None = None,
    published_server_id: str | None = None,
    workflow_execution_id: str | None = None,
    attributes: dict[str, Any] | None = None,
) -> Iterator[dict[str, Any]]:
    """Record one span around a block of work.

    The yielded dict may be updated by the caller with ``status``, ``attributes``
    or ``events`` before the block exits.
    """
    if not _enabled.get() or _recorder is None:
        yield {"status": "OK", "attributes": {}, "events": []}
        return

    resolved_trace = trace_id or current_trace_id() or new_trace_id()
    resolved_parent = parent_span_id or current_span_id()
    resolved_span = new_span_id()
    resolved_correlation = correlation_id or current_correlation_id()
    trace_token = _trace_id.set(resolved_trace)
    span_token = _span_id.set(resolved_span)
    corr_token = (
        set_correlation_token(resolved_correlation)
        if resolved_correlation and resolved_correlation != current_correlation_id()
        else None
    )
    started = datetime.now(UTC)
    started_perf = time.perf_counter()
    state: dict[str, Any] = {"status": "OK", "attributes": dict(attributes or {}), "events": []}
    try:
        yield state
    except Exception as exc:
        state["status"] = "ERROR"
        state["attributes"].setdefault("error.type", type(exc).__name__)
        state["attributes"].setdefault("error.message", str(exc)[:500])
        raise
    finally:
        finished = datetime.now(UTC)
        duration_ms = round((time.perf_counter() - started_perf) * 1000, 3)
        try:
            _recorder(
                {
                    "trace_id": resolved_trace,
                    "span_id": resolved_span,
                    "parent_span_id": resolved_parent,
                    "name": str(name)[:160],
                    "kind": str(kind)[:16],
                    "component": str(component)[:32],
                    "status": str(state.get("status") or "OK").upper()[:8],
                    "start_at": started,
                    "end_at": finished,
                    "duration_ms": duration_ms,
                    "actor_type": state.get("actor_type", actor_type),
                    "actor_name": state.get("actor_name", actor_name),
                    "agent_id": state.get("agent_id", agent_id),
                    "lease_id": state.get("lease_id", lease_id),
                    "published_server_id": state.get(
                        "published_server_id", published_server_id
                    ),
                    "workflow_execution_id": state.get(
                        "workflow_execution_id", workflow_execution_id
                    ),
                    "correlation_id": resolved_correlation,
                    "attributes": state.get("attributes") or {},
                    "events": state.get("events") or [],
                }
            )
        except Exception:  # pragma: no cover - telemetry never breaks work
            pass
        if corr_token is not None:
            reset_correlation_token(corr_token)
        _span_id.reset(span_token)
        _trace_id.reset(trace_token)
