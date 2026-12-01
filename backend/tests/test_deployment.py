from __future__ import annotations

import hashlib
import hmac
import json
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from servermind.core.config import RuntimeConfig
from servermind.core.errors import AppError
from servermind.core.security import SecretBox
from servermind.db.models import Agent, DeploymentSchedule, ServerProfile
from servermind.db.session import session_scope
from servermind.main import create_app
from servermind.services.deployment import CommandOutcome, DeploymentService


class FakeDeploymentAgent:
    """A target that behaves like a small Linux host without opening a socket."""

    def __init__(self) -> None:
        self.current: str | None = None
        self.previous: str | None = None
        self.releases: list[str] = []
        self.manifests: dict[str, dict[str, Any]] = {}
        self.uploads: dict[str, bytes] = {}
        self.env: dict[str, str] = {"APP_ENV": "production"}
        self.last_root: str | None = None
        self.fail_release: str | None = None
        self.preflight_ok = True
        self.reload_ok = True
        self.pruned: list[str] = []

    def preflight(self, target: dict[str, Any]) -> dict[str, Any]:
        return {
            "ok": self.preflight_ok,
            "checks": [{"name": "fake", "ok": self.preflight_ok}],
            "disk_free_kb": 10_000_000,
        }

    def ensure_layout(self, target: dict[str, Any]) -> None:
        return None

    def upload(self, local_path: Path, remote_path: str) -> dict[str, Any]:
        data = local_path.read_bytes()
        self.uploads[remote_path] = data
        return {"bytes_transferred": len(data), "remote_path": remote_path}

    def sha256(self, remote_path: str) -> str:
        return hashlib.sha256(self.uploads[remote_path]).hexdigest()

    def stage(
        self,
        target: dict[str, Any],
        release_id: str,
        archive_path: str,
        manifest: dict[str, Any],
    ) -> None:
        self.manifests[release_id] = manifest
        if release_id not in self.releases:
            self.releases.append(release_id)

    def read_manifest(self, target: dict[str, Any], release_id: str) -> dict[str, Any]:
        return self.manifests.get(release_id, {})

    def run_hook(
        self,
        target: dict[str, Any],
        command: str,
        *,
        cwd: str | None = None,
        timeout: int = 600,
    ) -> CommandOutcome:
        return CommandOutcome(0, f"ran:{command}")

    def switch(self, target: dict[str, Any], release_id: str) -> None:
        self.last_root = target.get("app_root")
        if self.current:
            self.previous = self.current
        self.current = release_id

    def reload(self, target: dict[str, Any]) -> CommandOutcome:
        return CommandOutcome(0 if self.reload_ok else 1, "reloaded")

    def health(self, target: dict[str, Any], expected_release: str) -> dict[str, Any]:
        ok = self.current == expected_release and self.fail_release != expected_release
        return {
            "ok": ok,
            "checks": [{"name": "release_identity", "ok": ok}],
            "release_id": self.current,
            "latency_ms": 5,
        }

    def prune(self, target: dict[str, Any], keep: list[str]) -> list[str]:
        removed = [name for name in self.releases if name not in set(keep)]
        self.releases = [name for name in self.releases if name in set(keep)]
        self.pruned.extend(removed)
        return removed

    def observe(self, target: dict[str, Any]) -> dict[str, Any]:
        return {
            "ok": True,
            "current": f"releases/{self.current}" if self.current else None,
            "releases": list(self.releases),
            "service": "active",
            "env_mode": "600",
            "disk_free_kb": 10_000_000,
        }

    def rotate_env(
        self, target: dict[str, Any], updates: dict[str, str]
    ) -> dict[str, Any]:
        self.env.update(updates)
        return {"path": "/var/www/app/shared/.env", "rotated_keys": sorted(updates), "keys": sorted(self.env), "mode": "600"}


@pytest.fixture()
def client(config: RuntimeConfig):
    app = create_app(config)
    with TestClient(app) as test_client:
        yield test_client


def _operator(client: TestClient) -> dict[str, str]:
    token = client.get("/api/v1/auth/session").json()["token"]
    return {"Authorization": f"Bearer {token}"}


