from __future__ import annotations

import json
import subprocess
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from servermind.core.config import RuntimeConfig
from servermind.main import create_app


@pytest.fixture()
def client(config: RuntimeConfig):
    app = create_app(config)
    with TestClient(app) as test_client:
        yield test_client


def _operator(client: TestClient) -> dict[str, str]:
    token = client.get("/api/v1/auth/session").json()["token"]
    return {"Authorization": f"Bearer {token}"}


def _configure(state, integration_id: str, **values) -> None:
    configs = dict(state.settings.get("integration_configs", {}) or {})
    configs[integration_id] = {
        "enabled": True,
        "target": values.pop("target", ""),
        "secret_name": values.pop("secret_name", ""),
        "options": values.pop("options", {}),
        **values,
    }
    state.settings.update({"integration_configs": configs})


def test_integration_catalog_covers_all_domains(client: TestClient):
    headers = _operator(client)
    rows = client.get("/api/v1/integrations", headers=headers).json()
    ids = {item["id"] for item in rows}
    expected = {
        "github-app",
        "gitlab",
        "bitbucket",
        "slack",
        "teams",
        "discord",
        "telegram",
        "pagerduty",
        "opsgenie",
        "email",
        "ntfy",
        "generic-webhook",
        "home-assistant",
        "jira",
        "linear",
        "s3",
        "vault",
        "onepassword",
        "bitwarden",
        "ansible",
        "terraform",
        "grafana",
        "cloudflare",
        "kubernetes",
        "proxmox",
        "kafka",
        "nats",
    }
    assert expected <= ids
    assert any(item["kind"] == "notify" for item in rows)
    assert any(item["kind"] == "secret" for item in rows)


def test_notification_providers_send_through_transport(client: TestClient):
    headers = _operator(client)
    state = client.app.state.servermind
    seen: list[tuple[str, dict]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        try:
            body = json.loads(request.content or b"{}")
        except ValueError:
            body = {"raw": request.content.decode("utf-8", errors="replace")}
        seen.append((str(request.url), body))
        return httpx.Response(202, json={"ok": True})

    state.integrations.http_transport = httpx.MockTransport(handler)
    _configure(state, "slack", target="https://hooks.slack.test/T1")
    result = client.post("/api/v1/integrations/slack/test", headers=headers).json()
    assert result["ok"] is True
    assert seen[0][0] == "https://hooks.slack.test/T1"
    assert seen[0][1]["text"].startswith("ServerMind integration test")

    state.workflows.create_secret({"name": "telegram-token", "value": "bot-token"})
    _configure(state, "telegram", target="12345", secret_name="telegram-token")
    telegram = client.post("/api/v1/integrations/telegram/test", headers=headers).json()
    assert telegram["ok"] is True
    assert "api.telegram.org/botbot-token/sendMessage" in seen[-1][0]

    _configure(state, "ntfy", target="https://ntfy.test/servermind")
    assert client.post("/api/v1/integrations/ntfy/test", headers=headers).json()["ok"] is True

    state.workflows.create_secret({"name": "pd-key", "value": "routing-key"})
    _configure(state, "pagerduty", secret_name="pd-key")
    assert client.post("/api/v1/integrations/pagerduty/test", headers=headers).json()["ok"] is True
    assert seen[-1][0] == "https://events.pagerduty.com/v2/enqueue"

    state.workflows.create_secret({"name": "ops-key", "value": "ops-key"})
    _configure(state, "opsgenie", secret_name="ops-key")
    assert client.post("/api/v1/integrations/opsgenie/test", headers=headers).json()["ok"] is True

    deliveries = client.get("/api/v1/integrations/deliveries", headers=headers).json()
    assert len(deliveries) >= 5
    assert all(item["status"] == "SENT" for item in deliveries if item["action"] == "test")


def test_generic_webhook_signature_and_issue_tracker(client: TestClient):
    headers = _operator(client)
    state = client.app.state.servermind
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(201, json={"id": "issue-1", "key": "OPS-1"})

    state.integrations.http_transport = httpx.MockTransport(handler)
    state.workflows.create_secret({"name": "hook-secret", "value": "hook-secret"})
    _configure(
        state,
        "generic-webhook",
        target="https://hooks.test/servermind",
        secret_name="hook-secret",
    )
    result = client.post(
        "/api/v1/integrations/generic-webhook/send",
        headers=headers,
        json={"message": "deployment finished", "severity": "info", "run_id": "r1"},
    ).json()
    assert result["ok"] is True
    assert seen[-1].headers["x-servermind-signature"].startswith("sha256=")

    state.workflows.create_secret({"name": "jira-token", "value": "jira-token"})
    _configure(
        state,
        "jira",
        target="https://company.atlassian.test",
        secret_name="jira-token",
        options={"email": "ops@example.com", "project": "OPS"},
    )
    created = client.post(
        "/api/v1/integrations/jira/action",
        headers=headers,
        json={"action": "issue.create", "payload": {"summary": "Deploy failed"}},
    ).json()
    assert created["ok"] is True
    assert seen[-1].url.path == "/rest/api/3/issue"
    assert seen[-1].headers["authorization"].startswith("Basic ")


def test_s3_sigv4_upload(client: TestClient):
    headers = _operator(client)
    state = client.app.state.servermind
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, text="")

    state.integrations.http_transport = httpx.MockTransport(handler)
    state.workflows.create_secret({"name": "s3-secret", "value": "secret-key"})
    _configure(
        state,
        "s3",
        target="https://s3.example.test",
        secret_name="s3-secret",
        options={"access_key": "access-key", "bucket": "releases", "region": "us-east-1"},
    )
    result = client.post(
        "/api/v1/integrations/s3/action",
        headers=headers,
        json={"action": "upload", "payload": {"key": "app/release.tgz", "content_base64": "aGVsbG8="}},
    ).json()
    assert result["ok"] is True
    assert result["result"]["bytes"] == 5
    assert seen[-1].method == "PUT"
    assert seen[-1].headers["authorization"].startswith("AWS4-HMAC-SHA256")


