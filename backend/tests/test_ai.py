from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from servermind.core.config import RuntimeConfig
from servermind.db.models import (
    AuditEvent,
    CommandRecord,
    DeploymentRelease,
    DeploymentRun,
    DeploymentTarget,
    ServerProfile,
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


def test_ai_explain_draft_triage_and_search(client: TestClient):
    headers = _operator(client)
    risky = client.post(
        "/api/v1/ai/explain", headers=headers, json={"command": "rm -rf /"}
    ).json()
    assert risky["irreversible"] is True
    assert risky["risk_score"] >= 60
    assert risky["decision"]["kind"] == "command_explain"
    safe = client.post("/api/v1/ai/explain", headers=headers, json={"command": "uname -a"}).json()
    assert safe["risk_score"] < risky["risk_score"]

    draft = client.post(
        "/api/v1/ai/workflows/draft",
        headers=headers,
        json={"prompt": "Check disk usage and run `df -h`", "save": False},
    ).json()
    assert draft["draft"]["nodes"]
    assert any("df -h" in str(node) for node in draft["draft"]["nodes"])
    assert draft["decision"]["kind"] == "workflow_draft"

    triage = client.get("/api/v1/ai/triage", headers=headers).json()
    assert triage["severity"] in {"low", "medium", "high"}
    assert "summary" in triage
    anomalies = client.get("/api/v1/ai/anomalies", headers=headers).json()
    assert "anomalies" in anomalies
    search = client.get("/api/v1/ai/search?q=workflow", headers=headers).json()
    assert search["query"] == "workflow"
    decisions = client.get("/api/v1/ai/decisions", headers=headers).json()
    assert len(decisions) >= 4


def test_ai_memory_runbooks_evals_and_autonomy(client: TestClient):
    headers = _operator(client)
    with session_scope() as db:
        profile = ServerProfile(
            display_name="ai-host",
            hostname="127.0.0.1",
            port=22,
            username="root",
            auth_method="password",
            password_enc="x",
        )
        db.add(profile)
        db.flush()
        for index in range(3):
            db.add(
                CommandRecord(
                    command_id=f"ai-{index}",
                    command_preview="systemctl status nginx",
                    status="COMPLETED",
                    exit_code=0,
                    published_server_id=None,
                )
            )
    memory = client.put(
        "/api/v1/ai/memory/published-1",
        headers=headers,
        json={"key": "runbook", "value": {"step": "check nginx"}},
    ).json()
    assert memory["key"] == "runbook"
    loaded = client.get("/api/v1/ai/memory/published-1", headers=headers).json()
    assert loaded["entries"][0]["value"]["step"] == "check nginx"

    suggestions = client.get("/api/v1/ai/runbooks/suggest", headers=headers).json()
    assert any(item["content"] == "systemctl status nginx" for item in suggestions["suggestions"])

    evals = client.get("/api/v1/ai/evals/run", headers=headers).json()
    assert evals["score"] >= 75
    regression = client.get("/api/v1/ai/regression", headers=headers).json()
    assert regression["tool_count"] >= 20

    updated = client.put(
        "/api/v1/ai/autonomy",
        headers=headers,
        json={
            "level": "approve",
            "policies": [
                {
                    "id": "restart-on-error",
                    "name": "Restart on repeated errors",
                    "when": {"pattern": "nginx", "min_count": 1},
                    "action": {"type": "workflow", "workflow_id": "wf-1"},
                    "autonomy": "approve",
                }
            ],
        },
    ).json()
    assert updated["level"] == "approve"
    assert updated["policies"][0]["id"] == "restart-on-error"


def test_ai_deploy_risk_release_notes_and_self_heal(client: TestClient):
    headers = _operator(client)
    with session_scope() as db:
        profile = ServerProfile(
            display_name="risk-host",
            hostname="127.0.0.2",
            port=22,
            username="root",
            auth_method="password",
            password_enc="x",
        )
        db.add(profile)
        db.flush()
        target = DeploymentTarget(
            name="risk-target",
            profile_id=profile.id,
            app_name="api",
            stack="custom",
            app_root="/var/www/api",
            retention_count=3,
        )
        db.add(target)
        db.flush()
        release = DeploymentRelease(
            release_id="rel-ai-1",
            target_id=target.id,
            app_name="api",
            artifact_sha256="a" * 64,
            file_count=400,
            migrations=[{"id": "m1"}],
            dependencies=["fastapi"],
        )
        db.add(release)
        db.flush()
        db.add(
            DeploymentRun(
                target_id=target.id,
                release_id="rel-ai-1",
                status="FAILED",
                phase="health",
                outcome="failed",
                correlation_id="ai-test-correlation",
            )
        )
    risk = client.get(
        f"/api/v1/ai/deploy-risk?release_id=rel-ai-1&target_id={target.id}", headers=headers
    ).json()
    assert risk["score"] > 0
    assert risk["level"] in {"low", "medium", "high"}
    notes = client.get("/api/v1/ai/release-notes/rel-ai-1", headers=headers).json()
    assert "Release rel-ai-1" in notes["markdown"]

    with session_scope() as db:
        db.add(
            AuditEvent(
                ts=datetime.now(UTC) - timedelta(minutes=5),
                category="DEPLOYMENT",
                level="ERROR",
                action="deployment.health_failed",
                message="nginx health failed",
            )
        )
    healed = client.get("/api/v1/ai/self-heal", headers=headers).json()
    assert healed["autonomy"] in {"suggest", "approve", "execute", "self_heal"}


def test_ai_chat_ops_plan_over_agent_api(client: TestClient):
    state = client.app.state.servermind
    agent = state.agents.create(
        name="ai-chat-agent",
        profile="observer",
        scopes=["context:write"],
    )
    response = client.post(
        "/api/v1/agent/ops",
        headers={"Authorization": f"Bearer {agent['api_key']}"},
        json={"method": "chat_ops", "args": {"message": "list servers", "execute": False}},
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["steps"][0]["tool"] == "list_servers"
    assert payload["execute"] is False
    capabilities = client.post(
        "/api/v1/agent/ops",
        headers={"Authorization": f"Bearer {agent['api_key']}"},
        json={"method": "get_capabilities", "args": {}},
    ).json()
    assert "chat_ops" in {tool["name"] for tool in capabilities["tools"]}
