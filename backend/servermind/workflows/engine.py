"""Asynchronous, resumable workflow execution engine.

The engine executes a node graph with parallel levels, conditional edges,
retries, timeouts, loops, sub-workflows, approvals, compensation, checkpoints,
replay, and mocked dry runs. It deliberately keeps side effects behind the
existing SSH runtime, upload service, and explicit HTTP/database/notification
handlers so every operation remains auditable.
"""

from __future__ import annotations

import ast
import asyncio
import hashlib
import json
import logging
import random
import re
import smtplib
import subprocess
import time
from collections.abc import Callable
from datetime import UTC, datetime
from email.message import EmailMessage
from pathlib import Path
from typing import Any

import httpx
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

from servermind.core import telemetry
from servermind.core.events import EVENT, EventBroker
from servermind.db.models import WorkflowExecution, WorkflowNodeApproval
from servermind.db.session import session_scope
from servermind.services.audit import AuditService
from servermind.services.published import PublishedService
from servermind.services.settings import SettingsService
from servermind.services.uploads import UploadService
from servermind.ssh.runtime import SSHRuntime
from servermind.ssh.types import CommandRequest
from servermind.workflows.nodes import WorkflowNodeContext, get_workflow_node

logger = logging.getLogger(__name__)


def _iso() -> str:
    return datetime.now(UTC).isoformat()


def _now() -> datetime:
    return datetime.now(UTC)


def interpolate(
    text: str,
    variables: dict[str, Any],
    secret_resolver: Callable[[str], str | None] | None = None,
) -> str:
    """Replace ``{{variable}}`` and ``{{secret.NAME}}`` references."""

    def replace(match: re.Match[str]) -> str:
        key = match.group(1)
        if key.startswith("secret.") and secret_resolver is not None:
            value = secret_resolver(key[7:])
            return value if value is not None else match.group(0)
        if key in variables:
            return str(variables[key])
        return match.group(0)

    return re.sub(r"\{\{([\w.\-]+)\}\}", replace, text or "")


def _track_cwd(command: str, tracked_cwd: str) -> str:
    match = re.match(r"^cd\s+(.+)$", command.strip())
    if not match:
        return tracked_cwd
    arg = match.group(1).strip().strip("'\"")
    if arg in {"", "~", "-"}:
        return "$HOME"
    if arg == "..":
        parts = [part for part in tracked_cwd.split("/") if part]
        parts.pop()
        return "/".join(parts) if parts else "$HOME"
    if arg.startswith("~/"):
        return f"$HOME/{arg[2:]}"
    if arg.startswith("/") or arg.startswith("$HOME"):
        return arg
    return f"{tracked_cwd}/{arg}"


_ALLOWED_CALLS = {
    "contains": lambda a, b: str(b) in str(a),
    "matches": lambda a, b: re.search(str(b), str(a)) is not None,
    "len": len,
    "int": int,
    "float": float,
    "str": str,
    "lower": lambda value: str(value).lower(),
    "upper": lambda value: str(value).upper(),
    "json": json.loads,
}

_ALLOWED_NODES = (
    ast.Expression,
    ast.BoolOp,
    ast.UnaryOp,
    ast.Compare,
    ast.Constant,
    ast.Name,
    ast.BinOp,
    ast.Call,
    ast.List,
    ast.Tuple,
    ast.Dict,
    ast.Subscript,
    ast.Slice,
    ast.And,
    ast.Or,
    ast.Not,
    ast.Eq,
    ast.NotEq,
    ast.Lt,
    ast.LtE,
    ast.Gt,
    ast.GtE,
    ast.In,
    ast.NotIn,
    ast.Add,
    ast.Sub,
    ast.Mult,
    ast.Div,
    ast.Mod,
    ast.Load,
)


def _safe_eval(expression: str, variables: dict[str, Any]) -> bool:
    try:
        tree = ast.parse(expression, mode="eval")
    except SyntaxError as exc:
        raise ValueError(f"Invalid condition syntax: {exc.msg}") from exc
    for node in ast.walk(tree):
        if not isinstance(node, _ALLOWED_NODES):
            raise ValueError(f"Unsupported condition element: {type(node).__name__}")
        if isinstance(node, ast.Call) and not (
            isinstance(node.func, ast.Name) and node.func.id in _ALLOWED_CALLS
        ):
            raise ValueError("Unsupported function in condition")
    scope = {"__builtins__": {}, **_ALLOWED_CALLS, **variables}
    return bool(eval(compile(tree, "<condition>", "eval"), scope, {}))


class WorkflowNodeError(RuntimeError):
    pass


class WorkflowApprovalRejected(WorkflowNodeError):
    pass


