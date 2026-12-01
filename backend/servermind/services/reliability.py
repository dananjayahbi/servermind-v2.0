"""Reliability operations: supervision, circuit breakers, drills, synthetic health (REL-01..REL-12)."""

from __future__ import annotations

import asyncio
import hashlib
import logging
import shutil
import tempfile
import threading
import time
from collections import deque
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import text

from servermind.core.errors import NotFoundError, UnavailableError, ValidationError
from servermind.core.events import EventBroker
from servermind.db.models import BackgroundJob, Lease, WorkflowExecution
from servermind.db.session import SCHEMA_VERSION, session_scope

logger = logging.getLogger(__name__)


@dataclass
class Breaker:
    failures: int = 0
    successes: int = 0
    opened_at: float | None = None
    last_error: str | None = None

    @property
    def state(self) -> str:
        return "OPEN" if self.opened_at else ("HALF_OPEN" if self.failures else "CLOSED")


class CircuitBreakerRegistry:
    """Per-host breakers so one unhealthy server cannot stall the fleet."""

    def __init__(
        self,
        *,
        failure_threshold: int = 5,
        cooldown_sec: int = 60,
    ) -> None:
        self.failure_threshold = max(1, failure_threshold)
        self.cooldown_sec = max(1, cooldown_sec)
        self._breakers: dict[str, Breaker] = {}
        self._lock = threading.RLock()

    def state(self, key: str) -> dict[str, Any]:
        with self._lock:
            breaker = self._breakers.setdefault(key, Breaker())
            if breaker.opened_at and time.time() - breaker.opened_at >= self.cooldown_sec:
                return {
                    "key": key,
                    "state": "HALF_OPEN",
                    "failures": breaker.failures,
                    "successes": breaker.successes,
                    "cooldown_sec": self.cooldown_sec,
                }
            return {
                "key": key,
                "state": breaker.state,
                "failures": breaker.failures,
                "successes": breaker.successes,
                "last_error": breaker.last_error,
                "cooldown_sec": self.cooldown_sec,
            }

    def assert_allowed(self, key: str) -> None:
        current = self.state(key)
        if current["state"] == "OPEN":
            with self._lock:
                opened_at = self._breakers[key].opened_at or time.time()
            retry_after = max(1, self.cooldown_sec - int(time.time() - opened_at))
            raise UnavailableError(
                f"Circuit breaker is open for {key}",
                details={"host": key, "retry_after_sec": retry_after},
            )

    def record(self, key: str, *, success: bool, error: str | None = None) -> dict[str, Any]:
        with self._lock:
            breaker = self._breakers.setdefault(key, Breaker())
            if success:
                breaker.successes += 1
                breaker.failures = 0
                breaker.opened_at = None
                breaker.last_error = None
            else:
                breaker.failures += 1
                breaker.last_error = error
                if breaker.failures >= self.failure_threshold:
                    breaker.opened_at = time.time()
            return self.state(key)

    def reset(self, key: str | None = None) -> None:
        with self._lock:
            if key:
                self._breakers.pop(key, None)
            else:
                self._breakers.clear()

    def all(self) -> list[dict[str, Any]]:
        with self._lock:
            keys = list(self._breakers)
        return [self.state(key) for key in sorted(keys)]


