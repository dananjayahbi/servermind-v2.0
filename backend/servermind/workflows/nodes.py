"""Workflow node extension registry (DEV-07)."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from servermind.core.errors import ValidationError


@dataclass(slots=True)
class WorkflowNodeContext:
    """The stable surface a custom workflow node receives."""

    engine: Any
    node: dict[str, Any]
    execution_id: str
    connection_id: str
    variables: dict[str, Any]
    completed: dict[str, Any]
    logs: list[dict[str, Any]]
    dry_run: bool
    plugin: str | None = None

    def interpolate(self, value: str) -> str:
        from servermind.workflows.engine import interpolate

        resolver = getattr(self.engine, "secret_resolver", None)
        return interpolate(value, self.variables, resolver)

    def log(self, message: str, level: str = "info") -> None:
        self.logs.append({"level": level, "message": message})

    def last_output(self) -> str:
        if not self.completed:
            return ""
        last = list(self.completed.values())[-1]
        return str((last or {}).get("output") or "")

    def last_exit_code(self) -> int:
        if not self.completed:
            return 0
        last = list(self.completed.values())[-1]
        return int((last or {}).get("exit_code") or 0)


NodeHandler = Callable[[WorkflowNodeContext, dict[str, Any]], Awaitable[dict[str, Any]] | dict[str, Any]]


@dataclass(frozen=True, slots=True)
class WorkflowNodeSpec:
    type: str
    label: str
    description: str
    handler: NodeHandler = field(compare=False, repr=False)
    category: str = "custom"
    version: str = "1.0.0"
    inputs: dict[str, Any] = field(default_factory=dict)
    outputs: dict[str, Any] = field(default_factory=dict)
    plugin: str | None = None

    def public(self) -> dict[str, Any]:
        return {
            "type": self.type,
            "label": self.label,
            "description": self.description,
            "category": self.category,
            "version": self.version,
            "inputs": self.inputs,
            "outputs": self.outputs,
            "plugin": self.plugin,
        }


NODE_REGISTRY: dict[str, WorkflowNodeSpec] = {}
RESERVED_TYPES = {
    "command",
    "script",
    "file_write",
    "file_upload",
    "local_path_upload",
    "local_build",
    "variable",
    "delay",
    "condition",
    "switch",
    "validation",
    "loop",
    "pool_loop",
    "subworkflow",
    "approval",
    "http",
    "database_query",
    "notification",
    "wait",
    "artifact",
    "compensation",
    "deploy_release",
    "package_artifact",
    "verify_checksum",
    "stage_release",
    "service_reload",
    "health_check",
    "switch_current",
    "rollback_release",
    "prune_releases",
}


def register_workflow_node(
    node_type: str,
    handler: NodeHandler,
    *,
    label: str | None = None,
    description: str = "",
    category: str = "custom",
    version: str = "1.0.0",
    inputs: dict[str, Any] | None = None,
    outputs: dict[str, Any] | None = None,
    plugin: str | None = None,
) -> WorkflowNodeSpec:
    node_type = str(node_type or "").strip()
    if not node_type or not node_type.replace("_", "").isalnum():
        raise ValidationError("Workflow node type must be an alphanumeric identifier")
    if node_type in RESERVED_TYPES:
        raise ValidationError(f"Workflow node type '{node_type}' is reserved")
    spec = WorkflowNodeSpec(
        type=node_type,
        label=label or node_type.replace("_", " ").title(),
        description=description,
        handler=handler,
        category=category,
        version=version,
        inputs=inputs or {},
        outputs=outputs or {},
        plugin=plugin,
    )
    NODE_REGISTRY[node_type] = spec
    return spec


def unregister_workflow_node(node_type: str) -> None:
    NODE_REGISTRY.pop(node_type, None)


def get_workflow_node(node_type: str) -> WorkflowNodeSpec | None:
    return NODE_REGISTRY.get(node_type)


def list_workflow_nodes() -> list[dict[str, Any]]:
    return [spec.public() for spec in sorted(NODE_REGISTRY.values(), key=lambda item: item.type)]


def reset_workflow_nodes() -> None:
    NODE_REGISTRY.clear()