def test_ansible_terraform_grafana_and_kubernetes(client: TestClient, tmp_path: Path):
    headers = _operator(client)
    state = client.app.state.servermind
    playbook_root = tmp_path / "playbooks"
    playbook_root.mkdir()
    (playbook_root / "site.yml").write_text("---\n- hosts: all\n  tasks: []\n", encoding="utf-8")
    calls: list[list[str]] = []

    def runner(command, **kwargs):
        calls.append(list(command))
        if command[0] == "kubectl":
            return subprocess.CompletedProcess(
                command,
                0,
                stdout=json.dumps(
                    {
                        "items": [
                            {
                                "metadata": {"name": "node-1"},
                                "status": {
                                    "conditions": [{"type": "Ready", "status": "True"}],
                                    "nodeInfo": {"kubeletVersion": "v1.30.0"},
                                },
                            }
                        ]
                    }
                ),
                stderr="",
            )
        return subprocess.CompletedProcess(command, 0, stdout="ok", stderr="")

    state.integrations.runner = runner
    _configure(state, "ansible", options={"playbook_root": str(playbook_root)})
    inventory = client.post(
        "/api/v1/integrations/ansible/action",
        headers=headers,
        json={"action": "inventory", "payload": {}},
    ).json()
    assert inventory["ok"] is True
    assert "[servermind]" in inventory["result"]["inventory"]["ini"]
    playbook = client.post(
        "/api/v1/integrations/ansible/action",
        headers=headers,
        json={"action": "playbook", "payload": {"playbook": "site.yml", "check": True}},
    ).json()
    assert playbook["ok"] is True
    assert any("ansible-playbook" in command[0] for command in calls)

    state_path = tmp_path / "terraform.tfstate"
    state_path.write_text(
        json.dumps(
            {
                "resources": [
                    {
                        "type": "servermind_profile",
                        "name": "web",
                        "instances": [{"attributes": {"hostname": "127.0.0.1"}}],
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    _configure(state, "terraform", options={"state_path": str(state_path)})
    terraform = client.post(
        "/api/v1/integrations/terraform/action",
        headers=headers,
        json={"action": "state.inspect", "payload": {}},
    ).json()
    assert terraform["ok"] is True
    assert terraform["result"]["resource_count"] == 1

    state.workflows.create_secret({"name": "grafana-token", "value": "grafana-token"})
    _configure(state, "grafana", target="https://grafana.test", secret_name="grafana-token")
    dashboard = client.post(
        "/api/v1/integrations/grafana/action",
        headers=headers,
        json={"action": "dashboard", "payload": {}},
    ).json()
    assert dashboard["ok"] is True
    assert dashboard["result"]["dashboard"]["uid"] == "servermind-overview"

    _configure(state, "kubernetes", options={"context": "test"})
    nodes = client.post(
        "/api/v1/integrations/kubernetes/action",
        headers=headers,
        json={"action": "inventory.read", "payload": {}},
    ).json()
    assert nodes["ok"] is True
    assert nodes["result"]["count"] == 1


def test_vault_cloudflare_and_proxmox_adapters(client: TestClient):
    headers = _operator(client)
    state = client.app.state.servermind
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if "vault.test" in str(request.url):
            return httpx.Response(200, json={"data": {"data": {"value": "vault-secret"}}})
        if "cloudflare" in str(request.url):
            return httpx.Response(200, json={"success": True})
        if "pve.test" in str(request.url):
            return httpx.Response(200, json={"data": [{"node": "pve-1", "status": "online"}]})
        return httpx.Response(200, json={})

    state.integrations.http_transport = httpx.MockTransport(handler)
    state.workflows.create_secret({"name": "vault-token", "value": "vault-token"})
    _configure(state, "vault", target="https://vault.test", secret_name="vault-token", options={"mount": "secret"})
    assert state.integrations.resolve_secret("db/password") == "vault-secret"

    state.workflows.create_secret({"name": "cf-token", "value": "cf-token"})
    _configure(
        state,
        "cloudflare",
        secret_name="cf-token",
        options={"zone_id": "zone-1", "record": "app.example.com"},
    )
    dns = client.post(
        "/api/v1/integrations/cloudflare/action",
        headers=headers,
        json={"action": "dns.update", "payload": {"content": "203.0.113.10"}},
    ).json()
    assert dns["ok"] is True
    assert any("api.cloudflare.com" in str(request.url) for request in seen)

    state.workflows.create_secret({"name": "pve-token", "value": "pve-token"})
    _configure(state, "proxmox", target="https://pve.test", secret_name="pve-token")
    inventory = client.post(
        "/api/v1/integrations/proxmox/action",
        headers=headers,
        json={"action": "inventory.read", "payload": {}},
    ).json()
    assert inventory["ok"] is True
    assert inventory["result"]["count"] == 1


def test_gitlab_webhook_verification_and_event_record(client: TestClient):
    headers = _operator(client)
    state = client.app.state.servermind
    state.workflows.create_secret({"name": "gitlab-hook", "value": "gitlab-secret"})
    _configure(state, "gitlab", secret_name="gitlab-hook", options={"workflow_map": {}})
    payload = {"project": {"path_with_namespace": "acme/api"}, "ref": "refs/heads/main", "after": "abc"}
    body = json.dumps(payload).encode()
    response = client.post(
        "/api/v1/integrations/gitlab/webhook",
        content=body,
        headers={"Content-Type": "application/json", "X-Gitlab-Token": "gitlab-secret", "X-Gitlab-Event": "Push Hook"},
    )
    assert response.status_code == 200, response.text
    assert response.json()["context"]["repository"] == "acme/api"
    rejected = client.post(
        "/api/v1/integrations/gitlab/webhook",
        content=body,
        headers={"Content-Type": "application/json", "X-Gitlab-Token": "wrong"},
    )
    assert rejected.status_code == 422
    events = client.get("/api/v1/data/events?event_type=integration.gitlab", headers=headers).json()
    assert isinstance(events, list)
