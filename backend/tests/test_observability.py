from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from servermind.core.config import RuntimeConfig
from servermind.db.models import (
    AuditEvent,
    CommandRecord,
    LeaseQueue,
    PublishedServer,
    ServerMetric,
    ServerProfile,
    ServiceObjective,
    SessionRecording,
    TraceSpan,
)
from servermind.db.session import session_scope
from servermind.main import create_app


@pytest.fixture()
def client(config: RuntimeConfig):
    app = create_app(config)
    with TestClient(app) as test_client:
        yield test_client


def _operator(client: TestClient) -> dict[str, str]:
    token = client.get("/api/v1/auth/session").json()["token"]
    return {"Authorization": f"Bearer {token}"}


def _server(client: TestClient, *, alias: str = "obs-host") -> str:
    with session_scope() as db:
        profile = ServerProfile(
            display_name=alias,
            hostname="127.0.0.1",
            port=2222,
            username="tester",
            auth_method="password",
            password_enc="x",
            environment="dev",
        )
        db.add(profile)
        db.flush()
        published = PublishedServer(
            profile_id=profile.id,
            alias=alias,
            status="AVAILABLE",
            connection_id=f"conn-{alias}",
        )
        db.add(published)
        db.flush()
    return published.id


def _seed_metrics(client: TestClient, published_id: str) -> None:
    now = datetime.now(UTC)
    with session_scope() as db:
        for index in range(20):
            cpu = 10.0 if index < 19 else 96.0
            db.add(
                ServerMetric(
                    published_server_id=published_id,
                    connection_id="conn-obs-host",
                    ts=now - timedelta(hours=20 - index),
                    cpu_percent=cpu,
                    mem_percent=40.0 + index * 0.2,
                    disk_percent=20.0 + index * 1.0,
                    disk_used_gb=20.0 + index * 1.0,
                    disk_total_gb=100.0,
                    load_1=0.5,
                )
            )
        for index in range(8):
            db.add(
                CommandRecord(
                    command_id=f"cmd-{index}",
                    connection_id="conn-obs-host",
                    published_server_id=published_id,
                    status="COMPLETED",
                    exit_code=0,
                    command_preview=f"echo {index}",
                    duration_ms=100 + index * 50,
                    stdout_bytes=100,
                    created_at=now - timedelta(minutes=index * 10),
                )
            )
        db.add(
            CommandRecord(
                command_id="cmd-fail",
                connection_id="conn-obs-host",
                published_server_id=published_id,
                status="ERROR",
                exit_code=1,
                command_preview="false",
                duration_ms=900,
                created_at=now - timedelta(minutes=5),
            )
        )


def test_http_trace_correlation_and_prometheus(client: TestClient):
    headers = _operator(client)
    response = client.get("/api/v1/health", headers={**headers, "X-Correlation-Id": "corr-http-1"})
    assert response.status_code == 200
    assert response.headers["X-Correlation-Id"] == "corr-http-1"
    assert response.headers.get("traceparent")

    traces = client.get(
        "/api/v1/observability/traces?correlation_id=corr-http-1", headers=headers
    ).json()
    assert traces
    trace = client.get(f"/api/v1/observability/traces/{traces[0]['trace_id']}", headers=headers)
    assert trace.status_code == 200
    assert trace.json()["found"] is True
    assert trace.json()["spans"]

    metrics = client.get("/metrics")
    assert metrics.status_code == 200
    assert "servermind_up 1" in metrics.text
    assert "servermind_servers" in metrics.text
    assert "# TYPE servermind_command_latency_seconds histogram" in metrics.text
    assert "servermind_command_latency_seconds_bucket" in metrics.text
    assert "# TYPE servermind_command_latency_seconds_bucket" not in metrics.text


