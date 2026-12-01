from __future__ import annotations

import socket
from datetime import UTC, datetime, timedelta

import pytest

from servermind.core.errors import (
    EnvironmentGuardError,
    ProfileNotFoundError,
    ServerMaintenanceError,
)
from servermind.db.models import PublishedServer, ServerMetric
from servermind.db.session import session_scope
from servermind.mcp.operations import AgentOperations


def _profile(services, *, name: str = "fleet-host", environment: str = "dev", **extra):
    data = {
        "display_name": name,
        "hostname": "127.0.0.1",
        "port": 2222,
        "username": "tester",
        "auth_method": "password",
        "password": "secret",
        "environment": environment,
        "tags": ["fleet"],
    }
    data.update(extra)
    return services["profiles"].create(data)


def _published(services, *, alias: str = "fleet-host", environment: str = "dev", name: str | None = None):
    profile = _profile(services, name=name or alias, environment=environment)
    connection_id = f"conn-{alias}"
    services["runtime"].create(profile, connection_id=connection_id)
    with session_scope() as db:
        row = PublishedServer(
            profile_id=profile["id"],
            alias=alias,
            status="AVAILABLE",
            connection_id=connection_id,
        )
        db.add(row)
        db.flush()
        return profile, row.id, connection_id


def _agent(services, name: str = "fleet-agent"):
    data = services["agents"].create(name=name)
    return services["agents"].authenticate(data["api_key"], ip="127.0.0.1")


def _ops(services, agent) -> AgentOperations:
    return AgentOperations(
        agent=agent,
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
    )


def test_import_ssh_config_preview_and_commit(services):
    fleet = services["fleet"]
    content = """
Host web1
    HostName 10.0.0.11
    User deploy
    Port 2222
    IdentityFile ~/.ssh/web1
    ProxyJump bastion

Host bastion
    HostName 10.0.0.1
    User jump
    IdentityFile ~/.ssh/bastion
"""
    preview = fleet.preview_import(source="ssh_config", content=content, filename="config")
    assert preview["summary"]["total"] == 2
    assert preview["entries"][0]["bastion_alias"] == "bastion"
    result = fleet.commit_import(preview["id"])
    assert len(result["created"]) == 2
    assert not result["errors"]
    again = fleet.preview_import(source="ssh_config", content=content)
    assert again["summary"]["duplicates"] == 2


def test_import_ansible_and_csv(services):
    fleet = services["fleet"]
    ansible = """
[web]
web1 ansible_host=10.0.0.21 ansible_user=deploy ansible_ssh_private_key_file=/keys/web
web2 ansible_host=10.0.0.22 ansible_user=deploy ansible_ssh_private_key_file=/keys/web

[db]
db1 ansible_host=10.0.0.31 ansible_user=dba
"""
    preview = fleet.preview_import(source="ansible", content=ansible)
    assert preview["summary"]["total"] == 3
    assert "web" in preview["summary"]["groups"]

    csv_content = "name,host,user,key,env,tags\ncsv1,10.0.0.41,deploy,/keys/csv,staging,\"staging,web\"\n"
    csv_preview = fleet.preview_import(source="csv", content=csv_content)
    assert csv_preview["entries"][0]["environment"] == "staging"
    assert "staging" in csv_preview["entries"][0]["tags"]


def test_groups_and_bulk_maintenance(services):
    fleet = services["fleet"]
    profile = _profile(services, name="bulk-host")
    group = fleet.create_group({"name": "web", "member_ids": [profile["id"]]})
    assert group["member_count"] == 1
    result = fleet.bulk(
        profile_ids=[profile["id"]],
        action="maintenance_on",
        params={"note": "patching"},
    )
    assert result["ok"] == 1
    refreshed = services["profiles"].get(profile["id"])
    assert refreshed.maintenance_mode is True
    assert refreshed.maintenance_note == "patching"
    off = fleet.bulk(profile_ids=[profile["id"]], action="maintenance_off")
    assert off["ok"] == 1
    assert services["profiles"].get(profile["id"]).maintenance_mode is False


def test_maintenance_blocks_claims(services):
    fleet = services["fleet"]
    profile, _published_id, _ = _published(services, alias="maint-host")
    agent = _agent(services, "maint-agent")
    fleet.set_maintenance(profile["id"], enabled=True, note="upgrade")
    with pytest.raises(ServerMaintenanceError):
        services["leases"].claim(agent, server="maint-host")
    fleet.set_maintenance(profile["id"], enabled=False)
    lease = services["leases"].claim(agent, server="maint-host")
    assert lease["status"] == "ACTIVE"


class _Stream:
    def __init__(self, text: str, code: int = 0) -> None:
        self._text = text
        self.channel = self

    def read(self) -> bytes:
        return self._text.encode()

    def recv_exit_status(self) -> int:
        return 0


