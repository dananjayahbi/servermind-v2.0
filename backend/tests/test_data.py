from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from servermind.core.config import RuntimeConfig
from servermind.core.errors import SchemaTooNewError
from servermind.db.models import Agent, AuditEvent, ServerProfile, WorkflowSecret
from servermind.db.session import init_database, session_scope
from servermind.main import create_app
from servermind.services.event_store import sign_webhook


@pytest.fixture()
def client(config: RuntimeConfig):
    app = create_app(config)
    with TestClient(app) as test_client:
        yield test_client


def _operator(client: TestClient) -> dict[str, str]:
    token = client.get("/api/v1/auth/session").json()["token"]
    return {"Authorization": f"Bearer {token}"}


def _state(client: TestClient):
    return client.app.state.servermind


def test_schema_migration_history_and_compatibility(client: TestClient):
    headers = _operator(client)
    data = client.get("/api/v1/data/migrations", headers=headers).json()
    assert data["schema_version"] >= 8
    assert data["compatibility"]["compatible"] is True
    assert any(item["version"] == data["schema_version"] for item in data["applied"])
    assert all(item["rollback_notes"] for item in data["applied"])
    assert data["pending"] == []
    overview = client.get("/api/v1/data/overview", headers=headers).json()
    assert overview["database"]["configured"] is True
    assert overview["schema"]["compatible"] is True
    assert "retention_runs" in overview


def test_schema_newer_than_application_is_refused(tmp_path: Path):
    config = RuntimeConfig.from_env(data_dir=tmp_path / "newer")
    paths = config.paths()
    paths.ensure()
    with sqlite3.connect(paths.db) as conn:
        conn.execute("PRAGMA user_version=999")
    with pytest.raises(SchemaTooNewError):
        init_database(paths, seed=False)


def test_backup_create_verify_and_staging_restore(client: TestClient):
    headers = _operator(client)
    created = client.post(
        "/api/v1/data/backups",
        headers=headers,
        json={"kind": "manual", "note": "test snapshot"},
    ).json()
    assert created["status"] == "VERIFIED"
    assert created["verification"]["integrity"] is True
    assert created["verification"]["tables"] > 10
    verified = client.post(
        f"/api/v1/data/backups/{created['id']}/verify", headers=headers
    ).json()
    assert verified["status"] == "VERIFIED"
    restored = client.post(
        f"/api/v1/data/backups/{created['id']}/restore",
        headers=headers,
        json={"confirm": True, "activate": False},
    ).json()
    assert restored["restored"] is True
    assert restored["activated"] is False
    assert Path(restored["path"]).exists()
    assert restored["verification"]["integrity"] is True
    download = client.get(
        f"/api/v1/data/backups/{created['id']}/download", headers=headers
    )
    assert download.status_code == 200
    assert len(download.content) > 100


def test_backup_restore_requires_confirmation(client: TestClient):
    headers = _operator(client)
    created = client.post(
        "/api/v1/data/backups", headers=headers, json={"kind": "manual"}
    ).json()
    response = client.post(
        f"/api/v1/data/backups/{created['id']}/restore",
        headers=headers,
        json={"activate": True},
    )
    assert response.status_code == 422


def test_wal_archive_and_point_in_time_recovery(client: TestClient):
    headers = _operator(client)
    archived = client.post(
        "/api/v1/data/wal/archive", headers=headers, json={"force": True}
    ).json()
    assert archived["base_id"]
    listing = client.get("/api/v1/data/wal", headers=headers).json()
    assert any(item["is_base"] for item in listing)
    target = (datetime.now(UTC) + timedelta(minutes=2)).isoformat()
    restored = client.post(
        "/api/v1/data/wal/restore",
        headers=headers,
        json={"target": target, "confirm": True},
    ).json()
    assert restored["restored"] is True
    assert Path(restored["path"]).exists()
    assert restored["verification"]["integrity"] is True


def test_retention_archive_and_restore(client: TestClient):
    headers = _operator(client)
    old = datetime.now(UTC) - timedelta(days=500)
    with session_scope() as db:
        for index in range(4):
            db.add(
                AuditEvent(
                    ts=old,
                    category="TEST",
                    level="INFO",
                    action=f"retention.{index}",
                    message="old row",
                )
            )
    dry = client.post(
        "/api/v1/data/retention/run",
        headers=headers,
        json={"table": "audit_events", "dry_run": True},
    ).json()
    target = next(item for item in dry["tables"] if item["table_name"] == "audit_events")
    assert target["candidates"] >= 4
    assert target["deleted"] == 0
    applied = client.post(
        "/api/v1/data/retention/run",
        headers=headers,
        json={"table": "audit_events", "dry_run": False},
    ).json()
    target = next(item for item in applied["tables"] if item["table_name"] == "audit_events")
    assert target["deleted"] >= 4
    archives = client.get("/api/v1/data/archives", headers=headers).json()
    assert archives
    restored = client.post(
        f"/api/v1/data/archives/{archives[0]['id']}/restore", headers=headers
    ).json()
    assert restored["restored"] >= 1


