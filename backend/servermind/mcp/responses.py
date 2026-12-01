"""Response shaping: metadata, pagination, truncation, and error payloads."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from servermind.core.errors import AppError
from servermind.mcp.catalog import CATALOG_VERSION, ERROR_CATALOGUE, TOOL_SPECS


def request_id() -> str:
    return str(uuid4())


def _now() -> str:
    return datetime.now(UTC).isoformat()


def base_meta(
    tool: str,
    *,
    request: str | None = None,
    agent: Any | None = None,
    context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    spec = TOOL_SPECS.get(tool)
    meta: dict[str, Any] = {
        "tool": tool,
        "version": spec.version if spec else CATALOG_VERSION,
        "catalog_version": CATALOG_VERSION,
        "request_id": request or request_id(),
        "generated_at": _now(),
    }
    if agent is not None:
        meta["profile"] = getattr(agent, "profile", "custom")
    if context:
        meta["context"] = context
    return meta


def attach(data: Any, meta: dict[str, Any], *, extra: dict[str, Any] | None = None) -> dict[str, Any]:
    """Attach ``_meta`` without changing a tool's established top-level shape."""
    merged = dict(data) if isinstance(data, dict) else {"result": data}
    if extra:
        merged.update(extra)
    merged["_meta"] = {**meta, **(merged.get("_meta") or {})}
    return merged


def paginate(
    items: list[Any],
    *,
    page: int | None = None,
    page_size: int | None = None,
    default_page_size: int = 50,
    max_page_size: int = 500,
) -> tuple[list[Any], dict[str, Any]]:
    total = len(items)
    size = max(1, min(int(page_size or default_page_size), max_page_size))
    current = max(1, int(page or 1))
    start = (current - 1) * size
    window = items[start : start + size]
    has_more = start + size < total
    meta = {
        "total": total,
        "page": current,
        "page_size": size,
        "has_more": has_more,
        "next_page": current + 1 if has_more else None,
        "next_cursor": str(current + 1) if has_more else None,
    }
    return window, meta


def truncate_text(text: str, limit_bytes: int) -> tuple[str, dict[str, Any]]:
    encoded = (text or "").encode("utf-8", errors="replace")
    if len(encoded) <= limit_bytes:
        return text, {
            "truncated": False,
            "original_bytes": len(encoded),
            "returned_bytes": len(encoded),
            "limit_bytes": limit_bytes,
        }
    truncated = encoded[: max(0, limit_bytes)].decode("utf-8", errors="replace")
    return truncated, {
        "truncated": True,
        "original_bytes": len(encoded),
        "returned_bytes": len(truncated.encode("utf-8", errors="replace")),
        "limit_bytes": limit_bytes,
    }


def apply_output_budget(payload: dict[str, Any], limit_bytes: int) -> dict[str, Any]:
    """Trim the largest string fields until the JSON payload fits the budget."""
    _PROTECTED_FIELDS = {
        "id",
        "lease_id",
        "request_id",
        "queue_id",
        "bundle_id",
        "reservation_id",
        "approval_id",
        "published_server_id",
        "agent_id",
        "server_ref",
        "code",
        "status",
        "tool",
        "version",
        "mode",
        "created_at",
        "expires_at",
        "deadline",
        "heartbeat_at",
    }
    try:
        size = len(json.dumps(payload, ensure_ascii=False, default=str).encode("utf-8"))
    except (TypeError, ValueError):
        return payload
    if size <= limit_bytes:
        return payload

    original = size
    candidate = dict(payload)
    strings: list[tuple[int, str]] = []

    def collect(node: Any, path: tuple[str, ...]) -> None:
        if isinstance(node, dict):
            for key, value in node.items():
                if key == "_meta":
                    continue
                collect(value, (*path, key))
        elif isinstance(node, list):
            for index, value in enumerate(node[:50]):
                collect(value, (*path, str(index)))
        elif isinstance(node, str):
            final = path[-1] if path else ""
            if final in _PROTECTED_FIELDS:
                return
            strings.append((len(node.encode("utf-8")), ".".join(path)))

    collect(candidate, ())
    strings.sort(reverse=True)
    for _length, path in strings:
        if size <= limit_bytes:
            break
        _set_path(candidate, path, "[truncated]")
        size = len(json.dumps(candidate, ensure_ascii=False, default=str).encode("utf-8"))
    meta = dict(candidate.get("_meta") or {})
    meta["truncation"] = {
        "truncated": True,
        "original_bytes": original,
        "returned_bytes": size,
        "limit_bytes": limit_bytes,
    }
    candidate["_meta"] = meta
    return candidate


def _set_path(node: Any, path: str, value: Any) -> None:
    parts = path.split(".") if path else []
    current = node
    for part in parts[:-1]:
        if isinstance(current, list):
            index = int(part)
            if index >= len(current):
                return
            current = current[index]
        elif isinstance(current, dict):
            current = current.get(part)
        else:
            return
        if current is None:
            return
    if not parts:
        return
    last = parts[-1]
    if isinstance(current, list):
        index = int(last)
        if index < len(current):
            current[index] = value
    elif isinstance(current, dict) and last in current:
        current[last] = value


def error_payload(exc: AppError, *, request: str | None = None) -> dict[str, Any]:
    entry = ERROR_CATALOGUE.get(exc.code, {})
    return {
        "error": {
            "code": exc.code,
            "message": exc.message,
            "retryable": entry.get("retryable", False),
            "category": entry.get("category", "server"),
            "remediation": entry.get("remediation")
            or "Inspect the message and adjust the request.",
            "details": exc.details or {},
        },
        "_meta": {
            "request_id": request or request_id(),
            "generated_at": _now(),
        },
    }


def error_json(exc: AppError, *, request: str | None = None) -> str:
    return json.dumps(error_payload(exc, request=request), ensure_ascii=False, default=str)
