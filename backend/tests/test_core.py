from __future__ import annotations

import sqlite3
from pathlib import Path

from servermind.core.config import RuntimeConfig
from servermind.core.security import (
    SecretBox,
    hash_agent_key,
    redact,
    verify_agent_key,
)
from servermind.db.session import init_database
from servermind.workflows.engine import _safe_eval, _topological_sort, interpolate


def test_agent_key_hash_roundtrip():
    key = "smk_example_key_value"
    digest = hash_agent_key(key)
    assert verify_agent_key(key, digest)
    assert not verify_agent_key("smk_wrong", digest)


def test_redaction_removes_common_secrets():
    payload = {
        "password": "hunter2",
        "command": "curl -H 'Authorization: Bearer smk_abcdefghijklmnopqrstuvwxyz123456'",
        "nested": {"passphrase": "secret", "safe": "value"},
    }
    cleaned = redact(payload)
    assert cleaned["password"] == "[REDACTED]"
    assert cleaned["nested"]["passphrase"] == "[REDACTED]"
    assert cleaned["nested"]["safe"] == "value"
    assert "smk_abcdefghijklmnopqrstuvwxyz123456" not in cleaned["command"]


def test_secret_box_roundtrip(tmp_path):
    box = SecretBox(tmp_path / "secret.key")
    token = box.encrypt("super-secret")
    assert token and token != "super-secret"
    assert box.decrypt(token) == "super-secret"


def test_interpolation():
    assert interpolate("hello {{name}}", {"name": "world"}) == "hello world"
    assert interpolate("{{missing}}", {}) == "{{missing}}"


def test_topological_sort_and_cycle():
    nodes = [
        {"id": "a", "type": "trigger"},
        {"id": "b", "type": "command"},
        {"id": "c", "type": "note"},
    ]
    edges = [
        {"source": "a", "target": "b"},
        {"source": "b", "target": "c"},
    ]
    assert [node["id"] for node in _topological_sort(nodes, edges)] == ["a", "b", "c"]
    with pytest.raises(ValueError):
        _topological_sort(nodes, [*edges, {"source": "c", "target": "a"}])


def test_safe_condition_eval():
    assert _safe_eval("contains(last_output, 'ok')", {"last_output": "all ok"}) is True
    assert _safe_eval("last_exit_code == 0", {"last_exit_code": 0}) is True
    assert _safe_eval("not contains(last_output, 'fail')", {"last_output": "ok"}) is True
    with pytest.raises(ValueError):
        _safe_eval("__import__('os').system('echo hacked')", {})


import pytest  # noqa: E402


def test_v1_database_upgrade_adds_agent_and_tunnel_columns(tmp_path: Path):
    config = RuntimeConfig.from_env(data_dir=tmp_path / "upgrade")
    paths = config.paths()
    paths.ensure()
    with sqlite3.connect(paths.db) as conn:
        conn.execute(
            """
            CREATE TABLE agents (
                id VARCHAR(36) PRIMARY KEY,
                name VARCHAR(80) NOT NULL,
                description TEXT,
                key_prefix VARCHAR(24) NOT NULL,
                key_hash VARCHAR(128) NOT NULL,
                status VARCHAR(24) NOT NULL,
                scopes JSON NOT NULL,
                last_seen_at DATETIME,
                last_used_ip VARCHAR(64),
                expires_at DATETIME,
                request_count INTEGER NOT NULL DEFAULT 0,
                created_at DATETIME,
                updated_at DATETIME
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE tunnels (
                id VARCHAR(36) PRIMARY KEY,
                connection_id VARCHAR(36) NOT NULL,
                local_port INTEGER NOT NULL,
                remote_host VARCHAR(255) NOT NULL,
                remote_port INTEGER NOT NULL,
                status VARCHAR(24) NOT NULL,
                created_at DATETIME,
                stopped_at DATETIME
            )
            """
        )
        conn.execute("PRAGMA user_version=1")

    init_database(paths, seed=False)

    with sqlite3.connect(paths.db) as conn:
        agent_columns = {row[1] for row in conn.execute("PRAGMA table_info(agents)")}
        tunnel_columns = {row[1] for row in conn.execute("PRAGMA table_info(tunnels)")}
        lease_columns = {row[1] for row in conn.execute("PRAGMA table_info(leases)")}
        profile_columns = {
            row[1] for row in conn.execute("PRAGMA table_info(server_profiles)")
        }
        workflow_columns = {
            row[1] for row in conn.execute("PRAGMA table_info(workflows)")
        }
        execution_columns = {
            row[1] for row in conn.execute("PRAGMA table_info(workflow_executions)")
        }
        tables = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
        }
        version = conn.execute("PRAGMA user_version").fetchone()[0]
    assert {"profile", "approval_mode", "max_concurrent_calls", "tool_allowlist"} <= agent_columns
    assert {"team", "max_active_leases", "max_queued_leases"} <= agent_columns
    assert {"owner_type", "agent_id", "lease_id", "auto_stop"} <= tunnel_columns
    assert {
        "mode",
        "priority",
        "capabilities",
        "intent",
        "heartbeat_at",
        "grace_seconds",
        "is_break_glass",
        "checkpoint",
    } <= lease_columns
    assert {
        "lease_queue",
        "lease_reservations",
        "lease_bundles",
        "server_pools",
        "server_groups",
        "server_runbooks",
        "server_blueprints",
        "topology_edges",
        "inventory_snapshots",
        "desired_states",
        "metric_alert_rules",
        "metric_alerts",
        "ssh_certificates",
        "host_key_records",
        "address_records",
        "discovery_jobs",
        "fleet_imports",
        "decommission_jobs",
        "session_recordings",
        "trace_spans",
        "service_objectives",
        "saved_searches",
        "alert_deliveries",
        "audit_anchors",
    } <= tables
    assert "server_class" in profile_columns
    assert {"environment", "bastion_profile_id", "agent_forwarding", "maintenance_mode"} <= profile_columns
    assert {
        "workflow_versions",
        "workflow_triggers",
        "workflow_secrets",
        "workflow_http_auth",
        "workflow_snippets",
        "workflow_node_approvals",
    } <= tables
    assert {
        "version",
        "published",
        "published_version",
        "inputs",
        "outputs",
        "limits",
        "concurrency_group",
    } <= workflow_columns
    assert {
        "workflow_version",
        "graph",
        "checkpoint",
        "outputs",
        "artifacts",
        "dry_run",
        "mode",
        "limits",
    } <= execution_columns
    assert version == 13