class _Key:
    def asbytes(self) -> bytes:
        return b"host-key"

    def get_name(self) -> str:
        return "ssh-ed25519"

    def get_base64(self) -> str:
        return "aG9zdC1rZXk="


class _Transport:
    def get_remote_server_key(self):
        return _Key()


class _FakeClient:
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def exec_command(self, command: str, timeout: int = 20):
        if command.startswith("df"):
            return None, _Stream("1000 400 40%\n"), _Stream("")
        if command.startswith("date"):
            return None, _Stream(str(int(datetime.now(UTC).timestamp()))), _Stream("")
        if command.startswith("sudo"):
            return None, _Stream(""), _Stream("")
        return None, _Stream(""), _Stream("")

    def get_transport(self):
        return _Transport()

    def close(self) -> None:
        return None


def test_preflight_reports_checks(services, monkeypatch):
    fleet = services["fleet"]
    profile = _profile(services, name="preflight-host")
    monkeypatch.setattr(
        "servermind.services.fleet.socket.getaddrinfo",
        lambda *args, **kwargs: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.5", 2222))],
    )
    monkeypatch.setattr(
        "servermind.services.fleet.socket.create_connection",
        lambda *args, **kwargs: _FakeClient(),
    )
    fleet._connect = lambda connection_profile, known_hosts: _FakeClient()
    result = fleet.preflight(profile["id"])
    checks = {item["id"]: item for item in result["checks"]}
    assert checks["dns"]["status"] == "ok"
    assert checks["auth"]["status"] == "ok"
    assert checks["disk"]["status"] == "ok"
    assert checks["host_key"]["status"] == "ok"
    assert result["summary"]["failed"] == 0


def test_host_key_change_requires_approval(services):
    fleet = services["fleet"]
    profile = _profile(services, name="trust-host")
    first = fleet._record_host_key(
        services["profiles"].get(profile["id"]), "SHA256:AAA", "ssh-ed25519"
    )
    assert first["status"] == "trusted"
    second = fleet._record_host_key(
        services["profiles"].get(profile["id"]), "SHA256:BBB", "ssh-ed25519"
    )
    assert second["status"] == "changed"
    assert second["previous_fingerprint"] == "SHA256:AAA"
    approved = fleet.approve_host_key(second["id"])
    assert approved["status"] == "trusted"


def test_runbooks_crud(services):
    fleet = services["fleet"]
    profile = _profile(services, name="runbook-host")
    runbook = fleet.create_runbook(
        profile["id"], {"title": "Restart nginx", "content": "systemctl reload nginx"}
    )
    assert fleet.list_runbooks(profile["id"])[0]["title"] == "Restart nginx"
    updated = fleet.update_runbook(runbook["id"], {"content": "systemctl restart nginx"})
    assert "restart" in updated["content"]
    fleet.delete_runbook(runbook["id"])
    assert fleet.list_runbooks(profile["id"]) == []


def test_health_score_and_badges(services):
    fleet = services["fleet"]
    profile = _profile(services, name="health-host", environment="prod")
    health = fleet.health_for_profile(profile["id"])
    assert health["score"] < 100
    badge_keys = {badge["key"] for badge in health["badges"]}
    assert "environment" in badge_keys
    assert health["environment"] == "prod"
    assert fleet.fleet_health()["servers"]


def test_blueprint_plan_and_apply_dry_run(services):
    fleet = services["fleet"]
    blueprint = fleet.create_blueprint(
        {
            "name": "baseline",
            "spec": {
                "packages": ["nginx", "curl"],
                "directories": ["/srv/app"],
                "services": ["nginx"],
                "commands": ["echo ready"],
            },
        }
    )
    profile = _profile(services, name="blueprint-host")
    result = fleet.apply_blueprint(profile["id"], blueprint["id"], dry_run=True)
    assert result["dry_run"] is True
    assert any(step["kind"] == "packages" for step in result["steps"])
    assert any(step["kind"] == "service" for step in result["steps"])
    assert result["ok"] is True


def test_topology_blast_radius(services):
    fleet = services["fleet"]
    web = _profile(services, name="topo-web")
    db = _profile(services, name="topo-db")
    cache = _profile(services, name="topo-cache")
    fleet.create_edge({"source_profile_id": web["id"], "target_profile_id": db["id"]})
    fleet.create_edge({"source_profile_id": cache["id"], "target_profile_id": web["id"]})
    radius = fleet.blast_radius(db["id"])
    names = {item["display_name"] for item in radius["affected"]}
    assert {"topo-web", "topo-cache"} <= names
    assert radius["affected_count"] == 2


