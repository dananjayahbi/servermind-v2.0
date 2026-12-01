"""Workflow persistence, validation, and execution orchestration."""

from __future__ import annotations

import json
import logging
import re
import secrets
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from servermind.core.errors import ConflictError, NotFoundError, ValidationError, WorkflowError
from servermind.core.events import EVENT, EventBroker
from servermind.core.security import SecretBox
from servermind.db.models import (
    Workflow,
    WorkflowExecution,
    WorkflowHttpAuth,
    WorkflowNodeApproval,
    WorkflowSecret,
    WorkflowSnippet,
    WorkflowTrigger,
    WorkflowVersion,
)
from servermind.db.session import session_scope
from servermind.services.audit import AuditService
from servermind.services.published import PublishedService
from servermind.services.settings import SettingsService
from servermind.services.uploads import UploadService
from servermind.ssh.runtime import SSHRuntime
from servermind.workflows.engine import WorkflowEngine, _topological_sort
from servermind.workflows.templates import build_default_templates

logger = logging.getLogger(__name__)

NODE_TYPES = {
    "trigger",
    "command",
    "script",
    "file_write",
    "file_upload",
    "local_path_upload",
    "local_build",
    "variable",
    "condition",
    "switch",
    "delay",
    "note",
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

TRIGGER_KINDS = {"webhook", "cron", "git", "file", "mcp", "cli"}


def _iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC).isoformat()