class WorkflowEngine:
    def __init__(
        self,
        *,
        runtime: SSHRuntime,
        uploads: UploadService,
        published: PublishedService,
        broker: EventBroker,
        audit: AuditService,
        settings: SettingsService,
        artifacts_dir: Path | None = None,
        deployments: Any | None = None,
    ) -> None:
        self.runtime = runtime
        self.uploads = uploads
        self.published = published
        self.broker = broker
        self.audit = audit
        self.settings = settings
        self.artifacts_dir = artifacts_dir or (Path.home() / ".servermind" / "workflow-artifacts")
        self.deployments = deployments
        self.secret_resolver: Callable[[str], str | None] | None = None
        self.http_auth_resolver: Callable[[str], dict[str, str]] | None = None
        self.pool_resolver: Callable[[str], list[dict[str, Any]]] | None = None
        self.workflow_runner: Callable[..., Any] | None = None
        self.execution_getter: Callable[[str], dict[str, Any]] | None = None
        self._cancel_events: dict[str, asyncio.Event] = {}
        self._tasks: dict[str, asyncio.Task] = {}
        self._approval_events: dict[tuple[str, str], asyncio.Event] = {}
        self._pause_flags: dict[str, bool] = {}
        self._step_mode: dict[str, bool] = {}
        self._step_events: dict[str, asyncio.Event] = {}
        self._graphs: dict[str, dict[str, Any]] = {}

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------
    async def start(
        self,
        *,
        execution_id: str,
        workflow: dict[str, Any],
        connection_id: str,
        variables: dict[str, Any],
        target_label: str,
        published_server_id: str | None = None,
        options: dict[str, Any] | None = None,
        resume: dict[str, Any] | None = None,
        replay: dict[str, Any] | None = None,
    ) -> None:
        self._cancel_events[execution_id] = asyncio.Event()
        self._pause_flags[execution_id] = bool((options or {}).get("pause"))
        self._step_mode[execution_id] = bool((options or {}).get("step_mode"))
        self._step_events[execution_id] = asyncio.Event()
        task = asyncio.create_task(
            self._run(
                execution_id=execution_id,
                workflow=workflow,
                connection_id=connection_id,
                variables=variables,
                target_label=target_label,
                published_server_id=published_server_id,
                options=options or {},
                resume=resume or {},
                replay=replay or {},
            ),
            name=f"workflow-{execution_id[:8]}",
        )
        self._tasks[execution_id] = task
        task.add_done_callback(lambda _t, eid=execution_id: self._cleanup(eid))

    def cancel(self, execution_id: str) -> None:
        event = self._cancel_events.get(execution_id)
        if event:
            event.set()
        for key in list(self._approval_events):
            if key[0] == execution_id:
                self._approval_events[key].set()
        task = self._tasks.get(execution_id)
        if task and not task.done():
            task.cancel()

    def pause(self, execution_id: str) -> None:
        self._pause_flags[execution_id] = True

    def resume(self, execution_id: str) -> None:
        self._pause_flags[execution_id] = False
        event = self._step_events.get(execution_id)
        if event:
            event.set()

    def step(self, execution_id: str) -> None:
        self._pause_flags[execution_id] = False
        self._step_mode[execution_id] = True
        event = self._step_events.get(execution_id)
        if event:
            event.set()

    def resolve_approval(
        self, execution_id: str, node_id: str, *, approved: bool
    ) -> None:
        event = self._approval_events.get((execution_id, node_id))
        if event:
            event.set()

    def _cleanup(self, execution_id: str) -> None:
        self._tasks.pop(execution_id, None)
        self._cancel_events.pop(execution_id, None)
        self._pause_flags.pop(execution_id, None)
        self._step_mode.pop(execution_id, None)
        self._step_events.pop(execution_id, None)
        self._graphs.pop(execution_id, None)
        for key in [key for key in self._approval_events if key[0] == execution_id]:
            self._approval_events.pop(key, None)

    async def shutdown(self) -> None:
        for task in list(self._tasks.values()):
            task.cancel()
        if self._tasks:
            await asyncio.gather(*self._tasks.values(), return_exceptions=True)
        self._tasks.clear()
        self._cancel_events.clear()
        self._approval_events.clear()

    # ------------------------------------------------------------------
    # Persistence
    # ------------------------------------------------------------------
    def _persist(
        self,
        execution_id: str,
        *,
        status: str | None = None,
        logs: list[dict[str, Any]] | None = None,
        error: str | None = None,
        checkpoint: dict[str, Any] | None = None,
        outputs: dict[str, Any] | None = None,
        artifacts: list[dict[str, Any]] | None = None,
        compensations: list[dict[str, Any]] | None = None,
        metrics: dict[str, Any] | None = None,
        completed: bool = False,
    ) -> None:
        with session_scope() as db:
            row = db.get(WorkflowExecution, execution_id)
            if row is None:
                return
            if status:
                row.status = status
            if logs is not None:
                row.logs = logs
            if error is not None:
                row.error = error
            if checkpoint is not None:
                row.checkpoint = checkpoint
            if outputs is not None:
                row.outputs = outputs
            if artifacts is not None:
                row.artifacts = artifacts
            if compensations is not None:
                row.compensations = compensations
            if metrics is not None:
                row.metrics = metrics
            if completed:
                row.completed_at = datetime.now(UTC)
            db.flush()

    def _publish(self, execution_id: str, action: str, **extra: Any) -> None:
        self.broker.publish(
            EVENT["WORKFLOW"],
            {"action": action, "execution_id": execution_id, **extra},
        )

    def _redact(self, value: Any, variables: dict[str, Any]) -> str:
        text_value = str(value or "")
        for key, secret in variables.items():
            if key.startswith("secret:") and secret:
                text_value = text_value.replace(str(secret), "***")
        return text_value

    # ------------------------------------------------------------------
    # Runner
    # ------------------------------------------------------------------
    async def _run(
        self,
        *,
        execution_id: str,
        workflow: dict[str, Any],
        connection_id: str,
        variables: dict[str, Any],
        target_label: str,
        published_server_id: str | None,
        options: dict[str, Any],
        resume: dict[str, Any],
        replay: dict[str, Any],
    ) -> None:
        nodes: list[dict[str, Any]] = list(workflow.get("nodes", []))
        edges: list[dict[str, Any]] = list(workflow.get("edges", []))
        self._graphs[execution_id] = {"nodes": nodes, "edges": edges}
        limits = dict(workflow.get("limits") or {})
        limits.update(options.get("limits") or {})
        max_parallel = max(1, int(limits.get("max_parallel_nodes") or options.get("max_parallel_nodes") or 4))
        max_duration = int(limits.get("max_duration_sec") or options.get("max_duration_sec") or 0)
        dry_run = bool(options.get("dry_run"))
        mode = str(options.get("mode") or ("REPLAY" if replay else "RUN")).upper()
        completed_results: dict[str, Any] = dict(resume.get("completed") or replay.get("completed") or {})
        state_variables: dict[str, Any] = {
            **variables,
            **(resume.get("variables") or {}),
            **(replay.get("variables") or {}),
        }
        state_outputs: dict[str, Any] = dict(resume.get("outputs") or replay.get("outputs") or {})
        state_artifacts: list[dict[str, Any]] = list(resume.get("artifacts") or replay.get("artifacts") or [])
        state_compensations: list[dict[str, Any]] = list(resume.get("compensations") or [])
        logs: list[dict[str, Any]] = list(resume.get("logs") or replay.get("logs") or [])
        edge_active: dict[str, bool] = dict(resume.get("edge_active") or replay.get("edge_active") or {})
        skipped: set[str] = set(resume.get("skipped") or [])
        started = time.monotonic()
        cancel_event = self._cancel_events[execution_id]
        semaphore = asyncio.Semaphore(max_parallel)
        root_nodes = [
            node
            for node in nodes
            if node.get("type") not in {"trigger", "note"}
            and not (node.get("data") or {}).get("parent_loop")
        ]
        edge_map: dict[str, list[dict[str, Any]]] = {}
        for edge in edges:
            edge_map.setdefault(str(edge.get("source")), []).append(edge)

        checkpoint_base = {
            "completed": completed_results,
            "variables": state_variables,
            "outputs": state_outputs,
            "artifacts": state_artifacts,
            "compensations": state_compensations,
            "logs": logs,
            "edge_active": edge_active,
            "skipped": list(skipped),
            "started_at": resume.get("started_at") or _iso(),
        }
        self._persist(
            execution_id,
            status="RUNNING",
            logs=logs,
            checkpoint=checkpoint_base,
            metrics={"started_monotonic": started},
        )
        self._publish(execution_id, "started", target_label=target_label, mode=mode)
        self.audit.emit(
            category="WORKFLOW",
            level="INFO",
            action="workflow.started",
            message=f"Workflow '{workflow.get('name')}' started on '{target_label}' ({mode})",
            actor_type="OPERATOR",
            actor_name="operator",
            connection_id=connection_id,
            published_server_id=published_server_id,
            correlation_id=execution_id,
            payload={"workflow_id": workflow.get("id"), "mode": mode, "dry_run": dry_run},
        )

        try:
            for level in _levels(root_nodes, edges):
                if cancel_event.is_set():
                    raise asyncio.CancelledError
                if max_duration and time.monotonic() - started > max_duration:
                    raise WorkflowNodeError(f"Workflow exceeded its {max_duration}s run limit")
                await self._gate(execution_id, cancel_event)
                batch: list[asyncio.Task] = []
                batch_nodes: list[dict[str, Any]] = []
                for node in level:
                    node_id = str(node["id"])
                    if node_id in completed_results or node_id in skipped:
                        continue
                    if not _node_is_reachable(node_id, edges, edge_active, skipped):
                        skipped.add(node_id)
                        logs.append(_log_entry(node, "skipped", "Blocked by an inactive branch"))
                        self._persist(execution_id, logs=logs)
                        continue
                    batch_nodes.append(node)
                    batch.append(
                        asyncio.create_task(
                            self._execute_with_retries(
                                node=node,
                                execution_id=execution_id,
                                connection_id=connection_id,
                                variables=state_variables,
                                completed=completed_results,
                                artifacts=state_artifacts,
                                logs=logs,
                                cancel_event=cancel_event,
                                semaphore=semaphore,
                                dry_run=dry_run,
                                mode=mode,
                                replay=replay,
                                edges=edge_map,
                            )
                        )
                    )
                if not batch:
                    continue
                results = await asyncio.gather(*batch, return_exceptions=True)
                for node, outcome in zip(batch_nodes, results, strict=False):
                    node_id = str(node["id"])
                    if isinstance(outcome, asyncio.CancelledError):
                        raise outcome
                    if isinstance(outcome, BaseException):
                        failed_result = {
                            "status": "failed",
                            "output": "",
                            "error": str(outcome),
                            "exit_code": 1,
                            "command_text": "",
                        }
                        completed_results[node_id] = failed_result
                        _append_or_update_log(logs, node, failed_result)
                        self._persist(execution_id, logs=logs)
                        await self._compensate(
                            execution_id=execution_id,
                            workflow=workflow,
                            connection_id=connection_id,
                            variables=state_variables,
                            completed=completed_results,
                            logs=logs,
                            compensations=state_compensations,
                            failed_node=node_id,
                            cancel_event=cancel_event,
                            dry_run=dry_run,
                        )
                        continue_on_error = bool((node.get("data") or {}).get("continue_on_error"))
                        if not continue_on_error:
                            raise outcome
                        skipped.add(node_id)
                        _deactivate_outgoing(edges, edge_active, node_id)
                        continue
                    completed_results[node_id] = outcome
                    _append_or_update_log(logs, node, outcome)
                    _activate_outgoing(
                        edges,
                        edge_active,
                        node,
                        outcome,
                        state_variables,
                    )
                    state_variables[f"node.{node_id}.output"] = outcome.get("output", "")
                    state_variables[f"node.{node_id}.status"] = outcome.get("status", "")
                    state_variables[f"node.{node_id}.exit_code"] = outcome.get("exit_code", 0)
                    for key, value in (outcome.get("outputs") or {}).items():
                        state_variables[str(key)] = value
                    for artifact in outcome.get("artifacts") or []:
                        state_artifacts.append(artifact)
                    if outcome.get("status") == "failed" and not outcome.get("continue_on_error"):
                        await self._compensate(
                            execution_id=execution_id,
                            workflow=workflow,
                            connection_id=connection_id,
                            variables=state_variables,
                            completed=completed_results,
                            logs=logs,
                            compensations=state_compensations,
                            failed_node=node_id,
                            cancel_event=cancel_event,
                            dry_run=dry_run,
                        )
                        raise WorkflowNodeError(outcome.get("error") or "Node failed")
                    checkpoint = {
                        **checkpoint_base,
                        "completed": completed_results,
                        "variables": state_variables,
                        "artifacts": state_artifacts,
                        "compensations": state_compensations,
                        "logs": logs,
                        "edge_active": edge_active,
                        "skipped": list(skipped),
                    }
                    self._persist(
                        execution_id,
                        logs=logs,
                        checkpoint=checkpoint,
                        artifacts=state_artifacts,
                        compensations=state_compensations,
                    )
                    self._publish(
                        execution_id,
                        "node",
                        node=_append_or_update_log(logs, node, outcome),
                        status=outcome.get("status"),
                        progress=_progress(completed_results, logs, root_nodes),
                    )
                    await self._step_gate(execution_id, cancel_event)

            final_outputs = _collect_outputs(
                workflow, state_variables, completed_results
            )
            state_outputs.update(final_outputs)
            checkpoint = {
                **checkpoint_base,
                "completed": completed_results,
                "variables": state_variables,
                "outputs": state_outputs,
                "artifacts": state_artifacts,
                "compensations": state_compensations,
                "logs": logs,
                "edge_active": edge_active,
                "skipped": list(skipped),
            }
            duration = round(time.monotonic() - started, 2)
            status = "SUCCEEDED"
            self._persist(
                execution_id,
                status=status,
                logs=logs,
                checkpoint=checkpoint,
                outputs=state_outputs,
                artifacts=state_artifacts,
                compensations=state_compensations,
                metrics={"duration_seconds": duration, "nodes": len(completed_results)},
                completed=True,
            )
            self._publish(
                execution_id,
                "finished",
                status=status,
                duration_seconds=duration,
                outputs=state_outputs,
            )
            self.audit.emit(
                category="WORKFLOW",
                level="INFO",
                action="workflow.finished",
                message=f"Workflow '{workflow.get('name')}' {status.lower()} in {duration}s",
                actor_type="OPERATOR",
                actor_name="operator",
                connection_id=connection_id,
                published_server_id=published_server_id,
                correlation_id=execution_id,
                payload={"duration_seconds": duration, "outputs": list(state_outputs)},
            )
        except asyncio.CancelledError:
            self._persist(
                execution_id,
                status="CANCELLED",
                logs=logs,
                error="Execution cancelled",
                checkpoint={
                    **checkpoint_base,
                    "completed": completed_results,
                    "variables": state_variables,
                    "artifacts": state_artifacts,
                    "logs": logs,
                    "edge_active": edge_active,
                    "skipped": list(skipped),
                },
                completed=True,
            )
            self._publish(execution_id, "finished", status="CANCELLED")
            self.audit.emit(
                category="WORKFLOW",
                level="WARNING",
                action="workflow.cancelled",
                message=f"Workflow '{workflow.get('name')}' cancelled",
                actor_type="OPERATOR",
                actor_name="operator",
                connection_id=connection_id,
                published_server_id=published_server_id,
                correlation_id=execution_id,
            )
            raise
        except Exception as exc:
            logger.exception("Workflow execution %s failed", execution_id)
            self._persist(
                execution_id,
                status="FAILED",
                logs=logs,
                error=str(exc),
                checkpoint={
                    **checkpoint_base,
                    "completed": completed_results,
                    "variables": state_variables,
                    "artifacts": state_artifacts,
                    "compensations": state_compensations,
                    "logs": logs,
                    "edge_active": edge_active,
                    "skipped": list(skipped),
                },
                compensations=state_compensations,
                completed=True,
            )
            self._publish(execution_id, "finished", status="FAILED", error=str(exc))
            self.audit.emit(
                category="WORKFLOW",
                level="ERROR",
                action="workflow.failed",
                message=f"Workflow '{workflow.get('name')}' failed: {exc}",
                actor_type="OPERATOR",
                actor_name="operator",
                connection_id=connection_id,
                published_server_id=published_server_id,
                correlation_id=execution_id,
                payload={"error": str(exc)[:1000]},
            )

    async def _gate(self, execution_id: str, cancel_event: asyncio.Event) -> None:
        while self._pause_flags.get(execution_id) and not cancel_event.is_set():
            await asyncio.sleep(0.2)
        if cancel_event.is_set():
            raise asyncio.CancelledError

    async def _step_gate(self, execution_id: str, cancel_event: asyncio.Event) -> None:
        if not self._step_mode.get(execution_id):
            return
        self._persist(execution_id, status="PAUSED")
        self._publish(execution_id, "paused", reason="step")
        event = self._step_events[execution_id]
        event.clear()
        while not event.is_set() and not cancel_event.is_set():
            await asyncio.sleep(0.2)
        if cancel_event.is_set():
            raise asyncio.CancelledError
        self._persist(execution_id, status="RUNNING")

    async def _execute_with_retries(
        self,
        *,
        node: dict[str, Any],
        execution_id: str,
        connection_id: str,
        variables: dict[str, Any],
        completed: dict[str, Any],
        artifacts: list[dict[str, Any]],
        logs: list[dict[str, Any]],
        cancel_event: asyncio.Event,
        semaphore: asyncio.Semaphore,
        dry_run: bool,
        mode: str,
        replay: dict[str, Any],
        edges: dict[str, list[dict[str, Any]]],
    ) -> dict[str, Any]:
        node_id = str(node["id"])
        replay_completed = replay.get("completed") or {}
        if mode == "REPLAY" and node_id in replay_completed:
            result = dict(replay_completed[node_id])
            result["status"] = "replayed"
            result["output"] = result.get("output") or ""
            return result
        data = node.get("data") or {}
        retry = data.get("retry") if isinstance(data.get("retry"), dict) else {}
        attempts = max(1, int(retry.get("attempts") or data.get("retries") or 1))
        base_delay = float(retry.get("base_delay") or data.get("retry_delay") or 2)
        max_delay = float(retry.get("max_delay") or 30)
        jitter = float(retry.get("jitter") or 0.2)
        timeout_sec = int(data.get("node_timeout") or data.get("timeout") or 0)
        last_error: Exception | None = None
        for attempt in range(1, attempts + 1):
            if cancel_event.is_set():
                raise asyncio.CancelledError
            node_log = _begin_log(logs, node)
            self._persist(execution_id, logs=logs)
            self._publish(
                execution_id,
                "node",
                node=node_log,
                status="running",
                attempt=attempt,
                progress=_progress(completed, logs, [node]),
            )
            try:
                async with semaphore:
                    with telemetry.span(
                        f"workflow.node.{node.get('type')}",
                        component="workflow",
                        kind="internal",
                        trace_id=telemetry.trace_id_for(execution_id),
                        correlation_id=execution_id,
                        actor_type="OPERATOR",
                        actor_name="workflow",
                        workflow_execution_id=execution_id,
                        attributes={
                            "workflow.node_id": node.get("id"),
                            "workflow.node_type": node.get("type"),
                            "workflow.attempt": attempt,
                            "workflow.dry_run": dry_run,
                        },
                    ) as span_state:
                        coroutine = self._run_node(
                            node=node,
                            execution_id=execution_id,
                            connection_id=connection_id,
                            variables=variables,
                            completed=completed,
                            artifacts=artifacts,
                            logs=logs,
                            cancel_event=cancel_event,
                            dry_run=dry_run,
                            mode=mode,
                            replay=replay,
                            edges=edges,
                        )
                        if timeout_sec:
                            result = await asyncio.wait_for(coroutine, timeout=timeout_sec)
                        else:
                            result = await coroutine
                        if result.get("status") == "failed":
                            span_state["status"] = "ERROR"
                            span_state["attributes"]["workflow.error"] = result.get("error")
                result.setdefault("status", "success")
                result["attempt"] = attempt
                if result.get("status") == "failed" and attempt < attempts:
                    raise WorkflowNodeError(result.get("error") or "Node failed")
                _finish_log(logs, node, result)
                return result
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                last_error = exc
                _finish_log(
                    logs,
                    node,
                    {"status": "failed", "error": str(exc), "output": ""},
                )
                if attempt >= attempts:
                    break
                delay = min(max_delay, base_delay * (2 ** (attempt - 1)))
                delay = delay * (1 + random.uniform(-jitter, jitter))
                self._publish(
                    execution_id,
                    "retry",
                    node_id=node_id,
                    attempt=attempt,
                    delay_seconds=round(delay, 2),
                    error=str(exc),
                )
                await asyncio.sleep(max(0.05, delay))
        raise last_error or WorkflowNodeError("Node failed")

    # ------------------------------------------------------------------
    # Node dispatch
    # ------------------------------------------------------------------
    async def _run_node(
        self,
        *,
        node: dict[str, Any],
        execution_id: str,
        connection_id: str,
        variables: dict[str, Any],
        completed: dict[str, Any],
        artifacts: list[dict[str, Any]],
        logs: list[dict[str, Any]],
        cancel_event: asyncio.Event,
        dry_run: bool,
        mode: str,
        replay: dict[str, Any],
        edges: dict[str, list[dict[str, Any]]],
    ) -> dict[str, Any]:
        node_type = node["type"]
        data = node.get("data") or {}
        if mode == "REPLAY":
            return _mocked(
                f"Replay: node '{data.get('label') or node_type}' was not executed",
                f"replay {node_type}",
            )
        local_connection = str(data.get("connection_id") or connection_id)
        if node_type == "command":
            command = interpolate(str(data.get("command", "")), variables, self.secret_resolver)
            if dry_run:
                return _mocked(f"Would run: {command}", command)
            connection = self.runtime.require(local_connection)
            if connection.state != "CONNECTED":
                raise RuntimeError(f"Target server is not connected (state: {connection.state})")
            prefix = "" if not data.get("cwd") else _cd_prefix(str(data["cwd"]))
            request = CommandRequest(
                command_text=f"{prefix}{command}",
                actor_type="OPERATOR",
                actor_name="workflow",
                timeout_sec=int(data.get("timeout") or 300),
            )
            result = await asyncio.to_thread(connection.execute, request)
            return {
                "status": "success" if result.exit_code == 0 else "failed",
                "output": _combine(result.stdout, result.stderr),
                "error": None if result.exit_code == 0 else f"Command exited with {result.exit_code}",
                "exit_code": result.exit_code,
                "command_text": command,
                "continue_on_error": bool(data.get("continue_on_error")),
            }
        if node_type == "script":
            script = interpolate(str(data.get("script", "")), variables, self.secret_resolver)
            if dry_run:
                return _mocked(f"Would run script ({len(script)} chars)", "bash script")
            connection = self.runtime.require(local_connection)
            if connection.state != "CONNECTED":
                raise RuntimeError(f"Target server is not connected (state: {connection.state})")
            if data.get("cwd"):
                script = f"{_cd_prefix(str(data['cwd']))}\n{script}"
            request = CommandRequest(
                command_text=script,
                actor_type="OPERATOR",
                actor_name="workflow",
                timeout_sec=int(data.get("timeout") or 600),
            )
            result = await asyncio.to_thread(connection.execute_script, request)
            return {
                "status": "success" if result.exit_code == 0 else "failed",
                "output": _combine(result.stdout, result.stderr),
                "error": None if result.exit_code == 0 else f"Script exited with {result.exit_code}",
                "exit_code": result.exit_code,
                "command_text": "bash script",
                "continue_on_error": bool(data.get("continue_on_error")),
            }
        if node_type == "file_write":
            remote_path = interpolate(str(data.get("remote_path", "")), variables, self.secret_resolver)
            content = interpolate(str(data.get("content", "")), variables, self.secret_resolver)
            if dry_run:
                return _mocked(f"Would write {len(content)} bytes to {remote_path}", f"write {remote_path}")
            connection = self.runtime.require(local_connection)
            sudo_prefix = "sudo " if data.get("sudo") else ""
            command = (
                f'{sudo_prefix}tee "{remote_path.replace(chr(34), chr(92) + chr(34))}" '
                f"> /dev/null << 'SM_FILE_EOF'\n{content}\nSM_FILE_EOF"
            )
            result = await asyncio.to_thread(
                connection.execute,
                CommandRequest(command_text=command, actor_name="workflow", timeout_sec=60),
            )
            return {
                "status": "success" if result.exit_code == 0 else "failed",
                "output": _combine(result.stdout, result.stderr) or f"Written to {remote_path}",
                "error": None if result.exit_code == 0 else f"Write failed with {result.exit_code}",
                "exit_code": result.exit_code,
                "command_text": f"write {remote_path}",
            }
        if node_type in {"file_upload", "local_path_upload"}:
            if node_type == "file_upload":
                artifact_id = data.get("local_file_id")
                if not artifact_id:
                    raise ValueError("No artifact selected for this upload node")
                _row, local_path = self.uploads.get_artifact(str(artifact_id))
                filename = _row.filename
            else:
                local_raw = interpolate(str(data.get("local_path", "")), variables, self.secret_resolver).strip()
                if not local_raw:
                    raise ValueError("No local path configured for this upload node")
                local_path = Path(local_raw).expanduser().resolve()
                if not local_path.is_file():
                    raise ValueError(f"Local file not found: {local_path}")
                filename = local_path.name
            remote_raw = interpolate(str(data.get("remote_path", "")), variables, self.secret_resolver).strip()
            remote_path = remote_raw or f"$HOME/{filename}"
            if dry_run:
                return _mocked(f"Would upload {filename} to {remote_path}", f"upload {filename}")
            connection = self.runtime.require(local_connection)
            result = await asyncio.to_thread(
                connection.upload, str(local_path), remote_path
            )
            if not result.success:
                raise RuntimeError(result.error or "Upload failed")
            output = (
                f"Uploaded {filename} ({result.bytes_transferred} bytes) -> "
                f"{result.remote_path} at {result.throughput_kbps:.0f} KB/s"
            )
            if data.get("extract"):
                extract_to = interpolate(
                    str(data.get("extract_to", "")), variables, self.secret_resolver
                ).strip() or str(Path(result.remote_path).parent)
                command = f'mkdir -p "{extract_to}" && tar -xzf "{result.remote_path}" -C "{extract_to}"'
                extract = await asyncio.to_thread(
                    connection.execute,
                    CommandRequest(command_text=command, actor_name="workflow", timeout_sec=600),
                )
                if extract.exit_code != 0:
                    raise RuntimeError(f"Extraction failed: {_combine(extract.stdout, extract.stderr)}")
                output += f"; extracted to {extract_to}"
            return {
                "status": "success",
                "output": output,
                "exit_code": 0,
                "command_text": f"upload {filename} -> {remote_path}",
            }
        if node_type == "local_build":
            command = interpolate(str(data.get("command", "")), variables, self.secret_resolver)
            if dry_run:
                return _mocked(f"Would run locally: {command}", command)
            cwd = interpolate(str(data.get("working_directory", "")), variables, self.secret_resolver).strip() or None
            result = await asyncio.to_thread(
                _run_local_command, command, cwd, int(data.get("timeout") or 300)
            )
            return {
                "status": "success" if result["exit_code"] == 0 else "failed",
                "output": _combine(result["stdout"], result["stderr"]),
                "error": None if result["exit_code"] == 0 else f"Local command exited with {result['exit_code']}",
                "exit_code": result["exit_code"],
                "command_text": command,
                "continue_on_error": bool(data.get("continue_on_error")),
            }
        if node_type == "variable":
            key = str(data.get("key") or "").strip()
            if not key:
                raise ValueError("Variable key is empty")
            value = interpolate(str(data.get("value") or ""), variables, self.secret_resolver)
            variables[key] = value
            if data.get("secret"):
                variables[f"secret:{key}"] = value
            return {
                "status": "success",
                "output": f"{key} = {'***' if data.get('secret') else value}",
                "exit_code": 0,
                "command_text": f"set {key}",
                "outputs": {key: value},
            }
        if node_type == "delay":
            seconds = max(0.1, float(data.get("seconds") or 1))
            if dry_run:
                return _mocked(f"Would wait {seconds:g}s")
            elapsed = 0.0
            while elapsed < seconds:
                if cancel_event.is_set():
                    raise asyncio.CancelledError
                step = min(0.5, seconds - elapsed)
                await asyncio.sleep(step)
                elapsed += step
            return {
                "status": "success",
                "output": f"Waited {seconds:g}s",
                "exit_code": 0,
                "command_text": f"sleep {seconds:g}",
            }
        if node_type == "condition":
            expression = interpolate(str(data.get("condition") or ""), variables, self.secret_resolver).strip()
            context = {
                **variables,
                "last_output": _last_output(completed),
                "last_exit_code": _last_exit_code(completed),
                "true": True,
                "false": False,
            }
            passed = True if not expression else _safe_eval(expression, context)
            on_false = data.get("on_false", "stop")
            if passed:
                return {
                    "status": "success",
                    "output": f"Condition passed: {expression}",
                    "exit_code": 0,
                    "command_text": f"if {expression}",
                    "branch": "true",
                }
            if on_false == "continue":
                return {
                    "status": "skipped",
                    "output": f"Condition false, continuing: {expression}",
                    "exit_code": 0,
                    "command_text": f"if {expression}",
                    "branch": "true",
                }
            if on_false == "branch":
                return {
                    "status": "skipped",
                    "output": f"Condition false, taking the false branch: {expression}",
                    "exit_code": 0,
                    "command_text": f"if {expression}",
                    "branch": "false",
                }
            return {
                "status": "failed",
                "output": f"Condition false: {expression}",
                "error": f"Condition failed: {expression}",
                "exit_code": 1,
                "command_text": f"if {expression}",
                "branch": "false",
                "continue_on_error": False,
            }
        if node_type == "switch":
            expression = interpolate(
                str(data.get("expression") or data.get("on") or ""), variables, self.secret_resolver
            ).strip()
            value = _evaluate_value(expression, variables)
            cases = data.get("cases") or []
            branch = str(data.get("default") or "default")
            for case in cases:
                if not isinstance(case, dict):
                    continue
                when = case.get("when")
                label = str(case.get("label") or case.get("value") or when)
                if str(when) == str(value) or (when is None and label == str(value)):
                    branch = label
                    break
            return {
                "status": "success",
                "output": f"switch {value!r} -> {branch}",
                "exit_code": 0,
                "command_text": f"switch {expression}",
                "branch": branch,
            }
        if node_type == "validation":
            mode = data.get("mode", "contains")
            pattern = interpolate(str(data.get("pattern") or ""), variables, self.secret_resolver)
            expect = interpolate(str(data.get("expect") or ""), variables, self.secret_resolver)
            on_fail = data.get("on_fail", "stop")
            haystack = _last_output(completed)
            last_exit = _last_exit_code(completed)
            if mode == "exit_code":
                expected_code = int(expect or 0)
                passed = last_exit == expected_code
                detail = f"exit_code {last_exit} == {expected_code}"
            elif mode == "regex":
                passed = re.search(pattern, haystack, re.MULTILINE) is not None
                detail = f"regex {pattern!r}"
            else:
                needle = expect or pattern
                passed = needle in haystack
                detail = f"contains {needle!r}"
            if passed:
                return {"status": "success", "output": f"Validation passed ({detail})", "exit_code": 0, "command_text": f"validate {detail}"}
            if on_fail == "continue":
                return {"status": "skipped", "output": f"Validation failed but continuing ({detail})", "exit_code": 0, "command_text": f"validate {detail}"}
            return {
                "status": "failed",
                "output": f"Validation failed ({detail})",
                "error": f"Validation failed ({detail})",
                "exit_code": 1,
                "command_text": f"validate {detail}",
            }
        if node_type in {"loop", "pool_loop"}:
            return await self._run_loop(
                node=node,
                execution_id=execution_id,
                connection_id=connection_id,
                variables=variables,
                completed=completed,
                artifacts=artifacts,
                logs=logs,
                cancel_event=cancel_event,
                dry_run=dry_run,
                mode=mode,
                replay=replay,
            )
        if node_type == "subworkflow":
            return await self._run_subworkflow(
                node=node,
                execution_id=execution_id,
                connection_id=connection_id,
                variables=variables,
                dry_run=dry_run,
            )
        if node_type == "approval":
            if dry_run or mode == "REPLAY":
                return _mocked("Approval auto-approved in dry run", "approval")
            await self._await_approval(execution_id, node, data, cancel_event)
            return {
                "status": "success",
                "output": data.get("message") or "Approved",
                "exit_code": 0,
                "command_text": "approval",
            }
        if node_type == "http":
            return await self._run_http(node, variables, dry_run)
        if node_type == "database_query":
            return await self._run_database(node, variables, dry_run)
        if node_type == "notification":
            return await self._run_notification(node, variables, dry_run)
        if node_type == "wait":
            return await self._run_wait(
                node=node,
                connection_id=connection_id,
                variables=variables,
                completed=completed,
                cancel_event=cancel_event,
                dry_run=dry_run,
            )
        if node_type == "artifact":
            return await self._run_artifact(
                node=node,
                execution_id=execution_id,
                connection_id=connection_id,
                variables=variables,
                artifacts=artifacts,
                dry_run=dry_run,
            )
        if node_type == "compensation":
            return {
                "status": "skipped",
                "output": "Compensation node skipped in normal flow",
                "exit_code": 0,
                "command_text": "",
            }
        if node_type in {
            "deploy_release",
            "package_artifact",
            "verify_checksum",
            "stage_release",
            "service_reload",
            "health_check",
            "switch_current",
            "rollback_release",
            "prune_releases",
        }:
            return await self._run_deployment_node(
                node=node,
                data=data,
                variables=variables,
                dry_run=dry_run,
            )
        custom = get_workflow_node(node_type)
        if custom is not None:
            if dry_run:
                return _mocked(
                    f"Would run custom node '{custom.label}'",
                    f"custom {node_type}",
                )
            context = WorkflowNodeContext(
                engine=self,
                node=node,
                execution_id=execution_id,
                connection_id=connection_id,
                variables=variables,
                completed=completed,
                logs=logs,
                dry_run=dry_run,
                plugin=custom.plugin,
            )
            result = custom.handler(context, data)
            if hasattr(result, "__await__"):
                result = await result  # type: ignore[misc]
            if not isinstance(result, dict):
                raise RuntimeError(f"Custom node '{node_type}' returned a non-object result")
            result.setdefault("status", "success")
            result.setdefault("exit_code", 0)
            result.setdefault("output", "")
            return result
        return {
            "status": "skipped",
            "output": f"Unsupported node type: {node_type}",
            "exit_code": 0,
            "command_text": "",
        }

    async def _run_deployment_node(
        self,
        *,
        node: dict[str, Any],
        data: dict[str, Any],
        variables: dict[str, Any],
        dry_run: bool,
    ) -> dict[str, Any]:
        if self.deployments is None:
            raise RuntimeError("Deployment nodes are not available in this runtime")
        node_type = node["type"]

        def value(key: str, default: str = "") -> str:
            return interpolate(
                str(data.get(key, default) or default), variables, self.secret_resolver
            ).strip()

        target = value("target") or value("target_id")
        release_id = value("release_id")
        if dry_run and node_type in {
            "deploy_release",
            "stage_release",
            "switch_current",
            "service_reload",
            "rollback_release",
            "prune_releases",
        }:
            return _mocked(
                f"Would run {node_type} for {target or 'workflow target'}",
                f"{node_type} {target}",
            )
        if node_type == "package_artifact":
            source = value("source_dir")
            if not source:
                raise ValueError("package_artifact requires source_dir")
            result = self.deployments.build_release(
                {
                    "target_id": target or None,
                    "app_name": value("app_name") or None,
                    "source_dir": source,
                    "channel": value("channel") or None,
                    "notes": value("notes") or None,
                    "build_command": value("build_command") or None,
                    "build_output_dir": value("build_output_dir") or None,
                    "workflow_execution_id": None,
                    "secret_scan": bool(data.get("secret_scan", True)),
                },
                actor="workflow",
            )
            return {
                "status": "success",
                "output": f"Built release {result['release_id']}",
                "exit_code": 0,
                "command_text": "package artifact",
                "outputs": {
                    "release_id": result["release_id"],
                    "artifact_sha256": result["artifact_sha256"],
                    "artifact_bytes": result["artifact_bytes"],
                },
            }
        if not target and node_type not in {"verify_checksum"}:
            raise ValueError(f"{node_type} requires a target")
        if node_type == "deploy_release":
            if not release_id:
                raise ValueError("deploy_release requires release_id")
            run = self.deployments.start_deployment(
                target_id=target,
                release_id=release_id,
                channel=value("channel") or None,
                trigger="workflow",
                actor_type="OPERATOR",
                actor_name="workflow",
                wait=True,
            )
            ok = run.get("status") == "SUCCEEDED"
            return {
                "status": "success" if ok else "failed",
                "output": (
                    f"Deployment {run.get('status')} in {run.get('duration_ms', 0)} ms"
                ),
                "error": None if ok else run.get("error"),
                "exit_code": 0 if ok else 1,
                "command_text": f"deploy {release_id} -> {target}",
                "outputs": {"run_id": run.get("id"), "status": run.get("status")},
            }
        if node_type == "verify_checksum":
            result = self.deployments.verify_release(release_id)
            return {
                "status": "success",
                "output": f"Checksum verified: {result['sha256']}",
                "exit_code": 0,
                "command_text": f"verify {release_id}",
                "outputs": result,
            }
        if node_type == "stage_release":
            result = self.deployments.stage_release_only(target, release_id, actor="workflow")
            return {
                "status": "success",
                "output": f"Staged {release_id} at {result['staging_path']}",
                "exit_code": 0,
                "command_text": f"stage {release_id}",
                "outputs": result,
            }
        if node_type == "switch_current":
            result = self.deployments.switch_only(target, release_id, actor="workflow")
            return {
                "status": "success",
                "output": f"current -> {result['release_id']}",
                "exit_code": 0,
                "command_text": f"switch {release_id}",
                "outputs": result,
            }
        if node_type == "service_reload":
            result = self.deployments.reload_target(target)
            return {
                "status": "success" if result.get("ok") else "failed",
                "output": result.get("output") or "Service reloaded",
                "error": None if result.get("ok") else result.get("output"),
                "exit_code": 0 if result.get("ok") else 1,
                "command_text": f"reload {target}",
                "outputs": result,
            }
        if node_type == "health_check":
            result = self.deployments.health_target(target, release_id=release_id or None)
            return {
                "status": "success" if result.get("ok") else "failed",
                "output": json.dumps(result, default=str)[:20_000],
                "error": None if result.get("ok") else "Health gate failed",
                "exit_code": 0 if result.get("ok") else 1,
                "command_text": f"health {target}",
                "outputs": result,
            }
        if node_type == "rollback_release":
            run = self.deployments.rollback(
                target, release_id=release_id or None, actor="workflow"
            )
            ok = run.get("status") == "SUCCEEDED"
            return {
                "status": "success" if ok else "failed",
                "output": f"Rollback {run.get('status')}",
                "error": None if ok else run.get("error"),
                "exit_code": 0 if ok else 1,
                "command_text": f"rollback {target}",
                "outputs": {"run_id": run.get("id"), "status": run.get("status")},
            }
        if node_type == "prune_releases":
            result = self.deployments.prune_target(target, actor="workflow")
            return {
                "status": "success",
                "output": f"Pruned {len(result.get('removed', []))} release(s)",
                "exit_code": 0,
                "command_text": f"prune {target}",
                "outputs": result,
            }
        return {
            "status": "skipped",
            "output": f"Unsupported deployment node: {node_type}",
            "exit_code": 0,
            "command_text": "",
        }

    # ------------------------------------------------------------------
    # Advanced nodes
    # ------------------------------------------------------------------
    async def _run_loop(
        self,
        *,
        node: dict[str, Any],
        execution_id: str,
        connection_id: str,
        variables: dict[str, Any],
        completed: dict[str, Any],
        artifacts: list[dict[str, Any]],
        logs: list[dict[str, Any]],
        cancel_event: asyncio.Event,
        dry_run: bool,
        mode: str,
        replay: dict[str, Any],
    ) -> dict[str, Any]:
        data = node.get("data") or {}
        items = self._loop_items(data, variables)
        if not items:
            return {"status": "success", "output": "Loop had no items", "exit_code": 0, "command_text": "loop", "items": []}
        workflow = self._graphs.get(execution_id) or {"nodes": [], "edges": []}
        body_nodes = [
            item for item in workflow["nodes"]
            if (item.get("data") or {}).get("parent_loop") == node["id"]
        ]
        body_edges = [
            edge for edge in workflow["edges"]
            if edge.get("source") in {item["id"] for item in body_nodes}
            or edge.get("target") in {item["id"] for item in body_nodes}
        ]
        if not body_nodes and isinstance(data.get("steps"), list):
            body_nodes = []
            for index, step in enumerate(data["steps"]):
                if not isinstance(step, dict):
                    continue
                body_nodes.append(
                    {
                        "id": f"{node['id']}-step-{index}",
                        "type": step.get("type", "command"),
                        "position": {"x": 0, "y": index * 80},
                        "data": step.get("data") or step,
                    }
                )
            body_edges = [
                {"id": f"{body_nodes[i]['id']}-{body_nodes[i + 1]['id']}", "source": body_nodes[i]["id"], "target": body_nodes[i + 1]["id"]}
                for i in range(len(body_nodes) - 1)
            ]
        item_var = str(data.get("item_var") or "item")
        max_parallel = max(1, int(data.get("max_parallel") or 1))
        semaphore = asyncio.Semaphore(max_parallel)
        results: list[dict[str, Any]] = []

        async def run_item(index: int, item: Any) -> dict[str, Any]:
            if cancel_event.is_set():
                raise asyncio.CancelledError
            item_vars = {
                **variables,
                item_var: item if isinstance(item, str) else json.dumps(item, default=str),
                "item": item if isinstance(item, str) else json.dumps(item, default=str),
                "index": index,
            }
            item_connection = connection_id
            if isinstance(item, dict) and item.get("connection_id"):
                item_connection = str(item["connection_id"])
                item_vars["target"] = item.get("alias") or item.get("hostname") or ""
                item_vars["target_alias"] = item.get("alias") or ""
            async with semaphore:
                try:
                    branch = await self._run_subset(
                        nodes=body_nodes,
                        edges=body_edges,
                        execution_id=execution_id,
                        connection_id=item_connection,
                        variables=item_vars,
                        completed={},
                        artifacts=artifacts,
                        logs=logs,
                        cancel_event=cancel_event,
                        dry_run=dry_run,
                        mode=mode,
                        replay=replay,
                    )
                    return {"index": index, "item": item, "status": "success", "result": branch}
                except Exception as exc:
                    if data.get("continue_on_error", True):
                        return {"index": index, "item": item, "status": "failed", "error": str(exc)}
                    raise

        tasks = [asyncio.create_task(run_item(index, item)) for index, item in enumerate(items)]
        for task in asyncio.as_completed(tasks):
            results.append(await task)
        results.sort(key=lambda item: item["index"])
        failed = [item for item in results if item["status"] == "failed"]
        status = "failed" if failed and not data.get("continue_on_error", True) else "success"
        return {
            "status": status,
            "output": f"Loop processed {len(results)} item(s), {len(failed)} failed",
            "error": None if status == "success" else f"{len(failed)} loop item(s) failed",
            "exit_code": 0 if status == "success" else 1,
            "command_text": f"loop over {len(items)} item(s)",
            "items": results,
            "outputs": {"loop_count": len(results), "loop_failed": len(failed)},
        }

    def _loop_items(self, data: dict[str, Any], variables: dict[str, Any]) -> list[Any]:
        matrix = data.get("matrix")
        if isinstance(matrix, dict) and matrix:
            import itertools

            keys = list(matrix)
            values = [matrix[key] if isinstance(matrix[key], list) else [matrix[key]] for key in keys]
            return [dict(zip(keys, combo, strict=False)) for combo in itertools.product(*values)]
        items = data.get("items")
        if isinstance(items, str):
            raw = interpolate(items, variables, self.secret_resolver)
            try:
                parsed = json.loads(raw)
                if isinstance(parsed, list):
                    return parsed
            except json.JSONDecodeError:
                return [line.strip() for line in raw.replace(",", "\n").splitlines() if line.strip()]
        if isinstance(items, list):
            return items
        source = str(data.get("items_from") or data.get("source") or "")
        if source and source in variables:
            raw = str(variables[source])
            try:
                parsed = json.loads(raw)
                if isinstance(parsed, list):
                    return parsed
            except json.JSONDecodeError:
                return [line.strip() for line in raw.replace(",", "\n").splitlines() if line.strip()]
        if data.get("pool") or source == "pool":
            pool = str(data.get("pool") or data.get("pool_name") or "")
            if self.pool_resolver and pool:
                return self.pool_resolver(pool)
        return []

    async def _run_subset(
        self,
        *,
        nodes: list[dict[str, Any]],
        edges: list[dict[str, Any]],
        execution_id: str,
        connection_id: str,
        variables: dict[str, Any],
        completed: dict[str, Any],
        artifacts: list[dict[str, Any]],
        logs: list[dict[str, Any]],
        cancel_event: asyncio.Event,
        dry_run: bool,
        mode: str,
        replay: dict[str, Any],
    ) -> dict[str, Any]:
        edge_active: dict[str, bool] = {}
        for level in _levels(nodes, edges):
            for node in level:
                node_id = str(node["id"])
                if not _node_is_reachable(node_id, edges, edge_active, set()):
                    continue
                result = await self._execute_with_retries(
                    node=node,
                    execution_id=execution_id,
                    connection_id=connection_id,
                    variables=variables,
                    completed=completed,
                    artifacts=artifacts,
                    logs=logs,
                    cancel_event=cancel_event,
                    semaphore=asyncio.Semaphore(1),
                    dry_run=dry_run,
                    mode=mode,
                    replay=replay,
                    edges={},
                )
                completed[node_id] = result
                variables[f"node.{node_id}.output"] = result.get("output", "")
                _activate_outgoing(edges, edge_active, node, result, variables)
                if result.get("status") == "failed" and not result.get("continue_on_error"):
                    raise WorkflowNodeError(result.get("error") or "Loop body failed")
        return {"completed": completed, "variables": variables}

    async def _run_subworkflow(
        self,
        *,
        node: dict[str, Any],
        execution_id: str,
        connection_id: str,
        variables: dict[str, Any],
        dry_run: bool,
    ) -> dict[str, Any]:
        data = node.get("data") or {}
        workflow_id = str(data.get("workflow_id") or "")
        if not workflow_id:
            raise ValueError("Sub-workflow node requires workflow_id")
        inputs = {
            key: interpolate(str(value), variables, self.secret_resolver)
            for key, value in (data.get("inputs") or {}).items()
        }
        if dry_run:
            return _mocked(f"Would run sub-workflow {workflow_id}", "subworkflow")
        if self.workflow_runner is None:
            raise WorkflowNodeError("Sub-workflow execution is not available")
        result = await self.workflow_runner(
            workflow_id=workflow_id,
            connection_id=connection_id,
            variables=inputs,
            triggered_by="subworkflow",
            parent_execution_id=execution_id,
        )
        wait = bool(data.get("wait", True))
        timeout = int(data.get("timeout") or 3600)
        if wait and self.execution_getter is not None:
            started = time.monotonic()
            status = result.get("status")
            while status in {"PENDING", "RUNNING", "PAUSED", "WAITING_APPROVAL"}:
                if time.monotonic() - started > timeout:
                    raise WorkflowNodeError(f"Sub-workflow timed out after {timeout}s")
                await asyncio.sleep(1)
                current = self.execution_getter(str(result["id"]))
                status = current.get("status")
                result = current
        if result.get("status") == "FAILED":
            raise WorkflowNodeError(result.get("error") or "Sub-workflow failed")
        return {
            "status": "success",
            "output": f"Sub-workflow {workflow_id} finished ({result.get('status')})",
            "exit_code": 0,
            "command_text": f"subworkflow {workflow_id}",
            "outputs": result.get("outputs") or {},
            "data": {"execution_id": result.get("id")},
        }

    async def _await_approval(
        self,
        execution_id: str,
        node: dict[str, Any],
        data: dict[str, Any],
        cancel_event: asyncio.Event,
    ) -> None:
        node_id = str(node["id"])
        with session_scope() as db:
            existing = (
                db.query(WorkflowNodeApproval)
                .filter(
                    WorkflowNodeApproval.execution_id == execution_id,
                    WorkflowNodeApproval.node_id == node_id,
                    WorkflowNodeApproval.status == "APPROVED",
                )
                .first()
            )
            if existing is not None:
                return
            row = WorkflowNodeApproval(
                execution_id=execution_id,
                node_id=node_id,
                node_label=(node.get("data") or {}).get("label"),
                status="PENDING",
                payload={
                    "message": data.get("message") or "Approve this workflow step",
                    "assignee": data.get("assignee"),
                },
            )
            db.add(row)
        self._persist(execution_id, status="WAITING_APPROVAL")
        self._publish(execution_id, "approval_required", node_id=node_id, message=data.get("message"))
        event = self._approval_events.setdefault((execution_id, node_id), asyncio.Event())
        timeout = int(data.get("timeout") or 86400)
        started = time.monotonic()
        while not event.is_set() and not cancel_event.is_set():
            if time.monotonic() - started > timeout:
                with session_scope() as db:
                    row = (
                        db.query(WorkflowNodeApproval)
                        .filter(
                            WorkflowNodeApproval.execution_id == execution_id,
                            WorkflowNodeApproval.node_id == node_id,
                            WorkflowNodeApproval.status == "PENDING",
                        )
                        .first()
                    )
                    if row is not None:
                        row.status = "EXPIRED"
                raise WorkflowNodeError("Approval timed out")
            await asyncio.sleep(0.4)
        if cancel_event.is_set():
            raise asyncio.CancelledError
        with session_scope() as db:
            row = (
                db.query(WorkflowNodeApproval)
                .filter(
                    WorkflowNodeApproval.execution_id == execution_id,
                    WorkflowNodeApproval.node_id == node_id,
                )
                .order_by(WorkflowNodeApproval.requested_at.desc())
                .first()
            )
            if row is not None and row.status == "REJECTED":
                raise WorkflowApprovalRejected(row.note or "Approval rejected")
        self._persist(execution_id, status="RUNNING")

    async def _run_http(self, node: dict[str, Any], variables: dict[str, Any], dry_run: bool) -> dict[str, Any]:
        data = node.get("data") or {}
        method = str(data.get("method") or "GET").upper()
        url = interpolate(str(data.get("url") or ""), variables, self.secret_resolver)
        headers = {
            str(key): interpolate(str(value), variables, self.secret_resolver)
            for key, value in (data.get("headers") or {}).items()
        }
        auth = str(data.get("auth_profile") or "")
        if auth and self.http_auth_resolver:
            headers.update(self.http_auth_resolver(auth))
        body = data.get("body")
        body_text = interpolate(str(body), variables, self.secret_resolver) if body is not None else None
        if dry_run:
            return _mocked(f"Would {method} {url}", f"http {method} {url}")
        timeout = float(data.get("timeout") or 30)
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.request(method, url, headers=headers, content=body_text)
        expected = data.get("expect_status")
        if expected is not None:
            allowed = expected if isinstance(expected, list) else [expected]
            if response.status_code not in [int(item) for item in allowed]:
                raise WorkflowNodeError(f"HTTP {response.status_code} did not match {expected}")
        content_type = response.headers.get("content-type", "")
        payload: Any = response.text
        if "json" in content_type:
            try:
                payload = response.json()
            except ValueError:
                payload = response.text
        return {
            "status": "success",
            "output": json.dumps(payload)[:200_000] if not isinstance(payload, str) else payload[:200_000],
            "exit_code": 0,
            "command_text": f"http {method} {url}",
            "outputs": {"status_code": response.status_code, "json": payload if isinstance(payload, (dict, list)) else None},
        }

    async def _run_database(self, node: dict[str, Any], variables: dict[str, Any], dry_run: bool) -> dict[str, Any]:
        data = node.get("data") or {}
        dsn = interpolate(str(data.get("dsn") or ""), variables, self.secret_resolver)
        query = interpolate(str(data.get("query") or ""), variables, self.secret_resolver).strip()
        if not dsn or not query:
            raise ValueError("database_query requires dsn and query")
        if not re.match(r"^(select|with|pragma|show|explain)\b", query, re.IGNORECASE):
            raise ValueError("Only read-only SELECT/WITH/PRAGMA/SHOW/EXPLAIN queries are allowed")
        if dry_run:
            return _mocked(f"Would run read-only query on {dsn}", "database query")
        max_rows = max(1, min(int(data.get("max_rows") or 200), 5000))
        engine: Engine = create_engine(dsn, future=True)
        try:
            with engine.connect() as connection:
                result = connection.execute(text(query), data.get("params") or {})
                rows = [dict(row._mapping) for row in result.fetchmany(max_rows)]
        finally:
            engine.dispose()
        return {
            "status": "success",
            "output": json.dumps(rows, default=str)[:200_000],
            "exit_code": 0,
            "command_text": "database query",
            "outputs": {"rows": rows, "row_count": len(rows)},
        }

    async def _run_notification(self, node: dict[str, Any], variables: dict[str, Any], dry_run: bool) -> dict[str, Any]:
        data = node.get("data") or {}
        channel = str(data.get("channel") or "webhook").lower()
        target = interpolate(str(data.get("target") or data.get("url") or ""), variables, self.secret_resolver)
        message = interpolate(str(data.get("message") or ""), variables, self.secret_resolver)
        if dry_run:
            return _mocked(f"Would notify via {channel}", f"notify {channel}")
        if channel in {"webhook", "slack", "discord", "teams"}:
            if not target:
                raise ValueError("Notification target URL is required")
            payload: dict[str, Any] = {"text": message}
            if channel == "slack":
                payload = {"text": message}
            elif channel in {"discord", "teams"}:
                payload = {"content": message} if channel == "discord" else {"text": message}
            async with httpx.AsyncClient(timeout=20) as client:
                response = await client.post(target, json=payload)
            if response.status_code >= 300:
                raise WorkflowNodeError(f"Notification returned {response.status_code}")
            return {"status": "success", "output": f"Sent {channel} notification", "exit_code": 0, "command_text": f"notify {channel}"}
        if channel == "email":
            host = str(self.settings.get("workflow_smtp_host", ""))
            if not host:
                raise ValueError("workflow_smtp_host is not configured")
            port = int(self.settings.get("workflow_smtp_port", 587))
            sender = str(self.settings.get("workflow_smtp_from", "servermind@localhost"))
            username = str(self.settings.get("workflow_smtp_user", ""))
            secret_name = str(self.settings.get("workflow_smtp_password_secret", ""))
            password = (
                self.secret_resolver(secret_name) if secret_name and self.secret_resolver else ""
            ) or ""
            email = EmailMessage()
            email["From"] = sender
            email["To"] = target
            email["Subject"] = interpolate(str(data.get("subject") or "ServerMind workflow"), variables, self.secret_resolver)
            email.set_content(message)
            use_tls = bool(self.settings.get("workflow_smtp_tls", True))

            def send() -> None:
                with smtplib.SMTP(host, port, timeout=20) as smtp:
                    if use_tls:
                        smtp.starttls()
                    if username:
                        smtp.login(username, password)
                    smtp.send_message(email)

            await asyncio.to_thread(send)
            return {"status": "success", "output": f"Emailed {target}", "exit_code": 0, "command_text": "notify email"}
        raise ValueError(f"Unsupported notification channel: {channel}")

    async def _run_wait(
        self,
        *,
        node: dict[str, Any],
        connection_id: str,
        variables: dict[str, Any],
        completed: dict[str, Any],
        cancel_event: asyncio.Event,
        dry_run: bool,
    ) -> dict[str, Any]:
        data = node.get("data") or {}
        if dry_run:
            return _mocked("Would wait for condition", "wait")
        mode = str(data.get("mode") or "command")
        timeout = int(data.get("timeout") or 300)
        interval = max(0.2, float(data.get("interval") or 5))
        started = time.monotonic()
        last_output = ""
        while time.monotonic() - started <= timeout:
            if cancel_event.is_set():
                raise asyncio.CancelledError
            try:
                if mode == "expression":
                    expression = interpolate(str(data.get("expression") or ""), variables, self.secret_resolver)
                    if _safe_eval(expression, {**variables, **_completed_context(completed)}):
                        return {"status": "success", "output": "Condition satisfied", "exit_code": 0, "command_text": "wait"}
                elif mode == "http":
                    response = await self._run_http(node, variables, dry_run=False)
                    if response.get("status") == "success":
                        return {**response, "command_text": "wait http"}
                else:
                    command = interpolate(str(data.get("command") or ""), variables, self.secret_resolver)
                    expect = interpolate(str(data.get("expect") or ""), variables, self.secret_resolver)
                    connection = self.runtime.require(str(data.get("connection_id") or connection_id))
                    result = await asyncio.to_thread(
                        connection.execute,
                        CommandRequest(command_text=command, actor_name="workflow", timeout_sec=max(10, int(interval) + 5)),
                    )
                    last_output = _combine(result.stdout, result.stderr)
                    if result.exit_code == 0 and (not expect or expect in last_output):
                        return {"status": "success", "output": last_output, "exit_code": 0, "command_text": f"wait {command}"}
            except Exception as exc:
                last_output = str(exc)
            await asyncio.sleep(interval)
        raise WorkflowNodeError(f"Wait condition timed out after {timeout}s: {last_output[:500]}")

    async def _run_artifact(
        self,
        *,
        node: dict[str, Any],
        execution_id: str,
        connection_id: str,
        variables: dict[str, Any],
        artifacts: list[dict[str, Any]],
        dry_run: bool,
    ) -> dict[str, Any]:
        data = node.get("data") or {}
        remote_path = interpolate(str(data.get("remote_path") or ""), variables, self.secret_resolver)
        if not remote_path:
            raise ValueError("artifact node requires remote_path")
        name = interpolate(str(data.get("name") or Path(remote_path).name), variables, self.secret_resolver)
        if dry_run:
            return _mocked(f"Would collect {remote_path}", f"artifact {remote_path}")
        target_dir = self.artifacts_dir / execution_id
        target_dir.mkdir(parents=True, exist_ok=True)
        local_path = target_dir / Path(name).name
        connection = self.runtime.require(connection_id)
        size = await asyncio.to_thread(connection.sftp_download, remote_path, str(local_path))
        digest = hashlib.sha256(local_path.read_bytes()).hexdigest()
        artifact = {
            "name": local_path.name,
            "path": str(local_path),
            "remote_path": remote_path,
            "size_bytes": size,
            "sha256": digest,
            "node_id": node["id"],
        }
        artifacts.append(artifact)
        return {
            "status": "success",
            "output": f"Collected {local_path.name} ({size} bytes)",
            "exit_code": 0,
            "command_text": f"artifact {remote_path}",
            "artifacts": [artifact],
            "outputs": {"artifact_path": str(local_path), "artifact_sha256": digest},
        }

    async def _compensate(
        self,
        *,
        execution_id: str,
        workflow: dict[str, Any],
        connection_id: str,
        variables: dict[str, Any],
        completed: dict[str, Any],
        logs: list[dict[str, Any]],
        compensations: list[dict[str, Any]],
        failed_node: str,
        cancel_event: asyncio.Event,
        dry_run: bool,
    ) -> None:
        if dry_run:
            return
        commands: list[tuple[str, str]] = []
        nodes = {str(node["id"]): node for node in workflow.get("nodes", [])}
        for node_id in reversed(list(completed)):
            data = (nodes.get(node_id) or {}).get("data") or {}
            rollback = data.get("rollback") or data.get("compensate")
            if isinstance(rollback, str) and rollback.strip():
                commands.append((node_id, rollback))
        for node in workflow.get("nodes", []):
            data = node.get("data") or {}
            if data.get("compensation_for") in completed or data.get("compensation_for") == failed_node:
                command = data.get("command") or data.get("script")
                if command:
                    commands.append((str(node["id"]), str(command)))
        for node_id, command in commands:
            if cancel_event.is_set():
                break
            try:
                connection = self.runtime.require(connection_id)
                result = await asyncio.to_thread(
                    connection.execute,
                    CommandRequest(
                        command_text=interpolate(command, variables, self.secret_resolver),
                        actor_name="workflow-compensation",
                        timeout_sec=300,
                    ),
                )
                entry = {
                    "node_id": node_id,
                    "command": command[:1000],
                    "status": "success" if result.exit_code == 0 else "failed",
                    "exit_code": result.exit_code,
                    "at": _iso(),
                }
            except Exception as exc:
                entry = {"node_id": node_id, "command": command[:1000], "status": "failed", "error": str(exc), "at": _iso()}
            compensations.append(entry)
            self._publish(execution_id, "compensation", entry=entry)
            self._persist(execution_id, compensations=compensations)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _log_entry(node: dict[str, Any], status: str, output: str) -> dict[str, Any]:
    return {
        "node_id": node["id"],
        "node_label": (node.get("data") or {}).get("label") or node["type"],
        "node_type": node["type"],
        "status": status,
        "started_at": _iso(),
        "completed_at": _iso(),
        "output": output[:200_000],
        "error": None,
        "command_text": "",
    }


