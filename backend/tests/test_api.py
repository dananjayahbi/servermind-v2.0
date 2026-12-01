from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from servermind.core.config import RuntimeConfig
from servermind.main import create_app


@pytest.fixture()
def client(config: RuntimeConfig):
    app = create_app(config)
    with TestClient(app) as test_client:
        yield test_client


def _token(client: TestClient) -> dict[str, str]:
    response = client.get("/api/v1/auth/session")
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['token']}"}


def test_health_and_auth(client: TestClient):
    health = client.get("/api/v1/health")
    assert health.status_code == 200
    assert health.json()["database"] is True
    assert client.get("/api/v1/profiles").status_code == 401
    headers = _token(client)
    assert client.get("/api/v1/profiles", headers=headers).status_code == 200


def test_profile_agent_and_lease_api(client: TestClient):
    headers = _token(client)
    profile = client.post(
        "/api/v1/profiles",
        headers=headers,
        json={
            "display_name": "API server",
            "hostname": "127.0.0.1",
            "port": 2222,
            "username": "deploy",
            "auth_method": "password",
            "password": "secret",
        },
    )
    assert profile.status_code == 201, profile.text
    agent = client.post(
        "/api/v1/agents",
        headers=headers,
        json={"name": "api-agent", "expires_in_days": 30},
    )
    assert agent.status_code == 201, agent.text
    key = agent.json()["api_key"]
    agent_headers = {"Authorization": f"Bearer {key}"}
    servers = client.get("/api/v1/agent/servers", headers=agent_headers)
    assert servers.status_code == 200
    assert len(servers.json()["unpublished_profiles"]) == 1
    assert client.get("/api/v1/agent/servers").status_code == 401


def test_agent_scopes_are_enforced(client: TestClient):
    headers = _token(client)
    agent = client.post(
        "/api/v1/agents",
        headers=headers,
        json={"name": "read-only", "scopes": ["servers:read"]},
    )
    agent_headers = {"Authorization": f"Bearer {agent.json()['api_key']}"}
    assert client.get("/api/v1/agent/servers", headers=agent_headers).status_code == 200
    denied = client.post(
        "/api/v1/agent/leases",
        headers=agent_headers,
        json={"server": "anything"},
    )
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] in {"FORBIDDEN", "TOOL_NOT_ALLOWED"}


def test_fleet_api_smoke(client: TestClient):
    headers = _token(client)
    profile = client.post(
        "/api/v1/profiles",
        headers=headers,
        json={
            "display_name": "Fleet API host",
            "hostname": "10.0.0.50",
            "port": 22,
            "username": "deploy",
            "auth_method": "password",
            "password": "secret",
            "environment": "prod",
        },
    )
    assert profile.status_code == 201, profile.text
    profile_id = profile.json()["id"]
    assert client.get("/api/v1/fleet/overview", headers=headers).status_code == 200
    health = client.get("/api/v1/fleet/health", headers=headers)
    assert health.status_code == 200
    assert health.json()["servers"][0]["environment"] == "prod"
    group = client.post(
        "/api/v1/fleet/groups",
        headers=headers,
        json={"name": "prod-web", "member_ids": [profile_id]},
    )
    assert group.status_code == 201, group.text
    preview = client.post(
        "/api/v1/fleet/imports/preview",
        headers=headers,
        json={
            "source": "csv",
            "content": "name,host,user,key\ncsv-host,10.0.0.60,deploy,/keys/csv\n",
        },
    )
    assert preview.status_code == 200, preview.text
    assert preview.json()["summary"]["valid"] == 1
    discovery = client.post(
        "/api/v1/fleet/discovery",
        headers=headers,
        json={"cidr": "192.168.50.0/30", "ports": [22]},
    )
    assert discovery.status_code == 201, discovery.text
    assert discovery.json()["status"] == "PENDING_APPROVAL"
    maintenance = client.post(
        f"/api/v1/profiles/{profile_id}/maintenance",
        headers=headers,
        json={"enabled": True, "note": "test"},
    )
    assert maintenance.status_code == 200
    assert maintenance.json()["maintenance_mode"] is True


