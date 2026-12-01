"""Workflow persistence, validation, and execution orchestration."""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any

from servermind.core.errors import ConflictError, NotFoundError, ValidationError, WorkflowError
from servermind.core.events import EVENT, EventBroker
from servermind.db.models import Workflow, WorkflowExecution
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
    "delay",
    "note",
    "validation",
}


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
    ) -> None:
        self.runtime = runtime
        self.engine = engine
        self.published = published
        self.uploads = uploads
        self.broker = broker
        self.audit = audit
        self.settings = settings

    # ------------------------------------------------------------------
    # Validation
    # ------------------------------------------------------------------
    def validate_graph(
        self,
        nodes: list[dict[str, Any]],
        edges: list[dict[str, Any]],
        variables: list[dict[str, Any]],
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
        for edge in edges:
            if edge.get("source") not in ids or edge.get("target") not in ids:
                raise ValidationError("Every edge must connect existing nodes")
        keys: set[str] = set()
        for variable in variables:
            key = str(variable.get("key") or "").strip()
            if not key:
                raise ValidationError("Every workflow variable requires a key")
            if key in keys:
                raise ValidationError(f"Duplicate variable key: {key}")
            keys.add(key)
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
        self.validate_graph(nodes, edges, variables)
        with session_scope() as db:
            row = Workflow(
                name=name[:160],
                description=data.get("description"),
                nodes=nodes,
                edges=edges,
                variables=variables,
                tags=[str(tag) for tag in (data.get("tags") or [])],
                template_key=data.get("template_key"),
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
            self.validate_graph(nodes, edges, variables)
            row.name = name[:160]
            row.description = data.get("description", row.description)
            row.nodes = nodes
            row.edges = edges
            row.variables = variables
            row.tags = [str(tag) for tag in data.get("tags", row.tags or [])]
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
    # Execution
    # ------------------------------------------------------------------
    def _execution_public(
        self, row: WorkflowExecution, workflow_name: str | None = None
    ) -> dict[str, Any]:
        return {
            "id": row.id,
            "workflow_id": row.workflow_id,
            "workflow_name": workflow_name,
            "target_connection_id": row.target_connection_id,
            "target_published_server_id": row.target_published_server_id,
            "target_label": row.target_label,
            "status": row.status,
            "variables": row.variables or {},
            "logs": row.logs or [],
            "error": row.error,
            "triggered_by": row.triggered_by,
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
        self, workflow: dict[str, Any], provided: dict[str, str]
    ) -> dict[str, str]:
        variables: dict[str, str] = {}
        for definition in workflow.get("variables", []):
            key = definition.get("key")
            if not key:
                continue
            variables[key] = str(definition.get("default") or "")
        for key, value in (provided or {}).items():
            variables[str(key)] = str(value)
        missing = [
            definition.get("label") or definition["key"]
            for definition in workflow.get("variables", [])
            if definition.get("required")
            and not str(variables.get(definition.get("key"), "")).strip()
        ]
        if missing:
            raise ValidationError(f"Missing required variables: {', '.join(missing)}")
        return variables

    async def run(
        self,
        *,
        workflow_id: str,
        target_connection_id: str | None,
        target_published_server_id: str | None,
        variables: dict[str, str] | None = None,
        triggered_by: str = "operator",
    ) -> dict[str, Any]:
        workflow = self.get(workflow_id)
        connection_id, label, published_id = self._resolve_target(
            target_connection_id=target_connection_id,
            target_published_server_id=target_published_server_id,
        )
        merged = self._merge_variables(workflow, variables or {})
        with session_scope() as db:
            row = WorkflowExecution(
                workflow_id=workflow_id,
                target_connection_id=connection_id,
                target_published_server_id=published_id,
                target_label=label,
                status="PENDING",
                variables=merged,
                logs=[],
                triggered_by=triggered_by,
            )
            db.add(row)
            db.flush()
            execution = self._execution_public(row, workflow["name"])
        await self.engine.start(
            execution_id=execution["id"],
            workflow=workflow,
            connection_id=connection_id,
            variables=merged,
            target_label=label,
            published_server_id=published_id,
        )
        self.broker.publish(EVENT["WORKFLOW"], {"action": "queued", "execution": execution})
        return execution

    async def run_many(
        self,
        *,
        workflow_id: str,
        targets: list[dict[str, str | None]],
        variables: dict[str, str] | None = None,
        triggered_by: str = "operator",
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
                )
            )
        return executions

    def cancel(self, execution_id: str) -> dict[str, Any]:
        with session_scope() as db:
            row = db.get(WorkflowExecution, execution_id)
            if row is None:
                raise NotFoundError("Execution not found", details={"execution_id": execution_id})
            if row.status not in {"PENDING", "RUNNING"}:
                raise ConflictError(f"Execution is already {row.status.lower()}")
            row.cancel_requested = True
            row.status = "CANCELLED"
            row.completed_at = datetime.now(UTC)
            db.flush()
            data = self._execution_public(row, row.workflow.name if row.workflow else None)
        self.engine.cancel(execution_id)
        self.broker.publish(EVENT["WORKFLOW"], {"action": "cancelling", "execution": data})
        return data

    def delete_execution(self, execution_id: str) -> None:
        with session_scope() as db:
            row = db.get(WorkflowExecution, execution_id)
            if row is None:
                raise NotFoundError("Execution not found")
            if row.status in {"PENDING", "RUNNING"}:
                raise ConflictError("Cancel the execution before deleting it")
            db.delete(row)

    def counts(self) -> dict[str, int]:
        with session_scope() as db:
            total = db.query(Workflow).count()
            running = (
                db.query(WorkflowExecution)
                .filter(WorkflowExecution.status.in_(["PENDING", "RUNNING"]))
                .count()
            )
            executions = db.query(WorkflowExecution).count()
        return {"workflows": total, "running": running, "executions": executions}