def _profile_id(name: str = "deploy-host") -> str:
    with session_scope() as db:
        profile = ServerProfile(
            display_name=name,
            hostname="127.0.0.1",
            port=2222,
            username="deploy",
            auth_method="password",
            password_enc="x",
            environment="staging",
        )
        db.add(profile)
        db.flush()
        return profile.id


@pytest.fixture()
def deploy(services, tmp_path: Path):
    agent = FakeDeploymentAgent()
    paths = services["paths"]
    service = DeploymentService(
        profiles=services["profiles"],
        published=services["published"],
        runtime=services["runtime"],
        uploads=services["uploads"],
        broker=services["audit"].broker,
        audit=services["audit"],
        settings=services["settings"],
        data_root=paths.root,
        box=SecretBox(paths.secret_key),
        observability=services["observability"],
        agent_factory=lambda _target, _connection: agent,
    )
    service.connection_factory = lambda _target: (None, False)
    return service, agent, services, tmp_path


def _target(service: DeploymentService, *, name: str = "app", **overrides: Any) -> dict[str, Any]:
    data = {
        "name": name,
        "profile_id": _profile_id(name),
        "app_name": "demo",
        "stack": "static",
        "app_root": f"/var/www/{name}",
        "exclude_patterns": ["tests/**", ".env"],
        "health_url": "http://127.0.0.1:9/health",
        "smoke_checks": [],
        "retention_count": 2,
    }
    data.update(overrides)
    return service.create_target(data)


def _source(root: Path, files: dict[str, str]) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    for relative, content in files.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    return root


def _build(service: DeploymentService, target: dict[str, Any], source: Path, **extra: Any) -> dict[str, Any]:
    return service.build_release(
        {
            "target_id": target["id"],
            "source_dir": str(source),
            "notes": extra.pop("notes", None),
            **extra,
        }
    )


def test_target_lifecycle_and_presets(services):
    service = DeploymentService(
        profiles=services["profiles"],
        published=services["published"],
        runtime=services["runtime"],
        uploads=services["uploads"],
        broker=services["audit"].broker,
        audit=services["audit"],
        settings=services["settings"],
        data_root=services["paths"].root,
        box=SecretBox(services["paths"].secret_key),
    )
    presets = service.presets()
    assert any(item["key"] == "nextjs" for item in presets)
    target = service.create_target(
        {
            "name": "next-app",
            "profile_id": _profile_id(),
            "app_name": "web",
            "stack": "nextjs",
        }
    )
    assert target["stack"] == "nextjs"
    assert target["reload_command"]
    assert target["default_channel"] == "stable"
    channels = service.list_channels(target["id"])
    assert channels[0]["name"] == "stable"
    updated = service.update_target(target["id"], {"retention_count": 8})
    assert updated["retention_count"] == 8
    archived = service.archive_target(target["id"], confirm=True)
    assert archived["archived"] is True
    assert service.list_targets() == []
    assert len(service.list_targets(include_archived=True)) == 1


def test_release_package_integrity_and_secret_policy(deploy):
    service, _agent, _services, tmp_path = deploy
    target = _target(service)
    source = _source(
        tmp_path / "src",
        {
            "index.html": "<h1>one</h1>",
            "tests/test_app.py": "def test(): pass",
            ".env": "SECRET=do-not-ship",
        },
    )
    release = _build(service, target, source)
    assert release["file_count"] == 1
    assert release["artifact_sha256"]
    assert release["artifact_signature"]
    assert release["release_notes"]
    assert service.verify_release(release["release_id"])["ok"] is True
    manifest = service.get_release(release["release_id"])["manifest"]
    assert manifest["release_id"] == release["release_id"]
    assert manifest["app"] == "demo"

    secret_source = _source(
        tmp_path / "bad",
        {"app.py": 'API_KEY = "abcdefghijklmnopqrstuvwxyz123456"'},
    )
    with pytest.raises(AppError) as excinfo:
        _build(service, target, secret_source)
    assert "secret" in str(excinfo.value).lower()