def _begin_log(logs: list[dict[str, Any]], node: dict[str, Any]) -> dict[str, Any]:
    for entry in logs:
        if entry.get("node_id") == node["id"]:
            entry.update({"status": "running", "started_at": _iso(), "completed_at": None, "error": None})
            return entry
    entry = {
        "node_id": node["id"],
        "node_label": (node.get("data") or {}).get("label") or node["type"],
        "node_type": node["type"],
        "status": "running",
        "started_at": _iso(),
        "completed_at": None,
        "output": "",
        "error": None,
        "command_text": "",
    }
    logs.append(entry)
    return entry


def _finish_log(logs: list[dict[str, Any]], node: dict[str, Any], result: dict[str, Any]) -> dict[str, Any]:
    entry = _begin_log(logs, node)
    entry.update(
        {
            "status": result.get("status", "success"),
            "completed_at": _iso(),
            "output": str(result.get("output") or "")[:200_000],
            "error": result.get("error"),
            "command_text": str(result.get("command_text") or "")[:20_000],
        }
    )
    return entry


def _append_or_update_log(logs: list[dict[str, Any]], node: dict[str, Any], result: dict[str, Any]) -> dict[str, Any]:
    return _finish_log(logs, node, result)


def _mocked(output: str, command_text: str = "") -> dict[str, Any]:
    return {
        "status": "mocked",
        "output": output,
        "exit_code": 0,
        "command_text": command_text or output,
    }


