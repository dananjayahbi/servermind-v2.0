"""Runtime MCP tool registration for plugins (DEV-08)."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from servermind.core.errors import ValidationError
from servermind.mcp.catalog import ALL_SCOPES, TOOL_SPECS, ToolSpec, _out

CUSTOM_TOOL_SPECS: dict[str, CustomToolSpec] = {}


@dataclass(slots=True)
class ToolCallContext:
    agent: Any
    operations: Any
    settings: Any
    audit: Any | None = None

    def require_scope(self, scope: str) -> None:
        if scope not in (getattr(self.agent, "scopes", None) or []):
            from servermind.core.errors import ForbiddenError

            raise ForbiddenError(f"The agent key does not have the '{scope}' scope")


ToolHandler = Callable[[ToolCallContext, dict[str, Any]], Awaitable[Any] | Any]


@dataclass(frozen=True, slots=True)
class CustomToolSpec:
    name: str
    summary: str
    scopes: tuple[str, ...]
    handler: ToolHandler = field(compare=False, repr=False)
    category: str = "custom"
    version: str = "1.0.0"
    mutating: bool = False
    input_schema: dict[str, Any] = field(default_factory=dict)
    output_schema: dict[str, Any] = field(default_factory=dict)
    plugin: str | None = None

    def public(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "summary": self.summary,
            "scopes": list(self.scopes),
            "category": self.category,
            "version": self.version,
            "mutating": self.mutating,
            "input_schema": self.input_schema,
            "output_schema": self.output_schema,
            "plugin": self.plugin,
        }


def register_custom_tool(
    name: str,
    handler: ToolHandler,
    *,
    summary: str,
    scopes: list[str] | tuple[str, ...] | None = None,
    category: str = "custom",
    version: str = "1.0.0",
    mutating: bool = False,
    input_schema: dict[str, Any] | None = None,
    output_schema: dict[str, Any] | None = None,
    plugin: str | None = None,
) -> CustomToolSpec:
    name = str(name or "").strip()
    if not name or not name.replace("_", "").isalnum():
        raise ValidationError("Custom tool names must be alphanumeric identifiers")
    if name in TOOL_SPECS:
        raise ValidationError(f"MCP tool '{name}' already exists")
    granted = tuple(str(scope) for scope in (scopes or []))
    unknown = [scope for scope in granted if scope not in ALL_SCOPES]
    if unknown:
        raise ValidationError(
            "Custom tools may only request existing scopes",
            details={"unknown_scopes": unknown},
        )
    spec = CustomToolSpec(
        name=name,
        summary=summary,
        scopes=granted,
        handler=handler,
        category=category,
        version=version,
        mutating=mutating,
        input_schema=input_schema or {"type": "object", "properties": {}},
        output_schema=output_schema
        or _out({"tool": {"type": "string"}, "result": {"type": ["object", "null"]}}),
        plugin=plugin,
    )
    CUSTOM_TOOL_SPECS[name] = spec
    TOOL_SPECS[name] = ToolSpec(
        name=name,
        summary=summary,
        scopes=granted,
        category=category,
        version=version,
        mutating=mutating,
        output_schema=spec.output_schema,
    )
    return spec


def unregister_custom_tool(name: str) -> None:
    CUSTOM_TOOL_SPECS.pop(name, None)
    TOOL_SPECS.pop(name, None)


def get_custom_tool(name: str) -> CustomToolSpec | None:
    return CUSTOM_TOOL_SPECS.get(name)


def list_custom_tools() -> list[dict[str, Any]]:
    return [spec.public() for spec in sorted(CUSTOM_TOOL_SPECS.values(), key=lambda item: item.name)]


def reset_custom_tools() -> None:
    for name in list(CUSTOM_TOOL_SPECS):
        unregister_custom_tool(name)
