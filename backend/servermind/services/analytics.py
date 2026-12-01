"""Analytics and dashboard aggregates."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func

from servermind.db.models import (
    AccessRequest,
    Agent,
    CommandRecord,
    Lease,
    PublishedServer,
    ServerMetric,
    Workflow,
    WorkflowExecution,
)
from servermind.db.session import session_scope


def _iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC).isoformat()


class AnalyticsService:
    def __init__(self, read_scope: Any | None = None) -> None:
        # DAT-10: analytics can read from a replica without touching writes.
        self.read_scope = read_scope or session_scope

    @staticmethod
    def _bucket(db: Any, column: Any, unit: str) -> Any:
        dialect = getattr(getattr(db, "bind", None), "dialect", None)
        name = getattr(dialect, "name", "sqlite")
        if name == "postgresql":
            pattern = 'YYYY-MM-DD"T"HH24:00' if unit == "hour" else "YYYY-MM-DD"
            return func.to_char(column, pattern)
        pattern = "%Y-%m-%dT%H:00" if unit == "hour" else "%Y-%m-%d"
        return func.strftime(pattern, column)

    def summary(self) -> dict[str, Any]:
        now = datetime.now(UTC)
        since_24h = now - timedelta(hours=24)
        since_7d = now - timedelta(days=7)
        with self.read_scope() as db:
            published_total = db.query(PublishedServer).count()
            available = (
                db.query(PublishedServer).filter(PublishedServer.status == "AVAILABLE").count()
            )
            leased = db.query(PublishedServer).filter(PublishedServer.status == "LEASED").count()
            fault = db.query(PublishedServer).filter(PublishedServer.status == "FAULT").count()
            agents_total = db.query(Agent).filter(Agent.status == "ACTIVE").count()
            agents_revoked = db.query(Agent).filter(Agent.status != "ACTIVE").count()
            active_leases = db.query(Lease).filter(Lease.status == "ACTIVE").count()
            pending_access = (
                db.query(AccessRequest).filter(AccessRequest.status == "PENDING").count()
            )
            workflows_total = db.query(Workflow).count()
            running_workflows = (
                db.query(WorkflowExecution)
                .filter(WorkflowExecution.status.in_(["PENDING", "RUNNING"]))
                .count()
            )
            commands_24h = (
                db.query(CommandRecord).filter(CommandRecord.created_at >= since_24h).count()
            )
            commands_total = db.query(CommandRecord).count()
            errors_24h = (
                db.query(CommandRecord)
                .filter(
                    CommandRecord.created_at >= since_24h,
                    (CommandRecord.status != "COMPLETED") | (CommandRecord.exit_code != 0),
                )
                .count()
            )
            avg_duration = (
                db.query(func.avg(CommandRecord.duration_ms))
                .filter(CommandRecord.created_at >= since_24h)
                .scalar()
            )
            top_servers = (
                db.query(CommandRecord.published_server_id, func.count(CommandRecord.id))
                .filter(
                    CommandRecord.created_at >= since_24h,
                    CommandRecord.published_server_id.isnot(None),
                )
                .group_by(CommandRecord.published_server_id)
                .order_by(func.count(CommandRecord.id).desc())
                .limit(5)
                .all()
            )
            server_names = (
                {
                    row.id: row.alias
                    for row in db.query(PublishedServer).filter(
                        PublishedServer.id.in_([server_id for server_id, _ in top_servers])
                    )
                }
                if top_servers
                else {}
            )

            from sqlalchemy import case

            hourly_rows = (
                db.query(
                    self._bucket(db, CommandRecord.created_at, "hour").label("bucket"),
                    func.count(CommandRecord.id),
                    func.sum(case((CommandRecord.exit_code == 0, 1), else_=0)),
                    func.sum(case((CommandRecord.exit_code != 0, 1), else_=0)),
                )
                .filter(CommandRecord.created_at >= since_24h)
                .group_by("bucket")
                .order_by("bucket")
                .all()
            )

            daily_rows = (
                db.query(
                    self._bucket(db, CommandRecord.created_at, "day").label("bucket"),
                    func.count(CommandRecord.id),
                )
                .filter(CommandRecord.created_at >= since_7d)
                .group_by("bucket")
                .order_by("bucket")
                .all()
            )

            workflow_rows = (
                db.query(WorkflowExecution.status, func.count(WorkflowExecution.id))
                .filter(WorkflowExecution.started_at >= since_7d)
                .group_by(WorkflowExecution.status)
                .all()
            )

            latest_metrics = {}
            for server in db.query(PublishedServer).all():
                metric = (
                    db.query(ServerMetric)
                    .filter(ServerMetric.published_server_id == server.id)
                    .order_by(ServerMetric.ts.desc())
                    .first()
                )
                if metric:
                    latest_metrics[server.id] = {
                        "cpu_percent": metric.cpu_percent,
                        "mem_percent": metric.mem_percent,
                        "disk_percent": metric.disk_percent,
                        "load_1": metric.load_1,
                        "ts": _iso(metric.ts),
                    }

        hourly = [
            {
                "bucket": row[0],
                "total": int(row[1] or 0),
                "success": int(row[2] or 0),
                "failed": int(row[3] or 0),
            }
            for row in hourly_rows
        ]
        daily = [{"bucket": row[0], "total": int(row[1] or 0)} for row in daily_rows]

        return {
            "kpis": {
                "published_total": published_total,
                "published_available": available,
                "published_leased": leased,
                "published_fault": fault,
                "agents_active": agents_total,
                "agents_revoked": agents_revoked,
                "active_leases": active_leases,
                "pending_access_requests": pending_access,
                "workflows": workflows_total,
                "running_workflows": running_workflows,
                "commands_24h": commands_24h,
                "commands_total": commands_total,
                "errors_24h": errors_24h,
                "avg_duration_ms": round(float(avg_duration or 0), 1),
                "error_rate": round(errors_24h / commands_24h * 100, 1) if commands_24h else 0.0,
                "lease_utilization": round(leased / published_total * 100, 1)
                if published_total
                else 0.0,
            },
            "command_series": hourly,
            "command_daily": daily,
            "top_servers": [
                {
                    "published_server_id": server_id,
                    "alias": server_names.get(server_id, "unknown"),
                    "count": int(count),
                }
                for server_id, count in top_servers
            ],
            "workflow_status": {status: int(count) for status, count in workflow_rows},
            "latest_metrics": latest_metrics,
            "generated_at": _iso(now),
        }

    def metrics_for_server(
        self, published_server_id: str, *, hours: int = 6
    ) -> list[dict[str, Any]]:
        since = datetime.now(UTC) - timedelta(hours=max(1, min(hours, 168)))
        with self.read_scope() as db:
            rows = (
                db.query(ServerMetric)
                .filter(
                    ServerMetric.published_server_id == published_server_id,
                    ServerMetric.ts >= since,
                )
                .order_by(ServerMetric.ts.asc())
                .limit(2000)
                .all()
            )
            return [
                {
                    "ts": _iso(row.ts),
                    "cpu_percent": row.cpu_percent,
                    "mem_percent": row.mem_percent,
                    "disk_percent": row.disk_percent,
                    "load_1": row.load_1,
                }
                for row in rows
            ]