def test_successful_deploy_and_rollback_to_any_release(deploy):
    service, agent, _services, tmp_path = deploy
    target = _target(service)
    first = _build(service, target, _source(tmp_path / "v1", {"index.html": "one"}))
    run = service.start_deployment(
        target_id=target["id"], release_id=first["release_id"], wait=True
    )
    assert run["status"] == "SUCCEEDED", run.get("error")
    assert all(step["status"] in {"SUCCESS", "SKIPPED"} for step in run["steps"])
    assert agent.current == first["release_id"]
    assert service.get_target(target["id"])["current_release_id"] == first["release_id"]

    second = _build(service, target, _source(tmp_path / "v2", {"index.html": "two"}))
    run = service.start_deployment(
        target_id=target["id"], release_id=second["release_id"], wait=True
    )
    assert run["status"] == "SUCCEEDED"
    assert agent.previous == first["release_id"]
    assert service.get_target(target["id"])["previous_release_id"] == first["release_id"]

    rolled = service.rollback(target["id"], release_id=first["release_id"], wait=True)
    assert rolled["status"] == "SUCCEEDED"
    assert agent.current == first["release_id"]
    assert service.get_target(target["id"])["current_release_id"] == first["release_id"]


def test_health_failure_rolls_back_automatically(deploy):
    service, agent, _services, tmp_path = deploy
    target = _target(service)
    first = _build(service, target, _source(tmp_path / "v1", {"index.html": "one"}))
    service.start_deployment(target_id=target["id"], release_id=first["release_id"], wait=True)

    second = _build(service, target, _source(tmp_path / "v2", {"index.html": "two"}))
    agent.fail_release = second["release_id"]
    run = service.start_deployment(
        target_id=target["id"], release_id=second["release_id"], wait=True
    )
    assert run["status"] == "ROLLED_BACK"
    assert run["outcome"] == "ROLLED_BACK"
    assert agent.current == first["release_id"]
    assert service.get_target(target["id"])["current_release_id"] == first["release_id"]


def test_unsafe_migration_blocks_before_switch(deploy):
    service, agent, _services, tmp_path = deploy
    target = _target(service)
    first = _build(service, target, _source(tmp_path / "v1", {"index.html": "one"}))
    service.start_deployment(target_id=target["id"], release_id=first["release_id"], wait=True)

    risky = _build(
        service,
        target,
        _source(
            tmp_path / "v2",
            {
                "index.html": "two",
                "migrations/001_drop.sql": "ALTER TABLE users DROP COLUMN email;",
            },
        ),
    )
    plan = service.migration_plan(risky["release_id"], base_release_id=first["release_id"])
    assert plan["safe"] is False
    assert plan["unsafe"]
    run = service.start_deployment(
        target_id=target["id"], release_id=risky["release_id"], wait=True
    )
    assert run["status"] == "FAILED"
    assert "migration" in (run.get("error") or "").lower()
    assert agent.current == first["release_id"]


def test_deployment_lock_is_independent_and_breakable(deploy):
    service, _agent, _services, tmp_path = deploy
    target = _target(service)
    release = _build(service, target, _source(tmp_path / "src", {"index.html": "one"}))
    lock_id = service._acquire_lock(target["id"], owner="slow-deploy")
    with pytest.raises(AppError) as excinfo:
        service.start_deployment(
            target_id=target["id"], release_id=release["release_id"], wait=True
        )
    assert "lock" in str(excinfo.value).lower()
    broken = service.break_lock(lock_id, note="stale test lock")
    assert broken["status"] == "BROKEN"
    run = service.start_deployment(
        target_id=target["id"], release_id=release["release_id"], wait=True
    )
    assert run["status"] == "SUCCEEDED"


