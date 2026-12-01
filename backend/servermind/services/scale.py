"""Background workers, queue abstraction, cache, admission, and output spill (SCL-01..SCL-12)."""

from __future__ import annotations

import asyncio
import hashlib
import logging
import statistics
import threading
import time
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import func

from servermind.core.errors import NotFoundError, ValidationError
from servermind.db.models import AuditEvent, BackgroundJob, CommandRecord, MetricRollup
from servermind.db.session import session_scope

logger = logging.getLogger(__name__)


def _iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC).isoformat()


class TTLCache:
    def __init__(self, ttl_seconds: float = 5.0, max_entries: int = 512) -> None:
        self.ttl_seconds = max(0.0, ttl_seconds)
        self.max_entries = max(1, max_entries)
        self._values: dict[str, tuple[float, Any]] = {}
        self._lock = threading.Lock()
        self.hits = 0
        self.misses = 0
        self.evictions = 0

    def get(self, key: str) -> Any | None:
        now = time.time()
        with self._lock:
            entry = self._values.get(key)
            if entry is None:
                self.misses += 1
                return None
            expires, value = entry
            if expires < now:
                self._values.pop(key, None)
                self.misses += 1
                return None
            self.hits += 1
            return value

    def set(self, key: str, value: Any) -> None:
        with self._lock:
            if len(self._values) >= self.max_entries:
                oldest = min(self._values, key=lambda item: self._values[item][0])
                self._values.pop(oldest, None)
                self.evictions += 1
            self._values[key] = (time.time() + self.ttl_seconds, value)

    def clear(self) -> None:
        with self._lock:
            self._values.clear()

    def stats(self) -> dict[str, Any]:
        total = self.hits + self.misses
        return {
            "entries": len(self._values),
            "hits": self.hits,
            "misses": self.misses,
            "evictions": self.evictions,
            "hit_rate": round(self.hits / total * 100, 1) if total else 0.0,
            "ttl_seconds": self.ttl_seconds,
        }