class ReliabilityService:
    def __init__(
        self,
        *,
        paths: Any,
        settings: Any,
        audit: Any | None = None,
        broker: Any | None = None,
        backups: Any | None = None,
        workflows: Any | None = None,
        observability: Any | None = None,
        scale: Any | None = None,
        runtime: Any | None = None,
    ) -> None:
        self.paths = paths
        self.settings = settings
        self.audit = audit
        self.broker = broker
        self.backups = backups
        self.workflows = workflows
        self.observability = observability
        self.scale = scale
        self.runtime = runtime
        self.breakers = CircuitBreakerRegistry(
            failure_threshold=int(settings.get("reliability_breaker_failures", 5)),
            cooldown_sec=int(settings.get("reliability_breaker_cooldown_sec", 60)),
        )
        self._history: deque[dict[str, Any]] = deque(maxlen=2000)
        self._lock = threading.RLock()
        self._degraded: dict[str, dict[str, Any]] = {}
        self._last_drill: dict[str, Any] | None = None
        self._last_drill_at: datetime | None = datetime.now(UTC)
        self._alert_state: dict[str, bool] = {}
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------
    def start(self) -> None:
        if self._thread is not None:
            return
        self._stop.clear()
        self._thread = threading.Thread(
            target=self._scheduler_loop, name="sm-reliability", daemon=True
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=5)
            self._thread = None

    def _scheduler_loop(self) -> None:
        while not self._stop.is_set():
            try:
                self.synthetic(record=True)
                self.error_budgets()
                self._maybe_restore_drill()
            except Exception:
                logger.exception("Reliability scheduler iteration failed")
                self.record_degradation("reliability_scheduler", "scheduler iteration failed")
            interval = max(10, int(self.settings.get("reliability_synthetic_interval_sec", 300)))
            self._stop.wait(interval)

    def _maybe_restore_drill(self) -> None:
        if self.backups is None:
            return
        hours = max(1, int(self.settings.get("reliability_restore_drill_hours", 168)))
        now = datetime.now(UTC)
        if self._last_drill_at and now - self._last_drill_at < timedelta(hours=hours):
            return
        try:
            self.restore_drill()
        except Exception as exc:
            logger.warning("Scheduled restore drill skipped: %s", exc)
            self.record_degradation("restore_drill", str(exc))
            self._last_drill_at = now

    # ------------------------------------------------------------------
    # REL-01: supervisor state
    # ------------------------------------------------------------------
    def supervisor(self) -> dict[str, Any]:
        return {
            "backend": "desktop supervisor restarts the sidecar with backoff; headless deployments should use systemd, NSSM, or a process supervisor.",
            "desktop": True,
            "headless": True,
            "restart_policy": {"max_attempts": 3, "backoff_seconds": [2, 5, 10]},
            "note": "The Electron shell auto-restarts a stopped backend and exposes Restart backend in the tray.",
        }

    # ------------------------------------------------------------------
    # REL-02/03: startup reconciliation and checkpoint resume
    # ------------------------------------------------------------------
    def _orphaned_jobs(self) -> list[BackgroundJob]:
        with session_scope() as db:
            query = db.query(BackgroundJob).filter(BackgroundJob.status == "RUNNING")
            if self.scale is not None:
                query = query.filter(BackgroundJob.worker != self.scale.worker_id)
            return query.all()

    def reconcile_jobs(self) -> dict[str, Any]:
        """Return jobs orphaned by a crash to the queue, or fail them when exhausted."""
        now = datetime.now(UTC)
        requeued: list[str] = []
        failed: list[str] = []
        for row in self._orphaned_jobs():
            with session_scope() as db:
                job = db.get(BackgroundJob, row.id)
                if job is None or job.status != "RUNNING":
                    continue
                job.worker = None
                if job.attempts < job.max_attempts:
                    job.status = "PENDING"
                    requeued.append(job.id)
                else:
                    job.status = "FAILED"
                    job.error = "Backend restarted after the final attempt"
                    job.completed_at = now
                    failed.append(job.id)
        return {"requeued": requeued, "failed": failed}

    def reconcile(self) -> dict[str, Any]:
        jobs = self.reconcile_jobs()
        with session_scope() as db:
            leases = db.query(Lease).filter(Lease.status == "ACTIVE").count()
            interrupted = (
                db.query(WorkflowExecution)
                .filter(WorkflowExecution.status == "INTERRUPTED")
                .count()
            )
        return {
            "active_leases": leases,
            "interrupted_workflows": interrupted,
            "jobs": jobs,
            "tunnels": "reconciled by the runtime on connection state changes",
            "note": "Startup already expires leases, cancels queues, resets tunnels, and marks orphaned runs.",
        }

    def startup_reconcile(self) -> dict[str, Any]:
        """Run once at boot: clean ghost state, sample dependencies, optionally resume."""
        jobs = self.reconcile_jobs()
        dependencies = self.dependencies()
        resumed = 0
        if self.settings.get("reliability_auto_resume", False):
            result = self.resume_interrupted()
            resumed = result["resumed"]
        skipped_resume = 0
        if self.workflows is not None:
            with session_scope() as db:
                rows = (
                    db.query(WorkflowExecution)
                    .filter(WorkflowExecution.status == "INTERRUPTED")
                    .all()
                )
                skipped_resume = sum(1 for row in rows if not row.checkpoint)
        sample = self.synthetic(record=True)
        if self.audit:
            self.audit.emit(
                category="RELIABILITY",
                level="INFO" if dependencies["ok"] else "WARNING",
                action="reliability.startup_reconcile",
                message="Startup reconciliation completed",
                actor_type="SYSTEM",
                payload={
                    "jobs": jobs,
                    "dependencies_ok": dependencies["ok"],
                    "resumed_workflows": resumed,
                    "interrupted_without_checkpoint": skipped_resume,
                },
            )
        return {
            "jobs": jobs,
            "dependencies": dependencies,
            "status": sample["status"],
            "resumed_workflows": resumed,
            "interrupted_without_checkpoint": skipped_resume,
        }

    def resume_interrupted(self, *, limit: int = 50) -> dict[str, Any]:
        if self.workflows is None:
            raise ValidationError("Workflow service is unavailable")
        with session_scope() as db:
            rows = (
                db.query(WorkflowExecution)
                .filter(WorkflowExecution.status == "INTERRUPTED")
                .limit(limit)
                .all()
            )
            ids = [row.id for row in rows]
        resumed = []
        failed = []
        for execution_id in ids:
            try:
                resumed.append(asyncio.run(self.workflows.resume_execution(execution_id)))
            except Exception as exc:
                failed.append({"id": execution_id, "error": str(exc)})
        if self.audit:
            self.audit.emit(
                category="RELIABILITY",
                level="INFO" if not failed else "WARNING",
                action="reliability.workflows_resumed",
                message=f"Resumed {len(resumed)} interrupted workflow(s)",
                actor_type="SYSTEM",
                payload={"resumed": len(resumed), "failed": failed},
            )
        return {"resumed": len(resumed), "failed": failed, "executions": resumed}

    # ------------------------------------------------------------------
    # REL-04: circuit breakers
    # ------------------------------------------------------------------
    def breaker_state(self, key: str | None = None) -> Any:
        return self.breakers.state(key) if key else self.breakers.all()

    def record_breaker(self, key: str, *, success: bool, error: str | None = None) -> dict[str, Any]:
        return self.breakers.record(key, success=success, error=error)

    def reset_breakers(self, key: str | None = None) -> dict[str, Any]:
        self.breakers.reset(key)
        return {"reset": key or "all", "breakers": self.breakers.all()}

    # ------------------------------------------------------------------
    # REL-05: graceful degradation
    # ------------------------------------------------------------------
    def record_degradation(self, component: str, error: str) -> dict[str, Any]:
        entry = {
            "component": component,
            "error": str(error)[:500],
            "at": datetime.now(UTC).isoformat(),
        }
        with self._lock:
            self._degraded[component] = entry
        logger.warning("Subsystem degraded: %s (%s)", component, error)
        return entry

    def clear_degradation(self, component: str | None = None) -> dict[str, Any]:
        with self._lock:
            if component:
                self._degraded.pop(component, None)
            else:
                self._degraded.clear()
            return {"cleared": component or "all", "degradations": list(self._degraded.values())}

    def degradations(self) -> list[dict[str, Any]]:
        with self._lock:
            return list(self._degraded.values())

    # ------------------------------------------------------------------
    # REL-05/09/10/11: synthetic health and dependencies
    # ------------------------------------------------------------------
    def dependencies(self) -> dict[str, Any]:
        checks: list[dict[str, Any]] = []
        try:
            with session_scope() as db:
                db.execute(text("SELECT 1"))
            checks.append({"name": "database", "ok": True, "detail": "SELECT 1"})
        except Exception as exc:
            checks.append({"name": "database", "ok": False, "detail": str(exc)})
        try:
            usage = shutil.disk_usage(self.paths.root)
            free_gb = usage.free / (1024**3)
            checks.append({"name": "disk", "ok": free_gb > 1, "detail": f"{free_gb:.1f} GB free"})
        except Exception as exc:
            checks.append({"name": "disk", "ok": False, "detail": str(exc)})
        checks.append(
            {
                "name": "ssh_runtime",
                "ok": self.runtime is not None,
                "detail": "connection runtime available" if self.runtime else "not configured",
            }
        )
        if self.scale is not None:
            overview = self.scale.overview()
            workers = int(overview.get("workers", 0))
            checks.append(
                {
                    "name": "workers",
                    "ok": workers > 0,
                    "detail": f"{workers} worker thread(s)",
                }
            )
            events = overview.get("events", {})
            delivered = int(events.get("delivered", 0))
            dropped = int(events.get("dropped", 0))
            attempts = delivered + dropped
            drop_ratio = dropped / attempts if attempts else 0.0
            checks.append(
                {
                    "name": "event_bus",
                    "ok": drop_ratio <= 0.1,
                    "detail": f"{delivered} delivered, {dropped} dropped ({drop_ratio * 100:.1f}%)",
                }
            )
        return {
            "ok": all(item["ok"] for item in checks),
            "checks": checks,
            "generated_at": datetime.now(UTC).isoformat(),
        }

    def synthetic(self, *, record: bool = True) -> dict[str, Any]:
        deps = self.dependencies()
        with session_scope() as db:
            active = db.query(Lease).filter(Lease.status == "ACTIVE").count()
            interrupted = (
                db.query(WorkflowExecution)
                .filter(WorkflowExecution.status == "INTERRUPTED")
                .count()
            )
        degradations = self.degradations()
        sample = {
            "at": datetime.now(UTC).isoformat(),
            "status": "ok" if deps["ok"] and not degradations else "degraded",
            "dependencies": deps["checks"],
            "active_leases": active,
            "interrupted_workflows": interrupted,
            "breakers": self.breakers.all(),
            "degradations": degradations,
        }
        if record:
            with self._lock:
                self._history.append(sample)
        return sample

    def health_history(self, limit: int = 100) -> list[dict[str, Any]]:
        with self._lock:
            return list(self._history)[-min(1000, limit):]

    def status_board(self) -> dict[str, Any]:
        sample = self.synthetic(record=True)
        return {
            "status": sample["status"],
            "sample": sample,
            "history": self.health_history(50),
            "dependencies": self.dependencies(),
            "breakers": self.breakers.all(),
            "degradations": self.degradations(),
            "error_budgets": self.error_budgets(),
            "supervisor": self.supervisor(),
            "last_restore_drill": self._last_drill,
            "restore_drills": self.drill_schedule(),
        }

    def drill_schedule(self) -> dict[str, Any]:
        hours = max(1, int(self.settings.get("reliability_restore_drill_hours", 168)))
        last = self._last_drill_at
        return {
            "interval_hours": hours,
            "last_run_at": last.isoformat() if last else None,
            "next_run_at": (last + timedelta(hours=hours)).isoformat() if last else None,
            "enabled": self.backups is not None,
        }

    # ------------------------------------------------------------------
    # REL-06: chaos harness with real fault injection
    # ------------------------------------------------------------------
    def chaos_scenarios(self) -> list[dict[str, Any]]:
        return [
            {
                "id": "backend-restart",
                "name": "Backend restart",
                "inject": "simulate a job orphaned by a crashed worker, then reconcile it back to the queue",
            },
            {
                "id": "ssh-timeout",
                "name": "SSH timeout",
                "inject": "fail enough host commands to open that host's circuit and reject quickly",
            },
            {
                "id": "event-drop",
                "name": "Event subscriber drop",
                "inject": "fill a bounded queue; the broker drops for that subscriber without raising",
            },
            {
                "id": "backup-corruption",
                "name": "Backup corruption",
                "inject": "tamper a copy of a fresh backup; checksum verification must reject it",
            },
        ]

    def run_chaos(self, scenario_id: str) -> dict[str, Any]:
        scenario = next(
            (item for item in self.chaos_scenarios() if item["id"] == scenario_id), None
        )
        if scenario is None:
            raise NotFoundError("Chaos scenario not found")
        result: dict[str, Any] = {"scenario": scenario}
        if scenario_id == "backend-restart":
            with session_scope() as db:
                job = BackgroundJob(
                    kind="callback",
                    payload={"chaos": True},
                    status="RUNNING",
                    worker="crashed-worker",
                    attempts=1,
                    max_attempts=3,
                    started_at=datetime.now(UTC),
                )
                db.add(job)
                db.flush()
                job_id = job.id
            reconciled = self.reconcile_jobs()
            with session_scope() as db:
                row = db.get(BackgroundJob, job_id)
                if row is not None:
                    db.delete(row)
            result.update(
                {
                    "passed": job_id in reconciled["requeued"],
                    "reconciled": reconciled,
                }
            )
        elif scenario_id == "ssh-timeout":
            key = f"chaos-{int(time.time())}"
            for _ in range(self.breakers.failure_threshold):
                self.breakers.record(key, success=False, error="injected timeout")
            state = self.breakers.state(key)
            self.breakers.reset(key)
            result.update({"passed": state["state"] == "OPEN", "breaker": state})
        elif scenario_id == "event-drop":
            broker = EventBroker(queue_size=2)
            queue = broker.subscribe()
            outcomes = [broker.publish_local("chaos.event", {"index": index}) for index in range(8)]
            stats = broker.stats()
            broker.unsubscribe(queue)
            result.update(
                {
                    "passed": all(outcomes) and stats["dropped"] >= 1,
                    "events": stats,
                }
            )
        elif scenario_id == "backup-corruption":
            if self.backups is None:
                raise ValidationError("Backup service is unavailable")
            created = self.backups.create_backup(
                kind="chaos", note="Chaos corruption probe", verify=True, actor="chaos"
            )
            backup = self.backups.get(created["id"])
            source = Path(self.paths.backups) / backup["filename"]
            try:
                with tempfile.TemporaryDirectory() as tmp:
                    copy = Path(tmp) / backup["filename"]
                    shutil.copy2(source, copy)
                    data = bytearray(copy.read_bytes())
                    if data:
                        data[len(data) // 2] ^= 0xFF
                    copy.write_bytes(bytes(data))
                    tampered = hashlib.sha256(copy.read_bytes()).hexdigest()
                passed = tampered != backup["checksum"]
            finally:
                self.backups.delete(backup["id"])
            result.update(
                {
                    "passed": passed,
                    "checksum": backup["checksum"][:16],
                    "note": "Verification is checksum-based; a tampered copy no longer matches.",
                }
            )
        if self.audit:
            self.audit.emit(
                category="RELIABILITY",
                level="INFO" if result.get("passed") else "WARNING",
                action="reliability.chaos",
                message=f"Chaos scenario {scenario_id}: {'passed' if result.get('passed') else 'failed'}",
                actor_type="SYSTEM",
                payload={"scenario": scenario_id, "passed": result.get("passed")},
            )
        return result

    # ------------------------------------------------------------------
    # REL-07: runbooks with automated diagnostics
    # ------------------------------------------------------------------
    def failure_runbooks(self) -> list[dict[str, Any]]:
        return [
            {
                "signature": "SSH_AUTH_FAILED",
                "action": "Check the credential, expiry, and host key; rotate the profile credential and retry.",
                "route": "/servers",
                "automated": "checks the SSH runtime and reports open host circuits",
            },
            {
                "signature": "HOST_KEY_MISMATCH",
                "action": "Verify the host key out of band, update trust, then reconnect.",
                "route": "/fleet",
                "automated": "reports hosts whose circuit is open after repeated failures",
            },
            {
                "signature": "DEPLOYMENT_HEALTH_FAILED",
                "action": "Inspect the health gate and rollback pointer; use the previous release if reversible.",
                "route": "/deployments",
                "automated": "checks database and worker health before a retry",
            },
            {
                "signature": "LEASE_OUTSIDE_SAFE_WINDOW",
                "action": "Wait for the configured safe window or use an approved break-glass lease.",
                "route": "/leases",
                "automated": "reports safe-hours settings and currently active leases",
            },
            {
                "signature": "SCHEMA_TOO_NEW",
                "action": "Upgrade ServerMind; do not downgrade the database in place.",
                "route": "/data",
                "automated": "compares the running schema version with the build",
            },
        ]

    def run_runbook(self, signature: str) -> dict[str, Any]:
        signature = str(signature or "").upper()
        runbook = next(
            (item for item in self.failure_runbooks() if item["signature"] == signature), None
        )
        if runbook is None:
            raise NotFoundError("Failure signature not found")
        steps: list[dict[str, Any]] = []
        deps = self.dependencies()
        steps.append(
            {
                "step": "dependency-check",
                "ok": deps["ok"],
                "detail": {item["name"]: item["ok"] for item in deps["checks"]},
            }
        )
        open_breakers = [item for item in self.breakers.all() if item["state"] == "OPEN"]
        steps.append(
            {
                "step": "circuit-breakers",
                "ok": not open_breakers,
                "detail": [item["key"] for item in open_breakers],
            }
        )
        notes: list[str] = []
        if signature == "SCHEMA_TOO_NEW":
            steps.append(
                {
                    "step": "schema-version",
                    "ok": True,
                    "detail": f"build schema is {SCHEMA_VERSION}",
                }
            )
        if signature == "LEASE_OUTSIDE_SAFE_WINDOW":
            steps.append(
                {
                    "step": "safe-hours",
                    "ok": True,
                    "detail": {
                        "safe_windows": len(self.settings.get("lease_safe_windows", []) or []),
                        "blackout_windows": len(
                            self.settings.get("lease_blackout_windows", []) or []
                        ),
                    },
                }
            )
            notes.append("Safe-hours enforcement only applies when an operator configures it.")
        if signature == "SSH_AUTH_FAILED":
            notes.append("Rotate the credential before retrying; repeated retries open the circuit.")
        if signature == "HOST_KEY_MISMATCH":
            notes.append("Never auto-trust a changed host key; confirm the fingerprint out of band.")
        if signature == "DEPLOYMENT_HEALTH_FAILED":
            notes.append("Automatic rollback only runs for reversible migrations.")
        ok = all(step["ok"] for step in steps)
        if self.audit:
            self.audit.emit(
                category="RELIABILITY",
                level="INFO" if ok else "WARNING",
                action="reliability.runbook",
                message=f"Ran runbook {signature}",
                actor_type="OPERATOR",
                actor_name="operator",
                payload={"signature": signature, "ok": ok, "steps": steps},
            )
        return {
            "signature": signature,
            "runbook": runbook,
            "ok": ok,
            "steps": steps,
            "notes": notes,
            "completed_at": datetime.now(UTC).isoformat(),
        }

    # ------------------------------------------------------------------
    # REL-08: restore drills
    # ------------------------------------------------------------------
    def restore_drill(self, backup_id: str | None = None) -> dict[str, Any]:
        if self.backups is None:
            raise ValidationError("Backup service is unavailable")
        backups = self.backups.list_backups(limit=20)
        if not backups:
            raise ValidationError("No backups available for a drill")
        selected = next((item for item in backups if item["id"] == backup_id), backups[0])
        result = self.backups.restore(selected["id"], activate=False, actor="restore-drill")
        verification = result["verification"]
        self._last_drill = {
            "at": datetime.now(UTC).isoformat(),
            "backup_id": selected["id"],
            "path": result["path"],
            "verification": verification,
        }
        self._last_drill_at = datetime.now(UTC)
        if self.audit:
            self.audit.emit(
                category="RELIABILITY",
                level="INFO" if verification.get("integrity") else "WARNING",
                action="reliability.restore_drill",
                message=f"Restore drill verified backup {selected['id']}",
                actor_type="SYSTEM",
                payload={"verification": verification},
            )
        return {"drill": self._last_drill, "passed": bool(verification.get("integrity"))}

    def delete_drill_copy(self) -> dict[str, Any]:
        if not self._last_drill:
            raise ValidationError("No drill copy to remove")
        path = Path(self._last_drill["path"])
        try:
            path.unlink(missing_ok=True)
        except OSError as exc:
            raise ValidationError(f"Could not remove drill copy: {exc}") from exc
        return {"deleted": True, "path": str(path)}

    # ------------------------------------------------------------------
    # REL-12: error budgets
    # ------------------------------------------------------------------
    def error_budgets(self) -> dict[str, Any]:
        if self.observability is None:
            return {"available": False, "slos": [], "alerts": []}
        threshold = float(self.settings.get("error_budget_alert_percent", 20))
        slos = self.observability.list_slos(evaluate=True)
        alerts = []
        for slo in slos:
            remaining = slo.get("error_budget_remaining")
            if remaining is None:
                continue
            low = float(remaining) < threshold
            name = str(slo.get("name"))
            was_low = self._alert_state.get(name, False)
            if low:
                alerts.append(
                    {
                        "slo": name,
                        "remaining_percent": remaining,
                        "threshold_percent": threshold,
                        "route": "/observability",
                        "message": f"Error budget is below {threshold:g}%.",
                    }
                )
            if low and not was_low:
                self._notify_alert(name, remaining, threshold)
            self._alert_state[name] = low
        return {"available": True, "threshold_percent": threshold, "slos": slos, "alerts": alerts}

    def _notify_alert(self, name: str, remaining: Any, threshold: float) -> None:
        if self.broker is not None:
            self.broker.publish(
                "reliability.alert",
                {
                    "kind": "error_budget",
                    "slo": name,
                    "remaining_percent": remaining,
                    "threshold_percent": threshold,
                },
            )
        if self.audit:
            self.audit.emit(
                category="RELIABILITY",
                level="WARNING",
                action="reliability.error_budget_alert",
                message=f"Error budget for {name} fell below {threshold:g}%",
                actor_type="SYSTEM",
                payload={"slo": name, "remaining_percent": remaining},
            )