def test_outbox_append_dispatch_replay_and_retry(client: TestClient):
    headers = _operator(client)
    created = client.post(
        "/api/v1/data/events",
        headers=headers,
        json={
            "event_type": "custom.test",
            "payload": {"answer": 42},
            "aggregate_type": "test",
            "aggregate_id": "a1",
            "idempotency_key": "idem-test",
        },
    ).json()
    assert created["status"] == "PENDING"
    duplicate = client.post(
        "/api/v1/data/events",
        headers=headers,
        json={
            "event_type": "custom.test",
            "payload": {"answer": 42},
            "idempotency_key": "idem-test",
        },
    ).json()
    assert duplicate["id"] == created["id"]
    dispatch = client.post(
        "/api/v1/data/events/dispatch", headers=headers, json={}
    ).json()
    assert dispatch["skipped"] >= 1 or dispatch["delivered"] >= 1
    stats = client.get("/api/v1/data/events/stats", headers=headers).json()
    assert stats["delivered"] >= 1
    replay = client.post(
        "/api/v1/data/events/replay",
        headers=headers,
        json={"event_ids": [created["id"]]},
    ).json()
    assert replay["replayed"] == 1
    retried = client.post(
        f"/api/v1/data/events/{created['id']}/retry", headers=headers
    ).json()
    assert retried["status"] == "PENDING"


def test_outbox_failure_retries_and_dead_letters(client: TestClient, monkeypatch):
    headers = _operator(client)
    state = _state(client)
    state.data.events.max_attempts = 1
    subscription = client.post(
        "/api/v1/data/subscriptions",
        headers=headers,
        json={
            "name": "test hook",
            "url": "https://example.invalid/hook",
            "event_types": ["custom.fail"],
        },
    ).json()
    assert subscription["has_secret"] is False
    event = client.post(
        "/api/v1/data/events",
        headers=headers,
        json={"event_type": "custom.fail", "payload": {"ok": False}},
    ).json()
    monkeypatch.setattr(
        type(state.data.events),
        "_deliver",
        lambda self, target, row: {
            "ok": False,
            "error": "simulated failure",
            "response_status": 500,
            "duration_ms": 2,
        },
    )
    dispatch = state.data.events.dispatch_pending()
    assert dispatch["failed"] >= 1
    deliveries = client.get(
        f"/api/v1/data/deliveries?event_id={event['id']}", headers=headers
    ).json()
    assert deliveries and deliveries[0]["status"] == "FAILED"
    detail = client.get(f"/api/v1/data/events/{event['id']}", headers=headers).json()
    assert detail["status"] == "DEAD"
    assert "simulated failure" in (detail["last_error"] or "")
    assert client.delete(
        f"/api/v1/data/subscriptions/{subscription['id']}", headers=headers
    ).json()["deleted"] is True


def test_webhook_signature_binds_timestamp_and_body():
    signature = sign_webhook("secret", b'{"a":1}', "1700000000")
    assert len(signature) == 64
    assert signature != sign_webhook("secret", b'{"a":1}', "1700000001")
    assert signature != sign_webhook("other", b'{"a":1}', "1700000000")


def test_outbox_success_marks_delivered(client: TestClient, monkeypatch):
    headers = _operator(client)
    state = _state(client)
    client.post(
        "/api/v1/data/subscriptions",
        headers=headers,
        json={
            "name": "success hook",
            "url": "https://example.invalid/hook",
            "event_types": ["custom.success"],
        },
    )
    event = client.post(
        "/api/v1/data/events",
        headers=headers,
        json={"event_type": "custom.success", "payload": {"ok": True}},
    ).json()
    monkeypatch.setattr(
        type(state.data.events),
        "_deliver",
        lambda self, target, row: {
            "ok": True,
            "error": None,
            "response_status": 202,
            "duration_ms": 3,
        },
    )
    dispatch = state.data.events.dispatch_pending()
    assert dispatch["delivered"] >= 1
    detail = client.get(f"/api/v1/data/events/{event['id']}", headers=headers).json()
    assert detail["status"] == "DELIVERED"
    assert detail["delivered_at"]