def test_release_diff_cache_parity_and_notes(deploy):
    service, _agent, _services, tmp_path = deploy
    source = tmp_path / "src"
    _source(
        source,
        {
            "index.html": "one",
            "requirements.txt": "fastapi==1.0\n",
            ".env.example": "APP_ENV=production\n",
        },
    )
    source_a = _target(service, name="app-a", env_keys=["APP_ENV", "DB_URL"])
    first = _build(service, source_a, source)
    second = _build(service, source_a, source)
    assert second["cache_hit"] is True
    (source / "extra.txt").write_text("new", encoding="utf-8")
    (source / "index.html").write_text("two", encoding="utf-8")
    third = _build(service, source_a, source)
    diff = service.diff_releases(first["release_id"], third["release_id"])
    assert "extra.txt" in diff["files"]["added"]
    assert "index.html" in diff["files"]["changed"]
    assert third["release_notes"].startswith("Release ")

    source_b = _target(service, name="app-b", env_keys=["APP_ENV"], stack="static")
    parity = service.parity_check(
        source_target_id=source_a["id"], target_id=source_b["id"]
    )
    assert parity["ok"] is False
    assert "DB_URL" in parity["missing_env_keys"]


def test_freeze_pin_and_approval_two_person(deploy):
    service, agent, _services, tmp_path = deploy
    target = _target(service, requires_approval=True, two_person=True)
    release = _build(service, target, _source(tmp_path / "src", {"index.html": "one"}))
    blocked = service.start_deployment(
        target_id=target["id"], release_id=release["release_id"], wait=True
    )
    assert blocked["status"] == "BLOCKED"
    approval = blocked["approval"]
    assert approval["required_approvals"] == 2
    first = service.decide_approval(approval["id"], approved=True, actor="alice")
    assert first["status"] == "PENDING_APPROVAL"
    with pytest.raises(AppError):
        service.decide_approval(approval["id"], approved=True, actor="alice")
    approved = service.decide_approval(
        approval["id"], approved=True, actor="bob", wait=True
    )
    assert approved["status"] == "APPROVED"
    run = service.get_run(blocked["id"])
    assert run["status"] == "SUCCEEDED"
    assert agent.current == release["release_id"]

    service.set_freeze(target["id"], frozen=True, reason="incident")
    second = _build(service, target, _source(tmp_path / "v2", {"index.html": "two"}))
    with pytest.raises(AppError) as excinfo:
        service.start_deployment(
            target_id=target["id"], release_id=second["release_id"], wait=True
        )
    assert "frozen" in str(excinfo.value).lower()
    # Rollback stays available during a freeze.
    rolled = service.rollback(target["id"], release_id=release["release_id"], wait=True)
    assert rolled["status"] == "SUCCEEDED"

    service.set_freeze(target["id"], frozen=False)
    service.pin_release(target["id"], release_id=release["release_id"])
    with pytest.raises(AppError) as excinfo:
        service.start_deployment(
            target_id=target["id"], release_id=second["release_id"], wait=True
        )
    assert "pinned" in str(excinfo.value).lower()


def test_schedule_rollout_drift_secrets_and_retention(deploy):
    service, agent, _services, tmp_path = deploy
    target = _target(service)
    first = _build(service, target, _source(tmp_path / "v1", {"index.html": "one"}))
    service.start_deployment(target_id=target["id"], release_id=first["release_id"], wait=True)
    drift = service.check_drift(target["id"])
    assert drift["status"] == "in_sync"
    agent.current = "20200101_000000_deadbeef"
    drift = service.check_drift(target["id"])
    assert drift["status"] == "drift"

    rotated = service.rotate_secrets(
        target["id"], keys={"DATABASE_URL": "postgres://new", "FEATURE": "on"}
    )
    assert rotated["keys"] == ["APP_ENV", "DATABASE_URL", "FEATURE"]
    assert rotated["reload_ok"] is True

    schedule = service.create_schedule(
        {
            "name": "Nightly window",
            "target_id": target["id"],
            "kind": "daily",
            "window_start": "02:00",
            "days": ["mon", "tue", "wed", "thu", "fri"],
        }
    )
    assert schedule["next_run_at"]
    with session_scope() as db:
        row = db.get(DeploymentSchedule, schedule["id"])
        row.next_run_at = datetime.now(UTC) - timedelta(minutes=1)
    assert service.sweep_schedules()["fired"] == 1
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        runs = service.list_runs(target_id=target["id"], status="SUCCEEDED")
        if runs:
            break
        time.sleep(0.05)
    assert service.list_runs(target_id=target["id"], status="SUCCEEDED")

    second = _build(service, target, _source(tmp_path / "v2", {"index.html": "two"}))
    rollout = service.create_rollout(
        {
            "name": "Canary one",
            "release_id": second["release_id"],
            "target_ids": [target["id"]],
            "strategy": "parallel",
            "wait": True,
        },
        wait=True,
    )
    assert rollout["status"] == "SUCCEEDED"

    third = _build(service, target, _source(tmp_path / "v3", {"index.html": "three"}))
    service.start_deployment(target_id=target["id"], release_id=third["release_id"], wait=True)
    pruned = service.prune_target(target["id"])
    assert pruned["keep"]
    assert "removed" in pruned