def test_audit_chain_anchor_and_tamper_detection(client: TestClient):
    headers = _operator(client)
    state = client.app.state.servermind
    state.audit.emit(
        category="SECURITY",
        level="INFO",
        action="observability.chain_test",
        message="chain entry",
        actor_type="OPERATOR",
    )
    state.audit.flush()

    integrity = client.get("/api/v1/observability/audit/integrity", headers=headers).json()
    assert integrity["valid"] is True
    assert integrity["verified"] >= 1

    anchor = client.post(
        "/api/v1/observability/audit/anchor", headers=headers, json={"note": "baseline"}
    )
    assert anchor.status_code == 201
    anchors = client.get("/api/v1/observability/audit/anchors", headers=headers).json()
    assert anchors

    with session_scope() as db:
        row = db.query(AuditEvent).order_by(AuditEvent.seq.asc()).first()
        assert row is not None
        row.message = "tampered"
    broken = client.get("/api/v1/observability/audit/integrity", headers=headers).json()
    assert broken["valid"] is False
    assert broken["broken"]["reason"] in {"entry_hash_mismatch", "previous_hash_mismatch"}


def test_observability_views_and_slo_lifecycle(client: TestClient):
    headers = _operator(client)
    published_id = _server(client)
    _seed_metrics(client, published_id)

    forecast = client.get(
        "/api/v1/observability/forecast?metric=disk_percent", headers=headers
    ).json()
    assert forecast["items"]
    assert forecast["items"][0]["samples"] >= 12

    anomalies = client.get("/api/v1/observability/anomalies", headers=headers).json()
    assert any(item["metric"] == "cpu_percent" for item in anomalies["items"])

    latency = client.get("/api/v1/observability/latency?hours=24", headers=headers).json()
    assert latency["overall"]["count"] >= 1
    assert latency["overall"]["p95_ms"] > 0
    assert latency["overall"]["histogram"]

    cost = client.get("/api/v1/observability/cost?days=30", headers=headers).json()
    assert cost["total_estimated_cost"] >= 0
    assert cost["agents"]

    created = client.post(
        "/api/v1/observability/slos",
        headers=headers,
        json={
            "name": "Observed success rate",
            "kind": "success_rate",
            "target": 99.0,
            "window_days": 30,
        },
    )
    assert created.status_code == 201
    slo_id = created.json()["id"]
    status = client.get("/api/v1/observability/slos/status", headers=headers).json()
    card = next(item for item in status if item["id"] == slo_id)
    assert card["status"]["total"] >= 1
    assert 0 <= card["status"]["budget_remaining"] <= 100

    updated = client.put(
        f"/api/v1/observability/slos/{slo_id}", headers=headers, json={"target": 95.0}
    )
    assert updated.status_code == 200
    assert updated.json()["target"] == 95.0
    assert client.delete(f"/api/v1/observability/slos/{slo_id}", headers=headers).status_code == 204


def test_timeline_correlation_and_saved_searches(client: TestClient):
    headers = _operator(client)
    published_id = _server(client, alias="obs-timeline")
    _seed_metrics(client, published_id)
    state = client.app.state.servermind
    state.audit.emit(
        category="COMMAND",
        level="WARNING",
        action="command.finished",
        message="timeline marker",
        published_server_id=published_id,
        correlation_id="corr-timeline",
        actor_type="OPERATOR",
    )
    state.audit.flush()

    timeline = client.get(
        f"/api/v1/observability/timeline?published_server_id={published_id}", headers=headers
    ).json()
    assert timeline["events"]
    kinds = {event["kind"] for event in timeline["events"]}
    assert "audit" in kinds
    assert "command" in kinds

    found = client.get(
        "/api/v1/observability/correlation/corr-timeline", headers=headers
    ).json()
    assert found["found"] is True
    assert found["audit"]
    assert found["timeline"]

    search = client.get(
        "/api/v1/observability/correlations?q=timeline", headers=headers
    ).json()
    assert any(item["correlation_id"] == "corr-timeline" for item in search)

    saved = client.post(
        "/api/v1/observability/saved-searches",
        headers=headers,
        json={"name": "Warnings", "kind": "audit", "query": {"level": "WARNING", "limit": 50}},
    )
    assert saved.status_code == 201
    run = client.post(
        f"/api/v1/observability/saved-searches/{saved.json()['id']}/run", headers=headers
    ).json()
    assert run["items"]
    assert client.delete(
        f"/api/v1/observability/saved-searches/{saved.json()['id']}", headers=headers
    ).status_code == 204


