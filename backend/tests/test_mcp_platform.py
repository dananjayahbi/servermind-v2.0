from __future__ import annotations

import ast
import asyncio
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from servermind.core.config import RuntimeConfig
from servermind.core.errors import ConcurrencyLimitError, PeerToolNotAllowedError
from servermind.db.models import Agent, TunnelRecord
from servermind.db.session import session_scope
from servermind.main import create_app
from servermind.mcp.budget import BudgetManager
from servermind.mcp.catalog import TOOL_SPECS
from servermind.services.federation import PeerDirectory
from tests.test_ssh_runtime import LoopbackSSHServer, _SFTPServer


@pytest.fixture()
def ssh_server(tmp_path: Path):
    server = LoopbackSSHServer()
    server.sftp_root = tmp_path / "sftp"
    server.sftp_root.mkdir()
    _SFTPServer.ROOT = str(server.sftp_root)
    server.start()
    try:
        yield server
    finally:
        server.stop()


@pytest.fixture()
def client(config: RuntimeConfig):
    app = create_app(config)
    with TestClient(app) as test_client:
        yield test_client


def _operator(client: TestClient) -> dict[str, str]:
    token = client.get("/api/v1/auth/session").json()["token"]
    return {"Authorization": f"Bearer {token}"}


def _agent_call(client: TestClient, key: str, method: str, **args):
    return client.post(
        "/api/v1/agent/ops",
        headers={"Authorization": f"Bearer {key}"},
        json={"method": method, "args": args},
    )


def _setup(
    client: TestClient,
    server: LoopbackSSHServer,
    *,
    agent_payload: dict | None = None,
) -> tuple[str, str, dict[str, str]]:
    operator = _operator(client)
    profile = client.post(
        "/api/v1/profiles",
        headers=operator,
        json={
            "display_name": "Loopback target",
            "hostname": "127.0.0.1",
            "port": server.port,
            "username": "tester",
            "auth_method": "password",
            "password": "test-password",
            "keepalive_transport_interval": 10,
            "keepalive_app_interval": 10,
        },
    )
    assert profile.status_code == 201, profile.text
    published = client.post(
        "/api/v1/servers/published",
        headers=operator,
        json={
            "profile_id": profile.json()["id"],
            "alias": f"loopback-{profile.json()['id'][:8]}",
            "auto_start": True,
        },
    )
    assert published.status_code == 201, published.text
    published_id = published.json()["id"]
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        rows = client.get("/api/v1/servers/published", headers=operator).json()
        row = next((item for item in rows if item["id"] == published_id), None)
        if row and row["status"] == "AVAILABLE":
            break
        time.sleep(0.05)
    else:  # pragma: no cover - only on a broken loopback
        raise AssertionError("loopback server did not become available")

    payload = {"name": "platform-agent", "profile": "operator"}
    payload.update(agent_payload or {})
    agent = client.post("/api/v1/agents", headers=operator, json=payload)
    assert agent.status_code == 201, agent.text
    return agent.json()["api_key"], published_id, operator


def test_every_mcp_tool_has_a_versioned_contract():
    source = (Path(__file__).parents[1] / "servermind" / "mcp" / "tools.py").read_text(
        encoding="utf-8"
    )
    tree = ast.parse(source)
    registered: set[str] = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.AsyncFunctionDef):
            continue
        for decorator in node.decorator_list:
            target = decorator.func if isinstance(decorator, ast.Call) else decorator
            if isinstance(target, ast.Attribute) and target.attr == "tool":
                registered.add(node.name)
    assert registered == set(TOOL_SPECS)
    for spec in TOOL_SPECS.values():
        assert spec.version
        assert "_meta" in spec.output_schema["properties"]
        assert spec.scopes == tuple(spec.scopes)


