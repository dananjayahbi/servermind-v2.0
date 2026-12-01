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
    tags: list[str] = []
    template_key: str | None = None


class WorkflowUpdate(BaseModel):
    name: str | None = None
    description: str | None = None
    nodes: list[dict[str, Any]] | None = None
    edges: list[dict[str, Any]] | None = None
    variables: list[dict[str, Any]] | None = None
    tags: list[str] | None = None


class RunRequest(BaseModel):
    connection_id: str | None = None
    published_server_id: str | None = None
    variables: dict[str, str] = {}


class RunManyRequest(BaseModel):
    targets: list[RunRequest]
    variables: dict[str, str] = {}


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
    )
