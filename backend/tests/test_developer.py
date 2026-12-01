from __future__ import annotations

import hashlib
import hmac
import json
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from servermind.core.config import RuntimeConfig
from servermind.main import create_app

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "integrations"))


@pytest.fixture()
def client(config: RuntimeConfig):
    app = create_app(config)
    with TestClient(app) as test_client:
        yield test_client


def _operator(client: TestClient) -> dict[str, str]:
    token = client.get("/api/v1/auth/session").json()["token"]
    return {"Authorization": f"Bearer {token}"}


def test_github_webhook_verifies_signature_and_records_event(client: TestClient):
    headers = _operator(client)
    state = client.app.state.servermind
    state.workflows.create_secret({"name": "github-hook", "value": "webhook-secret"})
    state.settings.update(
        {
            "github_enabled": True,
            "github_webhook_secret_secret": "github-hook",
            "github_workflow_map": {},
        }
    )
    payload = {
        "repository": {"full_name": "acme/repo"},
        "ref": "refs/heads/main",
        "after": "abc123",
        "sender": {"login": "octocat"},
    }
    body = json.dumps(payload).encode()
    signature = hmac.new(b"webhook-secret", body, hashlib.sha256).hexdigest()
    response = client.post(
        "/api/v1/integrations/github/webhook",
        content=body,
        headers={
            "Content-Type": "application/json",
            "X-GitHub-Event": "push",
            "X-GitHub-Delivery": "delivery-1",
            "X-Hub-Signature-256": f"sha256={signature}",
        },
    )
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["accepted"] is True
    assert result["matched"] is False
    assert result["context"]["repository"] == "acme/repo"
    assert result["context"]["branch"] == "main"
    events = client.get("/api/v1/data/events?event_type=integration.github", headers=headers).json()
    assert any(item["event_type"] == "integration.github" for item in events)
    unsigned = client.post(
        "/api/v1/integrations/github/webhook",
        content=body,
        headers={"Content-Type": "application/json", "X-GitHub-Event": "push"},
    )
    assert unsigned.status_code == 403
    state.settings.update({"github_workflow_map": {"acme/repo": "workflow-1"}})
    mapping = state.github.resolve_workflow(
        {"repository": "acme/repo", "branch": "main", "event": "push"}
    )
    assert mapping == {"workflow_id": "workflow-1"}
    status = client.get("/api/v1/integrations/github", headers=headers).json()
    assert status["enabled"] is True
    assert status["configured"] is True


def test_github_app_jwt_is_structurally_valid():
    import base64

    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa

    from servermind.services.github_app import generate_app_jwt

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode()
    token = generate_app_jwt("12345", pem)
    _header, payload, signature = token.split(".")
    assert len(signature) > 100
    decoded = json.loads(
        base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)).decode()
    )
    assert decoded["iss"] == "12345"
    assert decoded["exp"] > decoded["iat"]


def test_pulumi_provider_core_maps_resources():
    from pulumi_servermind import ServerMindProvider

    class FakeClient:
        def __init__(self) -> None:
            self.deleted: list[str] = []

        def create_profile(self, payload):
            return {"id": "profile-1", **payload}

        def publish_server(self, payload):
            return {"id": "published-1", **payload}

        def create_agent(self, payload):
            return {"id": "agent-1", "api_key": "smk_x", **payload}

        def revoke_agent(self, agent_id):
            self.deleted.append(agent_id)
            return {"revoked": True}

    fake = FakeClient()
    provider = ServerMindProvider(fake)
    assert provider.create("profile", {"display_name": "web"})["id"] == "profile-1"
    assert provider.create("published_server", {"profile_id": "profile-1"})["id"] == "published-1"
    assert provider.create("agent", {"name": "builder"})["id"] == "agent-1"
    provider.delete("agent", "agent-1")
    assert fake.deleted == ["agent-1"]
    with pytest.raises(ValueError):
        provider.create("unknown", {})