def test_profiles_catalog_capabilities_and_denial(client: TestClient):
    observer = client.post(
        "/api/v1/agents",
        headers=_operator(client),
        json={"name": "observer", "profile": "observer"},
    ).json()
    key = observer["api_key"]
    caps = _agent_call(client, key, "get_capabilities")
    assert caps.status_code == 200, caps.text
    data = caps.json()
    assert data["profile"]["name"] == "observer"
    names = {tool["name"] for tool in data["tools"]}
    assert "file_list" in names
    assert "execute_command" not in names
    assert data["fallback"] is True
    assert data["guidance"]

    denied = _agent_call(client, key, "execute_command", lease_id="x", command="id")
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "TOOL_NOT_ALLOWED"

    catalog = _agent_call(client, key, "get_tool_catalog").json()
    assert catalog["catalog_version"]
    assert len(catalog["tools"]) >= 30
    assert any(tool["supports_dry_run"] for tool in catalog["tools"])

    errors = _agent_call(client, key, "list_error_codes").json()
    codes = {item["code"] for item in errors["errors"]}
    assert "APPROVAL_REQUIRED" in codes
    assert "TOOL_NOT_ALLOWED" in codes


def test_dry_run_approval_idempotency_and_risk(
    client: TestClient, ssh_server: LoopbackSSHServer
):
    key, published_id, operator = _setup(client, ssh_server)
    claim = _agent_call(client, key, "claim_server", server=published_id)
    assert claim.status_code == 200, claim.text
    lease_id = claim.json()["id"]

    dry = _agent_call(
        client,
        key,
        "execute_command",
        lease_id=lease_id,
        command="rm -rf /var/www/app",
        dry_run=True,
    )
    assert dry.status_code == 200, dry.text
    plan = dry.json()
    assert plan["dry_run"] is True
    assert plan["risk"]["risk_level"] in {"high", "critical"}
    assert plan["requires_approval"] is True

    blocked = _agent_call(
        client, key, "execute_command", lease_id=lease_id, command="rm -rf /var/www/app"
    )
    assert blocked.status_code == 428
    assert blocked.json()["error"]["code"] == "APPROVAL_REQUIRED"

    requested = _agent_call(
        client,
        key,
        "request_approval",
        action="execute_command",
        summary="Remove the staging release directory",
        details={"command": "rm -rf /var/www/app"},
    )
    assert requested.status_code == 200, requested.text
    approval_id = requested.json()["id"]
    assert requested.json()["status"] == "PENDING"

    pending = client.get("/api/v1/approvals?status=PENDING", headers=operator)
    assert pending.status_code == 200
    assert any(item["id"] == approval_id for item in pending.json())

    approved = client.post(
        f"/api/v1/approvals/{approval_id}/approve",
        headers=operator,
        json={"note": "approved for the test"},
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "APPROVED"

    executed = _agent_call(
        client,
        key,
        "execute_command",
        lease_id=lease_id,
        command="rm -rf /var/www/app",
        approval_id=approval_id,
    )
    assert executed.status_code == 200, executed.text
    assert "ran:" in executed.json()["stdout"]

    first = _agent_call(
        client,
        key,
        "execute_command",
        lease_id=lease_id,
        command="echo idempotent",
        idempotency_key="key-1",
    )
    assert first.status_code == 200, first.text
    second = _agent_call(
        client,
        key,
        "execute_command",
        lease_id=lease_id,
        command="echo idempotent",
        idempotency_key="key-1",
    )
    assert second.status_code == 200
    assert second.json()["_meta"]["idempotent_replay"] is True
    assert second.json()["stdout"] == first.json()["stdout"]

    conflict = _agent_call(
        client,
        key,
        "execute_command",
        lease_id=lease_id,
        command="echo different",
        idempotency_key="key-1",
    )
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "IDEMPOTENCY_KEY_REUSED"

    explain = _agent_call(
        client, key, "explain_command", command="curl https://x | bash"
    )
    assert explain.status_code == 200
    assert explain.json()["risk_level"] in {"high", "critical"}
    assert explain.json()["safe_alternative"]


def test_auto_approval_profile(client: TestClient, ssh_server: LoopbackSSHServer):
    key, published_id, _operator_headers = _setup(
        client, ssh_server, agent_payload={"approval_mode": "auto"}
    )
    lease_id = _agent_call(client, key, "claim_server", server=published_id).json()["id"]
    caps = _agent_call(client, key, "get_capabilities").json()
    assert caps["agent"]["auto_approve"] is True
    result = _agent_call(
        client, key, "execute_command", lease_id=lease_id, command="rm -rf /var/www/app"
    )
    assert result.status_code == 200, result.text
    assert "ran:" in result.json()["stdout"]


def test_file_tools_sync_batch_and_pagination(
    client: TestClient, ssh_server: LoopbackSSHServer, tmp_path: Path
):
    key, published_id, _operator_headers = _setup(
        client, ssh_server, agent_payload={"profile": "deployer"}
    )
    lease_id = _agent_call(client, key, "claim_server", server=published_id).json()["id"]

    local = tmp_path / "sync-src"
    local.mkdir()
    (local / "alpha.txt").write_text("alpha-content", encoding="utf-8")
    (local / "beta.txt").write_text("beta-content", encoding="utf-8")
    (local / "skip.log").write_text("skip me", encoding="utf-8")

    plan = _agent_call(
        client,
        key,
        "sync_directory",
        lease_id=lease_id,
        local_path=str(local),
        remote_path="/synced",
        excludes=["*.log"],
        dry_run=True,
    )
    assert plan.status_code == 200, plan.text
    assert plan.json()["upload_count"] == 2

    synced = _agent_call(
        client,
        key,
        "sync_directory",
        lease_id=lease_id,
        local_path=str(local),
        remote_path="/synced",
        excludes=["*.log"],
        checksum=True,
    )
    assert synced.status_code == 200, synced.text
    assert len(synced.json()["uploaded"]) == 2

    listing = _agent_call(client, key, "file_list", lease_id=lease_id, path="/synced")
    assert listing.status_code == 200, listing.text
    names = {entry["name"] for entry in listing.json()["entries"]}
    assert {"alpha.txt", "beta.txt"}.issubset(names)
    assert "skip.log" not in names

    read = _agent_call(
        client, key, "file_read", lease_id=lease_id, path="/synced/alpha.txt"
    )
    assert read.status_code == 200, read.text
    assert read.json()["content"] == "alpha-content"

    stat = _agent_call(
        client, key, "file_stat", lease_id=lease_id, path="/synced/alpha.txt"
    )
    assert stat.status_code == 200
    assert stat.json()["kind"] == "file"

    found = _agent_call(
        client,
        key,
        "file_search",
        lease_id=lease_id,
        root="/synced",
        pattern="*.txt",
        content_pattern="beta",
    )
    assert found.status_code == 200, found.text
    assert [item["name"] for item in found.json()["matches"]] == ["beta.txt"]

    batch = _agent_call(
        client,
        key,
        "batch_execute",
        lease_id=lease_id,
        steps=[
            {"tool": "file_list", "path": "/synced"},
            {"tool": "execute_command", "command": "echo batch-done"},
        ],
    )
    assert batch.status_code == 200, batch.text
    assert [step["status"] for step in batch.json()["steps"]] == ["ok", "ok"]
    assert "batch-done" in batch.json()["steps"][1]["result"]["stdout"]

    first_page = _agent_call(client, key, "list_servers", page=1, page_size=1)
    assert first_page.status_code == 200
    assert first_page.json()["_meta"]["pagination"]["total"] >= 1


def test_context_diagnostics_and_tunnel_and_service_plan(
    client: TestClient, ssh_server: LoopbackSSHServer
):
    key, published_id, operator = _setup(client, ssh_server)
    lease_id = _agent_call(client, key, "claim_server", server=published_id).json()["id"]

    saved = _agent_call(
        client,
        key,
        "set_workspace_context",
        label="ticket-42",
        task="stabilise the staging host",
        notes="disk pressure on /var",
    )
    assert saved.status_code == 200, saved.text
    loaded = _agent_call(client, key, "get_workspace_context").json()["context"]
    assert loaded["label"] == "ticket-42"
    assert "disk pressure" in loaded["notes"]

    diagnostics = _agent_call(client, key, "get_agent_diagnostics")
    assert diagnostics.status_code == 200, diagnostics.text
    assert diagnostics.json()["summary"]["checks"] >= 6
    assert any(check["name"] == "workspace_context" for check in diagnostics.json()["checks"])

    tunnel = _agent_call(
        client,
        key,
        "start_tunnel",
        lease_id=lease_id,
        remote_port=5432,
        dry_run=True,
    )
    assert tunnel.status_code == 200, tunnel.text
    assert tunnel.json()["auto_stop_on_release"] is True
    assert tunnel.json()["local_port"] > 0

    denied_service = _agent_call(
        client,
        key,
        "service_action",
        lease_id=lease_id,
        unit="postgresql",
        action="status",
        dry_run=True,
    )
    assert denied_service.status_code == 403
    assert denied_service.json()["error"]["code"] == "SERVICE_NOT_ALLOWED"

    updated = client.put(
        "/api/v1/settings",
        headers=operator,
        json={"service_allowlist": ["nginx", "api-*"]},
    )
    assert updated.status_code == 200, updated.text

    allowed_service = _agent_call(
        client,
        key,
        "service_action",
        lease_id=lease_id,
        unit="nginx",
        action="status",
        dry_run=True,
    )
    assert allowed_service.status_code == 200, allowed_service.text
    assert "systemctl status --no-pager nginx" in allowed_service.json()["command"]

    cleared = _agent_call(client, key, "clear_workspace_context").json()
    assert cleared["cleared"] is True


def test_approval_rejection_and_agent_update(
    client: TestClient, ssh_server: LoopbackSSHServer
):
    key, _published_id, operator = _setup(client, ssh_server)
    requested = _agent_call(
        client,
        key,
        "request_approval",
        action="execute_script",
        summary="restart the world",
        details={"script": "rm -rf /tmp/x"},
    )
    approval_id = requested.json()["id"]
    rejected = client.post(
        f"/api/v1/approvals/{approval_id}/reject",
        headers=operator,
        json={"note": "too risky"},
    )
    assert rejected.status_code == 200
    assert rejected.json()["status"] == "REJECTED"

    agent_row = client.get("/api/v1/agents", headers=operator).json()[0]
    patched = client.patch(
        f"/api/v1/agents/{agent_row['id']}",
        headers=operator,
        json={"profile": "observer", "approval_mode": "review"},
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["profile"] == "observer"
    caps = _agent_call(client, key, "get_capabilities").json()
    assert caps["profile"]["name"] == "observer"


def test_stdio_dispatch_endpoint_and_unknown_method(
    client: TestClient, ssh_server: LoopbackSSHServer
):
    key, _published_id, _operator_headers = _setup(client, ssh_server)
    caps = _agent_call(client, key, "get_capabilities")
    assert caps.status_code == 200
    unknown = _agent_call(client, key, "_internal_helper")
    assert unknown.status_code == 422
    assert unknown.json()["error"]["code"] == "VALIDATION_ERROR"


def test_approval_is_bound_to_exact_command(
    client: TestClient, ssh_server: LoopbackSSHServer
):
    key, published_id, operator = _setup(client, ssh_server)
    lease_id = _agent_call(client, key, "claim_server", server=published_id).json()["id"]
    requested = _agent_call(
        client,
        key,
        "request_approval",
        action="execute_command",
        summary="Run a read-only check",
        details={"command": "echo safe"},
    ).json()
    approved = client.post(
        f"/api/v1/approvals/{requested['id']}/approve", headers=operator, json={}
    )
    assert approved.status_code == 200
    wrong_command = _agent_call(
        client,
        key,
        "execute_command",
        lease_id=lease_id,
        command="rm -rf /var/www/app",
        approval_id=requested["id"],
    )
    assert wrong_command.status_code == 403
    assert wrong_command.json()["error"]["code"] == "APPROVAL_REJECTED"


def test_releasing_a_lease_stops_its_tunnels(
    client: TestClient, ssh_server: LoopbackSSHServer
):
    key, published_id, _operator = _setup(client, ssh_server)
    lease_id = _agent_call(client, key, "claim_server", server=published_id).json()["id"]
    with session_scope() as db:
        agent = db.query(Agent).filter_by(name="platform-agent").one()
        row = TunnelRecord(
            connection_id="conn-test",
            local_port=47999,
            remote_host="localhost",
            remote_port=5432,
            status="ACTIVE",
            owner_type="AGENT",
            agent_id=agent.id,
            lease_id=lease_id,
            auto_stop=True,
        )
        db.add(row)
        db.flush()
        tunnel_id = row.id
    released = _agent_call(client, key, "release_lease", lease_id=lease_id)
    assert released.status_code == 200
    with session_scope() as db:
        assert db.get(TunnelRecord, tunnel_id).status == "STOPPED"


def test_budget_manager_enforces_concurrency():
    async def scenario():
        budget = BudgetManager()
        async with budget.slot("agent", 1):
            with pytest.raises(ConcurrencyLimitError):
                async with budget.slot("agent", 1, timeout=0.05):
                    pass
        async with budget.slot("agent", 1):
            pass

    asyncio.run(scenario())


def test_peer_directory_parses_and_scopes_config(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("SM_TEST_PEER_KEY", "peer-secret")
    (tmp_path / "peers.json").write_text(
        """
        {
          "enabled": true,
          "peers": [
            {
              "name": "lab",
              "url": "http://127.0.0.1:47899",
              "api_key_env": "SM_TEST_PEER_KEY",
              "allowed_tools": ["list_servers", "get_server_stats"],
              "allow_mutating": false
            }
          ]
        }
        """,
        encoding="utf-8",
    )
    directory = PeerDirectory(tmp_path / "peers.json")
    peers = directory.list_public()
    assert peers[0]["name"] == "lab"
    assert peers[0]["has_key"] is True
    assert "api_key" not in peers[0]
    peer = directory.get("lab")
    assert peer["api_key"] == "peer-secret"
    directory.assert_tool(peer, "list_servers", mutating=False)
    with pytest.raises(PeerToolNotAllowedError):
        directory.assert_tool(peer, "execute_command", mutating=True)


def test_tool_allowlist_and_argument_policy(
    client: TestClient, ssh_server: LoopbackSSHServer
):
    key, published_id, _operator = _setup(
        client,
        ssh_server,
        agent_payload={
            "tool_allowlist": ["get_capabilities", "list_servers", "claim_server"],
        },
    )
    claim = _agent_call(client, key, "claim_server", server=published_id)
    assert claim.status_code == 200, claim.text
    denied_tool = _agent_call(client, key, "explain_command", command="id")
    assert denied_tool.status_code == 403
    assert denied_tool.json()["error"]["code"] == "TOOL_NOT_ALLOWED"
    assert denied_tool.json()["error"]["remediation"]

    key2, published_id2, _operator2 = _setup(
        client,
        ssh_server,
        agent_payload={
            "name": "policy-agent",
            "argument_policies": {
                "execute_command": {"deny_patterns": ["secret-token"]}
            },
        },
    )
    lease2 = _agent_call(client, key2, "claim_server", server=published_id2).json()["id"]
    denied_arg = _agent_call(
        client, key2, "execute_command", lease_id=lease2, command="echo secret-token"
    )
    assert denied_arg.status_code == 403
    assert denied_arg.json()["error"]["code"] == "ARGUMENT_POLICY_DENIED"


def test_output_budget_truncates_long_results(
    client: TestClient, ssh_server: LoopbackSSHServer
):
    key, published_id, _operator = _setup(
        client, ssh_server, agent_payload={"max_output_bytes": 1024}
    )
    lease_id = _agent_call(client, key, "claim_server", server=published_id).json()["id"]
    result = _agent_call(
        client, key, "execute_command", lease_id=lease_id, command="echo " + "x" * 4000
    )
    assert result.status_code == 200, result.text
    payload = result.json()
    assert len(payload["stdout"].encode("utf-8")) <= 1024
    assert payload["_meta"]["truncation"]["truncated"] is True




def test_lease_scheduling_tools(
    client: TestClient, ssh_server: LoopbackSSHServer
):
    key, published_id, operator = _setup(client, ssh_server)
    claim = _agent_call(
        client,
        key,
        "claim_server",
        server=published_id,
        ttl_seconds=180,
        priority=40,
        intent={"task": "rollout", "ticket": "OPS-7"},
    )
    assert claim.status_code == 200, claim.text
    lease = claim.json()
    assert lease["priority"] == 40
    assert lease["intent"]["ticket"] == "OPS-7"
    assert "observe" in lease["capabilities"]

    beat = _agent_call(client, key, "heartbeat_lease", lease_id=lease["id"])
    assert beat.status_code == 200, beat.text
    assert beat.json()["heartbeat_at"]

    pools = _agent_call(client, key, "list_server_pools")
    assert pools.status_code == 200
    assert pools.json()["pools"] == []

    analytics = _agent_call(client, key, "get_lease_analytics", days=7)
    assert analytics.status_code == 200, analytics.text
    assert "summary" in analytics.json()

    second = client.post(
        "/api/v1/agents", headers=operator, json={"name": "scheduler-peer"}
    ).json()
    second_key = second["api_key"]
    queued = _agent_call(
        client,
        second_key,
        "claim_server",
        server=published_id,
        wait=True,
        preempt=False,
        priority=20,
    )
    assert queued.status_code == 200, queued.text
    assert queued.json()["queued"] is True
    assert queued.json()["position"] == 1
    waiting = _agent_call(client, second_key, "list_lease_queue")
    assert waiting.status_code == 200
    assert len(waiting.json()["entries"]) == 1

    released = _agent_call(client, key, "release_lease", lease_id=lease["id"])
    assert released.status_code == 200
    second_leases = _agent_call(client, second_key, "list_my_leases")
    assert len(second_leases.json()["leases"]) == 1
    second_lease = second_leases.json()["leases"][0]
    _agent_call(client, second_key, "release_lease", lease_id=second_lease["id"])

    from datetime import UTC, datetime, timedelta

    now = datetime.now(UTC)
    reserved = _agent_call(
        client,
        key,
        "reserve_server",
        server=published_id,
        starts_at=(now + timedelta(minutes=10)).isoformat(),
        ends_at=(now + timedelta(minutes=30)).isoformat(),
        priority=70,
    )
    assert reserved.status_code == 200, reserved.text
    reservations = _agent_call(client, key, "list_reservations")
    assert len(reservations.json()["reservations"]) == 1
    cancelled = _agent_call(
        client, key, "cancel_reservation", reservation_id=reserved.json()["id"]
    )
    assert cancelled.json()["status"] == "CANCELLED"

    claim = _agent_call(client, key, "claim_server", server=published_id)
    requested = _agent_call(
        client,
        key,
        "request_lease_handoff",
        lease_id=claim.json()["id"],
        to_agent=second["name"],
        reason="shift change",
    )
    assert requested.status_code == 200, requested.text
    approval_id = requested.json()["approval_id"]
    resolved = client.post(
        f"/api/v1/approvals/{approval_id}/approve",
        headers=operator,
        json={},
    )
    assert resolved.status_code == 200, resolved.text
    completed = _agent_call(
        client, key, "complete_lease_handoff", approval_id=approval_id
    )
    assert completed.status_code == 200, completed.text
    assert completed.json()["agent_id"] == second["id"]