class WorkflowService:
    def __init__(
        self,
        *,
        runtime: SSHRuntime,
        engine: WorkflowEngine,
        published: PublishedService,
        uploads: UploadService,
        broker: EventBroker,
        audit: AuditService,
        settings: SettingsService,
        box: SecretBox | None = None,
    ) -> None:
        self.runtime = runtime
        self.engine = engine
        self.published = published
        self.uploads = uploads
        self.broker = broker
        self.audit = audit
        self.settings = settings
        self.box = box
        engine.secret_resolver = self.resolve_secret
        engine.http_auth_resolver = self.resolve_http_auth
        engine.workflow_runner = self.run_subworkflow
        engine.execution_getter = self.get_execution

    # ------------------------------------------------------------------
    # Validation
    # ------------------------------------------------------------------
    def validate_graph(
        self,
        nodes: list[dict[str, Any]],
        edges: list[dict[str, Any]],
        variables: list[dict[str, Any]],
        *,
        inputs: list[dict[str, Any]] | None = None,
        outputs: dict[str, Any] | None = None,
        limits: dict[str, Any] | None = None,
    ) -> None:
        if (
            not isinstance(nodes, list)
            or not isinstance(edges, list)
            or not isinstance(variables, list)
        ):
            raise ValidationError("nodes, edges, and variables must be arrays")
        if len(nodes) > 300:
            raise ValidationError("A workflow may contain at most 300 nodes")
        if len(edges) > 600:
            raise ValidationError("A workflow may contain at most 600 edges")
        ids: set[str] = set()
        for node in nodes:
            if not isinstance(node, dict) or not node.get("id"):
                raise ValidationError("Every node requires an id")
            if node["id"] in ids:
                raise ValidationError(f"Duplicate node id: {node['id']}")
            ids.add(node["id"])
            if node.get("type") not in NODE_TYPES:
                raise ValidationError(f"Unknown node type: {node.get('type')}")
            if not isinstance(node.get("position"), dict):
                raise ValidationError(f"Node {node['id']} requires a position")
            if not isinstance(node.get("data"), dict):
                raise ValidationError(f"Node {node['id']} requires data")
            data = node["data"]
            for key in ("rollback", "compensate"):
                if key in data and data[key] is not None and not isinstance(data[key], str):
                    raise ValidationError(f"Node {node['id']} {key} must be text")
            retry = data.get("retry")
            if retry is not None:
                if not isinstance(retry, dict):
                    raise ValidationError(f"Node {node['id']} retry must be an object")
                try:
                    attempts = int(retry.get("attempts", 1))
                except (TypeError, ValueError) as exc:
                    raise ValidationError(f"Node {node['id']} retry.attempts must be a number") from exc
                if not 1 <= attempts <= 20:
                    raise ValidationError(f"Node {node['id']} retry.attempts must be 1..20")
            parent = data.get("parent_loop")
            if parent is not None and parent not in ids and parent != node["id"]:
                # Parent loops may be declared later; a second pass checks them.
                pass
        for edge in edges:
            if edge.get("source") not in ids or edge.get("target") not in ids:
                raise ValidationError("Every edge must connect existing nodes")
            condition = edge.get("condition") or (edge.get("data") or {}).get("condition")
            if condition is not None and not isinstance(condition, str):
                raise ValidationError("Edge conditions must be text")
        for node in nodes:
            parent = (node.get("data") or {}).get("parent_loop")
            if parent and parent not in ids:
                raise ValidationError(f"Loop parent '{parent}' does not exist")
        keys: set[str] = set()
        for variable in variables:
            key = str(variable.get("key") or "").strip()
            if not key:
                raise ValidationError("Every workflow variable requires a key")
            if key in keys:
                raise ValidationError(f"Duplicate variable key: {key}")
            keys.add(key)
            var_type = str(variable.get("type") or "string").lower()
            if var_type not in {"string", "number", "boolean", "json", "secret", "enum"}:
                raise ValidationError(f"Variable '{key}' has an unsupported type: {var_type}")
            if var_type == "enum" and not (
                isinstance(variable.get("options"), list) and variable["options"]
            ):
                raise ValidationError(f"Enum variable '{key}' requires options")
        input_keys: set[str] = set()
        for item in inputs or []:
            key = str(item.get("key") or "").strip()
            if not key:
                raise ValidationError("Every workflow input requires a key")
            if key in input_keys:
                raise ValidationError(f"Duplicate input key: {key}")
            input_keys.add(key)
        if outputs is not None and not isinstance(outputs, dict):
            raise ValidationError("outputs must be an object")
        if limits is not None:
            if not isinstance(limits, dict):
                raise ValidationError("limits must be an object")
            if "max_parallel_nodes" in limits and not 1 <= int(limits["max_parallel_nodes"]) <= 64:
                raise ValidationError("limits.max_parallel_nodes must be 1..64")
            if "max_duration_sec" in limits and int(limits["max_duration_sec"]) < 0:
                raise ValidationError("limits.max_duration_sec must be >= 0")
        try:
            _topological_sort(nodes, edges)
        except Exception as exc:
            raise ValidationError(str(exc)) from exc

    # ------------------------------------------------------------------
    # CRUD
    # ------------------------------------------------------------------
    def _summary(self, row: Workflow) -> dict[str, Any]:
        return {
            "id": row.id,
            "name": row.name,
            "description": row.description,
            "tags": row.tags or [],
            "node_count": len(row.nodes or []),
            "variable_count": len(row.variables or []),
            "template_key": row.template_key,
            "version": row.version,
            "published": row.published,
            "published_version": row.published_version,
            "concurrency_group": row.concurrency_group,
            "created_at": _iso(row.created_at),
            "updated_at": _iso(row.updated_at),
        }

    def _full(self, row: Workflow) -> dict[str, Any]:
        return {
            "id": row.id,
            "name": row.name,
            "description": row.description,
            "nodes": row.nodes or [],
            "edges": row.edges or [],
            "variables": row.variables or [],
            "tags": row.tags or [],
            "template_key": row.template_key,
            "version": row.version,
            "published": row.published,
            "published_version": row.published_version,
            "inputs": row.inputs or [],
            "outputs": row.outputs or {},
            "limits": row.limits or {},
            "concurrency_group": row.concurrency_group,
            "created_at": _iso(row.created_at),
            "updated_at": _iso(row.updated_at),
        }

    def list(self) -> list[dict[str, Any]]:
        with session_scope() as db:
            rows = db.query(Workflow).order_by(Workflow.updated_at.desc()).all()
            return [self._summary(row) for row in rows]

    def get(self, workflow_id: str) -> dict[str, Any]:
        with session_scope() as db:
            row = db.get(Workflow, workflow_id)
            if row is None:
                raise NotFoundError("Workflow not found", details={"workflow_id": workflow_id})
            return self._full(row)

    def create(self, data: dict[str, Any]) -> dict[str, Any]:
        name = str(data.get("name") or "").strip()
        if not name:
            raise ValidationError("Workflow name is required")
        nodes = data.get("nodes") or []
        edges = data.get("edges") or []
        variables = data.get("variables") or []
        inputs = data.get("inputs") or []
        outputs = data.get("outputs") or {}
        limits = data.get("limits") or {}
        self.validate_graph(
            nodes, edges, variables, inputs=inputs, outputs=outputs, limits=limits
        )
        with session_scope() as db:
            row = Workflow(
                name=name[:160],
                description=data.get("description"),
                nodes=nodes,
                edges=edges,
                variables=variables,
                tags=[str(tag) for tag in (data.get("tags") or [])],
                template_key=data.get("template_key"),
                version=1,
                published=bool(data.get("published", False)),
                published_version=None,
                inputs=inputs,
                outputs=outputs,
                limits=limits,
                concurrency_group=(data.get("concurrency_group") or None),
            )
            db.add(row)
            db.flush()
            result = self._full(row)
        self.broker.publish(EVENT["WORKFLOW"], {"action": "created", "workflow": result})
        return result

    def update(self, workflow_id: str, data: dict[str, Any]) -> dict[str, Any]:
        with session_scope() as db:
            row = db.get(Workflow, workflow_id)
            if row is None:
                raise NotFoundError("Workflow not found", details={"workflow_id": workflow_id})
            name = str(data.get("name", row.name)).strip()
            if not name:
                raise ValidationError("Workflow name is required")
            nodes = data.get("nodes", row.nodes or [])
            edges = data.get("edges", row.edges or [])
            variables = data.get("variables", row.variables or [])
            inputs = data.get("inputs", row.inputs or [])
            outputs = data.get("outputs", row.outputs or {})
            limits = data.get("limits", row.limits or {})
            self.validate_graph(
                nodes, edges, variables, inputs=inputs, outputs=outputs, limits=limits
            )
            row.name = name[:160]
            row.description = data.get("description", row.description)
            row.nodes = nodes
            row.edges = edges
            row.variables = variables
            row.tags = [str(tag) for tag in data.get("tags", row.tags or [])]
            row.inputs = inputs
            row.outputs = outputs
            row.limits = limits
            if "concurrency_group" in data:
                row.concurrency_group = data.get("concurrency_group") or None
            db.flush()
            result = self._full(row)
        self.broker.publish(EVENT["WORKFLOW"], {"action": "updated", "workflow": result})
        return result

    def delete(self, workflow_id: str) -> None:
        with session_scope() as db:
            row = db.get(Workflow, workflow_id)
            if row is None:
                raise NotFoundError("Workflow not found", details={"workflow_id": workflow_id})
            running = (
                db.query(WorkflowExecution)
                .filter(
                    WorkflowExecution.workflow_id == workflow_id,
                    WorkflowExecution.status.in_(["PENDING", "RUNNING"]),
                )
                .count()
            )
            if running:
                raise ConflictError("Cancel running executions before deleting this workflow")
            db.delete(row)
        self.broker.publish(EVENT["WORKFLOW"], {"action": "deleted", "workflow_id": workflow_id})

    def duplicate(self, workflow_id: str) -> dict[str, Any]:
        original = self.get(workflow_id)
        return self.create(
            {
                "name": f"{original['name']} (copy)",
                "description": original.get("description"),
                "nodes": original["nodes"],
                "edges": original["edges"],
                "variables": original["variables"],
                "tags": original.get("tags", []),
            }
        )

    def templates(self) -> list[dict[str, Any]]:
        return build_default_templates()

    # ------------------------------------------------------------------
    # Versions, drafts, and contracts
    # ------------------------------------------------------------------
    def _version_public(self, row: WorkflowVersion) -> dict[str, Any]:
        return {
            "id": row.id,
            "workflow_id": row.workflow_id,
            "version": row.version,
            "name": row.name,
            "description": row.description,
            "nodes": row.nodes or [],
            "edges": row.edges or [],
            "variables": row.variables or [],
            "inputs": row.inputs or [],
            "outputs": row.outputs or {},
            "limits": row.limits or {},
            "concurrency_group": row.concurrency_group,
            "notes": row.notes,
            "created_by": row.created_by,
            "created_at": _iso(row.created_at),
            "published_at": _iso(row.published_at),
        }

    def publish(
        self, workflow_id: str, *, notes: str | None = None, actor: str = "operator"
    ) -> dict[str, Any]:
        with session_scope() as db:
            row = db.get(Workflow, workflow_id)
            if row is None:
                raise NotFoundError("Workflow not found", details={"workflow_id": workflow_id})
            version = int(row.version or 1) + 1
            snapshot = WorkflowVersion(
                workflow_id=workflow_id,
                version=version,
                name=row.name,
                description=row.description,
                nodes=row.nodes or [],
                edges=row.edges or [],
                variables=row.variables or [],
                inputs=row.inputs or [],
                outputs=row.outputs or {},
                limits=row.limits or {},
                concurrency_group=row.concurrency_group,
                notes=notes,
                created_by=actor,
                published_at=datetime.now(UTC),
            )
            db.add(snapshot)
            row.version = version
            row.published = True
            row.published_version = version
            db.flush()
            result = self._version_public(snapshot)
        self.broker.publish(EVENT["WORKFLOW"], {"action": "published", "version": result})
        self.audit.emit(
            category="WORKFLOW",
            level="INFO",
            action="workflow.published",
            message=f"Published workflow version {result['version']}",
            actor_type="OPERATOR",
            actor_name=actor,
            payload={"workflow_id": workflow_id, "version": result["version"]},
        )
        return result

    def versions(self, workflow_id: str) -> list[dict[str, Any]]:
        with session_scope() as db:
            rows = (
                db.query(WorkflowVersion)
                .filter(WorkflowVersion.workflow_id == workflow_id)
                .order_by(WorkflowVersion.version.desc())
                .all()
            )
            return [self._version_public(row) for row in rows]

    def get_version(self, workflow_id: str, version: int) -> dict[str, Any]:
        with session_scope() as db:
            row = (
                db.query(WorkflowVersion)
                .filter(
                    WorkflowVersion.workflow_id == workflow_id,
                    WorkflowVersion.version == version,
                )
                .first()
            )
            if row is None:
                raise NotFoundError("Workflow version not found")
            return self._version_public(row)

    def restore_version(
        self, workflow_id: str, version: int, *, actor: str = "operator"
    ) -> dict[str, Any]:
        snapshot = self.get_version(workflow_id, version)
        return self.update(
            workflow_id,
            {
                "name": snapshot["name"],
                "description": snapshot["description"],
                "nodes": snapshot["nodes"],
                "edges": snapshot["edges"],
                "variables": snapshot["variables"],
                "inputs": snapshot["inputs"],
                "outputs": snapshot["outputs"],
                "limits": snapshot["limits"],
                "concurrency_group": snapshot["concurrency_group"],
            },
        )

    def _graph_for_run(
        self, workflow: dict[str, Any], *, version: int | None, use_draft: bool
    ) -> tuple[dict[str, Any], int | None]:
        if version is not None:
            snapshot = self.get_version(workflow["id"], version)
            return snapshot, version
        if not use_draft and workflow.get("published_version"):
            snapshot = self.get_version(workflow["id"], int(workflow["published_version"]))
            return snapshot, int(workflow["published_version"])
        return workflow, workflow.get("version")

    # ------------------------------------------------------------------
    # Execution
    # ------------------------------------------------------------------
    def _execution_public(
        self, row: WorkflowExecution, workflow_name: str | None = None
    ) -> dict[str, Any]:
        return {
            "id": row.id,
            "workflow_id": row.workflow_id,
            "workflow_name": workflow_name,
            "workflow_version": row.workflow_version,
            "target_connection_id": row.target_connection_id,
            "target_published_server_id": row.target_published_server_id,
            "target_label": row.target_label,
            "status": row.status,
            "variables": row.variables or {},
            "logs": row.logs or [],
            "error": row.error,
            "triggered_by": row.triggered_by,
            "trigger": row.trigger,
            "dry_run": row.dry_run,
            "mode": row.mode,
            "checkpoint": row.checkpoint or {},
            "outputs": row.outputs or {},
            "artifacts": row.artifacts or [],
            "compensations": row.compensations or [],
            "metrics": row.metrics or {},
            "parent_execution_id": row.parent_execution_id,
            "resumed_from": row.resumed_from,
            "pause_requested": row.pause_requested,
            "step_mode": row.step_mode,
            "concurrency_group": row.concurrency_group,
            "limits": row.limits or {},
            "started_at": _iso(row.started_at),
            "completed_at": _iso(row.completed_at),
            "created_at": _iso(row.created_at),
        }

    def list_executions(
        self,
        *,
        workflow_id: str | None = None,
        status: str | None = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        with session_scope() as db:
            q = db.query(WorkflowExecution)
            if workflow_id:
                q = q.filter(WorkflowExecution.workflow_id == workflow_id)
            if status:
                q = q.filter(WorkflowExecution.status == status.upper())
            rows = (
                q.order_by(WorkflowExecution.started_at.desc()).limit(max(1, min(limit, 200))).all()
            )
            return [self._execution_public(row) for row in rows]

    def get_execution(self, execution_id: str) -> dict[str, Any]:
        with session_scope() as db:
            row = db.get(WorkflowExecution, execution_id)
            if row is None:
                raise NotFoundError("Execution not found", details={"execution_id": execution_id})
            return self._execution_public(row, row.workflow.name if row.workflow else None)

    def _resolve_target(
        self, *, target_connection_id: str | None, target_published_server_id: str | None
    ) -> tuple[str, str, str | None]:
        if target_published_server_id:
            server = self.published.get(target_published_server_id)
            connection_id = server["connection_id"]
            label = f"{server['alias']} ({server['profile']['hostname']})"
            connection = self.runtime.require(connection_id)
            if connection.state != "CONNECTED":
                raise WorkflowError(
                    f"Published server is not connected (state: {connection.state})",
                    details={"server": server["alias"], "state": connection.state},
                )
            return connection_id, label, server["id"]
        if target_connection_id:
            connection = self.runtime.require(target_connection_id)
            if connection.state != "CONNECTED":
                raise WorkflowError(
                    f"Connection is not available (state: {connection.state})",
                    details={"connection_id": target_connection_id, "state": connection.state},
                )
            label = f"{connection.profile.display_name} ({connection.profile.hostname})"
            return target_connection_id, label, None
        raise ValidationError("A target connection or published server is required")

    def _merge_variables(
        self, workflow: dict[str, Any], provided: dict[str, Any]
    ) -> dict[str, Any]:
        variables: dict[str, Any] = {}
        for definition in workflow.get("variables", []):
            key = definition.get("key")
            if not key:
                continue
            default = definition.get("default", "")
            var_type = str(definition.get("type") or "string").lower()
            if var_type == "boolean":
                default = bool(default)
            elif var_type == "number" and default not in ("", None):
                try:
                    default = float(default)
                except (TypeError, ValueError):
                    default = 0
            variables[key] = default
        for key, value in (provided or {}).items():
            variables[str(key)] = value
        for item in workflow.get("inputs", []):
            key = item.get("key")
            if not key:
                continue
            variables.setdefault(key, item.get("default", ""))
            if provided.get(key) is not None:
                variables[key] = provided[key]
        missing = [
            definition.get("label") or definition["key"]
            for definition in workflow.get("variables", [])
            if definition.get("required")
            and (
                variables.get(definition.get("key")) in (None, "")
                or str(variables.get(definition.get("key"))).strip() == ""
            )
        ]
        if missing:
            raise ValidationError(f"Missing required variables: {', '.join(missing)}")
        for definition in workflow.get("variables", []):
            key = definition.get("key")
            if not key:
                continue
            value = variables.get(key)
            var_type = str(definition.get("type") or "string").lower()
            if var_type == "number" and value not in (None, ""):
                try:
                    variables[key] = float(value)
                except (TypeError, ValueError) as exc:
                    raise ValidationError(f"Variable '{key}' must be a number") from exc
            elif var_type == "boolean":
                if isinstance(value, bool):
                    continue
                if str(value).lower() in {"true", "1", "yes"}:
                    variables[key] = True
                elif str(value).lower() in {"false", "0", "no", ""}:
                    variables[key] = False
                else:
                    raise ValidationError(f"Variable '{key}' must be a boolean")
            elif var_type == "json" and value not in (None, ""):
                try:
                    variables[key] = json.loads(value) if isinstance(value, str) else value
                except json.JSONDecodeError as exc:
                    raise ValidationError(f"Variable '{key}' must be valid JSON") from exc
            elif var_type == "enum":
                options = [str(item) for item in definition.get("options") or []]
                if str(value) not in options:
                    raise ValidationError(
                        f"Variable '{key}' must be one of: {', '.join(options)}"
                    )
            pattern = definition.get("pattern")
            if pattern and value not in (None, "") and re.search(str(pattern), str(value)) is None:
                raise ValidationError(f"Variable '{key}' does not match its pattern")
        for item in workflow.get("inputs", []):
            key = item.get("key")
            if not key:
                continue
            if item.get("required") and provided.get(key) in (None, ""):
                raise ValidationError(f"Missing required input: {item.get('label') or key}")
        return variables

    async def run(
        self,
        *,
        workflow_id: str,
        target_connection_id: str | None,
        target_published_server_id: str | None,
        variables: dict[str, Any] | None = None,
        triggered_by: str = "operator",
        dry_run: bool = False,
        version: int | None = None,
        use_draft: bool = False,
        trigger: str = "manual",
        parent_execution_id: str | None = None,
        step_mode: bool = False,
        limits: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        workflow = self.get(workflow_id)
        graph, graph_version = self._graph_for_run(
            workflow, version=version, use_draft=use_draft
        )
        connection_id, label, published_id = self._resolve_target(
            target_connection_id=target_connection_id,
            target_published_server_id=target_published_server_id,
        )
        merged = self._merge_variables(graph, variables or {})
        merged = {key: value for key, value in merged.items()}
        merged.update({f"workflow.{key}": value for key, value in (variables or {}).items()})
        stored_variables = dict(merged)
        for definition in [*(graph.get("variables") or []), *(graph.get("inputs") or [])]:
            if str(definition.get("type") or "").lower() == "secret":
                key = definition.get("key")
                if key:
                    stored_variables[key] = "***"
        run_limits = dict(graph.get("limits") or {})
        run_limits.update(limits or {})
        group = graph.get("concurrency_group") or workflow.get("concurrency_group")
        if group:
            max_parallel = int(self.settings.get("max_parallel_workflows_per_workflow", 4))
            with session_scope() as db:
                active = (
                    db.query(WorkflowExecution)
                    .filter(
                        WorkflowExecution.concurrency_group == group,
                        WorkflowExecution.status.in_(["PENDING", "RUNNING", "PAUSED", "WAITING_APPROVAL"]),
                    )
                    .count()
                )
            if active >= max_parallel:
                raise ConflictError(
                    f"Concurrency group '{group}' already has {active} active run(s)",
                    details={"group": group, "limit": max_parallel},
                )
        with session_scope() as db:
            row = WorkflowExecution(
                workflow_id=workflow_id,
                target_connection_id=connection_id,
                target_published_server_id=published_id,
                target_label=label,
                status="PENDING",
                variables=stored_variables,
                logs=[],
                triggered_by=triggered_by,
                trigger=trigger,
                dry_run=dry_run,
                mode="DRY_RUN" if dry_run else "RUN",
                workflow_version=graph_version,
                graph={
                    "nodes": graph.get("nodes", []),
                    "edges": graph.get("edges", []),
                    "variables": graph.get("variables", []),
                    "inputs": graph.get("inputs", []),
                    "outputs": graph.get("outputs", {}),
                    "limits": run_limits,
                    "name": graph.get("name"),
                    "id": workflow_id,
                },
                limits=run_limits,
                concurrency_group=group,
                parent_execution_id=parent_execution_id,
                step_mode=step_mode,
            )
            db.add(row)
            db.flush()
            execution = self._execution_public(row, workflow["name"])
        await self.engine.start(
            execution_id=execution["id"],
            workflow={
                **graph,
                "id": workflow_id,
                "name": graph.get("name") or workflow["name"],
                "limits": run_limits,
            },
            connection_id=connection_id,
            variables=merged,
            target_label=label,
            published_server_id=published_id,
            options={
                "dry_run": dry_run,
                "mode": execution["mode"],
                "limits": run_limits,
                "step_mode": step_mode,
                "max_parallel_nodes": run_limits.get("max_parallel_nodes"),
            },
        )
        self.broker.publish(EVENT["WORKFLOW"], {"action": "queued", "execution": execution})
        return execution

    async def run_many(
        self,
        *,
        workflow_id: str,
        targets: list[dict[str, str | None]],
        variables: dict[str, Any] | None = None,
        triggered_by: str = "operator",
        dry_run: bool = False,
    ) -> list[dict[str, Any]]:
        if not targets:
            raise ValidationError("At least one target is required")
        max_parallel = int(self.settings.get("max_parallel_workflows", 8))
        if len(targets) > max_parallel:
            raise ValidationError(
                f"At most {max_parallel} parallel targets are allowed",
                details={"max_parallel": max_parallel},
            )
        executions = []
        for target in targets:
            executions.append(
                await self.run(
                    workflow_id=workflow_id,
                    target_connection_id=target.get("connection_id"),
                    target_published_server_id=target.get("published_server_id"),
                    variables=variables,
                    triggered_by=triggered_by,
                    dry_run=dry_run,
                )
            )
        return executions

    def cancel(self, execution_id: str) -> dict[str, Any]:
        with session_scope() as db:
            row = db.get(WorkflowExecution, execution_id)
            if row is None:
                raise NotFoundError("Execution not found", details={"execution_id": execution_id})
            if row.status not in {"PENDING", "RUNNING", "PAUSED", "WAITING_APPROVAL"}:
                raise ConflictError(f"Execution is already {row.status.lower()}")
            row.cancel_requested = True
            row.status = "CANCELLED"
            row.completed_at = datetime.now(UTC)
            db.flush()
            data = self._execution_public(row, row.workflow.name if row.workflow else None)
        self.engine.cancel(execution_id)
        self.broker.publish(EVENT["WORKFLOW"], {"action": "cancelling", "execution": data})
        return data

    def pause(self, execution_id: str, *, actor: str = "operator") -> dict[str, Any]:
        with session_scope() as db:
            row = db.get(WorkflowExecution, execution_id)
            if row is None:
                raise NotFoundError("Execution not found")
            if row.status not in {"PENDING", "RUNNING"}:
                raise ConflictError(f"Execution is {row.status.lower()} and cannot be paused")
            row.pause_requested = True
            row.status = "PAUSED"
            data = self._execution_public(row, row.workflow.name if row.workflow else None)
        self.engine.pause(execution_id)
        self.broker.publish(EVENT["WORKFLOW"], {"action": "paused", "execution": data})
        self.audit.emit(
            category="WORKFLOW",
            level="INFO",
            action="workflow.paused",
            message="Workflow execution paused",
            actor_type="OPERATOR",
            actor_name=actor,
            correlation_id=execution_id,
        )
        return data

    def resume(self, execution_id: str, *, actor: str = "operator") -> dict[str, Any]:
        with session_scope() as db:
            row = db.get(WorkflowExecution, execution_id)
            if row is None:
                raise NotFoundError("Execution not found")
            if row.status != "PAUSED":
                raise ConflictError(f"Execution is {row.status.lower()} and cannot be resumed")
            row.pause_requested = False
            row.status = "RUNNING"
            data = self._execution_public(row, row.workflow.name if row.workflow else None)
        self.engine.resume(execution_id)
        self.broker.publish(EVENT["WORKFLOW"], {"action": "resumed", "execution": data})
        self.audit.emit(
            category="WORKFLOW",
            level="INFO",
            action="workflow.resumed",
            message="Workflow execution resumed",
            actor_type="OPERATOR",
            actor_name=actor,
            correlation_id=execution_id,
        )
        return data

    def step(self, execution_id: str, *, actor: str = "operator") -> dict[str, Any]:
        with session_scope() as db:
            row = db.get(WorkflowExecution, execution_id)
            if row is None:
                raise NotFoundError("Execution not found")
            if row.status not in {"PAUSED", "RUNNING", "PENDING"}:
                raise ConflictError(f"Execution is {row.status.lower()} and cannot be stepped")
            row.pause_requested = False
            row.step_mode = True
            row.status = "RUNNING"
            data = self._execution_public(row, row.workflow.name if row.workflow else None)
        self.engine.step(execution_id)
        self.broker.publish(EVENT["WORKFLOW"], {"action": "stepped", "execution": data})
        return data

    def pending_approvals(self, execution_id: str | None = None) -> list[dict[str, Any]]:
        with session_scope() as db:
            query = db.query(WorkflowNodeApproval).filter(
                WorkflowNodeApproval.status == "PENDING"
            )
            if execution_id:
                query = query.filter(WorkflowNodeApproval.execution_id == execution_id)
            rows = query.order_by(WorkflowNodeApproval.requested_at.desc()).all()
            return [
                {
                    "id": row.id,
                    "execution_id": row.execution_id,
                    "node_id": row.node_id,
                    "node_label": row.node_label,
                    "status": row.status,
                    "payload": row.payload or {},
                    "requested_at": _iso(row.requested_at),
                }
                for row in rows
            ]

    def approve(
        self,
        execution_id: str,
        node_id: str,
        *,
        approved: bool = True,
        note: str | None = None,
        actor: str = "operator",
    ) -> dict[str, Any]:
        with session_scope() as db:
            row = (
                db.query(WorkflowNodeApproval)
                .filter(
                    WorkflowNodeApproval.execution_id == execution_id,
                    WorkflowNodeApproval.node_id == node_id,
                    WorkflowNodeApproval.status == "PENDING",
                )
                .order_by(WorkflowNodeApproval.requested_at.desc())
                .first()
            )
            if row is None:
                raise NotFoundError("Pending approval not found")
            row.status = "APPROVED" if approved else "REJECTED"
            row.resolved_at = datetime.now(UTC)
            row.resolved_by = actor
            row.note = note
            execution = db.get(WorkflowExecution, execution_id)
            if execution is not None and execution.status == "WAITING_APPROVAL":
                execution.status = "RUNNING" if approved else "FAILED"
                if not approved:
                    execution.completed_at = datetime.now(UTC)
            db.flush()
            data = {
                "execution_id": execution_id,
                "node_id": node_id,
                "status": row.status,
                "resolved_by": actor,
            }
        self.engine.resolve_approval(execution_id, node_id, approved=approved)
        self.broker.publish(EVENT["WORKFLOW"], {"action": "approval_resolved", "approval": data})
        return data

    async def replay(
        self,
        execution_id: str,
        *,
        from_node: str | None = None,
        execute_remaining: bool = False,
        actor: str = "operator",
    ) -> dict[str, Any]:
        original = self.get_execution(execution_id)
        graph = original.get("checkpoint") or {}
        completed = dict(graph.get("completed") or {})
        if from_node:
            log_ids = [entry.get("node_id") for entry in original.get("logs", [])]
            if from_node not in log_ids:
                raise ValidationError(f"Node '{from_node}' was not part of this execution")
            index = log_ids.index(from_node)
            completed = {
                key: value
                for key, value in completed.items()
                if key in log_ids[:index]
            }
        workflow = self.get(original["workflow_id"])
        with session_scope() as db:
            row = WorkflowExecution(
                workflow_id=original["workflow_id"],
                target_connection_id=original["target_connection_id"],
                target_published_server_id=original["target_published_server_id"],
                target_label=original["target_label"],
                status="PENDING",
                variables=original.get("variables") or {},
                logs=[],
                triggered_by=actor,
                trigger="replay",
                mode="REPLAY_EXECUTE" if execute_remaining else "REPLAY",
                workflow_version=original.get("workflow_version"),
                graph=workflow,
                resumed_from=execution_id,
                outputs=original.get("outputs") or {},
                limits=original.get("limits") or {},
            )
            db.add(row)
            db.flush()
            execution = self._execution_public(row, original.get("workflow_name"))
        self.broker.publish(EVENT["WORKFLOW"], {"action": "replay_queued", "execution": execution})
        await self.engine.start(
            execution_id=execution["id"],
            workflow=workflow,
            connection_id=original.get("target_connection_id") or "",
            variables=original.get("variables") or {},
            target_label=original.get("target_label") or "",
            published_server_id=original.get("target_published_server_id"),
            options={
                "mode": "REPLAY_EXECUTE" if execute_remaining else "REPLAY",
                "limits": original.get("limits") or {},
            },
            replay={
                "completed": completed,
                "variables": original.get("variables") or {},
                "outputs": original.get("outputs") or {},
                "logs": [],
            },
        )
        return execution

    def diff_executions(self, left_id: str, right_id: str) -> dict[str, Any]:
        left = self.get_execution(left_id)
        right = self.get_execution(right_id)
        left_nodes = {
            str(entry.get("node_id")): entry for entry in left.get("logs", [])
        }
        right_nodes = {
            str(entry.get("node_id")): entry for entry in right.get("logs", [])
        }
        node_ids = sorted(set(left_nodes) | set(right_nodes))
        diffs: list[dict[str, Any]] = []
        for node_id in node_ids:
            left_entry = left_nodes.get(node_id)
            right_entry = right_nodes.get(node_id)
            if left_entry == right_entry:
                continue
            diffs.append(
                {
                    "node_id": node_id,
                    "label": (left_entry or right_entry or {}).get("node_label"),
                    "left_status": (left_entry or {}).get("status"),
                    "right_status": (right_entry or {}).get("status"),
                    "left_exit_code": (left_entry or {}).get("exit_code"),
                    "right_exit_code": (right_entry or {}).get("exit_code"),
                    "left_output": (left_entry or {}).get("output"),
                    "right_output": (right_entry or {}).get("output"),
                    "left_error": (left_entry or {}).get("error"),
                    "right_error": (right_entry or {}).get("error"),
                }
            )
        return {
            "left": {
                "id": left_id,
                "status": left.get("status"),
                "duration": (left.get("metrics") or {}).get("duration_seconds"),
            },
            "right": {
                "id": right_id,
                "status": right.get("status"),
                "duration": (right.get("metrics") or {}).get("duration_seconds"),
            },
            "differences": diffs,
            "same_status": left.get("status") == right.get("status"),
        }

    async def resume_execution(self, execution_id: str, *, actor: str = "operator") -> dict[str, Any]:
        with session_scope() as db:
            row = db.get(WorkflowExecution, execution_id)
            if row is None:
                raise NotFoundError("Execution not found")
            if row.status not in {"FAILED", "CANCELLED", "PAUSED", "INTERRUPTED"}:
                raise ConflictError(f"Execution is {row.status.lower()} and cannot be resumed")
            if not row.checkpoint:
                raise ConflictError("Execution has no checkpoint to resume from")
            row.status = "RUNNING"
            row.error = None
            row.completed_at = None
            graph = row.graph or {}
            checkpoint = row.checkpoint or {}
            data = self._execution_public(row, row.workflow.name if row.workflow else None)
            connection_id = row.target_connection_id or ""
            published_id = row.target_published_server_id
        await self.engine.start(
            execution_id=execution_id,
            workflow=graph,
            connection_id=connection_id,
            variables=data.get("variables") or {},
            target_label=data.get("target_label") or "",
            published_server_id=published_id,
            options={
                "mode": "RESUME",
                "limits": data.get("limits") or {},
            },
            resume=checkpoint,
        )
        self.broker.publish(EVENT["WORKFLOW"], {"action": "resumed", "execution": data})
        return data

    def delete_execution(self, execution_id: str) -> None:
        with session_scope() as db:
            row = db.get(WorkflowExecution, execution_id)
            if row is None:
                raise NotFoundError("Execution not found")
            if row.status in {"PENDING", "RUNNING"}:
                raise ConflictError("Cancel the execution before deleting it")
            db.delete(row)

    # ------------------------------------------------------------------
    # Secrets, HTTP auth, snippets
    # ------------------------------------------------------------------
    def _require_box(self) -> SecretBox:
        if self.box is None:
            raise WorkflowError("Secret storage is not configured")
        return self.box

    def resolve_local_secret(self, name: str) -> str | None:
        with session_scope() as db:
            row = db.query(WorkflowSecret).filter(WorkflowSecret.name == name).first()
            if row is not None:
                return self._require_box().decrypt(row.value_enc)
        return None

    def resolve_secret(self, name: str) -> str | None:
        value = self.resolve_local_secret(name)
        if value is not None:
            return value
        resolver = getattr(self, "external_secret_resolver", None)
        if callable(resolver):
            return resolver(name)
        return None

    def list_secrets(self) -> list[dict[str, Any]]:
        with session_scope() as db:
            rows = db.query(WorkflowSecret).order_by(WorkflowSecret.name).all()
            return [
                {
                    "id": row.id,
                    "name": row.name,
                    "description": row.description,
                    "created_by": row.created_by,
                    "updated_at": _iso(row.updated_at),
                }
                for row in rows
            ]

    def create_secret(self, data: dict[str, Any], *, actor: str = "operator") -> dict[str, Any]:
        name = str(data.get("name") or "").strip()
        value = data.get("value")
        if not name or value is None:
            raise ValidationError("Secret name and value are required")
        with session_scope() as db:
            if db.query(WorkflowSecret).filter(WorkflowSecret.name == name).first():
                raise ConflictError(f"A secret named '{name}' already exists")
            row = WorkflowSecret(
                name=name[:80],
                value_enc=self._require_box().encrypt(str(value)),
                description=data.get("description") or None,
                created_by=actor,
            )
            db.add(row)
            db.flush()
            result = {"id": row.id, "name": row.name}
        self.audit.emit(
            category="CONFIG",
            level="INFO",
            action="workflow.secret_created",
            message=f"Created workflow secret '{name}'",
            actor_type="OPERATOR",
            actor_name=actor,
            payload={"secret_id": result["id"]},
        )
        return result

    def update_secret(self, secret_id: str, data: dict[str, Any], *, actor: str = "operator") -> dict[str, Any]:
        with session_scope() as db:
            row = db.get(WorkflowSecret, secret_id)
            if row is None:
                raise NotFoundError("Secret not found")
            if "name" in data:
                name = str(data.get("name") or "").strip()
                if not name:
                    raise ValidationError("Secret name cannot be blank")
                row.name = name[:80]
            if "value" in data and data["value"] is not None:
                row.value_enc = self._require_box().encrypt(str(data["value"]))
            if "description" in data:
                row.description = data.get("description") or None
            db.flush()
            result = {"id": row.id, "name": row.name}
        self.audit.emit(
            category="CONFIG",
            level="INFO",
            action="workflow.secret_updated",
            message=f"Updated workflow secret '{result['name']}'",
            actor_type="OPERATOR",
            actor_name=actor,
            payload={"secret_id": secret_id},
        )
        return result

    def delete_secret(self, secret_id: str, *, actor: str = "operator") -> None:
        with session_scope() as db:
            row = db.get(WorkflowSecret, secret_id)
            if row is None:
                raise NotFoundError("Secret not found")
            name = row.name
            db.delete(row)
        self.audit.emit(
            category="CONFIG",
            level="WARNING",
            action="workflow.secret_deleted",
            message=f"Deleted workflow secret '{name}'",
            actor_type="OPERATOR",
            actor_name=actor,
        )

    def resolve_http_auth(self, name: str) -> dict[str, str]:
        with session_scope() as db:
            row = db.query(WorkflowHttpAuth).filter(WorkflowHttpAuth.name == name).first()
            if row is None:
                raise WorkflowError(f"HTTP auth profile '{name}' not found")
            secret = self._require_box().decrypt(row.secret_enc) if row.secret_enc else None
            kind = row.kind
            if kind == "basic":
                import base64

                token = base64.b64encode(f"{row.username or ''}:{secret or ''}".encode()).decode()
                return {"Authorization": f"Basic {token}"}
            if kind == "header":
                return {row.header_name or "X-API-Key": secret or ""}
            return {"Authorization": f"Bearer {secret or ''}"}

    def list_http_auth(self) -> list[dict[str, Any]]:
        with session_scope() as db:
            rows = db.query(WorkflowHttpAuth).order_by(WorkflowHttpAuth.name).all()
            return [
                {
                    "id": row.id,
                    "name": row.name,
                    "kind": row.kind,
                    "username": row.username,
                    "header_name": row.header_name,
                    "description": row.description,
                    "updated_at": _iso(row.updated_at),
                }
                for row in rows
            ]

    def create_http_auth(self, data: dict[str, Any], *, actor: str = "operator") -> dict[str, Any]:
        name = str(data.get("name") or "").strip()
        kind = str(data.get("kind") or "bearer").lower()
        if not name:
            raise ValidationError("HTTP auth profile name is required")
        if kind not in {"bearer", "basic", "header"}:
            raise ValidationError("kind must be bearer, basic, or header")
        with session_scope() as db:
            if db.query(WorkflowHttpAuth).filter(WorkflowHttpAuth.name == name).first():
                raise ConflictError(f"An HTTP auth profile named '{name}' already exists")
            row = WorkflowHttpAuth(
                name=name[:80],
                kind=kind,
                username=data.get("username") or None,
                secret_enc=self._require_box().encrypt(str(data.get("secret") or "")),
                header_name=data.get("header_name") or None,
                description=data.get("description") or None,
            )
            db.add(row)
            db.flush()
            result = {"id": row.id, "name": row.name, "kind": row.kind}
        self.audit.emit(
            category="CONFIG",
            level="INFO",
            action="workflow.http_auth_created",
            message=f"Created HTTP auth profile '{name}'",
            actor_type="OPERATOR",
            actor_name=actor,
        )
        return result

    def delete_http_auth(self, auth_id: str, *, actor: str = "operator") -> None:
        with session_scope() as db:
            row = db.get(WorkflowHttpAuth, auth_id)
            if row is None:
                raise NotFoundError("HTTP auth profile not found")
            db.delete(row)

    def _snippet_public(self, row: WorkflowSnippet) -> dict[str, Any]:
        return {
            "id": row.id,
            "name": row.name,
            "category": row.category,
            "description": row.description,
            "node": row.node or {},
            "tags": row.tags or [],
            "created_at": _iso(row.created_at),
        }

    def list_snippets(self) -> list[dict[str, Any]]:
        with session_scope() as db:
            rows = db.query(WorkflowSnippet).order_by(WorkflowSnippet.category, WorkflowSnippet.name).all()
            return [self._snippet_public(row) for row in rows]

    def create_snippet(self, data: dict[str, Any], *, actor: str = "operator") -> dict[str, Any]:
        name = str(data.get("name") or "").strip()
        if not name:
            raise ValidationError("Snippet name is required")
        node = data.get("node") or {}
        if not isinstance(node, dict):
            raise ValidationError("Snippet node must be an object")
        with session_scope() as db:
            row = WorkflowSnippet(
                name=name[:120],
                category=str(data.get("category") or "general")[:80],
                description=data.get("description") or None,
                node=node,
                tags=[str(tag) for tag in (data.get("tags") or [])],
            )
            db.add(row)
            db.flush()
            result = self._snippet_public(row)
        self.audit.emit(
            category="WORKFLOW",
            level="INFO",
            action="workflow.snippet_created",
            message=f"Created snippet '{name}'",
            actor_type="OPERATOR",
            actor_name=actor,
        )
        return result

    def delete_snippet(self, snippet_id: str, *, actor: str = "operator") -> None:
        with session_scope() as db:
            row = db.get(WorkflowSnippet, snippet_id)
            if row is None:
                raise NotFoundError("Snippet not found")
            db.delete(row)

    def ensure_defaults(self) -> None:
        with session_scope() as db:
            if db.query(WorkflowSnippet).count() == 0:
                defaults = [
                    ("Check service", "operations", "Assert a systemd service is active", {"type": "command", "data": {"label": "Check nginx", "command": "systemctl is-active nginx"}}),
                    ("Retry-friendly deploy", "delivery", "Reload a service after upload", {"type": "command", "data": {"label": "Reload app", "command": "systemctl reload nginx", "retry": {"attempts": 3, "base_delay": 2}}}),
                    ("Notify Slack", "notifications", "Send a Slack message", {"type": "notification", "data": {"label": "Notify Slack", "channel": "slack", "target": "", "message": "Workflow finished"}}),
                    ("Wait for healthy", "operations", "Poll a health endpoint", {"type": "wait", "data": {"label": "Wait for health", "mode": "http", "url": "http://127.0.0.1/health", "timeout": 120, "interval": 5}}),
                ]
                for name, category, description, node in defaults:
                    db.add(
                        WorkflowSnippet(
                            name=name,
                            category=category,
                            description=description,
                            node=node,
                            tags=["built-in"],
                        )
                    )

    # ------------------------------------------------------------------
    # Triggers
    # ------------------------------------------------------------------
    def _trigger_public(self, row: WorkflowTrigger) -> dict[str, Any]:
        return {
            "id": row.id,
            "workflow_id": row.workflow_id,
            "name": row.name,
            "kind": row.kind,
            "config": row.config or {},
            "secret": row.secret,
            "enabled": row.enabled,
            "last_fired_at": _iso(row.last_fired_at),
            "next_run_at": _iso(row.next_run_at),
            "created_at": _iso(row.created_at),
        }

    def list_triggers(self, workflow_id: str | None = None) -> list[dict[str, Any]]:
        with session_scope() as db:
            query = db.query(WorkflowTrigger)
            if workflow_id:
                query = query.filter(WorkflowTrigger.workflow_id == workflow_id)
            rows = query.order_by(WorkflowTrigger.created_at.desc()).all()
            return [self._trigger_public(row) for row in rows]

    def create_trigger(self, workflow_id: str, data: dict[str, Any], *, actor: str = "operator") -> dict[str, Any]:
        kind = str(data.get("kind") or "webhook").lower()
        if kind not in TRIGGER_KINDS:
            raise ValidationError(f"kind must be one of: {', '.join(sorted(TRIGGER_KINDS))}")
        config = data.get("config") or {}
        if not isinstance(config, dict):
            raise ValidationError("config must be an object")
        if kind == "cron" and not config.get("expression"):
            raise ValidationError("Cron triggers require config.expression")
        with session_scope() as db:
            workflow = db.get(Workflow, workflow_id)
            if workflow is None:
                raise NotFoundError("Workflow not found")
            row = WorkflowTrigger(
                workflow_id=workflow_id,
                name=str(data.get("name") or f"{workflow.name} {kind}")[:120],
                kind=kind,
                config=config,
                secret=secrets.token_urlsafe(24),
                enabled=bool(data.get("enabled", True)),
            )
            db.add(row)
            db.flush()
            result = self._trigger_public(row)
        self.audit.emit(
            category="WORKFLOW",
            level="INFO",
            action="workflow.trigger_created",
            message=f"Created {kind} trigger",
            actor_type="OPERATOR",
            actor_name=actor,
            payload={"workflow_id": workflow_id, "trigger_id": result["id"]},
        )
        return result

    def update_trigger(self, trigger_id: str, data: dict[str, Any], *, actor: str = "operator") -> dict[str, Any]:
        with session_scope() as db:
            row = db.get(WorkflowTrigger, trigger_id)
            if row is None:
                raise NotFoundError("Trigger not found")
            if "name" in data:
                row.name = str(data.get("name") or row.name)[:120]
            if "config" in data:
                row.config = data.get("config") or {}
            if "enabled" in data:
                row.enabled = bool(data.get("enabled"))
            db.flush()
            return self._trigger_public(row)

    def delete_trigger(self, trigger_id: str, *, actor: str = "operator") -> None:
        with session_scope() as db:
            row = db.get(WorkflowTrigger, trigger_id)
            if row is None:
                raise NotFoundError("Trigger not found")
            db.delete(row)

    async def fire_trigger(
        self,
        trigger_id: str,
        *,
        payload: dict[str, Any] | None = None,
        target_published_server_id: str | None = None,
    ) -> dict[str, Any]:
        with session_scope() as db:
            row = db.get(WorkflowTrigger, trigger_id)
            if row is None or not row.enabled:
                raise NotFoundError("Enabled trigger not found")
            workflow_id = row.workflow_id
            kind = row.kind
            row.last_fired_at = datetime.now(UTC)
            config = dict(row.config or {})
        if target_published_server_id is None:
            target_published_server_id = config.get("published_server_id")
        if target_published_server_id is None:
            raise ValidationError("Trigger has no target server")
        variables = dict(config.get("variables") or {})
        variables.update(payload or {})
        execution = await self.run(
            workflow_id=workflow_id,
            target_connection_id=config.get("connection_id"),
            target_published_server_id=target_published_server_id,
            variables=variables,
            triggered_by=f"trigger:{kind}",
            dry_run=bool(config.get("dry_run")),
            trigger=kind,
        )
        return execution

    async def fire_webhook(
        self,
        workflow_id: str,
        token: str,
        *,
        payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        with session_scope() as db:
            row = (
                db.query(WorkflowTrigger)
                .filter(
                    WorkflowTrigger.workflow_id == workflow_id,
                    WorkflowTrigger.secret == token,
                    WorkflowTrigger.enabled.is_(True),
                    WorkflowTrigger.kind.in_(["webhook", "git"]),
                )
                .first()
            )
            if row is None:
                raise WorkflowError("Invalid webhook token")
            trigger_id = row.id
        return await self.fire_trigger(trigger_id, payload=payload)

    async def sweep_triggers(self) -> dict[str, int]:
        fired = 0
        now = datetime.now(UTC)
        with session_scope() as db:
            rows = db.query(WorkflowTrigger).filter(WorkflowTrigger.enabled.is_(True)).all()
            due: list[str] = []
            for row in rows:
                config = row.config or {}
                if row.kind == "cron":
                    expression = str(config.get("expression") or "")
                    if expression and _cron_matches(expression, now):
                        last = row.last_fired_at
                        if last is None or (now - (last.replace(tzinfo=UTC) if last.tzinfo is None else last)).total_seconds() >= 60:
                            due.append(row.id)
                elif row.kind == "file":
                    path = Path(str(config.get("path") or "")).expanduser()
                    if not path.exists():
                        continue
                    modified = datetime.fromtimestamp(path.stat().st_mtime, tz=UTC)
                    last = row.last_fired_at
                    if last is None or modified > (last.replace(tzinfo=UTC) if last.tzinfo is None else last):
                        due.append(row.id)
        for trigger_id in due:
            try:
                await self.fire_trigger(trigger_id)
                fired += 1
            except Exception:
                logger.exception("Trigger %s failed", trigger_id)
        return {"fired": fired}

    async def run_subworkflow(
        self,
        *,
        workflow_id: str,
        connection_id: str,
        variables: dict[str, Any],
        triggered_by: str = "subworkflow",
        parent_execution_id: str | None = None,
    ) -> dict[str, Any]:
        return await self.run(
            workflow_id=workflow_id,
            target_connection_id=connection_id,
            target_published_server_id=None,
            variables=variables,
            triggered_by=triggered_by,
            parent_execution_id=parent_execution_id,
            use_draft=True,
        )

    def reconcile_startup(self) -> None:
        with session_scope() as db:
            rows = (
                db.query(WorkflowExecution)
                .filter(WorkflowExecution.status.in_(["PENDING", "RUNNING", "WAITING_APPROVAL"]))
                .all()
            )
            for row in rows:
                row.status = "INTERRUPTED"
                row.error = "Backend restarted; resume from checkpoint"

    def counts(self) -> dict[str, int]:
        with session_scope() as db:
            total = db.query(Workflow).count()
            running = (
                db.query(WorkflowExecution)
                .filter(WorkflowExecution.status.in_(["PENDING", "RUNNING", "PAUSED", "WAITING_APPROVAL"]))
                .count()
            )
            executions = db.query(WorkflowExecution).count()
        return {"workflows": total, "running": running, "executions": executions}


def _cron_field(value: str, current: int, minimum: int, maximum: int) -> bool:
    for part in value.split(","):
        part = part.strip()
        if not part:
            continue
        step = 1
        if "/" in part:
            part, step_text = part.split("/", 1)
            try:
                step = max(1, int(step_text))
            except ValueError:
                step = 1
        if part == "*":
            if (current - minimum) % step == 0:
                return True
            continue
        if "-" in part:
            start_text, end_text = part.split("-", 1)
            try:
                start, end = int(start_text), int(end_text)
            except ValueError:
                continue
            if start <= current <= end and (current - start) % step == 0:
                return True
            continue
        try:
            if current == int(part):
                return True
        except ValueError:
            continue
    return False


def _cron_matches(expression: str, moment: datetime) -> bool:
    fields = expression.split()
    if len(fields) != 5:
        return False
    minute, hour, day, month, weekday = fields
    weekday_value = (moment.weekday() + 1) % 7
    return (
        _cron_field(minute, moment.minute, 0, 59)
        and _cron_field(hour, moment.hour, 0, 23)
        and _cron_field(day, moment.day, 1, 31)
        and _cron_field(month, moment.month, 1, 12)
        and _cron_field(weekday, weekday_value, 0, 6)
    )