def test_recording_playback_siem_and_otlp(client: TestClient):
    headers = _operator(client)
    state = client.app.state.servermind
    with session_scope() as db:
        recording = SessionRecording(
            connection_id="conn-rec",
            actor_type="AGENT",
            actor_name="recorder",
            entries=[
                {
                    "at": "2026-01-01T00:00:00+00:00",
                    "command": "uptime",
                    "status": "COMPLETED",
                    "exit_code": 0,
                    "duration_ms": 12,
                    "stdout": "up 3 days",
                },
                {
                    "at": "2026-01-01T00:00:02+00:00",
                    "command": "df -h",
                    "status": "COMPLETED",
                    "exit_code": 0,
                    "duration_ms": 20,
                    "stdout": "/dev/sda1 50%",
                },
            ],
        )
        db.add(recording)
        db.flush()
        recording_id = recording.id

    playback = client.get(
        f"/api/v1/observability/recordings/{recording_id}/playback", headers=headers
    ).json()
    assert len(playback["events"]) == 2
    assert playback["duration_ms"] == 2000
    assert playback["asciicast"].startswith("{")

    state.audit.emit(
        category="SECURITY",
        level="CRITICAL",
        action="siem.test",
        message="siem marker",
        actor_type="OPERATOR",
    )
    state.audit.flush()
    siem = client.get(
        "/api/v1/observability/export/siem?format=jsonl&limit=50", headers=headers
    )
    assert siem.status_code == 200
    assert "siem marker" in siem.text
    cef = client.get("/api/v1/observability/export/siem?format=cef&limit=50", headers=headers)
    assert "CEF:0|ServerMind" in cef.text

    client.get("/api/v1/health", headers=headers)
    otlp = client.get("/api/v1/observability/export/otlp", headers=headers).json()
    assert otlp["resourceSpans"]
    assert otlp["resourceSpans"][0]["scopeSpans"][0]["spans"]


def test_alert_rule_channels_roundtrip(client: TestClient):
    headers = _operator(client)
    created = client.post(
        "/api/v1/fleet/alert-rules",
        headers=headers,
        json={
            "name": "Channel rule",
            "metric": "cpu_percent",
            "operator": ">",
            "threshold": 80,
            "severity": "warning",
            "channels": [
                {"kind": "slack", "target": "https://hooks.example.invalid/x", "enabled": True}
            ],
        },
    )
    assert created.status_code == 201, created.text
    rule_id = created.json()["id"]
    assert created.json()["channels"][0]["kind"] == "slack"
    rules = client.get("/api/v1/fleet/alert-rules", headers=headers).json()
    assert any(item["id"] == rule_id and item["channels"] for item in rules)
    updated = client.put(
        f"/api/v1/fleet/alert-rules/{rule_id}",
        headers=headers,
        json={"channels": [{"kind": "email", "target": "ops@example.com", "enabled": False}]},
    )
    assert updated.status_code == 200
    assert updated.json()["channels"][0]["kind"] == "email"
    assert updated.json()["channels"][0]["enabled"] is False
    assert client.delete(
        f"/api/v1/fleet/alert-rules/{rule_id}", headers=headers
    ).status_code == 204


def test_alert_delivery_records_failure_without_external_network(client: TestClient):
    headers = _operator(client)
    state = client.app.state.servermind
    delivery = state.observability.dispatch_alert(
        message="delivery test",
        channels=[{"kind": "webhook", "target": "http://127.0.0.1:9/hook", "enabled": True}],
        severity="warning",
        detail={"test": True},
    )[0]
    assert delivery["status"] == "FAILED"
    deliveries = client.get(
        "/api/v1/observability/alerts/deliveries", headers=headers
    ).json()
    assert any(item["status"] == "FAILED" for item in deliveries)


