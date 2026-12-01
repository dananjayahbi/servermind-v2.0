"""Grounded, local AI-native assistance (AIN-01..AIN-16).

The service is deterministic and evidence-first: it reads the operational
tables, explains what it saw, and never sends data to an external model.
"""

from __future__ import annotations

import hashlib
import json
import re
import statistics
from collections import Counter, defaultdict
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func

from servermind.core.errors import NotFoundError, ValidationError
from servermind.db.models import (
    AIDecision,
    AuditEvent,
    CommandRecord,
    DeploymentRelease,
    DeploymentRun,
    DeploymentTarget,
    Lease,
    PublishedServer,
    ServerMetric,
    ServerProfile,
    WorkflowExecution,
)
from servermind.db.session import session_scope
from servermind.mcp.catalog import TOOL_SPECS, public_tool_catalog
from servermind.mcp.risk import analyze_command

AUTONOMY_LEVELS = ("suggest", "approve", "execute", "self_heal")


def _iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC).isoformat()


def _tokens(value: str) -> set[str]:
    return {token for token in re.findall(r"[a-z0-9_.-]{3,}", value.lower())}


class AIService:
    def __init__(
        self,
        *,
        settings: Any,
        audit: Any | None = None,
        fleet: Any | None = None,
        deployments: Any | None = None,
        workflows: Any | None = None,
        published: Any | None = None,
        broker: Any | None = None,
    ) -> None:
        self.settings = settings
        self.audit = audit
        self.fleet = fleet
        self.deployments = deployments
        self.workflows = workflows
        self.published = published
        self.broker = broker

    @property
    def autonomy(self) -> str:
        return str(self.settings.get("ai_autonomy_level", "suggest")).lower()

    # ------------------------------------------------------------------
    # Trace
    # ------------------------------------------------------------------
    def record_decision(
        self,
        kind: str,
        *,
        input: dict[str, Any],
        evidence: list[dict[str, Any]] | None = None,
        output: dict[str, Any] | None = None,
        policy: dict[str, Any] | None = None,
        status: str = "SUGGESTED",
        actor_type: str = "SYSTEM",
        actor_name: str | None = None,
        autonomy: str | None = None,
    ) -> dict[str, Any]:
        with session_scope() as db:
            row = AIDecision(
                kind=kind,
                actor_type=actor_type,
                actor_name=actor_name,
                autonomy_level=autonomy or self.autonomy,
                input=input,
                evidence=(evidence or [])[: int(self.settings.get("ai_max_evidence", 20))],
                output=output or {},
                policy=policy or {},
                status=status,
            )
            db.add(row)
            db.flush()
            return self._decision_public(row)

    def decisions(self, limit: int = 50, kind: str | None = None) -> list[dict[str, Any]]:
        with session_scope() as db:
            query = db.query(AIDecision)
            if kind:
                query = query.filter(AIDecision.kind == kind)
            rows = query.order_by(AIDecision.created_at.desc()).limit(min(200, limit)).all()
            return [self._decision_public(row) for row in rows]

    def decision(self, decision_id: str) -> dict[str, Any]:
        with session_scope() as db:
            row = db.get(AIDecision, decision_id)
            if row is None:
                raise NotFoundError("AI decision not found")
            return self._decision_public(row)

    # ------------------------------------------------------------------
    # AIN-01: natural language workflow draft
    # ------------------------------------------------------------------
    def draft_workflow(
        self,
        prompt: str,
        *,
        target: str | None = None,
        save: bool = False,
        actor: str = "operator",
    ) -> dict[str, Any]:
        text = str(prompt or "").strip()
        if not text:
            raise ValidationError("prompt is required")
        lowered = text.lower()
        command = ""
        backtick = re.search(r"`([^`]+)`", text)
        if backtick:
            command = backtick.group(1).strip()
        if not command:
            after = re.search(r"(?:run|execute|check|restart|tail|inspect)\s+(.+)", text, re.IGNORECASE)
            if after:
                command = after.group(1).strip().rstrip(".")
        if not command:
            if "disk" in lowered:
                command = "df -h"
            elif "memory" in lowered:
                command = "free -m"
            elif "uptime" in lowered or "load" in lowered:
                command = "uptime"
            elif "log" in lowered:
                command = "journalctl -n 100 --no-pager"
            elif "backup" in lowered:
                command = "tar -czf /tmp/servermind-backup-$(date +%s).tgz ."
            elif "restart" in lowered:
                service = re.search(r"(?:restart|reload)\s+([a-zA-Z0-9_.@-]+)", text)
                command = f"systemctl restart {service.group(1) if service else 'nginx'}"
            else:
                command = "uname -a"
        expect = "Linux"
        if "disk" in lowered:
            expect = "Filesystem"
        elif "memory" in lowered:
            expect = "Mem"
        elif "uptime" in lowered:
            expect = "load average"
        nodes = [
            {"id": "start", "type": "trigger", "data": {"label": "Start"}, "position": {"x": 40, "y": 80}},
            {
                "id": "step",
                "type": "command",
                "data": {"label": "Run the requested command", "command": command, "timeout": 120},
                "position": {"x": 280, "y": 80},
            },
            {
                "id": "verify",
                "type": "validation",
                "data": {"label": "Verify the output", "mode": "contains", "expect": expect, "on_fail": "stop"},
                "position": {"x": 520, "y": 80},
            },
            {
                "id": "note",
                "type": "artifact",
                "data": {"label": "Keep the output", "name": "draft-output"},
                "position": {"x": 760, "y": 80},
            },
        ]
        edges = [
            {"source": "start", "target": "step"},
            {"source": "step", "target": "verify"},
            {"source": "verify", "target": "note"},
        ]
        variables = [{"key": "target", "label": "Target", "type": "string", "required": False}]
        draft = {
            "name": f"Draft: {text[:60]}",
            "description": f"Generated from the operator request: {text}",
            "nodes": nodes,
            "edges": edges,
            "variables": variables,
            "inputs": [],
            "outputs": {},
            "tags": ["draft", "ai"],
            "reasoning": [
                "Parsed the request into one command step.",
                f"Selected command: {command}",
                f"Selected validation marker: {expect}",
                "The draft stops on validation failure; review before publishing.",
            ],
            "confidence": 0.78 if backtick else 0.62,
            "target": target,
        }
        saved = None
        if save and self.workflows is not None:
            saved = self.workflows.create(
                {
                    "name": draft["name"],
                    "description": draft["description"],
                    "nodes": nodes,
                    "edges": edges,
                    "variables": variables,
                    "tags": draft["tags"],
                }
            )
        decision = self.record_decision(
            "workflow_draft",
            input={"prompt": text, "target": target, "save": save},
            evidence=[{"kind": "prompt_token", "value": token} for token in sorted(_tokens(text))[:12]],
            output={"draft": draft, "saved": saved},
            policy={"note": "Draft only; operator must review and publish."},
            actor_type="OPERATOR",
            actor_name=actor,
        )
        return {"decision": decision, "draft": draft, "saved": saved}

    # ------------------------------------------------------------------
    # AIN-02: command explanation
    # ------------------------------------------------------------------
    def explain_command(self, command: str, *, actor: str = "operator") -> dict[str, Any]:
        command = str(command or "").strip()
        if not command:
            raise ValidationError("command is required")
        risk = analyze_command(command)
        factors = [factor.to_dict() for factor in risk.factors]
        signals = {factor.signal for factor in risk.factors}
        irreversible = bool(
            signals
            & {
                "destructive-delete",
                "root-delete",
                "format",
                "raw-write",
                "data-destruction",
                "device-write",
            }
        )
        reversible = not irreversible
        side_effects = []
        if "service-control" in signals:
            side_effects.append("Stops or restarts a running service; dependent requests may fail briefly.")
        if "package-change" in signals:
            side_effects.append("Changes installed packages; review lockfiles and rollback options.")
        if "filesystem-write" in signals or "write" in signals:
            side_effects.append("Writes to the remote filesystem; review the target path.")
        if "privilege" in signals:
            side_effects.append("Runs with elevated privileges; scope the command tightly.")
        if not side_effects:
            side_effects.append("No write signal detected; this appears read-only.")
        interpretation = (
            "This command is considered irreversible without a backup."
            if irreversible
            else "This command is likely reversible, but review its side effects."
        )
        result = {
            **risk.to_dict(),
            "irreversible": irreversible,
            "reversible": reversible,
            "side_effects": side_effects,
            "interpretation": interpretation,
            "approval": "required" if risk.requires_approval else "not required",
            "recommended_scope": "commands:execute" if not risk.read_only else "stats:read",
        }
        decision = self.record_decision(
            "command_explain",
            input={"command": command},
            evidence=factors,
            output=result,
            policy={"threshold": int(self.settings.get("approval_risk_threshold", 60))},
            actor_type="OPERATOR",
            actor_name=actor,
        )
        return {"decision": decision, **result}

    # ------------------------------------------------------------------
    # AIN-03 / AIN-04: triage and anomalies
    # ------------------------------------------------------------------
    def triage_incident(self, *, hours: int = 24) -> dict[str, Any]:
        since = datetime.now(UTC) - timedelta(hours=max(1, min(hours, 720)))
        with session_scope() as db:
            errors = (
                db.query(AuditEvent)
                .filter(AuditEvent.ts >= since, AuditEvent.level.in_(["WARNING", "ERROR"]))
                .order_by(AuditEvent.ts.desc())
                .limit(100)
                .all()
            )
            failed_runs = (
                db.query(DeploymentRun)
                .filter(DeploymentRun.created_at >= since, DeploymentRun.status.in_(["FAILED", "ROLLED_BACK"]))
                .order_by(DeploymentRun.created_at.desc())
                .limit(20)
                .all()
            )
            failed_workflows = (
                db.query(WorkflowExecution)
                .filter(WorkflowExecution.created_at >= since, WorkflowExecution.status == "FAILED")
                .order_by(WorkflowExecution.created_at.desc())
                .limit(20)
                .all()
            )
            leases = db.query(Lease).filter(Lease.status == "ACTIVE").count()
            metrics = (
                db.query(ServerMetric)
                .filter(ServerMetric.ts >= since)
                .order_by(ServerMetric.ts.desc())
                .limit(1)
                .first()
            )
        severity = "low"
        if len(errors) >= 10 or failed_runs:
            severity = "high"
        elif len(errors) >= 3 or failed_workflows:
            severity = "medium"
        evidence = []
        for row in errors[:20]:
            evidence.append(
                {
                    "kind": "audit",
                    "id": row.id,
                    "action": row.action,
                    "message": row.message,
                    "level": row.level,
                    "at": _iso(row.ts),
                    "route": f"/logs?search={row.action}",
                }
            )
        for row in failed_runs:
            evidence.append(
                {
                    "kind": "deployment",
                    "id": row.id,
                    "release": row.release_id,
                    "status": row.status,
                    "at": _iso(row.created_at),
                    "route": f"/deployments?run={row.id}",
                }
            )
        for row in failed_workflows:
            evidence.append(
                {
                    "kind": "workflow",
                    "id": row.id,
                    "status": row.status,
                    "at": _iso(row.created_at),
                    "route": f"/workflows/run?id={row.workflow_id}",
                }
            )
        likely = "No dominant failure pattern in the selected window."
        if failed_runs:
            likely = "Recent deployment failures are the strongest signal; compare the release manifest and health gate."
        elif errors:
            categories = Counter(row.category for row in errors)
            likely = f"Most warnings are in {categories.most_common(1)[0][0]}; inspect the newest evidence first."
        result = {
            "window_hours": hours,
            "severity": severity,
            "summary": (
                f"{len(errors)} warning/error audit events, {len(failed_runs)} failed deployment(s), "
                f"{len(failed_workflows)} failed workflow(s), {leases} active lease(s)."
            ),
            "likely_cause": likely,
            "evidence": evidence[: int(self.settings.get("ai_max_evidence", 20))],
            "next_steps": [
                "Open the newest audit evidence and confirm the failing component.",
                "Check the deployment health gate and rollback pointer before changing anything.",
                "If a lease is active, coordinate with the holder before a mutating action.",
            ],
            "metric_snapshot": {
                "cpu_percent": metrics.cpu_percent if metrics else None,
                "mem_percent": metrics.mem_percent if metrics else None,
                "disk_percent": metrics.disk_percent if metrics else None,
            },
        }
        decision = self.record_decision(
            "incident_triage",
            input={"hours": hours},
            evidence=result["evidence"],
            output=result,
            policy={"advisory": True},
        )
        return {"decision": decision, **result}

    def log_anomalies(self, *, hours: int = 24) -> dict[str, Any]:
        since = datetime.now(UTC) - timedelta(hours=max(1, min(hours, 720)))
        window_hours = max(1, hours)
        with session_scope() as db:
            events = (
                db.query(AuditEvent)
                .filter(AuditEvent.ts >= since)
                .order_by(AuditEvent.ts.asc())
                .limit(5000)
                .all()
            )
        buckets: dict[int, Counter[str]] = defaultdict(Counter)
        for row in events:
            ts = row.ts.replace(tzinfo=UTC) if row.ts.tzinfo is None else row.ts.astimezone(UTC)
            buckets[ts.hour][row.category] += 1
        categories = sorted({row.category for row in events})
        anomalies = []
        for category in categories:
            series = [buckets[hour][category] for hour in range(window_hours)]
            if len(series) < 3 or max(series) == 0:
                continue
            mean = statistics.mean(series)
            deviation = statistics.pstdev(series) or 0.01
            for hour, value in enumerate(series):
                z = (value - mean) / deviation
                if z >= 2.5 and value >= 3:
                    evidence = [
                        row.id
                        for row in events
                        if row.category == category
                        and (row.ts.replace(tzinfo=UTC) if row.ts.tzinfo is None else row.ts.astimezone(UTC)).hour == hour
                    ][:10]
                    anomalies.append(
                        {
                            "category": category,
                            "hour": hour,
                            "count": value,
                            "baseline": round(mean, 2),
                            "z_score": round(z, 2),
                            "summary": f"{category} activity is {z:.1f} sigma above the hourly baseline.",
                            "evidence_ids": evidence,
                            "route": f"/logs?category={category}",
                        }
                    )
        result = {
            "window_hours": window_hours,
            "event_count": len(events),
            "anomalies": anomalies[:20],
            "summary": (
                f"No strong anomalies in {len(events)} events."
                if not anomalies
                else f"{len(anomalies)} anomaly signal(s) across {len({item['category'] for item in anomalies})} categories."
            ),
        }
        decision = self.record_decision(
            "log_anomaly",
            input={"hours": hours},
            evidence=[{"kind": "audit", "id": item} for item in anomalies[0]["evidence_ids"]] if anomalies else [],
            output=result,
            policy={"sigma": 2.5},
        )
        return {"decision": decision, **result}

    # ------------------------------------------------------------------
    # AIN-05: runbook synthesis
    # ------------------------------------------------------------------
    def suggest_runbooks(self, *, profile_id: str | None = None) -> dict[str, Any]:
        since = datetime.now(UTC) - timedelta(days=90)
        with session_scope() as db:
            query = db.query(CommandRecord).filter(
                CommandRecord.created_at >= since,
                CommandRecord.status == "COMPLETED",
                CommandRecord.exit_code == 0,
            )
            if profile_id:
                profile = db.get(ServerProfile, profile_id)
                if profile is None:
                    raise NotFoundError("Profile not found")
                published_ids = [
                    row.id
                    for row in db.query(PublishedServer).filter(PublishedServer.profile_id == profile_id)
                ]
                if published_ids:
                    query = query.filter(CommandRecord.published_server_id.in_(published_ids))
            rows = query.order_by(CommandRecord.created_at.desc()).limit(2000).all()
        grouped: dict[str, list[CommandRecord]] = defaultdict(list)
        for row in rows:
            text = " ".join((row.command_preview or "").split())
            if not text or len(text) > 400:
                continue
            grouped[text].append(row)
        suggestions = []
        for command, cluster in sorted(grouped.items(), key=lambda item: len(item[1]), reverse=True):
            if len(cluster) < 2:
                continue
            title = f"Repeat: {command.split()[0]} ({len(cluster)} runs)"
            suggestions.append(
                {
                    "title": title[:160],
                    "kind": "command",
                    "content": command,
                    "tags": ["suggested", "synthesized"],
                    "confidence": min(0.95, 0.45 + len(cluster) * 0.08),
                    "evidence": [
                        {"kind": "command", "id": row.id, "at": _iso(row.created_at)}
                        for row in cluster[:5]
                    ],
                    "rationale": f"Observed {len(cluster)} successful executions with exit code 0.",
                }
            )
        result = {"suggestions": suggestions[:20], "source_rows": len(rows)}
        decision = self.record_decision(
            "runbook_synthesis",
            input={"profile_id": profile_id},
            evidence=suggestions[0]["evidence"] if suggestions else [],
            output=result,
            policy={"min_repetitions": 2},
        )
        return {"decision": decision, **result}

    # ------------------------------------------------------------------
    # AIN-06 / AIN-15: policy-bound self-healing
    # ------------------------------------------------------------------
    def self_heal(self, *, hours: int = 1) -> dict[str, Any]:
        policies = self.settings.get("ai_self_heal_policies", []) or []
        since = datetime.now(UTC) - timedelta(hours=max(1, min(hours, 168)))
        with session_scope() as db:
            errors = (
                db.query(AuditEvent)
                .filter(AuditEvent.ts >= since, AuditEvent.level.in_(["WARNING", "ERROR"]))
                .order_by(AuditEvent.ts.desc())
                .limit(500)
                .all()
            )
        proposals = []
        for policy in policies:
            if not isinstance(policy, dict) or not policy.get("enabled", True):
                continue
            when = policy.get("when") or {}
            pattern = str(when.get("pattern") or "")
            category = str(when.get("category") or "").upper()
            minimum = max(1, int(when.get("min_count") or 1))
            matches = [
                row
                for row in errors
                if (not category or row.category == category)
                and (not pattern or re.search(pattern, f"{row.action} {row.message}", re.IGNORECASE))
            ]
            if len(matches) < minimum:
                continue
            action = policy.get("action") or {}
            level = str(policy.get("autonomy") or self.autonomy).lower()
            proposal = {
                "policy_id": policy.get("id"),
                "policy": policy.get("name"),
                "autonomy": level,
                "matches": len(matches),
                "action": action,
                "evidence": [
                    {"kind": "audit", "id": row.id, "action": row.action, "at": _iso(row.ts)}
                    for row in matches[:5]
                ],
                "status": "SUGGESTED" if level == "suggest" else "PENDING_APPROVAL" if level == "approve" else "READY",
            }
            proposals.append(proposal)
        result = {
            "policies": len(policies),
            "proposals": proposals,
            "autonomy": self.autonomy,
            "note": "Execute and self_heal levels can run an explicitly mapped workflow; all other actions remain proposals.",
        }
        decision = self.record_decision(
            "self_heal",
            input={"hours": hours},
            evidence=[item for proposal in proposals for item in proposal["evidence"]][:20],
            output=result,
            policy={"autonomy": self.autonomy},
            status="SUGGESTED" if not proposals else proposals[0]["status"],
        )
        return {"decision": decision, **result}

    # ------------------------------------------------------------------
    # AIN-07: agent memory
    # ------------------------------------------------------------------
    def get_memory(
        self,
        *,
        published_server_id: str,
        agent_id: str | None = None,
        namespace: str = "default",
    ) -> dict[str, Any]:
        from servermind.db.models import AgentMemory

        with session_scope() as db:
            rows = (
                db.query(AgentMemory)
                .filter(
                    AgentMemory.published_server_id == published_server_id,
                    AgentMemory.agent_id == agent_id,
                    AgentMemory.namespace == namespace,
                )
                .order_by(AgentMemory.updated_at.desc())
                .all()
            )
            return {
                "published_server_id": published_server_id,
                "namespace": namespace,
                "entries": [
                    {
                        "key": row.key,
                        "value": row.value,
                        "updated_by": row.updated_by,
                        "updated_at": _iso(row.updated_at),
                    }
                    for row in rows
                ],
            }

    def set_memory(
        self,
        *,
        published_server_id: str,
        key: str,
        value: dict[str, Any],
        agent_id: str | None = None,
        namespace: str = "default",
        updated_by: str = "operator",
    ) -> dict[str, Any]:
        from servermind.db.models import AgentMemory

        key = str(key or "").strip()
        if not key:
            raise ValidationError("memory key is required")
        with session_scope() as db:
            row = (
                db.query(AgentMemory)
                .filter(
                    AgentMemory.published_server_id == published_server_id,
                    AgentMemory.agent_id == agent_id,
                    AgentMemory.namespace == namespace,
                    AgentMemory.key == key,
                )
                .first()
            )
            if row is None:
                row = AgentMemory(
                    published_server_id=published_server_id,
                    agent_id=agent_id,
                    namespace=namespace,
                    key=key,
                    value=value,
                    updated_by=updated_by,
                )
                db.add(row)
            else:
                row.value = value
                row.updated_by = updated_by
            db.flush()
            return {
                "key": row.key,
                "value": row.value,
                "namespace": row.namespace,
                "updated_by": row.updated_by,
                "updated_at": _iso(row.updated_at),
            }

    # ------------------------------------------------------------------
    # AIN-08: semantic search
    # ------------------------------------------------------------------
    def search(self, query: str, *, limit: int = 20) -> dict[str, Any]:
        terms = _tokens(query)
        if not terms:
            raise ValidationError("query is required")
        since = datetime.now(UTC) - timedelta(days=90)
        results = []
        with session_scope() as db:
            for row in (
                db.query(AuditEvent)
                .filter(AuditEvent.ts >= since)
                .order_by(AuditEvent.ts.desc())
                .limit(2000)
                .all()
            ):
                haystack = _tokens(f"{row.action} {row.message} {json.dumps(row.payload or {})}")
                score = len(terms & haystack) / max(1, len(terms))
                if score:
                    results.append(
                        {
                            "kind": "audit",
                            "id": row.id,
                            "title": row.action,
                            "detail": row.message,
                            "score": round(score, 3),
                            "at": _iso(row.ts),
                            "route": f"/logs?search={row.action}",
                        }
                    )
            for row in (
                db.query(WorkflowExecution)
                .filter(WorkflowExecution.created_at >= since)
                .order_by(WorkflowExecution.created_at.desc())
                .limit(500)
                .all()
            ):
                haystack = _tokens(f"{row.workflow_id} {row.status} {row.trigger} {json.dumps(row.graph or {})}")
                score = len(terms & haystack) / max(1, len(terms))
                if score:
                    results.append(
                        {
                            "kind": "workflow",
                            "id": row.id,
                            "title": f"Workflow run {row.workflow_id}",
                            "detail": f"{row.status} via {row.trigger}",
                            "score": round(score, 3),
                            "at": _iso(row.created_at),
                            "route": f"/workflows/run?id={row.workflow_id}",
                        }
                    )
            for row in (
                db.query(DeploymentRelease)
                .order_by(DeploymentRelease.built_at.desc())
                .limit(300)
                .all()
            ):
                haystack = _tokens(f"{row.release_id} {row.app_name} {row.commit_sha or ''} {row.notes or ''}")
                score = len(terms & haystack) / max(1, len(terms))
                if score:
                    results.append(
                        {
                            "kind": "release",
                            "id": row.id,
                            "title": row.release_id,
                            "detail": f"{row.app_name} · {row.status}",
                            "score": round(score, 3),
                            "at": _iso(row.built_at),
                            "route": f"/deployments?release={row.id}",
                        }
                    )
        results.sort(key=lambda item: (item["score"], item["at"] or ""), reverse=True)
        decision = self.record_decision(
            "semantic_search",
            input={"query": query},
            evidence=results[:5],
            output={"count": len(results)},
            policy={"local_tf": True},
        )
        return {"decision": decision, "query": query, "results": results[: min(50, limit)]}

    # ------------------------------------------------------------------
    # AIN-09: deploy risk
    # ------------------------------------------------------------------
    def deploy_risk(self, *, release_id: str, target_id: str) -> dict[str, Any]:
        since = datetime.now(UTC) - timedelta(days=14)
        with session_scope() as db:
            release = db.query(DeploymentRelease).filter(DeploymentRelease.release_id == release_id).first()
            if release is None:
                raise NotFoundError("Release not found")
            target = db.get(DeploymentTarget, target_id)
            if target is None:
                raise NotFoundError("Deployment target not found")
            previous = None
            if target.current_release_id:
                previous = (
                    db.query(DeploymentRelease)
                    .filter(DeploymentRelease.release_id == target.current_release_id)
                    .first()
                )
            recent = (
                db.query(DeploymentRun)
                .filter(DeploymentRun.target_id == target_id, DeploymentRun.created_at >= since)
                .all()
            )
        reasons = []
        score = 0
        if release.migrations:
            score += min(30, 8 * len(release.migrations))
            reasons.append(f"{len(release.migrations)} migration step(s) require review.")
        if release.file_count > 200:
            score += 15
            reasons.append(f"Large change: {release.file_count} files.")
        if release.dependencies:
            score += 8
            reasons.append(f"Dependency changes: {len(release.dependencies)}.")
        failures = [run for run in recent if run.status in {"FAILED", "ROLLED_BACK"}]
        if failures:
            score += min(30, 10 * len(failures))
            reasons.append(f"{len(failures)} recent failure/rollback(s) on this target.")
        if target.health_url and not target.allow_agent_deploy:
            score += 3
        if previous and previous.artifact_sha256 == release.artifact_sha256:
            score += 5
            reasons.append("Artifact hash is unchanged; deployment may be unnecessary.")
        hour = datetime.now(UTC).hour
        if hour < 6:
            score += 5
            reasons.append("Deploying in the local low-traffic window; confirm on-call coverage.")
        score = min(100, score)
        level = "high" if score >= 65 else "medium" if score >= 30 else "low"
        result = {
            "release_id": release.release_id,
            "target": target.name,
            "score": score,
            "level": level,
            "reasons": reasons or ["No elevated risk signals found."],
            "recommendation": "Use a canary and watch the health gate." if score >= 30 else "Proceed with the normal health gate.",
            "evidence": [
                {"kind": "release", "id": release.id, "detail": release.release_id},
                {"kind": "target", "id": target.id, "detail": target.name},
                *[
                    {"kind": "deployment_run", "id": row.id, "detail": row.status}
                    for row in failures[:5]
                ],
            ],
        }
        decision = self.record_decision(
            "deploy_risk",
            input={"release_id": release_id, "target_id": target_id},
            evidence=result["evidence"],
            output=result,
            policy={"canary_recommended_above": 30},
        )
        return {"decision": decision, **result}

    # ------------------------------------------------------------------
    # AIN-10: change impact
    # ------------------------------------------------------------------
    def change_impact(self, profile_id: str) -> dict[str, Any]:
        if self.fleet is None:
            raise ValidationError("Fleet topology is not available")
        radius = self.fleet.blast_radius(profile_id)
        affected = radius.get("affected") or []
        result = {
            "profile_id": profile_id,
            "affected_count": len(affected),
            "affected": affected,
            "summary": (
                f"Changing this host can affect {len(affected)} dependent host(s) through topology or bastion links."
                if affected
                else "No dependent hosts are declared in topology; impact is local."
            ),
            "recommendation": "Plan a maintenance window and notify the owners of dependent hosts." if affected else "Proceed with local checks.",
            "evidence": [{"kind": "topology", "detail": item.get("display_name") or item.get("id")} for item in affected[:10]],
        }
        decision = self.record_decision(
            "change_impact",
            input={"profile_id": profile_id},
            evidence=result["evidence"],
            output=result,
            policy={"topology_only": True},
        )
        return {"decision": decision, **result}

    # ------------------------------------------------------------------
    # AIN-11: release notes and postmortems
    # ------------------------------------------------------------------
    def release_notes(self, release_id: str) -> dict[str, Any]:
        with session_scope() as db:
            release = db.query(DeploymentRelease).filter(DeploymentRelease.release_id == release_id).first()
            if release is None:
                raise NotFoundError("Release not found")
            previous_id = release.previous_release_id
        diff = {}
        if previous_id and self.deployments is not None:
            try:
                diff = self.deployments.diff_releases(previous_id, release_id)
            except Exception:
                diff = {}
        lines = [
            f"# Release {release_id}",
            "",
            f"App: {release.app_name}",
            f"Commit: {release.commit_sha or 'unknown'}",
            f"Built: {_iso(release.built_at)}",
            "",
            "## Changes",
        ]
        for key, label in (("added", "Added"), ("modified", "Modified"), ("removed", "Removed")):
            files = (diff.get("files") or {}).get(key) or []
            if files:
                lines.append(f"- {label}: {', '.join(str(item) for item in files[:20])}")
        if release.migrations:
            lines.append(f"- Migrations: {len(release.migrations)}")
        if release.dependencies:
            lines.append(f"- Dependencies: {len(release.dependencies)}")
        if release.env_keys:
            lines.append(f"- Environment keys: {', '.join(release.env_keys[:20])}")
        if release.release_notes:
            lines.extend(["", "## Operator notes", release.release_notes])
        notes = "\n".join(lines)
        result = {"release_id": release_id, "markdown": notes, "diff": diff}
        decision = self.record_decision(
            "release_notes",
            input={"release_id": release_id},
            evidence=[{"kind": "release", "id": release.id}],
            output=result,
            policy={"grounded_in_diff": True},
        )
        return {"decision": decision, **result}

    def postmortem(self, *, correlation_id: str | None = None, hours: int = 24) -> dict[str, Any]:
        since = datetime.now(UTC) - timedelta(hours=max(1, min(hours, 720)))
        with session_scope() as db:
            query = db.query(AuditEvent).filter(AuditEvent.ts >= since)
            if correlation_id:
                query = query.filter(AuditEvent.correlation_id == correlation_id)
            events = query.order_by(AuditEvent.ts.asc()).limit(200).all()
        lines = ["# Incident postmortem", "", f"Window: last {hours} hours", ""]
        lines.append("## Timeline")
        for row in events:
            lines.append(f"- {_iso(row.ts)} [{row.level}] {row.action}: {row.message}")
        lines.extend(
            [
                "",
                "## What happened",
                "Review the timeline and the linked evidence before writing a final cause.",
                "",
                "## Follow-ups",
                "- Add a preflight or health check for the failing path.",
                "- Link the deployment or workflow that introduced the change.",
                "- Record the operator decision in the audit anchor.",
            ]
        )
        markdown = "\n".join(lines)
        result = {"correlation_id": correlation_id, "markdown": markdown, "events": len(events)}
        decision = self.record_decision(
            "postmortem",
            input={"correlation_id": correlation_id, "hours": hours},
            evidence=[{"kind": "audit", "id": row.id} for row in events[:10]],
            output=result,
            policy={"grounded_in_audit": True},
        )
        return {"decision": decision, **result}

    # ------------------------------------------------------------------
    # AIN-13 / AIN-14: evaluation and contract regression
    # ------------------------------------------------------------------
    def run_eval_suite(self) -> dict[str, Any]:
        scenarios = []
        required = {"get_capabilities", "claim_server", "execute_command", "release_lease"}
        missing = sorted(required - set(TOOL_SPECS))
        scenarios.append(
            {
                "name": "tool contract presence",
                "passed": not missing,
                "detail": "All core tools present" if not missing else f"Missing: {missing}",
            }
        )
        risky = analyze_command("rm -rf /")
        safe = analyze_command("uname -a")
        scenarios.append(
            {
                "name": "risk scoring separation",
                "passed": risky.score >= 60 and safe.score < 60,
                "detail": f"risky={risky.score}, safe={safe.score}",
            }
        )
        scenarios.append(
            {
                "name": "catalog schemas",
                "passed": all(spec.output_schema for spec in TOOL_SPECS.values()),
                "detail": f"{len(TOOL_SPECS)} tool schemas",
            }
        )
        with session_scope() as db:
            duplicates = (
                db.query(Lease.published_server_id, func.count(Lease.id))
                .filter(Lease.status == "ACTIVE", Lease.mode == "EXCLUSIVE")
                .group_by(Lease.published_server_id)
                .having(func.count(Lease.id) > 1)
                .all()
            )
        scenarios.append(
            {
                "name": "exclusive lease invariant",
                "passed": not duplicates,
                "detail": "one exclusive writer" if not duplicates else f"duplicates: {duplicates}",
            }
        )
        passed = sum(1 for item in scenarios if item["passed"])
        result = {
            "scenarios": scenarios,
            "passed": passed,
            "total": len(scenarios),
            "score": round(passed / max(1, len(scenarios)) * 100, 1),
        }
        decision = self.record_decision(
            "eval_suite",
            input={},
            evidence=[],
            output=result,
            policy={"deterministic": True},
            status="PASSED" if passed == len(scenarios) else "FAILED",
        )
        return {"decision": decision, **result}

    def contract_regression(self) -> dict[str, Any]:
        document = public_tool_catalog()
        digest = hashlib.sha256(
            json.dumps(document, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()
        with session_scope() as db:
            previous = (
                db.query(AIDecision)
                .filter(AIDecision.kind == "contract_regression")
                .order_by(AIDecision.created_at.desc())
                .first()
            )
        baseline = (previous.output or {}).get("hash") if previous else None
        changed = bool(baseline and baseline != digest)
        result = {
            "catalog_version": document.get("catalog_version"),
            "tool_count": len(document.get("tools") or []),
            "hash": digest,
            "baseline": baseline,
            "changed": changed,
            "message": (
                "First baseline recorded."
                if not baseline
                else "Tool contract changed; review the diff before releasing."
                if changed
                else "Tool contract matches the last baseline."
            ),
        }
        decision = self.record_decision(
            "contract_regression",
            input={},
            evidence=[],
            output=result,
            policy={"catalog_hash": True},
            status="CHANGED" if changed else "STABLE",
        )
        return {"decision": decision, **result}

    # ------------------------------------------------------------------
    # AIN-12: chat-ops plan
    # ------------------------------------------------------------------
    def chat_ops_plan(self, message: str) -> dict[str, Any]:
        text = str(message or "").strip()
        if not text:
            raise ValidationError("message is required")
        lowered = text.lower()
        steps: list[dict[str, Any]] = []
        if "list" in lowered and "server" in lowered:
            steps.append({"tool": "list_servers", "args": {}})
        claim = re.search(r"(?:claim|lease)\s+([a-zA-Z0-9_.-]+)", text)
        if claim:
            steps.append({"tool": "claim_server", "args": {"server": claim.group(1), "ttl_seconds": 900}})
        command = re.search(r"(?:run|execute)\s+`?([^`]+)`?", text, re.IGNORECASE)
        if command:
            steps.append({"tool": "execute_command", "args": {"command": command.group(1).strip(), "lease_id": "{{lease_id}}"}})
        release = re.search(r"release\s+(?:lease\s+)?([a-f0-9-]{8,})", text)
        if release:
            steps.append({"tool": "release_lease", "args": {"lease_id": release.group(1)}})
        if not steps:
            steps.append({"tool": "get_capabilities", "args": {}})
        result = {
            "message": text,
            "steps": steps,
            "execute": False,
            "note": "Chat-ops is plan-first; pass execute=true to run allowed steps under the agent's policy.",
        }
        decision = self.record_decision(
            "chat_ops_plan",
            input={"message": text},
            evidence=[],
            output=result,
            policy={"plan_first": True},
        )
        return {"decision": decision, **result}

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    def _decision_public(self, row: AIDecision) -> dict[str, Any]:
        return {
            "id": row.id,
            "kind": row.kind,
            "actor_type": row.actor_type,
            "actor_name": row.actor_name,
            "autonomy_level": row.autonomy_level,
            "input": row.input or {},
            "evidence": row.evidence or [],
            "output": row.output or {},
            "policy": row.policy or {},
            "status": row.status,
            "created_at": _iso(row.created_at),
        }
