"""Observability services for OBS-01 through OBS-16.

This module is deliberately dependency-light: it stores spans, computes
derived reliability and capacity views from the existing command, lease,
metric, workflow, and audit tables, and exports to Prometheus, OTLP and SIEM
formats without requiring an external collector.
"""

from __future__ import annotations

import json
import logging
import math
import queue
import secrets
import smtplib
import statistics
import threading
import time
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
from typing import Any

import httpx
from sqlalchemy import func

from servermind.core.errors import ConflictError, NotFoundError, ValidationError
from servermind.core.telemetry import set_span_recorder
from servermind.db.models import (
    Agent,
    AlertDelivery,
    AuditAnchor,
    AuditEvent,
    CommandRecord,
    Lease,
    LeaseQueue,
    MetricAlert,
    PublishedServer,
    SavedSearch,
    ServerMetric,
    ServerProfile,
    ServiceObjective,
    SessionRecording,
    TraceSpan,
    Workflow,
    WorkflowExecution,
)
from servermind.db.session import session_scope

CHANNEL_KINDS = {"webhook", "slack", "discord", "teams", "email"}
SLO_KINDS = {"success_rate", "latency", "queue_wait", "workflow_success"}
LATENCY_BUCKETS_MS = [10, 25, 50, 100, 250, 500, 1000, 2500, 5000, 10000, 30000, 60000]
SIEM_FORMATS = {"jsonl", "cef", "syslog"}
MAX_EXPORT_ROWS = 20000

logger = logging.getLogger(__name__)


def _iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC).isoformat()


def _aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    if len(ordered) == 1:
        return round(float(ordered[0]), 3)
    rank = (len(ordered) - 1) * max(0.0, min(pct, 100.0)) / 100.0
    low = math.floor(rank)
    high = math.ceil(rank)
    if low == high:
        return round(float(ordered[low]), 3)
    weight = rank - low
    return round(float(ordered[low] * (1 - weight) + ordered[high] * weight), 3)


