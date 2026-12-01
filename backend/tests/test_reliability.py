from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from servermind.core.config import RuntimeConfig
from servermind.db.models import BackgroundJob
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


def test_health_board_dependencies_and_history(client: TestClient):
    headers = _operator(client)
    status = client.get("/api/v1/reliability/status", headers=headers).json()
    assert status["status"] in {"ok", "degraded"}
    assert status["dependencies"]["checks"]
    assert status["supervisor"]["headless"] is True
    assert status["restore_drills"]["interval_hours"] >= 1
    sample = client.post("/api/v1/reliability/synthetic", headers=headers).json()
    assert sample["at"]
    history = client.get("/api/v1/reliability/history", headers=headers).json()
    assert history
    deps = client.get("/api/v1/reliability/dependencies", headers=headers).json()
    assert any(item["name"] == "database" for item in deps["checks"])


def test_circuit_breaker_and_chaos(client: TestClient):
    headers = _operator(client)
    state = client.app.state.servermind
    for _ in range(state.reliability.breakers.failure_threshold):
        state.reliability.breakers.record("bad-host", success=False, error="timeout")
    breaker = client.get("/api/v1/reliability/breakers?key=bad-host", headers=headers).json()
    assert breaker["state"] == "OPEN"
    reset = client.post(
        "/api/v1/reliability/breakers/reset", headers=headers, json={"key": "bad-host"}
    ).json()
    assert reset["breakers"] == []
    scenarios = client.get("/api/v1/reliability/chaos", headers=headers).json()
    assert {item["id"] for item in scenarios} >= {
        "backend-restart",
        "ssh-timeout",
        "event-drop",
        "backup-corruption",
    }
    for scenario in ("ssh-timeout", "event-drop", "backend-restart", "backup-corruption"):
        result = client.post(
            f"/api/v1/reliability/chaos/{scenario}", headers=headers
        ).json()
        assert result["passed"] is True, result


def test_restore_drill_and_error_budgets(client: TestClient):
    headers = _operator(client)
    backup = client.post(
        "/api/v1/data/backups", headers=headers, json={"kind": "manual", "note": "drill"}
    ).json()
    drill = client.post(
        "/api/v1/reliability/restore-drill",
        headers=headers,
        json={"backup_id": backup["id"]},
    ).json()
    assert drill["passed"] is True
    assert drill["drill"]["verification"]["integrity"] is True
    removed = client.delete("/api/v1/reliability/restore-drill/copy", headers=headers).json()
    assert removed["deleted"] is True
    budgets = client.get("/api/v1/reliability/error-budgets", headers=headers).json()
    assert budgets["available"] is True
    assert isinstance(budgets["alerts"], list)
    assert budgets["threshold_percent"] >= 1


def test_runbooks_run_automated_diagnostics(client: TestClient):
    headers = _operator(client)
    runbooks = client.get("/api/v1/reliability/runbooks", headers=headers).json()
    assert any(item["signature"] == "SCHEMA_TOO_NEW" for item in runbooks)
    result = client.post(
        "/api/v1/reliability/runbooks/SCHEMA_TOO_NEW", headers=headers, json={}
    ).json()
    assert result["ok"] is True
    assert any(step["step"] == "schema-version" for step in result["steps"])


def test_startup_reconcile_requeues_orphaned_jobs(client: TestClient):
    headers = _operator(client)
    with session_scope() as db:
        job = BackgroundJob(
            kind="callback",
            payload={},
            status="RUNNING",
            worker="dead-worker",
            attempts=1,
            max_attempts=3,
        )
        db.add(job)
        db.flush()
        job_id = job.id
    reconciled = client.post("/api/v1/reliability/reconcile", headers=headers).json()
    assert job_id in reconciled["jobs"]["requeued"]
    with session_scope() as db:
        row = db.get(BackgroundJob, job_id)
        if row is not None:
            db.delete(row)
    result = client.post("/api/v1/reliability/resume-interrupted", headers=headers, json={}).json()
    assert result["resumed"] == 0
    assert result["failed"] == []


def test_degradation_tracking_is_visible(client: TestClient):
    headers = _operator(client)
    state = client.app.state.servermind
    state.reliability.record_degradation("metrics", "test failure")
    board = client.get("/api/v1/reliability/status", headers=headers).json()
    assert any(item["component"] == "metrics" for item in board["degradations"])
    assert board["status"] == "degraded"
    cleared = state.reliability.clear_degradation("metrics")
    assert cleared["degradations"] == []