def test_inventory_and_drift(services, monkeypatch):
    fleet = services["fleet"]
    profile = _profile(services, name="drift-host")
    monkeypatch.setattr(
        fleet,
        "_capture_inventory",
        lambda profile_id, kinds: {
            "packages": [{"name": "nginx", "version": "1.24"}],
            "services": [{"name": "nginx.service", "active": "active", "enabled": "enabled"}],
        },
    )
    desired = fleet.set_desired_state(
        profile["id"],
        {
            "packages": {"nginx": "1.24", "curl": None},
            "services": {"nginx.service": "enabled"},
        },
    )
    assert desired["spec"]["packages"]["nginx"] == "1.24"
    drift = fleet.check_drift(profile["id"])
    assert drift["status"] == "DRIFT"
    assert any(item["name"] == "curl" for item in drift["drift"])

    fleet.set_desired_state(
        profile["id"],
        {
            "packages": {"nginx": "1.24"},
            "services": {"nginx.service": "enabled"},
        },
    )
    clean = fleet.check_drift(profile["id"])
    assert clean["status"] == "IN_SYNC"


def test_metric_alert_fires_on_sustained_samples(services):
    fleet = services["fleet"]
    _, published_id, connection_id = _published(services, alias="alert-host")
    rule = fleet.create_alert_rule(
        {
            "name": "CPU hot",
            "metric": "cpu_percent",
            "operator": ">=",
            "threshold": 90,
            "severity": "critical",
            "sustained_samples": 2,
        }
    )
    now = datetime.now(UTC)
    with session_scope() as db:
        for index in range(2):
            db.add(
                ServerMetric(
                    published_server_id=published_id,
                    connection_id=connection_id,
                    ts=now - timedelta(seconds=index * 30),
                    cpu_percent=95.0,
                )
            )
    summary = fleet.evaluate_alerts()
    assert summary["fired"] == 1
    alerts = fleet.list_alerts()
    assert alerts[0]["rule_id"] == rule["id"]
    assert alerts[0]["value"] == 95.0
    fleet.acknowledge_alert(alerts[0]["id"])
    assert fleet.list_alerts() == []


def test_command_execution_is_recorded(services):
    fleet = services["fleet"]
    _, _, _ = _published(services, alias="record-host")
    agent = _agent(services, "record-agent")
    lease = services["leases"].claim(agent, server="record-host")
    services["commands"].execute_agent(
        agent=agent, lease_id=lease["id"], command="echo hello"
    )
    recordings = fleet.list_recordings()
    assert recordings
    detail = fleet.get_recording(recordings[0]["id"])
    assert detail["entries"]
    assert "echo hello" in detail["entries"][0]["command"]


def test_decommission_lifecycle(services, tmp_path):
    fleet = services["fleet"]
    profile = _profile(services, name="retire-host")
    job = fleet.start_decommission(profile["id"], reason="hardware refresh")
    assert job["status"] == "DRAINING"
    archived = fleet.advance_decommission(job["id"])
    assert archived["status"] == "ARCHIVED"
    assert archived["archive_path"]
    revoked = fleet.advance_decommission(job["id"])
    assert revoked["status"] == "REVOKED"
    deleted = fleet.advance_decommission(job["id"])
    assert deleted["status"] == "DELETED"
    with pytest.raises(ProfileNotFoundError):
        services["profiles"].get(profile["id"])


def test_address_change_detection(services, monkeypatch):
    fleet = services["fleet"]
    profile = _profile(services, name="dynamic-host")
    answers = ["10.0.0.10", "10.0.0.10", "10.0.0.99"]

    def fake_getaddrinfo(*args, **kwargs):
        address = answers.pop(0)
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, 2222))]

    monkeypatch.setattr("servermind.services.fleet.socket.getaddrinfo", fake_getaddrinfo)
    first = fleet.check_address(profile["id"])
    assert first["changed"] is False
    second = fleet.check_address(profile["id"])
    assert second["changed"] is False
    third = fleet.check_address(profile["id"])
    assert third["changed"] is True
    assert third["previous_addresses"] == ["10.0.0.10"]
    ack = fleet.acknowledge_address_change(profile["id"])
    assert ack["changed"] is False


def test_environment_guard(services):
    fleet = services["fleet"]
    profile = _profile(services, name="prod-host", environment="prod")
    guards = services["settings"].get("fleet_environment_guards")
    guards["prod"] = {"require_approval": True, "allowed_profiles": [], "blocked_actions": []}
    services["settings"].update({"fleet_environment_guards": guards})
    agent = _agent(services, "guard-agent")
    with pytest.raises(EnvironmentGuardError):
        fleet.assert_agent_environment(profile["id"], action="execute_command", agent=agent)
    fleet.assert_agent_environment(
        profile["id"], action="execute_command", agent=agent, approved=True
    )