def _histogram(values: list[float], buckets: list[int]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    previous = 0
    for bound in buckets:
        count = sum(1 for value in values if value <= bound)
        rows.append({"le": bound, "count": count - previous})
        previous = count
    rows.append({"le": None, "count": max(0, len(values) - previous)})
    return rows


def _summarize(values: list[float]) -> dict[str, Any]:
    if not values:
        return {
            "count": 0,
            "avg_ms": 0.0,
            "min_ms": 0.0,
            "max_ms": 0.0,
            "p50_ms": 0.0,
            "p90_ms": 0.0,
            "p95_ms": 0.0,
            "p99_ms": 0.0,
            "histogram": _histogram([], LATENCY_BUCKETS_MS),
        }
    return {
        "count": len(values),
        "avg_ms": round(statistics.fmean(values), 3),
        "min_ms": round(min(values), 3),
        "max_ms": round(max(values), 3),
        "p50_ms": _percentile(values, 50),
        "p90_ms": _percentile(values, 90),
        "p95_ms": _percentile(values, 95),
        "p99_ms": _percentile(values, 99),
        "histogram": _histogram(values, LATENCY_BUCKETS_MS),
    }


def _linear_regression(points: list[tuple[float, float]]) -> tuple[float, float, float]:
    """Return (slope_per_hour, intercept, r_squared)."""
    if len(points) < 2:
        return 0.0, points[0][1] if points else 0.0, 0.0
    xs = [point[0] for point in points]
    ys = [point[1] for point in points]
    mean_x = statistics.fmean(xs)
    mean_y = statistics.fmean(ys)
    numerator = sum((x - mean_x) * (y - mean_y) for x, y in points)
    denominator = sum((x - mean_x) ** 2 for x in xs)
    slope = numerator / denominator if denominator else 0.0
    intercept = mean_y - slope * mean_x
    total = sum((y - mean_y) ** 2 for y in ys)
    residual = sum((y - (slope * x + intercept)) ** 2 for x, y in points)
    r_squared = 1 - (residual / total) if total else 0.0
    return slope, intercept, max(0.0, min(1.0, r_squared))


def _prom_escape(value: str) -> str:
    return str(value).replace("\\", "\\\\").replace("\n", "\\n").replace('"', '\\"')


def _prom_labels(labels: dict[str, Any]) -> str:
    if not labels:
        return ""
    body = ",".join(f'{key}="{_prom_escape(value)}"' for key, value in labels.items())
    return "{" + body + "}"


class ObservabilityService:
    def __init__(
        self,
        *,
        settings: Any,
        broker: Any | None = None,
        audit: Any | None = None,
        commands: Any | None = None,
        published: Any | None = None,
        fleet: Any | None = None,
        secret_resolver: Any | None = None,
    ) -> None:
        self.settings = settings
        self.broker = broker
        self.audit = audit
        self.commands = commands
        self.published = published
        self.fleet = fleet
        self.secret_resolver = secret_resolver
        self._span_queue: queue.Queue[dict[str, Any] | None] = queue.Queue(maxsize=20000)
        self._pending: list[dict[str, Any]] = []
        self._pending_lock = threading.Lock()
        self._stop = threading.Event()
        self._writer = threading.Thread(
            target=self._writer_loop, name="servermind-spans", daemon=True
        )
        self._started = False
        self._dropped = 0
        set_span_recorder(self.record_span)

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------
    def start(self) -> None:
        if self._started:
            return
        self._started = True
        if self.audit is not None:
            try:
                self.audit.ensure_chain()
            except Exception:
                pass
        self._writer.start()

    def stop(self) -> None:
        if not self._started:
            set_span_recorder(None)
            return
        self._stop.set()
        try:
            self._span_queue.put_nowait(None)
        except queue.Full:
            pass
        self._writer.join(timeout=5)
        set_span_recorder(None)
        self._started = False

    def flush_spans(self) -> None:
        with self._pending_lock:
            batch = self._pending
            self._pending = []
            while True:
                try:
                    item = self._span_queue.get_nowait()
                except queue.Empty:
                    break
                if item is None:
                    continue
                batch.append(item)
        while len(batch) >= 200:
            self._flush_spans(batch[:200])
            batch = batch[200:]
        if batch:
            self._flush_spans(batch)

    def _writer_loop(self) -> None:
        while not self._stop.is_set():
            try:
                item = self._span_queue.get(timeout=0.5)
            except queue.Empty:
                self.flush_spans()
                continue
            if item is None:
                self.flush_spans()
                break
            with self._pending_lock:
                self._pending.append(item)
                ready = len(self._pending) >= 100
            if ready:
                self.flush_spans()
        self.flush_spans()

    def _flush_spans(self, batch: list[dict[str, Any]]) -> None:
        try:
            with session_scope() as db:
                for item in batch:
                    db.add(TraceSpan(**item))
        except Exception:
            # Observability must never break the request path.
            logger.exception("Failed to persist %d span(s)", len(batch))

    # ------------------------------------------------------------------
    # OBS-01: traces
    # ------------------------------------------------------------------
    def record_span(self, payload: dict[str, Any]) -> None:
        if not self.settings.get("observability_enabled", True):
            return
        try:
            sample_rate = float(self.settings.get("observability_trace_sample_rate", 1.0))
        except (TypeError, ValueError):
            sample_rate = 1.0
        if sample_rate < 1.0 and secrets.randbelow(10000) / 10000 >= sample_rate:
            return
        try:
            self._span_queue.put_nowait(payload)
        except queue.Full:
            self._dropped += 1

    def list_traces(
        self,
        *,
        limit: int = 50,
        component: str | None = None,
        status: str | None = None,
        agent_id: str | None = None,
        since: datetime | None = None,
        correlation_id: str | None = None,
    ) -> list[dict[str, Any]]:
        self.flush_spans()
        since = since or datetime.now(UTC) - timedelta(hours=24)
        with session_scope() as db:
            root_query = db.query(TraceSpan).filter(
                TraceSpan.parent_span_id.is_(None), TraceSpan.start_at >= since
            )
            if component:
                root_query = root_query.filter(TraceSpan.component == component)
            if status:
                root_query = root_query.filter(TraceSpan.status == status.upper())
            if agent_id:
                root_query = root_query.filter(TraceSpan.agent_id == agent_id)
            if correlation_id:
                root_query = root_query.filter(TraceSpan.correlation_id == correlation_id)
            roots = (
                root_query.order_by(TraceSpan.start_at.desc())
                .limit(max(1, min(limit, 500)))
                .all()
            )
            trace_ids = [row.trace_id for row in roots]
            if not trace_ids:
                return []
            spans = (
                db.query(TraceSpan)
                .filter(TraceSpan.trace_id.in_(trace_ids))
                .order_by(TraceSpan.start_at.asc())
                .all()
            )
        grouped: dict[str, list[TraceSpan]] = {}
        for span in spans:
            grouped.setdefault(span.trace_id, []).append(span)
        results = []
        for root in roots:
            members = grouped.get(root.trace_id, [root])
            start = min(_aware(span.start_at) or root.start_at for span in members)
            end = max(_aware(span.end_at) or root.end_at for span in members)
            errors = [span for span in members if span.status == "ERROR"]
            results.append(
                {
                    "trace_id": root.trace_id,
                    "name": root.name,
                    "component": root.component,
                    "status": "ERROR" if errors else root.status,
                    "start_at": _iso(start),
                    "duration_ms": round((end - start).total_seconds() * 1000, 3),
                    "span_count": len(members),
                    "error_count": len(errors),
                    "agent_id": root.agent_id,
                    "actor_name": root.actor_name,
                    "correlation_id": root.correlation_id,
                    "attributes": dict(root.attributes or {}),
                }
            )
        return results

    def get_trace(self, trace_id: str) -> dict[str, Any]:
        self.flush_spans()
        with session_scope() as db:
            rows = (
                db.query(TraceSpan)
                .filter(TraceSpan.trace_id == trace_id)
                .order_by(TraceSpan.start_at.asc())
                .limit(int(self.settings.get("observability_max_spans_per_trace", 500)))
                .all()
            )
            if not rows:
                return {"trace_id": trace_id, "spans": [], "found": False}
            start_at = min(_aware(row.start_at) or row.start_at for row in rows)
            payload = [self._span_public(row, base=start_at) for row in rows]
        root = next((span for span in payload if not span["parent_span_id"]), payload[0])
        start = min(datetime.fromisoformat(span["start_at"]) for span in payload)
        end = max(datetime.fromisoformat(span["end_at"]) for span in payload)
        return {
            "trace_id": trace_id,
            "found": True,
            "name": root["name"],
            "status": "ERROR" if any(span["status"] == "ERROR" for span in payload) else root["status"],
            "start_at": _iso(start),
            "duration_ms": round((end - start).total_seconds() * 1000, 3),
            "spans": payload,
        }

    def _span_public(self, row: TraceSpan, *, base: datetime | None = None) -> dict[str, Any]:
        start = _aware(row.start_at) or row.start_at
        origin = base or start
        return {
            "id": row.id,
            "trace_id": row.trace_id,
            "span_id": row.span_id,
            "parent_span_id": row.parent_span_id,
            "name": row.name,
            "kind": row.kind,
            "component": row.component,
            "status": row.status,
            "start_at": _iso(row.start_at),
            "end_at": _iso(row.end_at),
            "duration_ms": row.duration_ms,
            "offset_ms": round((start - origin).total_seconds() * 1000, 3),
            "actor_type": row.actor_type,
            "actor_name": row.actor_name,
            "agent_id": row.agent_id,
            "lease_id": row.lease_id,
            "published_server_id": row.published_server_id,
            "workflow_execution_id": row.workflow_execution_id,
            "correlation_id": row.correlation_id,
            "attributes": dict(row.attributes or {}),
            "events": list(row.events or []),
        }

    def trace_stats(self, hours: int = 24) -> dict[str, Any]:
        since = datetime.now(UTC) - timedelta(hours=max(1, min(hours, 720)))
        with session_scope() as db:
            by_component = (
                db.query(TraceSpan.component, func.count(TraceSpan.id))
                .filter(TraceSpan.start_at >= since)
                .group_by(TraceSpan.component)
                .all()
            )
            by_status = (
                db.query(TraceSpan.status, func.count(TraceSpan.id))
                .filter(TraceSpan.start_at >= since)
                .group_by(TraceSpan.status)
                .all()
            )
            durations = [
                float(row[0] or 0)
                for row in db.query(TraceSpan.duration_ms)
                .filter(TraceSpan.start_at >= since, TraceSpan.parent_span_id.is_(None))
                .all()
            ]
        return {
            "components": {name: int(count) for name, count in by_component},
            "statuses": {status: int(count) for status, count in by_status},
            "p95_ms": _percentile(durations, 95),
            "slowest_ms": round(max(durations), 3) if durations else 0.0,
            "since": _iso(since),
        }

    # ------------------------------------------------------------------
    # OBS-11: correlation
    # ------------------------------------------------------------------
    def correlation(self, correlation_id: str) -> dict[str, Any]:
        self.flush_spans()
        with session_scope() as db:
            audit_rows = (
                db.query(AuditEvent)
                .filter(AuditEvent.correlation_id == correlation_id)
                .order_by(AuditEvent.ts.asc())
                .limit(500)
                .all()
            )
            commands = (
                db.query(CommandRecord)
                .filter(CommandRecord.command_id == correlation_id)
                .order_by(CommandRecord.created_at.asc())
                .limit(100)
                .all()
            )
            workflows = (
                db.query(WorkflowExecution)
                .filter(WorkflowExecution.id == correlation_id)
                .limit(20)
                .all()
            )
            leases = (
                db.query(Lease)
                .filter(Lease.id == correlation_id)
                .limit(20)
                .all()
            )
            spans = (
                db.query(TraceSpan)
                .filter(TraceSpan.correlation_id == correlation_id)
                .order_by(TraceSpan.start_at.asc())
                .limit(1000)
                .all()
            )
        return {
            "correlation_id": correlation_id,
            "found": bool(audit_rows or commands or workflows or leases or spans),
            "audit": [
                {
                    "id": row.id,
                    "seq": row.seq,
                    "timestamp": _iso(row.ts),
                    "category": row.category,
                    "level": row.level,
                    "actor_type": row.actor_type,
                    "actor_name": row.actor_name,
                    "action": row.action,
                    "message": row.message,
                    "published_server_id": row.published_server_id,
                    "lease_id": row.lease_id,
                    "agent_id": row.agent_id,
                    "payload": row.payload,
                }
                for row in audit_rows
            ],
            "commands": [self._command_public(row) for row in commands],
            "workflows": [
                {
                    "id": row.id,
                    "workflow_id": row.workflow_id,
                    "status": row.status,
                    "trigger": row.trigger,
                    "triggered_by": row.triggered_by,
                    "started_at": _iso(row.started_at),
                    "completed_at": _iso(row.completed_at),
                }
                for row in workflows
            ],
            "leases": [
                {
                    "id": row.id,
                    "published_server_id": row.published_server_id,
                    "agent_id": row.agent_id,
                    "status": row.status,
                    "mode": row.mode,
                    "issued_at": _iso(row.issued_at),
                    "expires_at": _iso(row.expires_at),
                }
                for row in leases
            ],
            "traces": sorted({row.trace_id for row in spans}),
            "spans": [
                self._span_public(
                    row, base=min((_aware(item.start_at) or item.start_at) for item in spans)
                )
                for row in spans
            ],
            "timeline": self._merge_timeline(
                audit_rows=audit_rows,
                commands=commands,
                workflows=workflows,
                leases=leases,
                spans=spans,
            ),
        }

    def search_correlations(self, query: str, *, limit: int = 25) -> list[dict[str, Any]]:
        self.flush_spans()
        pattern = f"%{query}%"
        with session_scope() as db:
            audit_rows = (
                db.query(AuditEvent.correlation_id, func.max(AuditEvent.ts), func.count(AuditEvent.id))
                .filter(
                    AuditEvent.correlation_id.isnot(None),
                    AuditEvent.correlation_id.ilike(pattern),
                )
                .group_by(AuditEvent.correlation_id)
                .limit(limit)
                .all()
            )
            span_rows = (
                db.query(TraceSpan.correlation_id, func.max(TraceSpan.start_at), func.count(TraceSpan.id))
                .filter(
                    TraceSpan.correlation_id.isnot(None),
                    TraceSpan.correlation_id.ilike(pattern),
                )
                .group_by(TraceSpan.correlation_id)
                .limit(limit)
                .all()
            )
        merged: dict[str, dict[str, Any]] = {}
        for cid, ts, count in [*audit_rows, *span_rows]:
            if not cid:
                continue
            entry = merged.setdefault(
                cid, {"correlation_id": cid, "last_seen": _iso(ts), "events": 0, "spans": 0}
            )
            entry["last_seen"] = _iso(ts)
            entry["events"] += int(count)
        return sorted(
            merged.values(), key=lambda item: item["last_seen"] or "", reverse=True
        )[:limit]

    # ------------------------------------------------------------------
    # OBS-04: incident timeline
    # ------------------------------------------------------------------
    def timeline(
        self,
        *,
        published_server_id: str | None = None,
        profile_id: str | None = None,
        correlation_id: str | None = None,
        since: datetime | None = None,
        until: datetime | None = None,
        limit: int = 200,
    ) -> dict[str, Any]:
        self.flush_spans()
        since = since or datetime.now(UTC) - timedelta(hours=24)
        until = until or datetime.now(UTC)
        with session_scope() as db:
            audit_query = db.query(AuditEvent).filter(
                AuditEvent.ts >= since, AuditEvent.ts <= until
            )
            if published_server_id:
                audit_query = audit_query.filter(
                    AuditEvent.published_server_id == published_server_id
                )
            if profile_id:
                audit_query = audit_query.filter(AuditEvent.profile_id == profile_id)
            if correlation_id:
                audit_query = audit_query.filter(AuditEvent.correlation_id == correlation_id)
            audit_rows = audit_query.order_by(AuditEvent.ts.asc()).limit(limit * 3).all()

            command_query = db.query(CommandRecord).filter(
                CommandRecord.created_at >= since, CommandRecord.created_at <= until
            )
            if published_server_id:
                command_query = command_query.filter(
                    CommandRecord.published_server_id == published_server_id
                )
            commands = command_query.order_by(CommandRecord.created_at.asc()).limit(limit * 2).all()

            workflow_query = db.query(WorkflowExecution).filter(
                WorkflowExecution.started_at >= since, WorkflowExecution.started_at <= until
            )
            if published_server_id:
                workflow_query = workflow_query.filter(
                    WorkflowExecution.target_published_server_id == published_server_id
                )
            workflows = workflow_query.order_by(WorkflowExecution.started_at.asc()).limit(limit).all()

            alert_query = db.query(MetricAlert).filter(
                MetricAlert.created_at >= since, MetricAlert.created_at <= until
            )
            if published_server_id:
                alert_query = alert_query.filter(
                    MetricAlert.published_server_id == published_server_id
                )
            alerts = alert_query.order_by(MetricAlert.created_at.asc()).limit(limit).all()

            recording_query = db.query(SessionRecording).filter(
                SessionRecording.started_at >= since, SessionRecording.started_at <= until
            )
            if published_server_id:
                recording_query = recording_query.filter(
                    SessionRecording.published_server_id == published_server_id
                )
            recordings = recording_query.order_by(SessionRecording.started_at.asc()).limit(limit).all()

            lease_query = db.query(Lease).filter(
                Lease.issued_at >= since, Lease.issued_at <= until
            )
            if published_server_id:
                lease_query = lease_query.filter(Lease.published_server_id == published_server_id)
            leases = lease_query.order_by(Lease.issued_at.asc()).limit(limit).all()

            span_query = db.query(TraceSpan).filter(
                TraceSpan.start_at >= since, TraceSpan.start_at <= until
            )
            if correlation_id:
                span_query = span_query.filter(TraceSpan.correlation_id == correlation_id)
            else:
                span_query = span_query.filter(TraceSpan.component != "http")
            if published_server_id:
                span_query = span_query.filter(TraceSpan.published_server_id == published_server_id)
            spans = span_query.order_by(TraceSpan.start_at.asc()).limit(limit * 3).all()

        events = self._merge_timeline(
            audit_rows=audit_rows,
            commands=commands,
            workflows=workflows,
            leases=leases,
            spans=spans,
            alerts=alerts,
            recordings=recordings,
        )
        events = [event for event in events if since <= datetime.fromisoformat(event["ts"]) <= until]
        events.sort(key=lambda item: item["ts"], reverse=True)
        counts: dict[str, int] = {}
        for event in events:
            counts[event["kind"]] = counts.get(event["kind"], 0) + 1
        return {
            "events": events[: max(1, min(limit, 1000))],
            "counts": counts,
            "since": _iso(since),
            "until": _iso(until),
            "filters": {
                "published_server_id": published_server_id,
                "profile_id": profile_id,
                "correlation_id": correlation_id,
            },
        }

    def _merge_timeline(
        self,
        *,
        audit_rows: list[AuditEvent],
        commands: list[CommandRecord],
        workflows: list[WorkflowExecution],
        leases: list[Lease],
        spans: list[TraceSpan],
        alerts: list[MetricAlert] | None = None,
        recordings: list[SessionRecording] | None = None,
    ) -> list[dict[str, Any]]:
        events: list[dict[str, Any]] = []
        for row in audit_rows:
            events.append(
                {
                    "id": f"audit:{row.id}",
                    "kind": "audit",
                    "ts": _iso(row.ts),
                    "severity": (row.level or "INFO").lower(),
                    "title": row.message or row.action,
                    "detail": row.action,
                    "actor": row.actor_name or row.actor_type,
                    "category": row.category,
                    "correlation_id": row.correlation_id,
                    "ref_id": row.id,
                    "published_server_id": row.published_server_id,
                    "profile_id": row.profile_id,
                    "payload": row.payload,
                }
            )
        for row in commands:
            events.append(
                {
                    "id": f"command:{row.id}",
                    "kind": "command",
                    "ts": _iso(row.created_at),
                    "severity": "error"
                    if row.status != "COMPLETED" or (row.exit_code not in (None, 0))
                    else "info",
                    "title": row.command_preview or "Command",
                    "detail": f"{row.status} · exit {row.exit_code} · {row.duration_ms}ms",
                    "actor": row.actor_type.lower(),
                    "category": "COMMAND",
                    "correlation_id": row.command_id,
                    "ref_id": row.command_id,
                    "published_server_id": row.published_server_id,
                    "profile_id": None,
                    "payload": {
                        "duration_ms": row.duration_ms,
                        "stdout_bytes": row.stdout_bytes,
                        "stderr_bytes": row.stderr_bytes,
                    },
                }
            )
        for row in workflows:
            events.append(
                {
                    "id": f"workflow:{row.id}",
                    "kind": "workflow",
                    "ts": _iso(row.started_at),
                    "severity": "error" if row.status == "FAILED" else "info",
                    "title": f"Workflow execution {row.status.lower()}",
                    "detail": row.target_label or row.trigger,
                    "actor": row.triggered_by,
                    "category": "WORKFLOW",
                    "correlation_id": row.id,
                    "ref_id": row.id,
                    "published_server_id": row.target_published_server_id,
                    "profile_id": None,
                    "payload": {"trigger": row.trigger, "dry_run": row.dry_run},
                }
            )
        for row in leases:
            events.append(
                {
                    "id": f"lease:{row.id}",
                    "kind": "lease",
                    "ts": _iso(row.issued_at),
                    "severity": "warning" if row.is_break_glass else "info",
                    "title": f"{row.mode} lease {row.status.lower()}",
                    "detail": row.release_reason or row.justification or "",
                    "actor": "system",
                    "category": "LEASE",
                    "correlation_id": row.id,
                    "ref_id": row.id,
                    "published_server_id": row.published_server_id,
                    "profile_id": None,
                    "payload": {"priority": row.priority, "ttl_seconds": row.ttl_seconds},
                }
            )
        for row in spans:
            if row.parent_span_id is not None:
                continue
            events.append(
                {
                    "id": f"span:{row.id}",
                    "kind": "trace",
                    "ts": _iso(row.start_at),
                    "severity": "error" if row.status == "ERROR" else "info",
                    "title": row.name,
                    "detail": f"{row.component} · {row.duration_ms}ms",
                    "actor": row.actor_name or row.actor_type.lower(),
                    "category": "TRACE",
                    "correlation_id": row.correlation_id,
                    "ref_id": row.trace_id,
                    "published_server_id": row.published_server_id,
                    "profile_id": None,
                    "payload": dict(row.attributes or {}),
                }
            )
        for row in alerts or []:
            events.append(
                {
                    "id": f"alert:{row.id}",
                    "kind": "alert",
                    "ts": _iso(row.created_at),
                    "severity": (row.severity or "warning").lower(),
                    "title": row.message,
                    "detail": f"{row.metric} = {row.value} (threshold {row.threshold})",
                    "actor": "system",
                    "category": "ALERT",
                    "correlation_id": None,
                    "ref_id": row.id,
                    "published_server_id": row.published_server_id,
                    "profile_id": row.profile_id,
                    "payload": {"metric": row.metric, "value": row.value},
                }
            )
        for row in recordings or []:
            events.append(
                {
                    "id": f"recording:{row.id}",
                    "kind": "recording",
                    "ts": _iso(row.started_at),
                    "severity": "info",
                    "title": f"Recorded session by {row.actor_name or row.actor_type}",
                    "detail": f"{len(row.entries or [])} commands",
                    "actor": row.actor_name or row.actor_type,
                    "category": "RECORDING",
                    "correlation_id": None,
                    "ref_id": row.id,
                    "published_server_id": row.published_server_id,
                    "profile_id": row.profile_id,
                    "payload": {"byte_count": row.byte_count},
                }
            )
        return sorted(events, key=lambda item: item["ts"] or "")

    # ------------------------------------------------------------------
    # OBS-02: Prometheus
    # ------------------------------------------------------------------
    def prometheus(self) -> str:
        namespace = str(self.settings.get("prometheus_namespace", "servermind"))
        lines: list[str] = []
        now = datetime.now(UTC)
        since_1h = now - timedelta(hours=1)

        def add(name: str, metric_type: str, help_text: str, samples: list[tuple[dict[str, Any], float]]) -> None:
            lines.append(f"# HELP {name} {help_text}")
            lines.append(f"# TYPE {name} {metric_type}")
            for labels, value in samples:
                lines.append(f"{name}{_prom_labels(labels)} {value}")

        with session_scope() as db:
            server_status = (
                db.query(PublishedServer.status, func.count(PublishedServer.id))
                .group_by(PublishedServer.status)
                .all()
            )
            lease_rows = (
                db.query(Lease.status, Lease.mode, func.count(Lease.id))
                .group_by(Lease.status, Lease.mode)
                .all()
            )
            queue_waiting = (
                db.query(func.count(LeaseQueue.id))
                .filter(LeaseQueue.status == "WAITING")
                .scalar()
                or 0
            )
            workflow_rows = (
                db.query(WorkflowExecution.status, func.count(WorkflowExecution.id))
                .group_by(WorkflowExecution.status)
                .all()
            )
            command_total = db.query(func.count(CommandRecord.id)).scalar() or 0
            command_failed = (
                db.query(func.count(CommandRecord.id))
                .filter(
                    (CommandRecord.status != "COMPLETED") | (CommandRecord.exit_code != 0)
                )
                .scalar()
                or 0
            )
            durations = [
                float(row[0] or 0)
                for row in db.query(CommandRecord.duration_ms)
                .filter(CommandRecord.created_at >= since_1h)
                .all()
            ]
            open_alerts = (
                db.query(func.count(MetricAlert.id))
                .filter(MetricAlert.acknowledged_at.is_(None))
                .scalar()
                or 0
            )
            metrics = []
            latest: dict[str, ServerMetric] = {}
            for row in (
                db.query(ServerMetric)
                .order_by(ServerMetric.ts.desc())
                .limit(5000)
                .all()
            ):
                if row.published_server_id not in latest:
                    latest[row.published_server_id] = row
            aliases = {
                row.id: row.alias
                for row in db.query(PublishedServer).filter(
                    PublishedServer.id.in_(list(latest))
                )
            } if latest else {}
            metrics = [
                {"server": aliases.get(server_id, server_id), **{
                    "cpu": row.cpu_percent,
                    "mem": row.mem_percent,
                    "disk": row.disk_percent,
                    "load1": row.load_1,
                }}
                for server_id, row in latest.items()
            ]
            slos = db.query(ServiceObjective).filter(ServiceObjective.enabled.is_(True)).all()
            slo_rows = [
                {"name": row.name, "kind": row.kind, "id": row.id, "target": row.target,
                 **self.evaluate_slo(row, db=db)}
                for row in slos
            ]

        add(
            f"{namespace}_up",
            "gauge",
            "Whether the backend is answering scrapes.",
            [({}, 1)],
        )
        add(
            f"{namespace}_servers",
            "gauge",
            "Published servers by status.",
            [({"status": status}, float(count)) for status, count in server_status],
        )
        add(
            f"{namespace}_leases",
            "gauge",
            "Leases by status and mode.",
            [
                ({"status": status, "mode": mode}, float(count))
                for status, mode, count in lease_rows
            ],
        )
        add(
            f"{namespace}_queue_waiting",
            "gauge",
            "Lease queue entries currently waiting.",
            [({}, float(queue_waiting))],
        )
        add(
            f"{namespace}_workflow_executions",
            "gauge",
            "Workflow executions by status.",
            [({"status": status}, float(count)) for status, count in workflow_rows],
        )
        add(
            f"{namespace}_commands_total",
            "counter",
            "Commands recorded since this database was created.",
            [({}, float(command_total))],
        )
        add(
            f"{namespace}_commands_failed_total",
            "counter",
            "Commands that failed or did not exit zero.",
            [({}, float(command_failed))],
        )
        add(
            f"{namespace}_open_alerts",
            "gauge",
            "Unacknowledged metric alerts.",
            [({}, float(open_alerts))],
        )
        add(
            f"{namespace}_command_duration_seconds",
            "summary",
            "Command duration percentiles over the last hour.",
            [
                ({"quantile": "0.5"}, _percentile(durations, 50) / 1000),
                ({"quantile": "0.9"}, _percentile(durations, 90) / 1000),
                ({"quantile": "0.95"}, _percentile(durations, 95) / 1000),
                ({"quantile": "0.99"}, _percentile(durations, 99) / 1000),
            ],
        )
        lines.append(
            f"{namespace}_command_duration_seconds_sum "
            f"{round(sum(float(value or 0) for value in durations) / 1000, 6)}"
        )
        lines.append(f"{namespace}_command_duration_seconds_count {len(durations)}")
        histogram_values = [value / 1000 for value in durations]
        histogram_base = f"{namespace}_command_latency_seconds"
        lines.append(f"# HELP {histogram_base} Cumulative command duration buckets over the last hour.")
        lines.append(f"# TYPE {histogram_base} histogram")
        for bound, count in zip(
            LATENCY_BUCKETS_MS,
            [sum(1 for value in durations if value <= bound) for bound in LATENCY_BUCKETS_MS],
            strict=False,
        ):
            lines.append(f'{histogram_base}_bucket{{le="{bound / 1000}"}} {float(count)}')
        lines.append(f'{histogram_base}_bucket{{le="+Inf"}} {float(len(histogram_values))}')
        lines.append(f"{histogram_base}_sum {round(sum(histogram_values), 6)}")
        lines.append(f"{histogram_base}_count {len(histogram_values)}")
        for metric in ("cpu_percent", "mem_percent", "disk_percent", "load_1"):
            key = {"cpu_percent": "cpu", "mem_percent": "mem", "disk_percent": "disk", "load_1": "load1"}[metric]
            add(
                f"{namespace}_server_{metric}",
                "gauge",
                f"Latest sampled {metric} per server.",
                [({"server": item["server"]}, float(item[key])) for item in metrics],
            )
        add(
            f"{namespace}_slo_attainment_ratio",
            "gauge",
            "SLO attainment as a ratio between 0 and 1.",
            [({"name": row["name"], "kind": row["kind"]}, row["attainment"] / 100) for row in slo_rows],
        )
        add(
            f"{namespace}_slo_budget_remaining_ratio",
            "gauge",
            "Remaining error budget as a ratio between 0 and 1.",
            [({"name": row["name"], "kind": row["kind"]}, row["budget_remaining"] / 100) for row in slo_rows],
        )
        lines.append("")
        return "\n".join(lines)

    # ------------------------------------------------------------------
    # OBS-03: per-server log tail
    # ------------------------------------------------------------------
    def tail_logs(
        self,
        *,
        published_server_id: str,
        source: str = "journal",
        lines: int = 200,
        unit: str | None = None,
        path: str | None = None,
        container: str | None = None,
        grep: str | None = None,
        actor: str = "operator",
    ) -> dict[str, Any]:
        if self.commands is None or self.published is None:
            raise ValidationError("Log tail is not available")
        maximum = int(self.settings.get("log_tail_max_lines", 500))
        count = max(1, min(int(lines or 200), maximum))
        server = self.published.get(published_server_id)
        command = self._tail_command(
            source=source, lines=count, unit=unit, path=path, container=container, grep=grep
        )
        result = self.commands.execute_operator(
            connection_id=server["connection_id"],
            command=command,
            timeout_sec=30,
            actor_name=actor,
        )
        text = result.get("stdout") or ""
        output_lines = text.splitlines()
        return {
            "published_server_id": published_server_id,
            "alias": server.get("alias"),
            "source": source,
            "command": command,
            "count": len(output_lines),
            "lines": output_lines,
            "stderr": (result.get("stderr") or "")[:4000],
            "status": result.get("status"),
            "exit_code": result.get("exit_code"),
            "truncated": bool(result.get("truncated")),
            "collected_at": _iso(datetime.now(UTC)),
        }

    @staticmethod
    def _tail_command(
        *,
        source: str,
        lines: int,
        unit: str | None,
        path: str | None,
        container: str | None,
        grep: str | None,
    ) -> str:
        import re
        import shlex

        source = (source or "journal").lower()
        if source == "file":
            if not path:
                raise ValidationError("path is required for file log tail")
            command = f"tail -n {int(lines)} -- {shlex.quote(path)}"
        elif source == "docker":
            if not container:
                raise ValidationError("container is required for docker log tail")
            safe_container = re.sub(r"[^A-Za-z0-9_.-]", "", container)
            if not safe_container:
                raise ValidationError("container name is invalid")
            command = f"docker logs --tail {int(lines)} {safe_container} 2>&1"
        else:
            if unit and not re.match(r"^[A-Za-z0-9@._:+-]+$", unit):
                raise ValidationError("unit name is invalid")
            command = f"journalctl -n {int(lines)} --no-pager -o short-iso"
            if unit:
                command += f" -u {unit}"
        if grep:
            command += f" | grep -i -- {shlex.quote(grep[:200])}"
        return command

    # ------------------------------------------------------------------
    # OBS-05: alert delivery
    # ------------------------------------------------------------------
    def _channel_public(self, entry: dict[str, Any]) -> dict[str, Any]:
        return {
            "kind": str(entry.get("kind") or "webhook"),
            "target": str(entry.get("target") or ""),
            "enabled": bool(entry.get("enabled", True)),
        }

    def dispatch_alert(
        self,
        *,
        message: str,
        channels: list[dict[str, Any]],
        alert_id: str | None = None,
        rule_id: str | None = None,
        severity: str = "warning",
        detail: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        deliveries = []
        for raw in channels or []:
            if not isinstance(raw, dict):
                continue
            channel = self._channel_public(raw)
            if not channel["enabled"]:
                continue
            status = "SENT"
            error: str | None = None
            started = time.perf_counter()
            try:
                self._send_channel(
                    kind=channel["kind"],
                    target=channel["target"],
                    message=message,
                    severity=severity,
                    detail=detail or {},
                )
            except Exception as exc:
                status = "FAILED"
                error = str(exc)[:1000]
            delivery = {
                "alert_id": alert_id,
                "rule_id": rule_id,
                "channel": channel["kind"],
                "target": channel["target"][:500] if channel["target"] else None,
                "status": status,
                "error": error,
                "detail": {
                    "severity": severity,
                    "elapsed_ms": round((time.perf_counter() - started) * 1000, 2),
                    **(detail or {}),
                },
            }
            try:
                with session_scope() as db:
                    row = AlertDelivery(**delivery)
                    db.add(row)
                    db.flush()
                    delivery["id"] = row.id
                    delivery["created_at"] = _iso(row.created_at)
            except Exception:
                delivery["id"] = None
                delivery["created_at"] = _iso(datetime.now(UTC))
            deliveries.append(delivery)
        return deliveries

    def _send_channel(
        self,
        *,
        kind: str,
        target: str,
        message: str,
        severity: str,
        detail: dict[str, Any],
    ) -> None:
        timeout = float(self.settings.get("alert_delivery_timeout_sec", 15))
        if kind == "email":
            self._send_email(target=target, subject=f"ServerMind {severity} alert", body=message)
            return
        if not target:
            raise ValueError(f"{kind} channel requires a target URL")
        if kind == "slack":
            payload: dict[str, Any] = {"text": message}
        elif kind == "discord":
            payload = {"content": message}
        elif kind == "teams":
            payload = {
                "type": "message",
                "attachments": [
                    {
                        "contentType": "application/vnd.microsoft.card.adaptive",
                        "content": {
                            "$schema": "http://adaptivecards.io/schemas/adaptive-card.json",
                            "type": "AdaptiveCard",
                            "version": "1.4",
                            "body": [{"type": "TextBlock", "text": message, "wrap": True}],
                        },
                    }
                ],
            }
        else:
            payload = {"text": message, "severity": severity, "detail": detail}
        with httpx.Client(timeout=timeout) as client:
            response = client.post(target, json=payload)
        if response.status_code >= 300:
            raise RuntimeError(f"{kind} endpoint returned {response.status_code}")

    def _send_email(self, *, target: str, subject: str, body: str) -> None:
        host = str(self.settings.get("workflow_smtp_host", ""))
        if not host:
            raise ValueError("workflow_smtp_host is not configured")
        port = int(self.settings.get("workflow_smtp_port", 587))
        sender = str(self.settings.get("workflow_smtp_from", "servermind@localhost"))
        username = str(self.settings.get("workflow_smtp_user", ""))
        password = ""
        secret_name = str(self.settings.get("workflow_smtp_password_secret", ""))
        if secret_name and self.secret_resolver is not None:
            password = self.secret_resolver(secret_name) or ""
        message = EmailMessage()
        message["From"] = sender
        message["To"] = target
        message["Subject"] = subject
        message.set_content(body)
        with smtplib.SMTP(host, port, timeout=20) as smtp:
            if bool(self.settings.get("workflow_smtp_tls", True)):
                smtp.starttls()
            if username:
                smtp.login(username, password)
            smtp.send_message(message)

    def test_channel(self, channel: dict[str, Any], *, message: str | None = None) -> dict[str, Any]:
        deliveries = self.dispatch_alert(
            message=message or "ServerMind test notification: alert delivery is working.",
            channels=[channel],
            severity="info",
            detail={"test": True},
        )
        return deliveries[0] if deliveries else {"status": "SKIPPED", "channel": channel.get("kind")}

    def list_deliveries(self, *, limit: int = 100, status: str | None = None) -> list[dict[str, Any]]:
        with session_scope() as db:
            query = db.query(AlertDelivery)
            if status:
                query = query.filter(AlertDelivery.status == status.upper())
            rows = query.order_by(AlertDelivery.created_at.desc()).limit(max(1, min(limit, 1000))).all()
            return [
                {
                    "id": row.id,
                    "alert_id": row.alert_id,
                    "rule_id": row.rule_id,
                    "channel": row.channel,
                    "target": row.target,
                    "status": row.status,
                    "error": row.error,
                    "detail": dict(row.detail or {}),
                    "created_at": _iso(row.created_at),
                }
                for row in rows
            ]

    # ------------------------------------------------------------------
    # OBS-06: SLOs
    # ------------------------------------------------------------------
    def _slo_public(self, row: ServiceObjective) -> dict[str, Any]:
        return {
            "id": row.id,
            "name": row.name,
            "description": row.description,
            "kind": row.kind,
            "target": row.target,
            "threshold_ms": row.threshold_ms,
            "threshold_sec": row.threshold_sec,
            "window_days": row.window_days,
            "scope": dict(row.scope or {}),
            "enabled": row.enabled,
            "created_at": _iso(row.created_at),
            "updated_at": _iso(row.updated_at),
        }

    def list_slos(self, *, evaluate: bool = True) -> list[dict[str, Any]]:
        with session_scope() as db:
            rows = db.query(ServiceObjective).order_by(ServiceObjective.name).all()
            return [
                {**self._slo_public(row), **({"status": self.evaluate_slo(row, db=db)} if evaluate else {})}
                for row in rows
            ]

    def create_slo(self, data: dict[str, Any], *, actor: str = "operator") -> dict[str, Any]:
        name = str(data.get("name") or "").strip()
        if not name:
            raise ValidationError("name is required")
        kind = str(data.get("kind") or "success_rate").lower()
        if kind not in SLO_KINDS:
            raise ValidationError(f"kind must be one of: {', '.join(sorted(SLO_KINDS))}")
        target = float(data.get("target", 99.0))
        if not 0 < target <= 100:
            raise ValidationError("target must be between 0 and 100")
        with session_scope() as db:
            if db.query(ServiceObjective).filter(func.lower(ServiceObjective.name) == name.lower()).first():
                raise ConflictError(f"An SLO named '{name}' already exists")
            row = ServiceObjective(
                name=name[:120],
                description=data.get("description"),
                kind=kind,
                target=target,
                threshold_ms=max(1, int(data.get("threshold_ms", 2000))),
                threshold_sec=max(1, int(data.get("threshold_sec", 300))),
                window_days=max(1, min(int(data.get("window_days", 30)), 365)),
                scope=data.get("scope") if isinstance(data.get("scope"), dict) else {},
                enabled=bool(data.get("enabled", True)),
            )
            db.add(row)
            db.flush()
            return self._slo_public(row)

    def update_slo(self, slo_id: str, data: dict[str, Any], *, actor: str = "operator") -> dict[str, Any]:
        with session_scope() as db:
            row = db.get(ServiceObjective, slo_id)
            if row is None:
                raise NotFoundError("SLO not found")
            if data.get("name"):
                row.name = str(data["name"])[:120]
            if "description" in data:
                row.description = data["description"]
            if "kind" in data:
                kind = str(data["kind"]).lower()
                if kind not in SLO_KINDS:
                    raise ValidationError(f"kind must be one of: {', '.join(sorted(SLO_KINDS))}")
                row.kind = kind
            if "target" in data:
                row.target = float(data["target"])
            if "threshold_ms" in data:
                row.threshold_ms = max(1, int(data["threshold_ms"]))
            if "threshold_sec" in data:
                row.threshold_sec = max(1, int(data["threshold_sec"]))
            if "window_days" in data:
                row.window_days = max(1, min(int(data["window_days"]), 365))
            if "scope" in data and isinstance(data["scope"], dict):
                row.scope = data["scope"]
            if "enabled" in data:
                row.enabled = bool(data["enabled"])
            db.flush()
            return self._slo_public(row)

    def delete_slo(self, slo_id: str) -> None:
        with session_scope() as db:
            row = db.get(ServiceObjective, slo_id)
            if row is None:
                raise NotFoundError("SLO not found")
            db.delete(row)

    def evaluate_slo(
        self, row: ServiceObjective, *, db: Any | None = None
    ) -> dict[str, Any]:
        if db is not None:
            return self._evaluate_slo(row, db)
        with session_scope() as session:
            return self._evaluate_slo(row, session)

    def _evaluate_slo(self, row: ServiceObjective, db: Any) -> dict[str, Any]:
        now = datetime.now(UTC)
        since = now - timedelta(days=max(1, row.window_days))
        scope = dict(row.scope or {})
        good = 0
        total = 0
        extra: dict[str, Any] = {}
        if row.kind in {"success_rate", "latency"}:
            query = db.query(CommandRecord).filter(CommandRecord.created_at >= since)
            if scope.get("published_server_id"):
                query = query.filter(CommandRecord.published_server_id == scope["published_server_id"])
            if scope.get("agent_id"):
                query = query.filter(CommandRecord.agent_id == scope["agent_id"])
            if scope.get("mode"):
                query = query.filter(CommandRecord.mode == scope["mode"])
            rows = query.all()
            total = len(rows)
            if row.kind == "success_rate":
                good = sum(
                    1
                    for item in rows
                    if item.status == "COMPLETED" and item.exit_code in (0, None)
                )
            else:
                good = sum(1 for item in rows if float(item.duration_ms or 0) <= row.threshold_ms)
                durations = [float(item.duration_ms or 0) for item in rows]
                extra["p50_ms"] = _percentile(durations, 50)
                extra["p95_ms"] = _percentile(durations, 95)
                extra["threshold_ms"] = row.threshold_ms
        elif row.kind == "queue_wait":
            query = db.query(LeaseQueue).filter(LeaseQueue.granted_at.isnot(None)).filter(
                LeaseQueue.granted_at >= since
            )
            if scope.get("published_server_id"):
                query = query.filter(LeaseQueue.published_server_id == scope["published_server_id"])
            rows = query.all()
            total = len(rows)
            waits = [
                max(0.0, ((_aware(item.granted_at) or now) - (_aware(item.created_at) or now)).total_seconds())
                for item in rows
            ]
            good = sum(1 for value in waits if value <= row.threshold_sec)
            extra["p95_wait_sec"] = _percentile(waits, 95)
            extra["threshold_sec"] = row.threshold_sec
        elif row.kind == "workflow_success":
            query = db.query(WorkflowExecution).filter(WorkflowExecution.started_at >= since)
            if scope.get("workflow_id"):
                query = query.filter(WorkflowExecution.workflow_id == scope["workflow_id"])
            rows = query.all()
            total = len(rows)
            good = sum(1 for item in rows if item.status in {"COMPLETED", "SUCCESS"})
        attainment = round((good / total) * 100, 3) if total else 100.0
        budget_total = max(0.001, 100.0 - row.target)
        bad = total - good
        allowed = total * budget_total / 100.0
        consumed = min(100.0, (bad / allowed) * 100) if allowed else (100.0 if bad else 0.0)
        remaining = max(0.0, 100.0 - consumed)
        if not total:
            status = "no_data"
        elif remaining <= 0:
            status = "exhausted"
        elif remaining <= 20:
            status = "at_risk"
        elif attainment < row.target:
            status = "breach"
        else:
            status = "healthy"
        trend = self._slo_trend(row, db, now, since)
        return {
            "attainment": attainment,
            "target": row.target,
            "status": status,
            "total": total,
            "good": good,
            "bad": bad,
            "error_budget_total": round(budget_total, 3),
            "budget_consumed": round(consumed, 2),
            "budget_remaining": round(remaining, 2),
            "burn_rate": round(consumed / max(1.0, 100.0), 3),
            "trend": trend,
            "since": _iso(since),
            "generated_at": _iso(now),
            **extra,
        }

    def _slo_trend(
        self, row: ServiceObjective, db: Any, now: datetime, since: datetime
    ) -> list[dict[str, Any]]:
        buckets = 7
        span = (now - since) / buckets
        points: list[dict[str, Any]] = []
        for index in range(buckets):
            start = since + span * index
            end = since + span * (index + 1)
            good = 0
            total = 0
            if row.kind in {"success_rate", "latency"}:
                query = (
                    db.query(CommandRecord)
                    .filter(CommandRecord.created_at >= start, CommandRecord.created_at < end)
                )
                if row.kind == "success_rate":
                    rows = query.all()
                    total = len(rows)
                    good = sum(
                        1
                        for item in rows
                        if item.status == "COMPLETED" and item.exit_code in (0, None)
                    )
                else:
                    rows = query.all()
                    total = len(rows)
                    good = sum(
                        1 for item in rows if float(item.duration_ms or 0) <= row.threshold_ms
                    )
            elif row.kind == "queue_wait":
                rows = (
                    db.query(LeaseQueue)
                    .filter(LeaseQueue.granted_at >= start, LeaseQueue.granted_at < end)
                    .all()
                )
                total = len(rows)
                good = sum(
                    1
                    for item in rows
                    if ((_aware(item.granted_at) or end) - (_aware(item.created_at) or start)).total_seconds()
                    <= row.threshold_sec
                )
            elif row.kind == "workflow_success":
                rows = (
                    db.query(WorkflowExecution)
                    .filter(WorkflowExecution.started_at >= start, WorkflowExecution.started_at < end)
                    .all()
                )
                total = len(rows)
                good = sum(1 for item in rows if item.status in {"COMPLETED", "SUCCESS"})
            points.append(
                {
                    "bucket": _iso(start),
                    "attainment": round((good / total) * 100, 2) if total else 100.0,
                    "total": total,
                }
            )
        return points

    # ------------------------------------------------------------------
    # OBS-07: anomaly detection
    # ------------------------------------------------------------------
    def anomalies(
        self, *, sigma: float | None = None, limit: int = 100
    ) -> dict[str, Any]:
        threshold = float(sigma if sigma is not None else self.settings.get("anomaly_sigma_threshold", 3.0))
        minimum = int(self.settings.get("anomaly_min_samples", 8))
        since = datetime.now(UTC) - timedelta(days=7)
        items: list[dict[str, Any]] = []
        with session_scope() as db:
            servers = db.query(PublishedServer).all()
            alias = {server.id: server.alias for server in servers}
            for server in servers:
                rows = (
                    db.query(ServerMetric)
                    .filter(
                        ServerMetric.published_server_id == server.id,
                        ServerMetric.ts >= since,
                    )
                    .order_by(ServerMetric.ts.asc())
                    .all()
                )
                if len(rows) < minimum:
                    continue
                for metric in ("cpu_percent", "mem_percent", "disk_percent", "load_1"):
                    values = [float(getattr(row, metric, 0) or 0) for row in rows]
                    mean = statistics.fmean(values)
                    deviation = statistics.pstdev(values)
                    if deviation <= 0:
                        continue
                    observed = values[-1]
                    zscore = (observed - mean) / deviation
                    if abs(zscore) >= threshold:
                        items.append(
                            {
                                "kind": "server_metric",
                                "published_server_id": server.id,
                                "alias": alias.get(server.id, server.alias),
                                "metric": metric,
                                "observed": round(observed, 3),
                                "baseline": round(mean, 3),
                                "deviation": round(deviation, 3),
                                "zscore": round(zscore, 3),
                                "direction": "spike" if zscore > 0 else "drop",
                                "severity": "critical" if abs(zscore) >= threshold + 2 else "warning",
                                "samples": len(values),
                                "observed_at": _iso(rows[-1].ts),
                            }
                        )
            # Command latency drift: last hour against the trailing week.
            hour_ago = datetime.now(UTC) - timedelta(hours=1)
            recent = (
                db.query(CommandRecord)
                .filter(CommandRecord.created_at >= hour_ago)
                .all()
            )
            baseline_rows = (
                db.query(CommandRecord)
                .filter(CommandRecord.created_at >= since, CommandRecord.created_at < hour_ago)
                .all()
            )
            baseline = [float(row.duration_ms or 0) for row in baseline_rows]
            if len(baseline) >= minimum and recent:
                baseline_p95 = _percentile(baseline, 95)
                recent_p95 = _percentile([float(row.duration_ms or 0) for row in recent], 95)
                mean = statistics.fmean(baseline)
                deviation = statistics.pstdev(baseline)
                if deviation > 0:
                    zscore = (recent_p95 - mean) / deviation
                    if zscore >= threshold:
                        items.append(
                            {
                                "kind": "command_latency",
                                "metric": "p95_ms",
                                "observed": round(recent_p95, 3),
                                "baseline": round(baseline_p95, 3),
                                "deviation": round(deviation, 3),
                                "zscore": round(zscore, 3),
                                "direction": "spike",
                                "severity": "critical" if zscore >= threshold + 2 else "warning",
                                "samples": len(recent),
                                "observed_at": _iso(hour_ago),
                            }
                        )
        items.sort(key=lambda item: abs(item["zscore"]), reverse=True)
        return {
            "items": items[: max(1, min(limit, 500))],
            "sigma": threshold,
            "min_samples": minimum,
            "generated_at": _iso(datetime.now(UTC)),
        }

    # ------------------------------------------------------------------
    # OBS-08: cost and resource attribution
    # ------------------------------------------------------------------
    def cost(self, *, days: int = 30) -> dict[str, Any]:
        since = datetime.now(UTC) - timedelta(days=max(1, min(days, 365)))
        rate = float(self.settings.get("cost_rate_per_minute", 0.01))
        workflow_rate = float(self.settings.get("cost_workflow_run", 0.0))
        currency = str(self.settings.get("cost_currency", "USD"))
        with session_scope() as db:
            commands = (
                db.query(CommandRecord)
                .filter(CommandRecord.created_at >= since)
                .all()
            )
            leases = db.query(Lease).filter(Lease.issued_at >= since).all()
            executions = (
                db.query(WorkflowExecution)
                .filter(WorkflowExecution.started_at >= since)
                .all()
            )
            agents = {row.id: row.name for row in db.query(Agent).all()}
            workflows = {row.id: row.name for row in db.query(Workflow).all()}
            servers = {row.id: row.alias for row in db.query(PublishedServer).all()}

        def empty(name: str) -> dict[str, Any]:
            return {
                "name": name,
                "commands": 0,
                "duration_ms": 0,
                "duration_minutes": 0.0,
                "output_bytes": 0,
                "leases": 0,
                "workflow_runs": 0,
                "estimated_cost": 0.0,
            }

        by_agent: dict[str, dict[str, Any]] = {}
        by_server: dict[str, dict[str, Any]] = {}
        for row in commands:
            agent_key = row.agent_id or "operator"
            agent = by_agent.setdefault(agent_key, empty(agents.get(agent_key, "operator")))
            agent["commands"] += 1
            agent["duration_ms"] += int(row.duration_ms or 0)
            agent["output_bytes"] += int(row.stdout_bytes or 0) + int(row.stderr_bytes or 0)
            server_key = row.published_server_id or "unassigned"
            server = by_server.setdefault(server_key, empty(servers.get(server_key, "unassigned")))
            server["commands"] += 1
            server["duration_ms"] += int(row.duration_ms or 0)
            server["output_bytes"] += int(row.stdout_bytes or 0) + int(row.stderr_bytes or 0)
        for row in leases:
            agent = by_agent.setdefault(row.agent_id, empty(agents.get(row.agent_id, "unknown")))
            agent["leases"] += 1
            server = by_server.setdefault(
                row.published_server_id,
                empty(servers.get(row.published_server_id, "unknown")),
            )
            server["leases"] += 1
        by_workflow: dict[str, dict[str, Any]] = {}
        for row in executions:
            workflow = by_workflow.setdefault(
                row.workflow_id, empty(workflows.get(row.workflow_id, "workflow"))
            )
            workflow["workflow_runs"] += 1
            if row.workflow_id not in workflows:
                workflow["name"] = row.workflow_id
            if row.started_at and row.completed_at:
                started = _aware(row.started_at)
                completed = _aware(row.completed_at)
                if started and completed:
                    workflow["duration_ms"] += int((completed - started).total_seconds() * 1000)
        for entry in [*by_agent.values(), *by_server.values(), *by_workflow.values()]:
            entry["duration_minutes"] = round(entry["duration_ms"] / 60000, 3)
            entry["estimated_cost"] = round(
                entry["duration_minutes"] * rate + entry["workflow_runs"] * workflow_rate, 4
            )
        total_cost = round(sum(entry["estimated_cost"] for entry in by_agent.values()), 4)
        return {
            "currency": currency,
            "rate_per_minute": rate,
            "workflow_run_rate": workflow_rate,
            "window_days": days,
            "since": _iso(since),
            "total_estimated_cost": total_cost,
            "agents": sorted(by_agent.values(), key=lambda item: item["estimated_cost"], reverse=True),
            "servers": sorted(by_server.values(), key=lambda item: item["estimated_cost"], reverse=True),
            "workflows": sorted(by_workflow.values(), key=lambda item: item["estimated_cost"], reverse=True),
            "generated_at": _iso(datetime.now(UTC)),
        }

    # ------------------------------------------------------------------
    # OBS-09: latency
    # ------------------------------------------------------------------
    def latency(self, *, hours: int = 24) -> dict[str, Any]:
        since = datetime.now(UTC) - timedelta(hours=max(1, min(hours, 720)))
        with session_scope() as db:
            rows = (
                db.query(CommandRecord)
                .filter(CommandRecord.created_at >= since)
                .order_by(CommandRecord.created_at.asc())
                .limit(MAX_EXPORT_ROWS)
                .all()
            )
            agents = {
                row.id: row.name
                for row in db.query(Agent).all()
            }
            servers = {row.id: row.alias for row in db.query(PublishedServer).all()}
        values = [float(row.duration_ms or 0) for row in rows]
        by_agent: dict[str, list[float]] = {}
        by_server: dict[str, list[float]] = {}
        for row in rows:
            key = row.agent_id or "operator"
            by_agent.setdefault(key, []).append(float(row.duration_ms or 0))
            if row.published_server_id:
                by_server.setdefault(row.published_server_id, []).append(float(row.duration_ms or 0))
        hourly: dict[str, list[float]] = {}
        for row in rows:
            bucket = (row.created_at or datetime.now(UTC)).strftime("%Y-%m-%dT%H:00")
            hourly.setdefault(bucket, []).append(float(row.duration_ms or 0))
        return {
            "window_hours": hours,
            "since": _iso(since),
            "overall": _summarize(values),
            "by_agent": [
                {
                    "agent_id": key,
                    "agent_name": agents.get(key, key),
                    **_summarize(group),
                }
                for key, group in sorted(by_agent.items(), key=lambda item: len(item[1]), reverse=True)
            ],
            "by_server": [
                {
                    "published_server_id": key,
                    "alias": servers.get(key, key),
                    **_summarize(group),
                }
                for key, group in sorted(by_server.items(), key=lambda item: len(item[1]), reverse=True)
            ],
            "hourly": [
                {"bucket": bucket, "p95_ms": _percentile(group, 95), "count": len(group)}
                for bucket, group in sorted(hourly.items())
            ],
            "generated_at": _iso(datetime.now(UTC)),
        }

    # ------------------------------------------------------------------
    # OBS-10: lease contention
    # ------------------------------------------------------------------
    def contention(self, *, days: int = 30) -> dict[str, Any]:
        since = datetime.now(UTC) - timedelta(days=max(1, min(days, 365)))
        with session_scope() as db:
            queue_rows = (
                db.query(LeaseQueue).filter(LeaseQueue.created_at >= since).all()
            )
            lease_rows = db.query(Lease).filter(Lease.issued_at >= since).all()
            servers = {row.id: row.alias for row in db.query(PublishedServer).all()}

        waits = [
            max(0.0, ((_aware(row.granted_at) or datetime.now(UTC)) - (_aware(row.created_at) or datetime.now(UTC))).total_seconds())
            for row in queue_rows
            if row.granted_at is not None
        ]
        waiting = sum(1 for row in queue_rows if row.status == "WAITING")
        granted = sum(1 for row in queue_rows if row.status == "GRANTED")
        cancelled = sum(1 for row in queue_rows if row.status == "CANCELLED")
        expired = sum(1 for row in queue_rows if row.status == "EXPIRED")
        preemptions = sum(1 for row in lease_rows if row.preempted_by)
        break_glass = sum(1 for row in lease_rows if row.is_break_glass)
        shared = sum(1 for row in lease_rows if row.mode == "SHARED_READ")
        held_seconds = 0.0
        for row in lease_rows:
            issued = _aware(row.issued_at)
            ended = _aware(row.released_at) or _aware(row.expires_at) or datetime.now(UTC)
            if issued:
                held_seconds += max(0.0, (ended - issued).total_seconds())
        per_server: dict[str, dict[str, Any]] = {}
        for row in queue_rows:
            key = row.published_server_id or row.pool_id or "pool"
            entry = per_server.setdefault(
                key,
                {
                    "published_server_id": row.published_server_id,
                    "alias": servers.get(row.published_server_id or "", "pool"),
                    "requests": 0,
                    "granted": 0,
                    "wait_seconds": [],
                    "preemptions": 0,
                },
            )
            entry["requests"] += 1
            if row.granted_at is not None:
                entry["granted"] += 1
                entry["wait_seconds"].append(
                    max(0.0, ((_aware(row.granted_at) or datetime.now(UTC)) - (_aware(row.created_at) or datetime.now(UTC))).total_seconds())
                )
        for row in lease_rows:
            if not row.preempted_by:
                continue
            entry = per_server.setdefault(
                row.published_server_id,
                {
                    "published_server_id": row.published_server_id,
                    "alias": servers.get(row.published_server_id, "unknown"),
                    "requests": 0,
                    "granted": 0,
                    "wait_seconds": [],
                    "preemptions": 0,
                },
            )
            entry["preemptions"] += 1
        server_rows = []
        for entry in per_server.values():
            waits_for_server = entry.pop("wait_seconds")
            server_rows.append(
                {
                    **entry,
                    "avg_wait_sec": round(statistics.fmean(waits_for_server), 3) if waits_for_server else 0.0,
                    "p95_wait_sec": _percentile(waits_for_server, 95),
                }
            )
        server_rows.sort(key=lambda item: (item["preemptions"], item["requests"]), reverse=True)
        return {
            "window_days": days,
            "since": _iso(since),
            "queue": {
                "requests": len(queue_rows),
                "waiting": waiting,
                "granted": granted,
                "cancelled": cancelled,
                "expired": expired,
                "avg_wait_sec": round(statistics.fmean(waits), 3) if waits else 0.0,
                "p95_wait_sec": _percentile(waits, 95),
                "max_wait_sec": round(max(waits), 3) if waits else 0.0,
            },
            "leases": {
                "total": len(lease_rows),
                "preemptions": preemptions,
                "break_glass": break_glass,
                "shared_read": shared,
                "held_hours": round(held_seconds / 3600, 3),
            },
            "servers": server_rows,
            "generated_at": _iso(datetime.now(UTC)),
        }

    # ------------------------------------------------------------------
    # OBS-12: saved searches
    # ------------------------------------------------------------------
    def _search_public(self, row: SavedSearch) -> dict[str, Any]:
        return {
            "id": row.id,
            "name": row.name,
            "kind": row.kind,
            "query": dict(row.query or {}),
            "pinned": row.pinned,
            "owner": row.owner,
            "last_used_at": _iso(row.last_used_at),
            "created_at": _iso(row.created_at),
            "updated_at": _iso(row.updated_at),
        }

    def list_saved_searches(self) -> list[dict[str, Any]]:
        with session_scope() as db:
            rows = (
                db.query(SavedSearch)
                .order_by(SavedSearch.pinned.desc(), SavedSearch.updated_at.desc())
                .all()
            )
            return [self._search_public(row) for row in rows]

    def create_saved_search(self, data: dict[str, Any], *, owner: str = "operator") -> dict[str, Any]:
        name = str(data.get("name") or "").strip()
        if not name:
            raise ValidationError("name is required")
        kind = str(data.get("kind") or "audit").lower()
        with session_scope() as db:
            row = SavedSearch(
                name=name[:120],
                kind=kind[:24],
                query=data.get("query") if isinstance(data.get("query"), dict) else {},
                pinned=bool(data.get("pinned", False)),
                owner=str(data.get("owner") or owner)[:120],
            )
            db.add(row)
            db.flush()
            return self._search_public(row)

    def update_saved_search(
        self, search_id: str, data: dict[str, Any], *, actor: str = "operator"
    ) -> dict[str, Any]:
        with session_scope() as db:
            row = db.get(SavedSearch, search_id)
            if row is None:
                raise NotFoundError("Saved search not found")
            if data.get("name"):
                row.name = str(data["name"])[:120]
            if data.get("kind"):
                row.kind = str(data["kind"])[:24]
            if isinstance(data.get("query"), dict):
                row.query = data["query"]
            if "pinned" in data:
                row.pinned = bool(data["pinned"])
            db.flush()
            return self._search_public(row)

    def delete_saved_search(self, search_id: str) -> None:
        with session_scope() as db:
            row = db.get(SavedSearch, search_id)
            if row is None:
                raise NotFoundError("Saved search not found")
            db.delete(row)

    def run_saved_search(self, search_id: str) -> dict[str, Any]:
        with session_scope() as db:
            row = db.get(SavedSearch, search_id)
            if row is None:
                raise NotFoundError("Saved search not found")
            row.last_used_at = datetime.now(UTC)
            query = dict(row.query or {})
            kind = row.kind
            name = row.name
        if kind == "traces":
            return {"kind": kind, "name": name, "items": self.list_traces(
                component=query.get("component"),
                status=query.get("status"),
                agent_id=query.get("agent_id"),
                limit=int(query.get("limit", 50)),
            )}
        if kind == "timeline":
            return {"kind": kind, "name": name, **self.timeline(
                published_server_id=query.get("published_server_id"),
                profile_id=query.get("profile_id"),
                correlation_id=query.get("correlation_id"),
                limit=int(query.get("limit", 200)),
            )}
        if kind == "correlation":
            return {"kind": kind, "name": name, **self.correlation(str(query.get("correlation_id") or ""))}
        with session_scope() as db:
            audit_query = db.query(AuditEvent)
            if query.get("category"):
                audit_query = audit_query.filter(AuditEvent.category == str(query["category"]).upper())
            if query.get("level"):
                audit_query = audit_query.filter(AuditEvent.level == str(query["level"]).upper())
            if query.get("search"):
                pattern = f"%{query['search']}%"
                audit_query = audit_query.filter(
                    AuditEvent.message.ilike(pattern) | AuditEvent.action.ilike(pattern)
                )
            if query.get("agent_id"):
                audit_query = audit_query.filter(AuditEvent.agent_id == query["agent_id"])
            rows = (
                audit_query.order_by(AuditEvent.ts.desc())
                .limit(int(query.get("limit", 200)))
                .all()
            )
            items = [
                {
                    "id": item.id,
                    "seq": item.seq,
                    "timestamp": _iso(item.ts),
                    "category": item.category,
                    "level": item.level,
                    "actor_name": item.actor_name or item.actor_type,
                    "action": item.action,
                    "message": item.message,
                    "correlation_id": item.correlation_id,
                }
                for item in rows
            ]
        return {"kind": kind, "name": name, "items": items}

    # ------------------------------------------------------------------
    # OBS-13: recording playback
    # ------------------------------------------------------------------
    def playback(self, recording_id: str) -> dict[str, Any]:
        if self.fleet is None:
            raise ValidationError("Session recordings are not available")
        recording = self.fleet.get_recording(recording_id)
        entries = list(recording.get("entries") or [])
        base: datetime | None = None
        events = []
        for index, entry in enumerate(entries):
            at = entry.get("at")
            try:
                stamp = datetime.fromisoformat(str(at))
            except (TypeError, ValueError):
                stamp = datetime.now(UTC)
            if stamp.tzinfo is None:
                stamp = stamp.replace(tzinfo=UTC)
            base = base or stamp
            events.append(
                {
                    "index": index,
                    "offset_ms": round((stamp - base).total_seconds() * 1000, 3),
                    "at": _iso(stamp),
                    "command": entry.get("command"),
                    "status": entry.get("status"),
                    "exit_code": entry.get("exit_code"),
                    "duration_ms": entry.get("duration_ms"),
                    "stdout": entry.get("stdout"),
                    "stderr": entry.get("stderr"),
                    "truncated": entry.get("truncated", False),
                }
            )
        duration = events[-1]["offset_ms"] if events else 0
        asciicast_lines = [
            json.dumps(
                {
                    "version": 2,
                    "width": 120,
                    "height": 32,
                    "timestamp": int((base or datetime.now(UTC)).timestamp()),
                    "env": {"TERM": "xterm-256color", "SHELL": "/bin/bash"},
                }
            )
        ]
        for event in events:
            output = f"$ {event['command']}\n"
            if event.get("stdout"):
                output += str(event["stdout"]).rstrip() + "\n"
            if event.get("stderr"):
                output += str(event["stderr"]).rstrip() + "\n"
            asciicast_lines.append(
                json.dumps([round(event["offset_ms"] / 1000, 3), "o", output])
            )
        return {
            "recording": {key: value for key, value in recording.items() if key != "entries"},
            "events": events,
            "duration_ms": duration,
            "asciicast": "\n".join(asciicast_lines) + "\n",
        }

    # ------------------------------------------------------------------
    # OBS-14: audit integrity surface
    # ------------------------------------------------------------------
    def audit_integrity(self, *, limit: int | None = None) -> dict[str, Any]:
        if self.audit is None:
            raise ValidationError("Audit service is not available")
        return self.audit.verify_chain(limit=limit)

    def anchor_audit(self, *, actor: str = "operator", note: str | None = None) -> dict[str, Any]:
        if self.audit is None:
            raise ValidationError("Audit service is not available")
        return self.audit.anchor_chain(actor=actor, note=note)

    # ------------------------------------------------------------------
    # OBS-15: SIEM and OTLP export
    # ------------------------------------------------------------------
    def siem_export(
        self,
        *,
        fmt: str = "jsonl",
        limit: int = 5000,
        since: datetime | None = None,
        until: datetime | None = None,
        category: str | None = None,
        level: str | None = None,
    ) -> tuple[str, str]:
        fmt = (fmt or "jsonl").lower()
        if fmt not in SIEM_FORMATS:
            raise ValidationError("format must be jsonl, cef, or syslog")
        with session_scope() as db:
            query = db.query(AuditEvent)
            if since:
                query = query.filter(AuditEvent.ts >= since)
            if until:
                query = query.filter(AuditEvent.ts <= until)
            if category:
                query = query.filter(AuditEvent.category == category.upper())
            if level:
                query = query.filter(AuditEvent.level == level.upper())
            rows = (
                query.order_by(AuditEvent.ts.asc())
                .limit(max(1, min(limit, MAX_EXPORT_ROWS)))
                .all()
            )
        if fmt == "jsonl":
            body = "\n".join(
                json.dumps(
                    {
                        "id": row.id,
                        "seq": row.seq,
                        "timestamp": _iso(row.ts),
                        "category": row.category,
                        "level": row.level,
                        "actor_type": row.actor_type,
                        "actor_id": row.actor_id,
                        "actor_name": row.actor_name,
                        "action": row.action,
                        "message": row.message,
                        "profile_id": row.profile_id,
                        "published_server_id": row.published_server_id,
                        "connection_id": row.connection_id,
                        "lease_id": row.lease_id,
                        "agent_id": row.agent_id,
                        "correlation_id": row.correlation_id,
                        "payload": row.payload,
                        "prev_hash": row.prev_hash,
                        "entry_hash": row.entry_hash,
                    },
                    ensure_ascii=False,
                    default=str,
                )
                for row in rows
            )
            content_type = "application/x-ndjson"
        elif fmt == "cef":
            severity = {"DEBUG": 1, "INFO": 3, "WARNING": 6, "ERROR": 8, "CRITICAL": 10}
            lines = []
            for row in rows:
                action = str(row.action or "event").replace("|", "_")
                message = str(row.message or "").replace("|", "_").replace("\n", " ")
                extensions = (
                    f"rt={int((_aware(row.ts) or datetime.now(UTC)).timestamp() * 1000)} "
                    f"cat={row.category} "
                    f"suser={row.actor_name or row.actor_type} "
                    f"cs1={row.correlation_id or ''} cs1Label=correlationId "
                    f"cs2={row.lease_id or ''} cs2Label=leaseId "
                    f"cs3={row.published_server_id or ''} cs3Label=publishedServerId "
                    f"cs4={row.seq or 0} cs4Label=auditSeq"
                )
                lines.append(
                    f"CEF:0|ServerMind|ServerMind|2.0.0|{action}|{message}|"
                    f"{severity.get(str(row.level).upper(), 3)}|{extensions}"
                )
            body = "\n".join(lines)
            content_type = "text/plain"
        else:
            lines = []
            for row in rows:
                stamp = (_aware(row.ts) or datetime.now(UTC)).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
                host = str(row.published_server_id or "servermind")[:120]
                message = json.dumps(
                    {
                        "category": row.category,
                        "level": row.level,
                        "action": row.action,
                        "message": row.message,
                        "actor": row.actor_name or row.actor_type,
                        "correlation_id": row.correlation_id,
                        "seq": row.seq,
                    },
                    ensure_ascii=False,
                    default=str,
                )
                lines.append(f"<134>1 {stamp} {host} servermind - - - {message}")
            body = "\n".join(lines)
            content_type = "text/plain"
        return body, content_type

    def otlp_export(self, *, limit: int = 1000, since: datetime | None = None) -> dict[str, Any]:
        self.flush_spans()
        since = since or datetime.now(UTC) - timedelta(hours=24)
        with session_scope() as db:
            rows = (
                db.query(TraceSpan)
                .filter(TraceSpan.start_at >= since)
                .order_by(TraceSpan.start_at.asc())
                .limit(max(1, min(limit, MAX_EXPORT_ROWS)))
                .all()
            )
        grouped: dict[str, list[TraceSpan]] = {}
        for row in rows:
            grouped.setdefault(row.trace_id, []).append(row)
        kind_map = {"internal": 1, "server": 2, "client": 3, "producer": 4, "consumer": 5}
        scope_spans = []
        for _trace_id, spans in grouped.items():
            otlp_spans = []
            for row in spans:
                start = _aware(row.start_at) or row.start_at
                end = _aware(row.end_at) or row.end_at
                attributes = [
                    {"key": key, "value": {"stringValue": str(value)}}
                    for key, value in (row.attributes or {}).items()
                ]
                otlp_spans.append(
                    {
                        "traceId": row.trace_id,
                        "spanId": row.span_id,
                        "parentSpanId": row.parent_span_id or "",
                        "name": row.name,
                        "kind": kind_map.get(row.kind, 1),
                        "startTimeUnixNano": str(int(start.timestamp() * 1_000_000_000)),
                        "endTimeUnixNano": str(int(end.timestamp() * 1_000_000_000)),
                        "attributes": attributes,
                        "status": {
                            "code": 2 if row.status == "ERROR" else 1,
                            "message": str((row.attributes or {}).get("error.message", "")),
                        },
                    }
                )
            scope_spans.append(
                {
                    "scope": {"name": "servermind", "version": "2.0.0"},
                    "spans": otlp_spans,
                }
            )
        return {
            "resourceSpans": [
                {
                    "resource": {
                        "attributes": [
                            {"key": "service.name", "value": {"stringValue": "servermind"}},
                            {"key": "service.version", "value": {"stringValue": "2.0.0"}},
                        ]
                    },
                    "scopeSpans": scope_spans,
                }
            ]
        }

    # ------------------------------------------------------------------
    # OBS-16: capacity forecast
    # ------------------------------------------------------------------
    def forecast(
        self,
        *,
        horizon_days: int | None = None,
        window_days: int | None = None,
        metric: str | None = None,
    ) -> dict[str, Any]:
        horizon = int(horizon_days or self.settings.get("forecast_horizon_days", 7))
        window = int(window_days or self.settings.get("forecast_window_days", 30))
        minimum = int(self.settings.get("forecast_min_points", 12))
        since = datetime.now(UTC) - timedelta(days=max(1, min(window, 365)))
        metrics = [metric] if metric else ["cpu_percent", "mem_percent", "disk_percent"]
        items: list[dict[str, Any]] = []
        with session_scope() as db:
            servers = {row.id: row for row in db.query(PublishedServer).all()}
            profiles = {row.id: row for row in db.query(ServerProfile).all()}
            for server in servers.values():
                rows = (
                    db.query(ServerMetric)
                    .filter(
                        ServerMetric.published_server_id == server.id,
                        ServerMetric.ts >= since,
                    )
                    .order_by(ServerMetric.ts.asc())
                    .all()
                )
                if len(rows) < minimum:
                    continue
                origin = _aware(rows[0].ts) or datetime.now(UTC)
                for key in metrics:
                    points = [
                        (
                            ((_aware(row.ts) or origin) - origin).total_seconds() / 3600,
                            float(getattr(row, key, 0) or 0),
                        )
                        for row in rows
                    ]
                    slope, _intercept, r_squared = _linear_regression(points)
                    latest = points[-1][1]
                    hours_ahead = max(1, horizon) * 24
                    projected = max(0.0, min(100.0, latest + slope * hours_ahead))
                    threshold = 90.0
                    days_to_threshold: float | None = None
                    if slope > 0 and latest < threshold:
                        hours_to = (threshold - latest) / slope
                        days_to_threshold = round(hours_to / 24, 2)
                    elif latest >= threshold:
                        days_to_threshold = 0.0
                    profile = profiles.get(server.profile_id)
                    items.append(
                        {
                            "published_server_id": server.id,
                            "alias": server.alias,
                            "environment": profile.environment if profile else "dev",
                            "metric": key,
                            "current": round(latest, 3),
                            "slope_per_day": round(slope * 24, 4),
                            "projected": round(projected, 3),
                            "horizon_days": horizon,
                            "threshold": threshold,
                            "days_to_threshold": days_to_threshold,
                            "confidence": round(r_squared, 3),
                            "samples": len(points),
                            "observed_at": _iso(rows[-1].ts),
                        }
                    )
                    if key == "disk_percent":
                        usage = [float(getattr(row, "disk_used_gb", 0) or 0) for row in rows]
                        totals = [float(getattr(row, "disk_total_gb", 0) or 0) for row in rows]
                        total = totals[-1] if totals else 0
                        if total > 0 and len(usage) >= minimum:
                            usage_points = [
                                (
                                    ((_aware(row.ts) or origin) - origin).total_seconds() / 3600,
                                    float(getattr(row, "disk_used_gb", 0) or 0),
                                )
                                for row in rows
                            ]
                            usage_slope, _, _ = _linear_regression(usage_points)
                            free_gb = max(0.0, total - usage[-1])
                            if usage_slope > 0:
                                items[-1]["days_until_full"] = round(free_gb / (usage_slope * 24), 2)
                            else:
                                items[-1]["days_until_full"] = None
                            items[-1]["free_gb"] = round(free_gb, 2)
                            items[-1]["total_gb"] = round(total, 2)
        items.sort(
            key=lambda item: (
                item["days_to_threshold"] is None,
                item["days_to_threshold"] if item["days_to_threshold"] is not None else 10**9,
                -abs(item["slope_per_day"]),
            )
        )
        return {
            "horizon_days": horizon,
            "window_days": window,
            "min_points": minimum,
            "items": items,
            "generated_at": _iso(datetime.now(UTC)),
        }

    # ------------------------------------------------------------------
    # Overview
    # ------------------------------------------------------------------
    def overview(self) -> dict[str, Any]:
        now = datetime.now(UTC)
        since_24h = now - timedelta(hours=24)
        with session_scope() as db:
            traces_24h = (
                db.query(func.count(TraceSpan.id))
                .filter(TraceSpan.start_at >= since_24h)
                .scalar()
                or 0
            )
            trace_errors_24h = (
                db.query(func.count(TraceSpan.id))
                .filter(TraceSpan.start_at >= since_24h, TraceSpan.status == "ERROR")
                .scalar()
                or 0
            )
            open_alerts = (
                db.query(func.count(MetricAlert.id))
                .filter(MetricAlert.acknowledged_at.is_(None))
                .scalar()
                or 0
            )
            slos = db.query(ServiceObjective).filter(ServiceObjective.enabled.is_(True)).all()
            slo_rows = [
                {"name": row.name, "kind": row.kind, "id": row.id, "target": row.target,
                 **self.evaluate_slo(row, db=db)}
                for row in slos
            ]
            deliveries = (
                db.query(func.count(AlertDelivery.id))
                .filter(AlertDelivery.created_at >= since_24h)
                .scalar()
                or 0
            )
            failed_deliveries = (
                db.query(func.count(AlertDelivery.id))
                .filter(AlertDelivery.created_at >= since_24h, AlertDelivery.status == "FAILED")
                .scalar()
                or 0
            )
            recordings = (
                db.query(func.count(SessionRecording.id))
                .filter(SessionRecording.started_at >= since_24h)
                .scalar()
                or 0
            )
            saved = db.query(func.count(SavedSearch.id)).scalar() or 0
            latest_metrics = (
                db.query(ServerMetric).order_by(ServerMetric.ts.desc()).limit(200).all()
            )
            head = None
            anchor_count = db.query(func.count(AuditAnchor.id)).scalar() or 0
        anomalies = self.anomalies(limit=10)
        at_risk = [row for row in slo_rows if row["status"] in {"at_risk", "exhausted", "breach"}]
        average_cpu = (
            round(statistics.fmean([row.cpu_percent for row in latest_metrics]), 2)
            if latest_metrics
            else 0.0
        )
        average_mem = (
            round(statistics.fmean([row.mem_percent for row in latest_metrics]), 2)
            if latest_metrics
            else 0.0
        )
        average_disk = (
            round(statistics.fmean([row.disk_percent for row in latest_metrics]), 2)
            if latest_metrics
            else 0.0
        )
        if self.audit is not None:
            try:
                head = self.audit.chain_head()
            except Exception:
                head = None
        return {
            "traces_24h": int(traces_24h),
            "trace_errors_24h": int(trace_errors_24h),
            "open_alerts": int(open_alerts),
            "alert_deliveries_24h": int(deliveries),
            "failed_deliveries_24h": int(failed_deliveries),
            "slos": len(slo_rows),
            "slos_at_risk": len(at_risk),
            "anomalies": anomalies["items"],
            "anomaly_count": len(anomalies["items"]),
            "recordings_24h": int(recordings),
            "saved_searches": int(saved),
            "audit_head": head,
            "audit_anchors": int(anchor_count),
            "average_cpu": average_cpu,
            "average_mem": average_mem,
            "average_disk": average_disk,
            "slo_cards": [
                {
                    "id": row["id"],
                    "name": row["name"],
                    "kind": row["kind"],
                    "target": row["target"],
                    "attainment": row["attainment"],
                    "budget_remaining": row["budget_remaining"],
                    "status": row["status"],
                }
                for row in slo_rows
            ],
            "generated_at": _iso(now),
        }

    def ensure_defaults(self) -> None:
        with session_scope() as db:
            if db.query(ServiceObjective).count():
                return
            db.add(
                ServiceObjective(
                    name="Command success rate",
                    description="Share of leased commands that finish cleanly.",
                    kind="success_rate",
                    target=99.0,
                    window_days=30,
                )
            )
            db.add(
                ServiceObjective(
                    name="Command latency",
                    description="Share of commands that finish within two seconds.",
                    kind="latency",
                    target=95.0,
                    threshold_ms=2000,
                    window_days=30,
                )
            )

    def prune(self, days: int | None = None) -> int:
        retention = int(days or self.settings.get("observability_trace_retention_days", 14))
        cutoff = datetime.now(UTC) - timedelta(days=max(1, retention))
        with session_scope() as db:
            return int(db.query(TraceSpan).filter(TraceSpan.start_at < cutoff).delete())