def test_workflow_automation_api(client: TestClient):
    headers = _token(client)
    profile = client.post(
        "/api/v1/profiles",
        headers=headers,
        json={
            "display_name": "Workflow API host",
            "hostname": "127.0.0.1",
            "port": 2222,
            "username": "deploy",
            "auth_method": "password",
            "password": "secret",
        },
    )
    assert profile.status_code == 201
    workflow = client.post(
        "/api/v1/workflows",
        headers=headers,
        json={
            "name": "API automation",
            "nodes": [
                {
                    "id": "start",
                    "type": "trigger",
                    "position": {"x": 0, "y": 0},
                    "data": {"label": "Start"},
                },
                {
                    "id": "cmd",
                    "type": "command",
                    "position": {"x": 200, "y": 0},
                    "data": {"label": "Echo", "command": "echo api"},
                },
            ],
            "edges": [{"id": "e1", "source": "start", "target": "cmd"}],
            "variables": [],
            "inputs": [],
            "outputs": {"message": "{{node.cmd.output}}"},
            "limits": {"max_parallel_nodes": 2},
        },
    )
    assert workflow.status_code == 201, workflow.text
    workflow_id = workflow.json()["id"]
    published = client.post(
        f"/api/v1/workflows/{workflow_id}/publish",
        headers=headers,
        json={"notes": "api"},
    )
    assert published.status_code == 200, published.text
    versions = client.get(f"/api/v1/workflows/{workflow_id}/versions", headers=headers)
    assert versions.status_code == 200
    assert versions.json()[0]["version"] == 2
    secret = client.post(
        "/api/v1/workflow-secrets",
        headers=headers,
        json={"name": "API_SECRET", "value": "hidden"},
    )
    assert secret.status_code == 201, secret.text
    listed = client.get("/api/v1/workflow-secrets", headers=headers)
    assert listed.status_code == 200
    assert listed.json()[0]["name"] == "API_SECRET"
    trigger = client.post(
        f"/api/v1/workflows/{workflow_id}/triggers",
        headers=headers,
        json={"name": "hook", "kind": "webhook", "config": {}},
    )
    assert trigger.status_code == 201, trigger.text
    assert trigger.json()["secret"]
    snippets = client.get("/api/v1/workflow-snippets", headers=headers)
    assert snippets.status_code == 200
    approvals = client.get("/api/v1/workflow-approvals", headers=headers)
    assert approvals.status_code == 200


def test_mcp_requires_agent_key(client: TestClient):
    headers = _token(client)
    agent = client.post(
        "/api/v1/agents",
        headers=headers,
        json={"name": "mcp-agent"},
    )
    key = agent.json()["api_key"]
    assert client.post("/mcp", json={}).status_code == 401
    response = client.post(
        "/mcp",
        headers={
            "Authorization": f"Bearer {key}",
            "Accept": "application/json, text/event-stream",
            "Content-Type": "application/json",
        },
        json={
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "test", "version": "1.0"},
            },
        },
    )
    assert response.status_code == 200, response.text
    assert "text/event-stream" in response.headers.get("content-type", "")


def test_workflow_crud_and_templates(client: TestClient):
    headers = _token(client)
    templates = client.get("/api/v1/workflows/templates", headers=headers)
    assert templates.status_code == 200
    assert len(templates.json()) >= 3
    created = client.post(
        "/api/v1/workflows",
        headers=headers,
        json={
            "name": "Smoke",
            "nodes": [
                {
                    "id": "t",
                    "type": "trigger",
                    "position": {"x": 0, "y": 0},
                    "data": {"label": "Start"},
                },
                {
                    "id": "c",
                    "type": "command",
                    "position": {"x": 200, "y": 0},
                    "data": {"label": "Run", "command": "echo hello"},
                },
            ],
            "edges": [{"id": "e", "source": "t", "target": "c"}],
            "variables": [],
            "tags": ["smoke"],
        },
    )
    assert created.status_code == 201, created.text
    workflow_id = created.json()["id"]
    assert client.get(f"/api/v1/workflows/{workflow_id}", headers=headers).status_code == 200
    assert (
        client.post(f"/api/v1/workflows/{workflow_id}/duplicate", headers=headers).status_code
        == 201
    )
    assert client.delete(f"/api/v1/workflows/{workflow_id}", headers=headers).status_code == 204


def test_settings_round_trip(client: TestClient):
    headers = _token(client)
    response = client.put("/api/v1/settings", headers=headers, json={"lease_default_ttl_sec": 1200})
    assert response.status_code == 200
    assert response.json()["lease_default_ttl_sec"] == 1200
    assert (
        client.put("/api/v1/settings", headers=headers, json={"theme": "dark"}).status_code == 422
    )
    reset = client.post("/api/v1/settings/reset", headers=headers)
    assert reset.status_code == 200
    assert reset.json()["port"] == 47831
    assert reset.json()["lease_default_ttl_sec"] == 900
