"""Workflow CRUD, execution, and history."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field

from servermind.api.deps import OperatorDep, StateDep

router = APIRouter(tags=["workflows"])


class WorkflowCreate(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    description: str | None = None
    nodes: list[dict[str, Any]] = []
    edges: list[dict[str, Any]] = []
    variables: list[dict[str, Any]] = []
    inputs: list[dict[str, Any]] = []
    outputs: dict[str, Any] = {}
    limits: dict[str, Any] = {}
    concurrency_group: str | None = None
    tags: list[str] = []
    template_key: str | None = None


class WorkflowUpdate(BaseModel):
    name: str | None = None
    description: str | None = None
    nodes: list[dict[str, Any]] | None = None
    edges: list[dict[str, Any]] | None = None
    variables: list[dict[str, Any]] | None = None
    inputs: list[dict[str, Any]] | None = None
    outputs: dict[str, Any] | None = None
    limits: dict[str, Any] | None = None
    concurrency_group: str | None = None
    tags: list[str] | None = None


class RunRequest(BaseModel):
    connection_id: str | None = None
    published_server_id: str | None = None
    variables: dict[str, Any] = {}
    dry_run: bool = False
    version: int | None = None
    use_draft: bool = False
    step_mode: bool = False
    limits: dict[str, Any] = {}


class RunManyRequest(BaseModel):
    targets: list[RunRequest]
    variables: dict[str, Any] = {}
    dry_run: bool = False


class PublishRequest(BaseModel):
    notes: str | None = None


class ApprovalDecision(BaseModel):
    approved: bool = True
    note: str | None = None


class ReplayRequest(BaseModel):
    from_node: str | None = None
    execute_remaining: bool = False


class SecretCreate(BaseModel):
    name: str
    value: str
    description: str | None = None


class SecretUpdate(BaseModel):
    name: str | None = None
    value: str | None = None
    description: str | None = None


class HttpAuthCreate(BaseModel):
    name: str
    kind: str = "bearer"
    username: str | None = None
    secret: str | None = None
    header_name: str | None = None
    description: str | None = None


class SnippetCreate(BaseModel):
    name: str
    category: str = "general"
    description: str | None = None
    node: dict[str, Any] = {}
    tags: list[str] = []


class TriggerCreate(BaseModel):
    name: str | None = None
    kind: str = "webhook"
    config: dict[str, Any] = {}
    enabled: bool = True


class TriggerUpdate(BaseModel):
    name: str | None = None
    config: dict[str, Any] | None = None
    enabled: bool | None = None


class WebhookPayload(BaseModel):
    payload: dict[str, Any] = {}


@router.get("/workflows")
async def list_workflows(state: StateDep, _operator: OperatorDep) -> list[dict[str, Any]]:
    return state.workflows.list()


@router.get("/workflows/templates")
async def list_templates(state: StateDep, _operator: OperatorDep) -> list[dict[str, Any]]:
    return state.workflows.templates()


@router.get("/executions")
async def list_executions(
    state: StateDep,
    _operator: OperatorDep,
    workflow_id: str | None = Query(default=None),
    status: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
) -> list[dict[str, Any]]:
    return state.workflows.list_executions(workflow_id=workflow_id, status=status, limit=limit)


@router.get("/executions/{execution_id}")
async def get_execution(
    execution_id: str, state: StateDep, _operator: OperatorDep
) -> dict[str, Any]:
    return state.workflows.get_execution(execution_id)


@router.post("/executions/{execution_id}/cancel")
async def cancel_execution(
    execution_id: str, state: StateDep, _operator: OperatorDep
) -> dict[str, Any]:
    return state.workflows.cancel(execution_id)


@router.delete("/executions/{execution_id}", status_code=204)
async def delete_execution(execution_id: str, state: StateDep, _operator: OperatorDep) -> None:
    state.workflows.delete_execution(execution_id)


@router.post("/workflows", status_code=201)
async def create_workflow(
    payload: WorkflowCreate, state: StateDep, _operator: OperatorDep
) -> dict[str, Any]:
    return state.workflows.create(payload.model_dump())


@router.get("/workflows/{workflow_id}")
async def get_workflow(workflow_id: str, state: StateDep, _operator: OperatorDep) -> dict[str, Any]:
    return state.workflows.get(workflow_id)


@router.put("/workflows/{workflow_id}")
async def update_workflow(
    workflow_id: str,
    payload: WorkflowUpdate,
    state: StateDep,
    _operator: OperatorDep,
) -> dict[str, Any]:
    return state.workflows.update(workflow_id, payload.model_dump(exclude_unset=True))


@router.delete("/workflows/{workflow_id}", status_code=204)
async def delete_workflow(workflow_id: str, state: StateDep, _operator: OperatorDep) -> None:
    state.workflows.delete(workflow_id)


@router.post("/workflows/{workflow_id}/duplicate", status_code=201)
async def duplicate_workflow(
    workflow_id: str, state: StateDep, _operator: OperatorDep
) -> dict[str, Any]:
    return state.workflows.duplicate(workflow_id)


@router.get("/workflows/{workflow_id}/executions")
async def workflow_executions(
    workflow_id: str,
    state: StateDep,
    _operator: OperatorDep,
    limit: int = Query(default=50, ge=1, le=200),
) -> list[dict[str, Any]]:
    return state.workflows.list_executions(workflow_id=workflow_id, limit=limit)


@router.post("/workflows/{workflow_id}/run", status_code=202)
async def run_workflow(
    workflow_id: str,
    payload: RunRequest,
    state: StateDep,
    _operator: OperatorDep,
) -> dict[str, Any]:
    return await state.workflows.run(
        workflow_id=workflow_id,
        target_connection_id=payload.connection_id,
        target_published_server_id=payload.published_server_id,
        variables=payload.variables,
        dry_run=payload.dry_run,
        version=payload.version,
        use_draft=payload.use_draft,
        step_mode=payload.step_mode,
        limits=payload.limits,
    )


@router.post("/workflows/{workflow_id}/run-many", status_code=202)
async def run_workflow_many(
    workflow_id: str,
    payload: RunManyRequest,
    state: StateDep,
    _operator: OperatorDep,
) -> list[dict[str, Any]]:
    targets = [
        {
            "connection_id": target.connection_id,
            "published_server_id": target.published_server_id,
        }
        for target in payload.targets
    ]
    return await state.workflows.run_many(
        workflow_id=workflow_id,
        targets=targets,
        variables=payload.variables,
        dry_run=payload.dry_run,
    )


@router.post("/workflows/{workflow_id}/publish")
async def publish_workflow(
    workflow_id: str, payload: PublishRequest, state: StateDep, _operator: OperatorDep
) -> dict[str, Any]:
    return state.workflows.publish(workflow_id, notes=payload.notes)


@router.get("/workflows/{workflow_id}/versions")
async def list_versions(
    workflow_id: str, state: StateDep, _operator: OperatorDep
) -> list[dict[str, Any]]:
    return state.workflows.versions(workflow_id)


@router.get("/workflows/{workflow_id}/versions/{version}")
async def get_version(
    workflow_id: str, version: int, state: StateDep, _operator: OperatorDep
) -> dict[str, Any]:
    return state.workflows.get_version(workflow_id, version)


@router.post("/workflows/{workflow_id}/versions/{version}/restore")
async def restore_version(
    workflow_id: str, version: int, state: StateDep, _operator: OperatorDep
) -> dict[str, Any]:
    return state.workflows.restore_version(workflow_id, version)


@router.post("/executions/{execution_id}/pause")
async def pause_execution(
    execution_id: str, state: StateDep, _operator: OperatorDep
) -> dict[str, Any]:
    return state.workflows.pause(execution_id)


@router.post("/executions/{execution_id}/resume")
async def resume_execution(
    execution_id: str, state: StateDep, _operator: OperatorDep
) -> dict[str, Any]:
    return state.workflows.resume(execution_id)


@router.post("/executions/{execution_id}/step")
async def step_execution(
    execution_id: str, state: StateDep, _operator: OperatorDep
) -> dict[str, Any]:
    return state.workflows.step(execution_id)


@router.post("/executions/{execution_id}/resume-from-checkpoint")
async def resume_checkpoint(
    execution_id: str, state: StateDep, _operator: OperatorDep
) -> dict[str, Any]:
    return await state.workflows.resume_execution(execution_id)


@router.post("/executions/{execution_id}/replay")
async def replay_execution(
    execution_id: str, payload: ReplayRequest, state: StateDep, _operator: OperatorDep
) -> dict[str, Any]:
    return await state.workflows.replay(
        execution_id,
        from_node=payload.from_node,
        execute_remaining=payload.execute_remaining,
    )


@router.get("/executions/{execution_id}/diff/{other_id}")
async def diff_executions(
    execution_id: str, other_id: str, state: StateDep, _operator: OperatorDep
) -> dict[str, Any]:
    return state.workflows.diff_executions(execution_id, other_id)


@router.get("/workflow-approvals")
async def pending_approvals(
    state: StateDep, _operator: OperatorDep, execution_id: str | None = None
) -> list[dict[str, Any]]:
    return state.workflows.pending_approvals(execution_id)


@router.post("/executions/{execution_id}/approvals/{node_id}")
async def decide_approval(
    execution_id: str,
    node_id: str,
    payload: ApprovalDecision,
    state: StateDep,
    _operator: OperatorDep,
) -> dict[str, Any]:
    return state.workflows.approve(
        execution_id, node_id, approved=payload.approved, note=payload.note
    )


@router.get("/workflow-secrets")
async def list_secrets(state: StateDep, _operator: OperatorDep) -> list[dict[str, Any]]:
    return state.workflows.list_secrets()


@router.post("/workflow-secrets", status_code=201)
async def create_secret(
    payload: SecretCreate, state: StateDep, _operator: OperatorDep
) -> dict[str, Any]:
    return state.workflows.create_secret(payload.model_dump())


@router.put("/workflow-secrets/{secret_id}")
async def update_secret(
    secret_id: str, payload: SecretUpdate, state: StateDep, _operator: OperatorDep
) -> dict[str, Any]:
    return state.workflows.update_secret(secret_id, payload.model_dump(exclude_unset=True))


@router.delete("/workflow-secrets/{secret_id}", status_code=204)
async def delete_secret(
    secret_id: str, state: StateDep, _operator: OperatorDep
) -> None:
    state.workflows.delete_secret(secret_id)


@router.get("/workflow-http-auth")
async def list_http_auth(state: StateDep, _operator: OperatorDep) -> list[dict[str, Any]]:
    return state.workflows.list_http_auth()


@router.post("/workflow-http-auth", status_code=201)
async def create_http_auth(
    payload: HttpAuthCreate, state: StateDep, _operator: OperatorDep
) -> dict[str, Any]:
    return state.workflows.create_http_auth(payload.model_dump())


@router.delete("/workflow-http-auth/{auth_id}", status_code=204)
async def delete_http_auth(
    auth_id: str, state: StateDep, _operator: OperatorDep
) -> None:
    state.workflows.delete_http_auth(auth_id)


@router.get("/workflow-snippets")
async def list_snippets(state: StateDep, _operator: OperatorDep) -> list[dict[str, Any]]:
    return state.workflows.list_snippets()


@router.post("/workflow-snippets", status_code=201)
async def create_snippet(
    payload: SnippetCreate, state: StateDep, _operator: OperatorDep
) -> dict[str, Any]:
    return state.workflows.create_snippet(payload.model_dump())


@router.delete("/workflow-snippets/{snippet_id}", status_code=204)
async def delete_snippet(
    snippet_id: str, state: StateDep, _operator: OperatorDep
) -> None:
    state.workflows.delete_snippet(snippet_id)


@router.get("/workflow-triggers")
async def list_triggers(
    state: StateDep, _operator: OperatorDep, workflow_id: str | None = None
) -> list[dict[str, Any]]:
    return state.workflows.list_triggers(workflow_id)


@router.post("/workflows/{workflow_id}/triggers", status_code=201)
async def create_trigger(
    workflow_id: str, payload: TriggerCreate, state: StateDep, _operator: OperatorDep
) -> dict[str, Any]:
    return state.workflows.create_trigger(workflow_id, payload.model_dump())


@router.put("/workflow-triggers/{trigger_id}")
async def update_trigger(
    trigger_id: str, payload: TriggerUpdate, state: StateDep, _operator: OperatorDep
) -> dict[str, Any]:
    return state.workflows.update_trigger(trigger_id, payload.model_dump(exclude_unset=True))


@router.delete("/workflow-triggers/{trigger_id}", status_code=204)
async def delete_trigger(
    trigger_id: str, state: StateDep, _operator: OperatorDep
) -> None:
    state.workflows.delete_trigger(trigger_id)


@router.post("/workflow-triggers/{trigger_id}/fire")
async def fire_trigger(
    trigger_id: str, payload: WebhookPayload, state: StateDep, _operator: OperatorDep
) -> dict[str, Any]:
    return await state.workflows.fire_trigger(trigger_id, payload=payload.payload)


@router.post("/workflows/{workflow_id}/webhook/{token}", status_code=202)
async def webhook_run(
    workflow_id: str, token: str, payload: WebhookPayload, state: StateDep
) -> dict[str, Any]:
    return await state.workflows.fire_webhook(workflow_id, token, payload=payload.payload)