def test_tenant_channel_and_promotion_parity(deploy):
    service, agent, _services, tmp_path = deploy
    target = _target(service, env_keys=["DB_URL"])
    channel = service.create_channel(
        target["id"],
        {
            "name": "tenant-a",
            "tenant": "acme",
            "app_root": "/var/www/tenant-a",
        },
    )
    release = _build(service, target, _source(tmp_path / "src", {"index.html": "tenant"}))
    run = service.start_deployment(
        target_id=target["id"],
        release_id=release["release_id"],
        channel=channel["name"],
        wait=True,
    )
    assert run["status"] == "SUCCEEDED", run.get("error")
    assert agent.last_root == "/var/www/tenant-a"
    assert service.get_target(target["id"])["current_release_id"] is None
    channels = service.list_channels(target["id"])
    tenant_channel = next(item for item in channels if item["name"] == "tenant-a")
    assert tenant_channel["release_id"] == release["release_id"]

    destination = _target(service, name="prod", env_keys=[])
    with pytest.raises(AppError) as excinfo:
        service.promote_release(
            release["release_id"],
            target_id=destination["id"],
            source_target_id=target["id"],
            wait=True,
        )
    assert "parity" in str(excinfo.value).lower()


def test_webhook_signature_and_notifications(deploy):
    service, _agent, _services, tmp_path = deploy
    target = _target(service)
    release = _build(service, target, _source(tmp_path / "src", {"index.html": "one"}))
    service.create_webhook(
        {"name": "merge-hook", "target_id": target["id"], "secret": "hook-secret"}
    )
    body = json.dumps({"release_id": release["release_id"]}).encode("utf-8")
    signature = hmac.new(b"hook-secret", body, hashlib.sha256).hexdigest()
    with pytest.raises(AppError):
        service.receive_webhook("merge-hook", body=body, signature="bad")
    result = service.receive_webhook(
        "merge-hook", body=body, signature=f"sha256={signature}"
    )
    assert result["received"] is True
    assert result["release_id"] == release["release_id"]
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        run = service.get_run(result["run_id"])
        if run["status"] in {"SUCCEEDED", "FAILED", "ROLLED_BACK"}:
            break
        time.sleep(0.05)
    assert service.get_run(result["run_id"])["status"] == "SUCCEEDED"
    assert service.list_webhooks()[0]["name"] == "merge-hook"


def test_deployment_api_and_agent_tools(client: TestClient):
    headers = _operator(client)
    profile = client.post(
        "/api/v1/profiles",
        headers=headers,
        json={
            "display_name": "deploy-api",
            "hostname": "127.0.0.1",
            "port": 2222,
            "username": "deploy",
            "auth_method": "password",
            "password": "secret",
        },
    )
    assert profile.status_code == 201, profile.text
    target = client.post(
        "/api/v1/deployments/targets",
        headers=headers,
        json={
            "name": "api-target",
            "profile_id": profile.json()["id"],
            "app_name": "api-app",
            "stack": "static",
            "allow_agent_deploy": True,
        },
    )
    assert target.status_code == 201, target.text
    target_data = target.json()
    assert client.get("/api/v1/deployments/overview", headers=headers).status_code == 200
    assert client.get("/api/v1/deployments/presets", headers=headers).status_code == 200
    assert client.get(
        f"/api/v1/deployments/targets/{target_data['id']}/channels", headers=headers
    ).json()[0]["name"] == "stable"
    assert client.get("/api/v1/deployments/targets", headers=headers).json()[0]["name"] == "api-target"
    assert (
        client.delete(
            f"/api/v1/deployments/targets/{target_data['id']}", headers=headers
        ).status_code
        == 422
    )

    agent = client.post(
        "/api/v1/agents",
        headers=headers,
        json={"name": "deployer-agent", "profile": "deployer"},
    )
    assert agent.status_code == 201, agent.text
    agent_headers = {"Authorization": f"Bearer {agent.json()['api_key']}"}
    targets = client.post(
        "/api/v1/agent/ops",
        headers=agent_headers,
        json={"method": "list_deploy_targets", "args": {}},
    )
    assert targets.status_code == 200, targets.text
    assert targets.json()["targets"][0]["name"] == "api-target"
    caps = client.post(
        "/api/v1/agent/ops",
        headers=agent_headers,
        json={"method": "get_capabilities", "args": {}},
    )
    assert "start_deployment" in caps.json()["tools"][1]["name"] or any(
        item["name"] == "start_deployment" for item in caps.json()["tools"]
    )


