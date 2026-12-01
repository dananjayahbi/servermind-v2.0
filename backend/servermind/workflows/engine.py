"""Asynchronous workflow execution engine."""

from __future__ import annotations

import ast
import asyncio
import logging
import re
import subprocess
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from servermind.core.events import EVENT, EventBroker
from servermind.db.models import WorkflowExecution
from servermind.db.session import session_scope
from servermind.services.audit import AuditService
from servermind.services.published import PublishedService
from servermind.services.settings import SettingsService
from servermind.services.uploads import UploadService
from servermind.ssh.runtime import SSHRuntime
from servermind.ssh.types import CommandRequest

logger = logging.getLogger(__name__)


def _iso() -> str:
    return datetime.now(UTC).isoformat()


def interpolate(text: str, variables: dict[str, str]) -> str:
    return re.sub(r"\{\{(\w+)\}\}", lambda m: variables.get(m.group(1), m.group(0)), text or "")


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
    ) -> None:
        self.runtime = runtime
        self.uploads = uploads
        self.published = published
        self.broker = broker
        self.audit = audit
        self.settings = settings
        self._cancel_events: dict[str, asyncio.Event] = {}
        self._tasks: dict[str, asyncio.Task] = {}

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------
    async def start(
        self,
        *,
        execution_id: str,
        workflow: dict[str, Any],
        connection_id: str,
        variables: dict[str, str],
        target_label: str,
        published_server_id: str | None = None,
    ) -> None:
        self._cancel_events[execution_id] = asyncio.Event()
        task = asyncio.create_task(
            self._run(
                execution_id=execution_id,
                workflow=workflow,
                connection_id=connection_id,
                variables=variables,
                target_label=target_label,
                published_server_id=published_server_id,
            ),
            name=f"workflow-{execution_id[:8]}",
        )
        self._tasks[execution_id] = task
        task.add_done_callback(lambda _t, eid=execution_id: self._cleanup(eid))

    def cancel(self, execution_id: str) -> None:
        event = self._cancel_events.get(execution_id)
        if event:
            event.set()
        task = self._tasks.get(execution_id)
        if task and not task.done():
            task.cancel()

    def _cleanup(self, execution_id: str) -> None:
        self._tasks.pop(execution_id, None)
        self._cancel_events.pop(execution_id, None)

    async def shutdown(self) -> None:
        for task in list(self._tasks.values()):
            task.cancel()
        if self._tasks:
            await asyncio.gather(*self._tasks.values(), return_exceptions=True)
        self._tasks.clear()
        self._cancel_events.clear()

    # ------------------------------------------------------------------
    # Persistence helpers
    # ------------------------------------------------------------------
    def _persist(
        self,
        execution_id: str,
        *,
        status: str | None = None,
        logs: list[dict[str, Any]] | None = None,
        error: str | None = None,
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
            if completed:
                row.completed_at = datetime.now(UTC)
            db.flush()

    def _publish(self, execution_id: str, action: str, **extra: Any) -> None:
        self.broker.publish(
            EVENT["WORKFLOW"],
            {"action": action, "execution_id": execution_id, **extra},
        )

    # ------------------------------------------------------------------
    # Runner
    # ------------------------------------------------------------------
    async def _run(
        self,
        *,
        execution_id: str,
        workflow: dict[str, Any],
        connection_id: str,
        variables: dict[str, str],
        target_label: str,
        published_server_id: str | None,
    ) -> None:
        nodes = workflow.get("nodes", [])
        edges = workflow.get("edges", [])
        logs: list[dict[str, Any]] = []
        cancel_event = self._cancel_events[execution_id]
        last_output = ""
        last_exit_code: int | None = None
        tracked_cwd = "$HOME"
        started = time.monotonic()

        self._persist(execution_id, status="RUNNING", logs=logs)
        self._publish(execution_id, "started", target_label=target_label)
        self.audit.emit(
            category="WORKFLOW",
            level="INFO",
            action="workflow.started",
            message=f"Workflow '{workflow.get('name')}' started on '{target_label}'",
            actor_type="OPERATOR",
            actor_name="operator",
            connection_id=connection_id,
            published_server_id=published_server_id,
            correlation_id=execution_id,
            payload={"workflow_id": workflow.get("id"), "variables": list(variables)},
        )

        try:
            ordered = _topological_sort(nodes, edges)
            for node in ordered:
                if cancel_event.is_set():
                    raise asyncio.CancelledError
                if node["type"] in {"trigger", "note"}:
                    continue
                node_log = {
                    "node_id": node["id"],
                    "node_label": (node.get("data") or {}).get("label") or node["type"],
                    "node_type": node["type"],
                    "status": "running",
                    "started_at": _iso(),
                    "output": "",
                    "error": None,
                    "command_text": "",
                }
                logs.append(node_log)
                self._persist(execution_id, logs=logs)
                self._publish(
                    execution_id,
                    "node",
                    node=node_log,
                    status="running",
                    progress=_progress(logs, ordered),
                )
                try:
                    result = await self._run_node(
                        node,
                        connection_id=connection_id,
                        variables=variables,
                        tracked_cwd=tracked_cwd,
                        last_output=last_output,
                        last_exit_code=last_exit_code,
                        execution_id=execution_id,
                        logs=logs,
                        cancel_event=cancel_event,
                    )
                    tracked_cwd = result.get("tracked_cwd", tracked_cwd)
                    last_output = result.get("output", last_output)
                    last_exit_code = result.get("exit_code", last_exit_code)
                    node_log.update(
                        {
                            "status": result.get("status", "success"),
                            "completed_at": _iso(),
                            "output": (result.get("output") or "")[:200_000],
                            "error": result.get("error"),
                            "command_text": (result.get("command_text") or "")[:20_000],
                        }
                    )
                    if result.get("status") == "failed" and not result.get("continue_on_error"):
                        raise WorkflowNodeError(result.get("error") or "Node failed")
                    if result.get("command_text"):
                        self.audit.emit(
                            category="COMMAND",
                            level="INFO" if result.get("status") == "success" else "WARNING",
                            action="workflow.command",
                            message=(
                                f"Workflow node '{node_log['node_label']}' "
                                f"{result.get('status', 'finished')}"
                            ),
                            actor_type="OPERATOR",
                            actor_name="workflow",
                            connection_id=connection_id,
                            published_server_id=published_server_id,
                            correlation_id=execution_id,
                            payload={
                                "node_id": node["id"],
                                "command": str(result.get("command_text"))[:500],
                                "exit_code": result.get("exit_code"),
                                "output_bytes": len(result.get("output") or ""),
                            },
                        )
                    self._persist(execution_id, logs=logs)
                    self._publish(
                        execution_id,
                        "node",
                        node=node_log,
                        status=node_log["status"],
                        progress=_progress(logs, ordered),
                    )
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    node_log.update(
                        {
                            "status": "failed",
                            "completed_at": _iso(),
                            "error": str(exc),
                        }
                    )
                    self._persist(execution_id, logs=logs)
                    self._publish(
                        execution_id,
                        "node",
                        node=node_log,
                        status="failed",
                        progress=_progress(logs, ordered),
                    )
                    continue_on_error = bool((node.get("data") or {}).get("continue_on_error"))
                    if not continue_on_error:
                        raise

            duration = round(time.monotonic() - started, 2)
            status = "SUCCEEDED"
            self._persist(execution_id, status=status, logs=logs, completed=True)
            self._publish(execution_id, "finished", status=status, duration_seconds=duration)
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
                payload={"duration_seconds": duration},
            )
        except asyncio.CancelledError:
            self._persist(
                execution_id,
                status="CANCELLED",
                logs=logs,
                error="Execution cancelled",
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

    # ------------------------------------------------------------------
    # Nodes
    # ------------------------------------------------------------------
    async def _run_node(
        self,
        node: dict[str, Any],
        *,
        connection_id: str,
        variables: dict[str, str],
        tracked_cwd: str,
        last_output: str,
        last_exit_code: int | None,
        execution_id: str,
        logs: list[dict[str, Any]],
        cancel_event: asyncio.Event,
    ) -> dict[str, Any]:
        node_type = node["type"]
        data = node.get("data") or {}
        connection = self.runtime.require(connection_id)
        if connection.state != "CONNECTED":
            raise RuntimeError(f"Target server is not connected (state: {connection.state})")

        if node_type == "command":
            command = interpolate(data.get("command", ""), variables)
            prefix = "" if tracked_cwd == "$HOME" else _cd_prefix(tracked_cwd)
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
                "error": None
                if result.exit_code == 0
                else f"Command exited with {result.exit_code}",
                "exit_code": result.exit_code,
                "command_text": command,
                "tracked_cwd": _track_cwd(command, tracked_cwd),
                "continue_on_error": bool(data.get("continue_on_error")),
            }

        if node_type == "script":
            script = interpolate(data.get("script", ""), variables)
            if tracked_cwd != "$HOME":
                script = f"{_cd_prefix(tracked_cwd)}\n{script}"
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
                "error": None
                if result.exit_code == 0
                else f"Script exited with {result.exit_code}",
                "exit_code": result.exit_code,
                "command_text": "bash script",
                "tracked_cwd": tracked_cwd,
                "continue_on_error": bool(data.get("continue_on_error")),
            }

        if node_type == "file_write":
            remote_path = interpolate(data.get("remote_path", ""), variables)
            content = interpolate(data.get("content", ""), variables)
            sudo_prefix = "sudo " if data.get("sudo") else ""
            cd_prefix = "" if tracked_cwd == "$HOME" else _cd_prefix(tracked_cwd)
            command = (
                f'{cd_prefix}{sudo_prefix}tee "{remote_path.replace(chr(34), chr(92) + chr(34))}" '
                f"> /dev/null << 'SM_FILE_EOF'\n{content}\nSM_FILE_EOF"
            )
            request = CommandRequest(
                command_text=command,
                actor_type="OPERATOR",
                actor_name="workflow",
                timeout_sec=60,
            )
            result = await asyncio.to_thread(connection.execute, request)
            return {
                "status": "success" if result.exit_code == 0 else "failed",
                "output": _combine(result.stdout, result.stderr) or f"Written to {remote_path}",
                "error": None if result.exit_code == 0 else f"Write failed with {result.exit_code}",
                "exit_code": result.exit_code,
                "command_text": f"write {remote_path}",
                "tracked_cwd": tracked_cwd,
                "continue_on_error": bool(data.get("continue_on_error")),
            }

        if node_type in {"file_upload", "local_path_upload"}:
            if node_type == "file_upload":
                artifact_id = data.get("local_file_id")
                if not artifact_id:
                    raise ValueError("No artifact selected for this upload node")
                _row, local_path = self.uploads.get_artifact(artifact_id)
                filename = _row.filename
            else:
                local_raw = interpolate(data.get("local_path", ""), variables).strip()
                if not local_raw:
                    raise ValueError("No local path configured for this upload node")
                local_path = Path(local_raw).expanduser().resolve()
                if not local_path.is_file():
                    raise ValueError(f"Local file not found: {local_path}")
                filename = local_path.name
            remote_raw = interpolate(data.get("remote_path", ""), variables).strip()
            remote_path = remote_raw or f"{tracked_cwd}/{filename}"
            if remote_path.startswith("~/"):
                remote_path = f"$HOME/{remote_path[2:]}"
            elif remote_path == "~":
                remote_path = "$HOME"
            upload_id = f"{execution_id}-{node['id']}"
            progress_state: dict[str, Any] = {"last": 0.0}

            def progress_cb(sent: int, total: int) -> None:
                now = time.monotonic()
                if now - progress_state["last"] < 0.7 and sent < total:
                    return
                progress_state["last"] = now
                pct = int(sent / total * 100) if total else 0
                filled = int(pct / 5)
                bar = "█" * filled + "░" * (20 - filled)
                text = f"[{bar}] {pct}% {sent / 1048576:.1f} / {total / 1048576:.1f} MB"
                for item in logs:
                    if item.get("node_id") == node["id"]:
                        item["output"] = text
                        break
                self._publish(
                    execution_id,
                    "progress",
                    node_id=node["id"],
                    progress_text=text,
                    upload_id=upload_id,
                    bytes_sent=sent,
                    total_bytes=total,
                )

            result = await asyncio.to_thread(
                connection.upload,
                str(local_path),
                remote_path,
                progress_callback=progress_cb,
            )
            if not result.success:
                raise RuntimeError(result.error or "Upload failed")
            output = (
                f"Uploaded {filename} ({result.bytes_transferred} bytes) -> "
                f"{result.remote_path} at {result.throughput_kbps:.0f} KB/s"
            )
            if data.get("extract"):
                extract_to = interpolate(data.get("extract_to", ""), variables).strip()
                if not extract_to:
                    extract_to = str(Path(result.remote_path).parent)
                if extract_to.startswith("~/"):
                    extract_to = f"$HOME/{extract_to[2:]}"
                command = (
                    f'mkdir -p "{extract_to}" && tar -xzf "{result.remote_path}" -C "{extract_to}"'
                )
                request = CommandRequest(
                    command_text=command,
                    actor_type="OPERATOR",
                    actor_name="workflow",
                    timeout_sec=600,
                )
                extract_result = await asyncio.to_thread(connection.execute, request)
                if extract_result.exit_code != 0:
                    raise RuntimeError(
                        f"Extraction failed: {_combine(extract_result.stdout, extract_result.stderr)}"
                    )
                output += f"; extracted to {extract_to}"
            return {
                "status": "success",
                "output": output,
                "exit_code": 0,
                "command_text": f"upload {filename} -> {remote_path}",
                "tracked_cwd": tracked_cwd,
            }

        if node_type == "local_build":
            command = interpolate(data.get("command", ""), variables)
            cwd = interpolate(data.get("working_directory", ""), variables).strip() or None
            timeout = int(data.get("timeout") or 300)
            result = await asyncio.to_thread(_run_local_command, command, cwd, timeout)
            return {
                "status": "success" if result["exit_code"] == 0 else "failed",
                "output": _combine(result["stdout"], result["stderr"]),
                "error": None
                if result["exit_code"] == 0
                else f"Local command exited with {result['exit_code']}",
                "exit_code": result["exit_code"],
                "command_text": command,
                "tracked_cwd": tracked_cwd,
                "continue_on_error": bool(data.get("continue_on_error")),
            }

        if node_type == "variable":
            key = str(data.get("key") or "").strip()
            if not key:
                raise ValueError("Variable key is empty")
            variables[key] = interpolate(str(data.get("value") or ""), variables)
            return {
                "status": "success",
                "output": f"{key} = {variables[key]}",
                "exit_code": 0,
                "command_text": f"set {key}",
                "tracked_cwd": tracked_cwd,
            }

        if node_type == "delay":
            seconds = max(0.1, float(data.get("seconds") or 1))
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
                "tracked_cwd": tracked_cwd,
            }

        if node_type == "condition":
            expression = interpolate(str(data.get("condition") or ""), variables).strip()
            context = {
                **variables,
                "last_output": last_output,
                "last_exit_code": last_exit_code if last_exit_code is not None else 0,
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
                    "tracked_cwd": tracked_cwd,
                }
            if on_false == "continue":
                return {
                    "status": "skipped",
                    "output": f"Condition false, continuing: {expression}",
                    "exit_code": 0,
                    "command_text": f"if {expression}",
                    "tracked_cwd": tracked_cwd,
                }
            return {
                "status": "failed",
                "output": f"Condition false: {expression}",
                "error": f"Condition failed: {expression}",
                "exit_code": 1,
                "command_text": f"if {expression}",
                "tracked_cwd": tracked_cwd,
                "continue_on_error": on_false == "continue",
            }

        if node_type == "validation":
            mode = data.get("mode", "contains")
            pattern = interpolate(str(data.get("pattern") or ""), variables)
            expect = interpolate(str(data.get("expect") or ""), variables)
            on_fail = data.get("on_fail", "stop")
            haystack = last_output
            if mode == "exit_code":
                expected_code = int(expect or 0)
                passed = (last_exit_code if last_exit_code is not None else 0) == expected_code
                detail = f"exit_code {last_exit_code} == {expected_code}"
            elif mode == "regex":
                passed = re.search(pattern, haystack, re.MULTILINE) is not None
                detail = f"regex {pattern!r}"
            else:
                needle = expect or pattern
                passed = needle in haystack
                detail = f"contains {needle!r}"
            if passed:
                return {
                    "status": "success",
                    "output": f"Validation passed ({detail})",
                    "exit_code": 0,
                    "command_text": f"validate {detail}",
                    "tracked_cwd": tracked_cwd,
                }
            if on_fail == "continue":
                return {
                    "status": "skipped",
                    "output": f"Validation failed but continuing ({detail})",
                    "exit_code": 0,
                    "command_text": f"validate {detail}",
                    "tracked_cwd": tracked_cwd,
                }
            return {
                "status": "failed",
                "output": f"Validation failed ({detail})",
                "error": f"Validation failed ({detail})",
                "exit_code": 1,
                "command_text": f"validate {detail}",
                "tracked_cwd": tracked_cwd,
                "continue_on_error": on_fail == "continue",
            }

        return {
            "status": "skipped",
            "output": f"Unsupported node type: {node_type}",
            "exit_code": 0,
            "command_text": "",
            "tracked_cwd": tracked_cwd,
        }