def test_log_tail_command_builder_and_lease_capability():
    from servermind.core.errors import ValidationError
    from servermind.services.observability import ObservabilityService

    journal = ObservabilityService._tail_command(
        source="journal", lines=50, unit="nginx.service", path=None, container=None, grep=None
    )
    assert "journalctl" in journal and "-u nginx.service" in journal
    file_command = ObservabilityService._tail_command(
        source="file", lines=10, unit=None, path="/var/log/app.log", container=None, grep="error"
    )
    assert "tail -n 10" in file_command and "grep -i" in file_command
    docker = ObservabilityService._tail_command(
        source="docker", lines=5, unit=None, path=None, container="api", grep=None
    )
    assert docker.startswith("docker logs")
    with pytest.raises(ValidationError):
        ObservabilityService._tail_command(
            source="journal", lines=5, unit="bad unit; rm", path=None, container=None, grep=None
        )


def test_agent_observability_tools(client: TestClient):
    headers = _operator(client)
    created = client.post(
        "/api/v1/agents", headers=headers, json={"name": "obs-reader", "profile": "observer"}
    ).json()
    key = created["api_key"]

    def call(method: str, **args: object):
        return client.post(
            "/api/v1/agent/ops",
            headers={"Authorization": f"Bearer {key}"},
            json={"method": method, "args": args},
        )

    caps = call("get_capabilities")
    assert caps.status_code == 200, caps.text
    names = {tool["name"] for tool in caps.json()["tools"]}
    assert {"list_traces", "get_trace", "search_correlation"} <= names

    traces = call("list_traces", limit=5)
    assert traces.status_code == 200, traces.text
    assert "traces" in traces.json()
    correlation = call("search_correlation", correlation_id="missing-correlation")
    assert correlation.status_code == 200, correlation.text
    assert correlation.json()["correlation_id"] == "missing-correlation"


def test_contention_metrics(client: TestClient):
    headers = _operator(client)
    published_id = _server(client, alias="obs-contention")
    state = client.app.state.servermind
    agent = state.agents.create(name="obs-agent")
    now = datetime.now(UTC)
    with session_scope() as db:
        db.add(
            LeaseQueue(
                published_server_id=published_id,
                agent_id=agent["id"],
                status="GRANTED",
                created_at=now - timedelta(minutes=5),
                granted_at=now - timedelta(minutes=4),
                expires_at=now + timedelta(hours=1),
            )
        )
        db.add(
            LeaseQueue(
                published_server_id=published_id,
                agent_id=agent["id"],
                status="WAITING",
                created_at=now - timedelta(minutes=1),
                expires_at=now + timedelta(hours=1),
            )
        )
    contention = client.get("/api/v1/observability/contention?days=30", headers=headers).json()
    assert contention["queue"]["requests"] >= 2
    assert contention["queue"]["granted"] >= 1
    assert contention["queue"]["avg_wait_sec"] > 0
    assert contention["servers"]


def test_trace_store_records_child_spans(client: TestClient):
    headers = _operator(client)
    state = client.app.state.servermind
    state.observability.record_span(
        {
            "trace_id": "a" * 32,
            "span_id": "b" * 16,
            "parent_span_id": None,
            "name": "test.root",
            "kind": "internal",
            "component": "test",
            "status": "OK",
            "start_at": datetime.now(UTC),
            "end_at": datetime.now(UTC),
            "duration_ms": 1.0,
            "actor_type": "SYSTEM",
            "actor_name": None,
            "agent_id": None,
            "lease_id": None,
            "published_server_id": None,
            "workflow_execution_id": None,
            "correlation_id": "corr-span",
            "attributes": {"answer": 42},
            "events": [],
        }
    )
    traces = client.get(
        "/api/v1/observability/traces?correlation_id=corr-span", headers=headers
    ).json()
    assert traces
    assert traces[0]["span_count"] == 1
    with session_scope() as db:
        assert db.query(TraceSpan).count() >= 1
        assert db.query(ServiceObjective).count() >= 2