def test_api_deploy_flow_with_fake_target(client: TestClient, tmp_path: Path):
    state = client.app.state.servermind
    fake_agent = FakeDeploymentAgent()
    state.deployments.connection_factory = lambda _target: (None, False)
    state.deployments._agent_factory = lambda _target, _connection: fake_agent
    headers = _operator(client)
    profile = client.post(
        "/api/v1/profiles",
        headers=headers,
        json={
            "display_name": "api-deploy-host",
            "hostname": "127.0.0.1",
            "port": 2222,
            "username": "deploy",
            "auth_method": "password",
            "password": "secret",
        },
    )
    assert profile.status_code == 201
    target = client.post(
        "/api/v1/deployments/targets",
        headers=headers,
        json={
            "name": "api-deploy",
            "profile_id": profile.json()["id"],
            "app_name": "api-deploy",
            "stack": "static",
            "app_root": "/var/www/api-deploy",
            "health_url": "http://127.0.0.1:9/health",
            "smoke_checks": [],
        },
    )
    assert target.status_code == 201, target.text
    target_id = target.json()["id"]
    source = _source(tmp_path / "src", {"index.html": "api"})

    preview = client.post(
        "/api/v1/deployments/preview",
        headers=headers,
        json={"target_id": target_id, "release_id": "missing"},
    )
    assert preview.status_code == 404
    release = client.post(
        "/api/v1/deployments/releases",
        headers=headers,
        json={"target_id": target_id, "source_dir": str(source)},
    )
    assert release.status_code == 201, release.text
    release_id = release.json()["release_id"]

    preview = client.post(
        "/api/v1/deployments/preview",
        headers=headers,
        json={"target_id": target_id, "release_id": release_id},
    )
    assert preview.status_code == 200, preview.text
    assert preview.json()["ready"] is True
    assert len(preview.json()["phases"]) == 15

    run = client.post(
        "/api/v1/deployments/runs",
        headers=headers,
        json={"target_id": target_id, "release_id": release_id},
    )
    assert run.status_code == 201, run.text
    run_id = run.json()["id"]
    deadline = time.monotonic() + 15
    status = run.json()["status"]
    while time.monotonic() < deadline:
        detail = client.get(f"/api/v1/deployments/runs/{run_id}", headers=headers)
        status = detail.json()["status"]
        if status in {"SUCCEEDED", "FAILED", "ROLLED_BACK"}:
            break
        time.sleep(0.05)
    detail = client.get(f"/api/v1/deployments/runs/{run_id}", headers=headers).json()
    assert detail["status"] == "SUCCEEDED", detail.get("error")
    assert any(step["phase"] == "HEALTH" for step in detail["steps"])
    assert client.get(
        f"/api/v1/deployments/targets/{target_id}", headers=headers
    ).json()["current_release_id"] == release_id

    diff = client.get(
        f"/api/v1/deployments/releases/diff?left={release_id}&right={release_id}",
        headers=headers,
    )
    assert diff.status_code == 200, diff.text
    assert diff.json()["left"] == release_id
    assert client.post(
        f"/api/v1/deployments/releases/{release_id}/verify", headers=headers
    ).status_code == 200
    assert client.get("/api/v1/deployments/locks", headers=headers).status_code == 200
    assert client.get("/api/v1/deployments/schedules", headers=headers).status_code == 200
    assert client.get("/api/v1/deployments/rollouts", headers=headers).status_code == 200
    assert client.get("/api/v1/deployments/webhooks", headers=headers).status_code == 200
    assert client.get(
        f"/api/v1/deployments/targets/{target_id}/drift", headers=headers
    ).json()["status"] == "in_sync"

    schedule = client.post(
        "/api/v1/deployments/schedules",
        headers=headers,
        json={
            "name": "API schedule",
            "target_id": target_id,
            "kind": "daily",
            "window_start": "03:00",
        },
    )
    assert schedule.status_code == 201, schedule.text
    assert client.put(
        f"/api/v1/deployments/schedules/{schedule.json()['id']}",
        headers=headers,
        json={"enabled": False},
    ).status_code == 200
    assert client.delete(
        f"/api/v1/deployments/schedules/{schedule.json()['id']}", headers=headers
    ).status_code == 204

    rollout = client.post(
        "/api/v1/deployments/rollouts",
        headers=headers,
        json={
            "name": "API rollout",
            "release_id": release_id,
            "target_ids": [target_id],
            "strategy": "parallel",
        },
    )
    assert rollout.status_code == 201, rollout.text
    assert client.get(
        f"/api/v1/deployments/rollouts/{rollout.json()['id']}", headers=headers
    ).status_code == 200

    webhook = client.post(
        "/api/v1/deployments/webhooks",
        headers=headers,
        json={"name": "api-hook", "target_id": target_id, "secret": "api-secret"},
    )
    assert webhook.status_code == 201, webhook.text
    body = json.dumps({"release_id": release_id}).encode("utf-8")
    signature = hmac.new(b"api-secret", body, hashlib.sha256).hexdigest()
    received = client.post(
        "/api/v1/deployments/webhooks/api-hook/receive",
        content=body,
        headers={"X-ServerMind-Signature": f"sha256={signature}"},
    )
    assert received.status_code == 200, received.text
    assert received.json()["release_id"] == release_id


