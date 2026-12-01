from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient

from servermind.core.config import RuntimeConfig
from servermind.db.models import CommandRecord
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


def test_worker_pool_runs_durable_job(client: TestClient):
    headers = _operator(client)
    state = client.app.state.servermind
    job = state.scale.enqueue("callback", {"value": 1}, priority=90)
    assert job["status"] == "PENDING"
    status = "PENDING"
    for _ in range(40):
        time.sleep(0.1)
        current = client.get(f"/api/v1/scale/jobs/{job['id']}", headers=headers).json()
        status = current["status"]
        if status in {"SUCCEEDED", "FAILED"}:
            break
    assert status == "SUCCEEDED"
    listed = client.get("/api/v1/scale/jobs?limit=10", headers=headers).json()
    assert listed
    duplicate = state.scale.enqueue("callback", {}, idempotency_key="scale-idem")
    duplicate_again = state.scale.enqueue("callback", {}, idempotency_key="scale-idem")
    assert duplicate["id"] == duplicate_again["id"]


def test_cache_outputs_and_overview(client: TestClient):
    headers = _operator(client)
    state = client.app.state.servermind
    assert state.scale.cached("key", lambda: 41) == 41
    assert state.scale.cached("key", lambda: 42) == 41
    assert state.scale.cache.stats()["hits"] >= 1
    output = state.scale.store_output("hello scale", name="test")
    assert output["bytes"] == 11
    assert client.get(f"/api/v1/scale/outputs/{output['id']}", headers=headers).text == "hello scale"
    overview = client.get("/api/v1/scale/overview", headers=headers).json()
    assert overview["worker_id"]
    assert overview["gateway"]["stateless"] is True
    assert overview["events"]["bounded"] is True


def test_load_harness_and_partitions(client: TestClient):
    headers = _operator(client)
    state = client.app.state.servermind
    result = state.scale.load_test(lambda _index: None, concurrency=20, iterations=100)
    assert result["iterations"] == 100
    assert result["errors"] == 0
    assert result["p95_ms"] >= 0
    with session_scope() as db:
        for index in range(3):
            db.add(
                CommandRecord(
                    command_id=f"scale-{index}",
                    command_preview="uname -a",
                    status="COMPLETED",
                    exit_code=0,
                    duration_ms=12,
                )
            )
    rolled = client.post("/api/v1/scale/partitions/rollup", headers=headers).json()
    assert rolled["groups"] >= 1
    partitions = client.get("/api/v1/scale/partitions", headers=headers).json()
    assert partitions["rollups"]
    fairness = client.get("/api/v1/scale/fairness", headers=headers).json()
    assert "policy" in fairness


def test_admission_controls_are_visible(client: TestClient):
    headers = _operator(client)
    state = client.app.state.servermind
    state.scale.admit(accepted=True)
    state.scale.admit(accepted=False)
    snapshot = client.get("/api/v1/scale/admission", headers=headers).json()
    assert snapshot["accepted"] >= 1
    assert snapshot["rejected"] >= 1
    assert snapshot["max_queue"] >= 1
