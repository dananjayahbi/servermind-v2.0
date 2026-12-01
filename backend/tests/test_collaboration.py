from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from servermind.core.config import RuntimeConfig
from servermind.db.models import Agent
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


def test_comments_handoffs_presence_and_shares(client: TestClient):
    headers = _operator(client)
    comment = client.post(
        "/api/v1/collaboration/comments",
        headers=headers,
        json={"entity_type": "run", "entity_id": "run-1", "body": "Health looked clean."},
    ).json()
    listed = client.get(
        "/api/v1/collaboration/comments?entity_type=run&entity_id=run-1", headers=headers
    ).json()
    assert listed[0]["body"] == "Health looked clean."
    resolved = client.post(
        f"/api/v1/collaboration/comments/{comment['id']}/resolve", headers=headers
    ).json()
    assert resolved["resolved"] is True

    handoff = client.post(
        "/api/v1/collaboration/handoffs",
        headers=headers,
        json={"body": "Watch the canary for 20 minutes.", "scope_type": "release", "scope_id": "rel-1"},
    ).json()
    ack = client.post(
        f"/api/v1/collaboration/handoffs/{handoff['id']}/ack", headers=headers
    ).json()
    assert ack["status"] == "ACKNOWLEDGED"

    presence = client.post(
        "/api/v1/collaboration/presence", headers=headers, json={"location": "/deployments"}
    ).json()
    assert presence["location"] == "/deployments"
    assert client.get("/api/v1/collaboration/presence", headers=headers).json()

    share = client.post(
        "/api/v1/collaboration/shares",
        headers=headers,
        json={"scope_type": "run", "scope_id": "run-1", "ttl_seconds": 3600},
    ).json()
    assert share["token"]
    assert share["url"].startswith("/share?token=")
    resolved_share = client.get(
        f"/api/v1/collaboration/shares/resolve/{share['token']}"
    ).json()
    assert resolved_share["scope_id"] == "run-1"
    assert resolved_share["uses"] == 1
    client.post(f"/api/v1/collaboration/shares/{share['id']}/revoke", headers=headers)
    rejected = client.get(f"/api/v1/collaboration/shares/resolve/{share['token']}")
    assert rejected.status_code == 404


def test_oncall_incidents_teams_reviews_and_postmortems(client: TestClient):
    headers = _operator(client)
    schedule = client.post(
        "/api/v1/collaboration/oncall",
        headers=headers,
        json={"name": "Primary", "members": ["alice", "bob"], "rotation_hours": 12},
    ).json()
    current = client.get("/api/v1/collaboration/oncall/current", headers=headers).json()
    assert current[0]["current"] in {"alice", "bob"}
    assert schedule["members"] == ["alice", "bob"]

    incident = client.post(
        "/api/v1/collaboration/incidents",
        headers=headers,
        json={"name": "DB latency", "linked_type": "deployment", "linked_id": "run-1"},
    ).json()
    client.post(
        "/api/v1/collaboration/comments",
        headers=headers,
        json={"entity_type": "incident", "entity_id": incident["id"], "body": "Investigating."},
    )
    closed = client.post(
        f"/api/v1/collaboration/incidents/{incident['id']}/close",
        headers=headers,
        json={"note": "Recovered."},
    ).json()
    assert closed["status"] == "CLOSED"

    team = client.post(
        "/api/v1/collaboration/teams",
        headers=headers,
        json={"name": "Platform", "members": ["alice"], "permissions": {"deploy": True}},
    ).json()
    assert team["name"] == "Platform"
    updated = client.put(
        f"/api/v1/collaboration/teams/{team['id']}",
        headers=headers,
        json={"members": ["alice", "bob"]},
    ).json()
    assert "bob" in updated["members"]

    review = client.post(
        "/api/v1/collaboration/reviews",
        headers=headers,
        json={"name": "Q4 access review", "entry_ids": ["a1", "a2"]},
    ).json()
    signed = client.post(
        f"/api/v1/collaboration/reviews/{review['id']}/sign-off", headers=headers
    ).json()
    assert signed["status"] == "SIGNED_OFF"

    template = client.post(
        "/api/v1/collaboration/postmortem-templates",
        headers=headers,
        json={"name": "Standard", "sections": [{"title": "Timeline"}]},
    ).json()
    postmortem = client.post(
        "/api/v1/collaboration/postmortems",
        headers=headers,
        json={"title": "DB latency incident", "content": "# Timeline\n- 12:00 alert", "template_id": template["id"]},
    ).json()
    signed_postmortem = client.post(
        f"/api/v1/collaboration/postmortems/{postmortem['id']}/sign-off", headers=headers
    ).json()
    assert signed_postmortem["status"] == "SIGNED_OFF"


def test_approval_quorum_records_votes(client: TestClient):
    headers = _operator(client)
    state = client.app.state.servermind
    agent_data = state.agents.create(name="quorum-agent", profile="observer")
    with session_scope() as db:
        agent = db.get(Agent, agent_data["id"])
        assert agent is not None
    approval = state.approvals.request(
        agent,
        action="execute_command",
        summary="Quorum test",
        required_approvals=2,
        risk_level="high",
        risk_score=70,
    )
    assert approval["required_approvals"] == 2
    first = state.approvals.resolve(approval["id"], approved=True, actor="alice", note="ok")
    assert first["status"] == "PENDING"
    second = state.approvals.resolve(approval["id"], approved=True, actor="bob", note="ok")
    assert second["status"] == "APPROVED"
    votes = client.get(
        f"/api/v1/collaboration/approval-votes/{approval['id']}", headers=headers
    ).json()
    assert votes["approvals"] == 2
    assert {item["voter"] for item in votes["votes"]} == {"alice", "bob"}
    # A duplicate vote by the same operator is idempotent.
    duplicate = state.approvals.resolve(approval["id"], approved=True, actor="bob")
    assert duplicate["status"] == "APPROVED"