def test_agent_ops_deployment_gate(services):
    from servermind.mcp.catalog import profile_for
    from servermind.mcp.operations import AgentOperations

    agent_row = Agent(
        name="deploy-bot",
        key_prefix="smk_deploybot",
        key_hash="x",
        profile="deployer",
        scopes=list(profile_for("deployer").scopes),
    )
    with session_scope() as db:
        db.add(agent_row)
        db.flush()
        agent = db.get(Agent, agent_row.id)
        db.expunge(agent)
    service = DeploymentService(
        profiles=services["profiles"],
        published=services["published"],
        runtime=services["runtime"],
        uploads=services["uploads"],
        broker=services["audit"].broker,
        audit=services["audit"],
        settings=services["settings"],
        data_root=services["paths"].root,
        box=SecretBox(services["paths"].secret_key),
    )
    service.connection_factory = lambda _target: (None, False)
    agent_profile = agent
    target = service.create_target(
        {
            "name": "gated",
            "profile_id": _profile_id("gated"),
            "app_name": "gated",
            "stack": "static",
            "allow_agent_deploy": False,
        }
    )
    ops = AgentOperations(
        agent=agent_profile,
        published=services["published"],
        leases=services["leases"],
        commands=services["commands"],
        access=services["access"],
        uploads=services["uploads"],
        runtime=services["runtime"],
        audit=services["audit"],
        settings=services["settings"],
        approvals=services["approvals"],
        idempotency=services["idempotency"],
        context=services["context"],
        tunnels=services["tunnels"],
        federation=services["federation"],
        fleet=services["fleet"],
        workflows=services["workflows"],
        deployments=service,
    )
    import asyncio

    assert asyncio.run(ops.list_deploy_targets())["targets"] == []
    with pytest.raises(AppError) as excinfo:
        asyncio.run(
            ops.preview_deployment(target=target["id"], release_id="20200101_000000_abcd")
        )
    assert "not enabled" in str(excinfo.value).lower()