def _levels(nodes: list[dict[str, Any]], edges: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    node_map = {node["id"]: node for node in nodes}
    indegree = {node["id"]: 0 for node in nodes}
    adjacency: dict[str, list[str]] = {node["id"]: [] for node in nodes}
    for edge in edges:
        source, target = edge.get("source"), edge.get("target")
        if source in adjacency and target in indegree:
            adjacency[source].append(target)
            indegree[target] += 1
    levels: list[list[dict[str, Any]]] = []
    current = [node_id for node_id, degree in indegree.items() if degree == 0]
    seen = 0
    while current:
        levels.append([node_map[node_id] for node_id in current])
        seen += len(current)
        next_level: list[str] = []
        for node_id in current:
            for neighbor in adjacency[node_id]:
                indegree[neighbor] -= 1
                if indegree[neighbor] == 0:
                    next_level.append(neighbor)
        current = next_level
    if seen != len(nodes):
        raise ValueError("Workflow graph contains a cycle")
    return levels


def _node_is_reachable(
    node_id: str,
    edges: list[dict[str, Any]],
    edge_active: dict[str, bool],
    skipped: set[str],
) -> bool:
    incoming = [edge for edge in edges if edge.get("target") == node_id]
    if not incoming:
        return True
    return any(
        edge_active.get(str(edge.get("id")) or f"{edge.get('source')}->{edge.get('target')}", True)
        and str(edge.get("source")) not in skipped
        for edge in incoming
    )


def _activate_outgoing(
    edges: list[dict[str, Any]],
    edge_active: dict[str, bool],
    node: dict[str, Any],
    result: dict[str, Any],
    variables: dict[str, Any],
) -> None:
    outgoing = [edge for edge in edges if edge.get("source") == node["id"]]
    branch = result.get("branch")
    for edge in outgoing:
        key = str(edge.get("id")) or f"{edge.get('source')}->{edge.get('target')}"
        label = str(edge.get("label") or (edge.get("data") or {}).get("label") or edge.get("sourceHandle") or "")
        condition = edge.get("condition") or (edge.get("data") or {}).get("condition")
        if branch is not None:
            if label:
                edge_active[key] = label == str(branch)
            else:
                edge_active[key] = result.get("status") != "failed"
            continue
        if condition:
            try:
                edge_active[key] = _safe_eval(
                    interpolate(str(condition), variables), {**variables, **_result_context(result)}
                )
            except Exception:
                edge_active[key] = False
            continue
        edge_active[key] = result.get("status") != "failed"


def _deactivate_outgoing(edges: list[dict[str, Any]], edge_active: dict[str, bool], node_id: str) -> None:
    for edge in edges:
        if edge.get("source") == node_id:
            key = str(edge.get("id")) or f"{edge.get('source')}->{edge.get('target')}"
            edge_active[key] = False


def _result_context(result: dict[str, Any]) -> dict[str, Any]:
    return {
        "status": result.get("status"),
        "output": result.get("output", ""),
        "error": result.get("error"),
        "exit_code": result.get("exit_code", 0),
    }


def _completed_context(completed: dict[str, Any]) -> dict[str, Any]:
    return {
        "last_output": _last_output(completed),
        "last_exit_code": _last_exit_code(completed),
    }


def _last_output(completed: dict[str, Any]) -> str:
    for result in reversed(list(completed.values())):
        if result.get("output"):
            return str(result["output"])
    return ""


def _last_exit_code(completed: dict[str, Any]) -> int:
    for result in reversed(list(completed.values())):
        if result.get("exit_code") is not None:
            return int(result["exit_code"])
    return 0


def _evaluate_value(expression: str, variables: dict[str, Any]) -> Any:
    text_value = expression.strip()
    if not text_value:
        return ""
    if text_value.startswith("{{") and text_value.endswith("}}"):
        key = text_value[2:-2].strip()
        return variables.get(key, "")
    if text_value in variables:
        return variables[text_value]
    try:
        return json.loads(text_value)
    except json.JSONDecodeError:
        return text_value


def _collect_outputs(
    workflow: dict[str, Any], variables: dict[str, Any], completed: dict[str, Any]
) -> dict[str, Any]:
    spec = workflow.get("outputs") or {}
    if not isinstance(spec, dict):
        return {}
    outputs: dict[str, Any] = {}
    for name, expression in spec.items():
        if isinstance(expression, str) and expression.startswith("{{") and expression.endswith("}}"):
            key = expression[2:-2].strip()
            outputs[str(name)] = variables.get(key)
        elif isinstance(expression, str) and expression in completed:
            outputs[str(name)] = completed[expression].get("output")
        else:
            outputs[str(name)] = expression
    return outputs


def _progress(completed: dict[str, Any], logs: list[dict[str, Any]], nodes: list[dict[str, Any]]) -> dict[str, Any]:
    total = len(nodes)
    done = sum(1 for node in nodes if node["id"] in completed)
    return {"completed": done, "total": total, "percent": int(done / total * 100) if total else 100}


def _cd_prefix(path: str) -> str:
    escaped = path.replace('"', '\\"')
    return f'cd "{escaped}" &&'


def _combine(stdout: str, stderr: str) -> str:
    return "\n".join(part for part in (stdout, stderr) if part.strip())


def _run_local_command(command: str, cwd: str | None, timeout: int) -> dict[str, Any]:
    try:
        completed = subprocess.run(
            command,
            shell=True,
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        return {
            "stdout": completed.stdout[-200_000:],
            "stderr": completed.stderr[-200_000:],
            "exit_code": completed.returncode,
        }
    except subprocess.TimeoutExpired:
        return {"stdout": "", "stderr": f"Local command timed out after {timeout}s", "exit_code": 124}
    except Exception as exc:
        return {"stdout": "", "stderr": str(exc), "exit_code": 1}


def _topological_sort(
    nodes: list[dict[str, Any]], edges: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    ordered: list[dict[str, Any]] = []
    for level in _levels(nodes, edges):
        ordered.extend(level)
    return ordered