class ScaleService:
    def __init__(
        self,
        *,
        paths: Any,
        settings: Any,
        audit: Any | None = None,
        broker: Any | None = None,
        workflows: Any | None = None,
        deployments: Any | None = None,
        backups: Any | None = None,
        runtime: Any | None = None,
        leases: Any | None = None,
    ) -> None:
        self.paths = paths
        self.settings = settings
        self.audit = audit
        self.broker = broker
        self.workflows = workflows
        self.deployments = deployments
        self.backups = backups
        self.runtime = runtime
        self.leases = leases
        self.cache = TTLCache(float(settings.get("cache_ttl_sec", 5)), 512)
        self.worker_id = f"worker-{uuid.uuid4().hex[:8]}"
        self.gateway_instance = f"gateway-{uuid.uuid4().hex[:10]}"
        self._threads: list[threading.Thread] = []
        self._stop = threading.Event()
        self._output_dir = Path(
            settings.get("output_spill_dir", "") or (paths.artifacts / "outputs")
        )
        self._output_dir.mkdir(parents=True, exist_ok=True)
        self._memory_outputs: dict[str, tuple[str, int]] = {}
        self._output_lock = threading.Lock()
        self._admission_lock = threading.Lock()
        self._admission = {"accepted": 0, "rejected": 0, "queued": 0, "peak_queue": 0}

    # ------------------------------------------------------------------
    # SCL-01/02: worker pool and durable queue
    # ------------------------------------------------------------------
    def start(self) -> None:
        if self._threads:
            return
        worker_count = max(1, int(self.settings.get("worker_threads", 4)))
        for index in range(worker_count):
            thread = threading.Thread(
                target=self._worker_loop,
                name=f"sm-worker-{index + 1}",
                daemon=True,
            )
            thread.start()
            self._threads.append(thread)
        logger.info("Started %d background worker(s) as %s", worker_count, self.worker_id)

    def stop(self) -> None:
        self._stop.set()
        for thread in self._threads:
            thread.join(timeout=5)
        self._threads.clear()

    def enqueue(
        self,
        kind: str,
        payload: dict[str, Any] | None = None,
        *,
        priority: int = 50,
        max_attempts: int | None = None,
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        kind = str(kind or "").strip()
        if not kind:
            raise ValidationError("kind is required")
        if kind not in {"workflow_run", "deployment", "backup", "callback"}:
            raise ValidationError(f"Unknown background job kind: {kind}")
        with session_scope() as db:
            if idempotency_key:
                existing = (
                    db.query(BackgroundJob)
                    .filter(BackgroundJob.idempotency_key == idempotency_key)
                    .first()
                )
                if existing is not None:
                    return self._job_public(existing)
            row = BackgroundJob(
                kind=kind,
                payload=payload or {},
                priority=max(0, min(100, priority)),
                max_attempts=max_attempts or int(self.settings.get("job_max_attempts", 3)),
                idempotency_key=idempotency_key,
            )
            db.add(row)
            db.flush()
            result = self._job_public(row)
        if self.broker:
            self.broker.publish("scale.job", {"job_id": result["id"], "kind": kind, "status": "PENDING"})
        return result

    def jobs(self, status: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
        with session_scope() as db:
            query = db.query(BackgroundJob)
            if status:
                query = query.filter(BackgroundJob.status == status.upper())
            rows = query.order_by(BackgroundJob.created_at.desc()).limit(min(500, limit)).all()
            return [self._job_public(row) for row in rows]

    def job(self, job_id: str) -> dict[str, Any]:
        with session_scope() as db:
            row = db.get(BackgroundJob, job_id)
            if row is None:
                raise NotFoundError("Background job not found")
            return self._job_public(row)

    def _claim(self) -> BackgroundJob | None:
        with session_scope() as db:
            row = (
                db.query(BackgroundJob)
                .filter(BackgroundJob.status == "PENDING")
                .order_by(BackgroundJob.priority.desc(), BackgroundJob.created_at.asc())
                .first()
            )
            if row is None:
                return None
            row.status = "RUNNING"
            row.worker = self.worker_id
            row.started_at = datetime.now(UTC)
            row.attempts += 1
            db.flush()
            # Detach so the worker can execute without an open transaction.
            return row

    def _worker_loop(self) -> None:
        poll = max(0.1, float(self.settings.get("worker_poll_sec", 1.0)))
        while not self._stop.is_set():
            try:
                job = self._claim()
                if job is None:
                    self._stop.wait(poll)
                    continue
                self._execute(job)
            except Exception:
                logger.exception("Background worker iteration failed")
                self._stop.wait(poll)

    def _execute(self, job: BackgroundJob) -> None:
        try:
            result = self._dispatch(job.kind, job.payload or {})
            self._finish(job.id, "SUCCEEDED", result=result)
        except Exception as exc:
            logger.exception("Background job %s failed", job.id)
            with session_scope() as db:
                row = db.get(BackgroundJob, job.id)
                if row is not None:
                    row.error = str(exc)[:4000]
                    row.status = "PENDING" if row.attempts < row.max_attempts else "FAILED"
                    if row.status == "FAILED":
                        row.completed_at = datetime.now(UTC)
        if self.broker:
            self.broker.publish("scale.job", {"job_id": job.id, "status": "FINISHED"})

    def _finish(self, job_id: str, status: str, *, result: dict[str, Any] | None = None) -> None:
        with session_scope() as db:
            row = db.get(BackgroundJob, job_id)
            if row is None:
                return
            row.status = status
            row.result = result or {}
            row.completed_at = datetime.now(UTC)
            row.error = None

    def _dispatch(self, kind: str, payload: dict[str, Any]) -> dict[str, Any]:
        if kind == "workflow_run":
            if self.workflows is None:
                raise RuntimeError("Workflow service is not available")
            result = asyncio.run(
                self.workflows.run(
                    workflow_id=str(payload.get("workflow_id")),
                    target_connection_id=payload.get("connection_id"),
                    target_published_server_id=payload.get("published_server_id"),
                    variables=payload.get("variables") or {},
                    triggered_by=str(payload.get("triggered_by") or "worker"),
                )
            )
            return {"execution": result}
        if kind == "deployment":
            if self.deployments is None:
                raise RuntimeError("Deployment service is not available")
            result = self.deployments.start_deployment(
                target_id=str(payload.get("target_id")),
                release_id=str(payload.get("release_id")),
                channel=payload.get("channel"),
                trigger="worker",
                actor_type="SYSTEM",
                actor_name="worker",
            )
            return {"deployment": result}
        if kind == "backup":
            if self.backups is None:
                raise RuntimeError("Backup service is not available")
            return {"backup": self.backups.create_backup(kind="worker")}
        if kind == "callback":
            return {"callback": "noop"}
        raise ValidationError(f"Unsupported job kind: {kind}")

    # ------------------------------------------------------------------
    # SCL-03: connection pool stats
    # ------------------------------------------------------------------
    def connections(self) -> dict[str, Any]:
        if self.runtime is None:
            return {"available": False}
        state_counts = self.runtime.count_by_state()
        return {
            "available": True,
            "connections": state_counts,
            "total": sum(state_counts.values()),
            "max_parallel_commands": int(self.settings.get("max_concurrent_commands", 64)),
            "note": "SSH connections are long-lived; commands are serialized per connection and run in worker threads.",
        }

    # ------------------------------------------------------------------
    # SCL-04/12: event stats and batching
    # ------------------------------------------------------------------
    def events(self) -> dict[str, Any]:
        stats = self.broker.stats() if self.broker is not None and hasattr(self.broker, "stats") else {}
        return {
            **stats,
            "batch_ms": int(self.settings.get("event_batch_ms", 50)),
            "compression": "permessage-deflate negotiated by the WebSocket client",
            "bounded": True,
        }

    # ------------------------------------------------------------------
    # SCL-05: admission control
    # ------------------------------------------------------------------
    def admit(self, *, accepted: bool) -> dict[str, Any]:
        with self._admission_lock:
            if accepted:
                self._admission["accepted"] += 1
            else:
                self._admission["rejected"] += 1
            self._admission["queued"] = max(
                0,
                self._admission["accepted"] - self._admission["rejected"],
            )
            self._admission["peak_queue"] = max(
                self._admission["peak_queue"], self._admission["queued"]
            )
            return dict(self._admission)

    def admission(self) -> dict[str, Any]:
        with self._admission_lock:
            return {
                **self._admission,
                "max_queue": int(self.settings.get("admission_max_queue", 500)),
                "wait_sec": int(self.settings.get("admission_wait_sec", 10)),
                "budget": self._budget_snapshot(),
            }

    def _budget_snapshot(self) -> dict[str, Any]:
        budget = getattr(self, "budget", None)
        if budget is None or not hasattr(budget, "snapshot_all"):
            return {}
        return budget.snapshot_all()

    # ------------------------------------------------------------------
    # SCL-06: output spill
    # ------------------------------------------------------------------
    def store_output(self, text: str, *, name: str = "output") -> dict[str, Any]:
        data = text.encode("utf-8", errors="replace")
        limit = int(self.settings.get("output_memory_limit_bytes", 1048576))
        output_id = hashlib.sha256(data).hexdigest()[:24]
        path = self._output_dir / f"{output_id}.txt"
        path.write_bytes(data)
        with self._output_lock:
            self._memory_outputs[output_id] = (name, len(data))
            while len(self._memory_outputs) > 128:
                self._memory_outputs.pop(next(iter(self._memory_outputs)))
        return {
            "id": output_id,
            "name": name,
            "bytes": len(data),
            "path": str(path),
            "spilled": len(data) > limit,
            "truncated": False,
            "url": f"/api/v1/scale/outputs/{output_id}",
        }

    def read_output(self, output_id: str) -> tuple[str, str]:
        path = self._output_dir / f"{output_id}.txt"
        if not path.exists():
            raise NotFoundError("Output not found")
        name = self._memory_outputs.get(output_id, ("output", 0))[0]
        return name, path.read_text(encoding="utf-8", errors="replace")

    def outputs(self) -> list[dict[str, Any]]:
        with self._output_lock:
            return [
                {"id": output_id, "name": name, "bytes": size}
                for output_id, (name, size) in self._memory_outputs.items()
            ]

    # ------------------------------------------------------------------
    # SCL-08: cache
    # ------------------------------------------------------------------
    def cached(self, key: str, factory: Callable[[], Any]) -> Any:
        cached = self.cache.get(key)
        if cached is not None:
            return cached
        value = factory()
        self.cache.set(key, value)
        return value

    # ------------------------------------------------------------------
    # SCL-09: load harness
    # ------------------------------------------------------------------
    def load_test(
        self,
        task: Callable[[int], Any],
        *,
        concurrency: int = 20,
        iterations: int | None = None,
    ) -> dict[str, Any]:
        limit = int(self.settings.get("load_test_max_concurrency", 100))
        workers = max(1, min(limit, int(concurrency)))
        total = int(iterations or workers)
        latencies: list[float] = []
        errors = 0
        started = time.perf_counter()

        def run(index: int) -> None:
            nonlocal errors
            item_start = time.perf_counter()
            try:
                task(index)
            except Exception:
                errors += 1
            finally:
                latencies.append((time.perf_counter() - item_start) * 1000)

        with ThreadPoolExecutor(max_workers=workers) as executor:
            list(executor.map(run, range(total)))
        latencies.sort()
        elapsed = max(0.001, time.perf_counter() - started)
        return {
            "concurrency": workers,
            "iterations": total,
            "errors": errors,
            "elapsed_sec": round(elapsed, 3),
            "throughput_per_sec": round(total / elapsed, 1),
            "p50_ms": round(statistics.median(latencies), 2) if latencies else 0,
            "p95_ms": round(latencies[int(len(latencies) * 0.95) - 1], 2) if latencies else 0,
            "max_ms": round(max(latencies), 2) if latencies else 0,
        }

    # ------------------------------------------------------------------
    # SCL-10: fairness
    # ------------------------------------------------------------------
    def fairness(self) -> dict[str, Any]:
        if self.leases is None:
            return {"available": False}
        queue_rows = self.leases.list_queue(status="WAITING", limit=500)
        by_agent: dict[str, int] = {}
        for row in queue_rows:
            agent = str((row.get("agent") or {}).get("name") or row.get("agent_id") or "unknown")
            by_agent[agent] = by_agent.get(agent, 0) + 1
        return {
            "available": True,
            "waiting": len(queue_rows),
            "by_agent": sorted(
                [{"agent": key, "waiting": value} for key, value in by_agent.items()],
                key=lambda item: item["waiting"],
                reverse=True,
            ),
            "policy": "priority desc, recent grant count asc, then FIFO",
        }

    # ------------------------------------------------------------------
    # SCL-11: partitions and rollups
    # ------------------------------------------------------------------
    def rollup_metrics(self, *, months: int | None = None) -> dict[str, Any]:
        since = datetime.now(UTC) - timedelta(days=30 * max(1, months or 12))
        with session_scope() as db:
            rows = (
                db.query(CommandRecord)
                .filter(CommandRecord.created_at >= since)
                .all()
            )
            grouped: dict[tuple[str, str], list[float]] = {}
            for row in rows:
                created = row.created_at.replace(tzinfo=UTC) if row.created_at.tzinfo is None else row.created_at
                bucket = created.strftime("%Y-%m")
                grouped.setdefault((bucket, "command_duration_ms"), []).append(float(row.duration_ms or 0))
                grouped.setdefault((bucket, "command_count"), []).append(1.0)
            for (bucket, name), values in grouped.items():
                row = (
                    db.query(MetricRollup)
                    .filter(MetricRollup.bucket == bucket, MetricRollup.name == name)
                    .first()
                )
                if row is None:
                    row = MetricRollup(bucket=bucket, name=name)
                    db.add(row)
                row.value = round(sum(values), 2)
                row.count = len(values)
            return {"buckets": len({bucket for bucket, _ in grouped}), "groups": len(grouped)}

    def partitions(self) -> dict[str, Any]:
        with session_scope() as db:
            rollups = (
                db.query(MetricRollup)
                .order_by(MetricRollup.bucket.desc())
                .limit(120)
                .all()
            )
            audit_months = (
                db.query(func.count(AuditEvent.id))
                .filter(AuditEvent.ts >= datetime.now(UTC) - timedelta(days=365))
                .scalar()
                or 0
            )
            return {
                "rollups": [
                    {"bucket": row.bucket, "name": row.name, "value": row.value, "count": row.count}
                    for row in rollups
                ],
                "audit_rows_last_year": int(audit_months),
                "retention_partition_months": int(self.settings.get("partition_months", 12)),
                "note": "SQLite uses monthly rollups and indexed hot tables; PostgreSQL deployments can promote these buckets to native partitions.",
            }

    # ------------------------------------------------------------------
    # SCL-07: gateway
    # ------------------------------------------------------------------
    def gateway(self) -> dict[str, Any]:
        return {
            "instance": self.gateway_instance,
            "stateless": True,
            "workers": len(self._threads),
            "subscribers": self.broker.subscriber_count() if self.broker else 0,
            "header": "X-ServerMind-Gateway",
            "note": "The MCP HTTP endpoint is stateless per request; run multiple instances behind a loopback reverse proxy with the same agent keys.",
        }

    def overview(self) -> dict[str, Any]:
        with session_scope() as db:
            counts = dict(
                db.query(BackgroundJob.status, func.count(BackgroundJob.id))
                .group_by(BackgroundJob.status)
                .all()
            )
        return {
            "worker_id": self.worker_id,
            "workers": len(self._threads),
            "queue_backend": self.settings.get("queue_backend", "database"),
            "jobs": counts,
            "cache": self.cache.stats(),
            "admission": self.admission(),
            "connections": self.connections(),
            "events": self.events(),
            "fairness": self.fairness(),
            "gateway": self.gateway(),
            "partitions": self.partitions(),
        }

    def _job_public(self, row: BackgroundJob) -> dict[str, Any]:
        return {
            "id": row.id,
            "kind": row.kind,
            "payload": row.payload or {},
            "status": row.status,
            "priority": row.priority,
            "attempts": row.attempts,
            "max_attempts": row.max_attempts,
            "worker": row.worker,
            "result": row.result or {},
            "error": row.error,
            "created_at": _iso(row.created_at),
            "started_at": _iso(row.started_at),
            "completed_at": _iso(row.completed_at),
        }