def test_key_rotation_reencrypts_every_secret(client: TestClient):
    headers = _operator(client)
    state = _state(client)
    with session_scope() as db:
        db.add(
            ServerProfile(
                display_name="rotation-host",
                hostname="127.0.0.1",
                port=22,
                username="root",
                auth_method="password",
                password_enc=state.box.encrypt("super-secret"),
            )
        )
        db.add(WorkflowSecret(name="rotation-secret", value_enc=state.box.encrypt("value")))
    before = client.get("/api/v1/data/keys", headers=headers).json()
    rotated = client.post(
        "/api/v1/data/keys/rotate",
        headers=headers,
        json={"confirm": True, "reason": "test rotation"},
    ).json()
    assert rotated["status"] == "SUCCEEDED"
    assert rotated["values_reencrypted"] >= 2
    assert rotated["from_fingerprint"] != rotated["to_fingerprint"]
    after = client.get("/api/v1/data/keys", headers=headers).json()
    assert after["primary"] == rotated["to_fingerprint"]
    assert any(key["id"] == before["primary"] and key["status"] != "ACTIVE" for key in after["keys"])
    verification = client.get("/api/v1/data/keys/verify", headers=headers).json()
    assert verification["ok"] is True
    with session_scope() as db:
        profile = db.query(ServerProfile).filter_by(display_name="rotation-host").one()
        assert state.box.decrypt(profile.password_enc) == "super-secret"
        secret = db.query(WorkflowSecret).filter_by(name="rotation-secret").one()
        assert state.box.decrypt(secret.value_enc) == "value"


def test_workspace_create_activate_export_and_import(client: TestClient, tmp_path: Path):
    headers = _operator(client)
    state = _state(client)
    created = client.post(
        "/api/v1/data/workspaces",
        headers=headers,
        json={"name": "Team Sandbox", "description": "second context"},
    ).json()
    assert created["slug"] == "team-sandbox"
    assert Path(created["path"]).is_dir()
    listing = client.get("/api/v1/data/workspaces", headers=headers).json()
    assert any(item["id"] == created["id"] for item in listing)
    activated = client.post(
        f"/api/v1/data/workspaces/{created['id']}/activate", headers=headers
    ).json()
    assert activated["restart_required"] is True
    marker = state.paths.base_root / "workspaces" / "active.json"
    assert marker.exists()
    export = client.post(
        "/api/v1/data/workspaces/default/export",
        headers=headers,
        json={"include_keys": True},
    ).json()
    assert export["kind"] == "export"
    bundle = state.paths.transfers / export["filename"]
    assert bundle.exists()
    imported = client.post(
        "/api/v1/data/workspaces/import",
        headers=headers,
        params={"name": "Imported Copy"},
        files={"file": (bundle.name, bundle.read_bytes(), "application/gzip")},
    ).json()
    assert imported["rows"] > 0
    assert imported["keys_imported"] is True
    assert any(
        item["name"] == "Imported Copy"
        for item in client.get("/api/v1/data/workspaces", headers=headers).json()
    )
    # Reset the pending marker so later tests see the default workspace.
    marker.unlink(missing_ok=True)


def test_sqlite_replica_refresh_and_analytics_reads(client: TestClient, tmp_path: Path):
    headers = _operator(client)
    replica = tmp_path / "replica.db"
    updated = client.put(
        "/api/v1/settings",
        headers=headers,
        json={"analytics_replica_url": f"sqlite:///{replica.as_posix()}"},
    )
    assert updated.status_code == 200
    refreshed = client.post("/api/v1/data/replica/refresh", headers=headers).json()
    assert refreshed["configured"] is True
    assert refreshed["reachable"] is True
    status = client.get("/api/v1/data/replica", headers=headers).json()
    assert status["reachable"] is True
    assert status["size_bytes"] > 0
    summary = client.get("/api/v1/analytics/summary", headers=headers).json()
    assert "kpis" in summary
    tested = client.post("/api/v1/data/replica/test", headers=headers).json()
    assert tested["reachable"] is True


def test_data_tables_and_vacuum(client: TestClient):
    headers = _operator(client)
    tables = client.get("/api/v1/data/tables", headers=headers).json()
    names = {item["table"] for item in tables}
    assert {"agents", "leases", "domain_events", "retention_policies"} <= names
    vacuum = client.post("/api/v1/data/vacuum", headers=headers).json()
    assert vacuum["vacuumed"] is True


def test_workspace_bundle_round_trips_json_columns(client: TestClient):
    headers = _operator(client)
    state = _state(client)
    with session_scope() as db:
        db.add(
            Agent(
                name="bundle-agent",
                key_prefix="smk_bundle_test",
                key_hash="0" * 64,
                scopes=["observe"],
            )
        )
    export = client.post(
        "/api/v1/data/workspaces/default/export", headers=headers, json={}
    ).json()
    bundle = state.paths.transfers / export["filename"]
    with __import__("gzip").open(bundle, "rt", encoding="utf-8") as handle:
        payload = json.load(handle)
    assert payload["format"] == "servermind-workspace"
    agents = payload["tables"]["agents"][0]
    assert isinstance(agents["scopes"], (list, str))
    assert payload["table_checksums"]