class WorkflowNodeError(RuntimeError):
    pass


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
        return {
            "stdout": "",
            "stderr": f"Local command timed out after {timeout}s",
            "exit_code": 124,
        }
    except Exception as exc:
        return {"stdout": "", "stderr": str(exc), "exit_code": 1}


def _topological_sort(
    nodes: list[dict[str, Any]], edges: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    node_map = {node["id"]: node for node in nodes}
    indegree = {node["id"]: 0 for node in nodes}
    adjacency: dict[str, list[str]] = {node["id"]: [] for node in nodes}
    for edge in edges:
        source, target = edge.get("source"), edge.get("target")
        if source in adjacency and target in indegree:
            adjacency[source].append(target)
            indegree[target] += 1
    queue = [node["id"] for node in nodes if indegree[node["id"]] == 0]
    ordered: list[dict[str, Any]] = []
    while queue:
        current = queue.pop(0)
        ordered.append(node_map[current])
        for neighbor in adjacency[current]:
            indegree[neighbor] -= 1
            if indegree[neighbor] == 0:
                queue.append(neighbor)
    if len(ordered) != len(nodes):
        raise ValueError("Workflow graph contains a cycle")
    return ordered


def _progress(logs: list[dict[str, Any]], ordered: list[dict[str, Any]]) -> dict[str, Any]:
    executable = [node for node in ordered if node["type"] not in {"trigger", "note"}]
    done = sum(1 for log in logs if log.get("status") in {"success", "failed", "skipped"})
    return {
        "completed": done,
        "total": len(executable),
        "percent": int(done / len(executable) * 100) if executable else 100,
    }
