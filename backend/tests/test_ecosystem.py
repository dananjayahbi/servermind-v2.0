from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from servermind.core.config import RuntimeConfig
from servermind.main import create_app

V1_CONFIG = {
    "schema_version": 1,
    "app_settings": {
        "ipc_port": 17433,
        "ui_theme": "dark",
        "log_buffer_size": 500,
        "log_max_file_size_mb": 10,
    },
    "server_profiles": [
        {
            "id": "v1-one",
            "display_name": "legacy-web",
            "hostname": "127.0.0.1",
            "port": 22,
            "username": "deploy",
            "ppk_file_path": "",
            "auth_method": "password",
            "password": "secret-one",
            "sudo_password": "secret-sudo",
            "notes": "imported",
        },
        {
            "id": "v1-duplicate",
            "display_name": "legacy-web-copy",
            "hostname": "127.0.0.1",
            "port": 22,
            "username": "deploy",
            "ppk_file_path": "",
            "auth_method": "password",
            "password": "secret-two",
        },
        {
            "id": "v1-broken",
            "display_name": "",
            "hostname": "",
            "username": "",
            "ppk_file_path": "",
            "auth_method": "password",
        },
    ],
}


@pytest.fixture()
def client(config: RuntimeConfig):
    app = create_app(config)
    with TestClient(app) as test_client:
        yield test_client


def _operator(client: TestClient) -> dict[str, str]:
    token = client.get("/api/v1/auth/session").json()["token"]
    return {"Authorization": f"Bearer {token}"}


def test_template_gallery_and_workflow_install(client: TestClient):
    headers = _operator(client)
    gallery = client.get("/api/v1/ecosystem/templates", headers=headers).json()
    kinds = {item["kind"] for item in gallery}
    assert {"workflow", "deploy", "runbook", "example"}.issubset(kinds)
    assert any(item["kind"] == "deploy" for item in gallery)
    installed = client.post(
        "/api/v1/ecosystem/registry/bundled-template-inspect/install",
        headers=headers,
        json={"name": "Inspect via gallery"},
    ).json()
    assert installed["kind"] == "template"
    assert installed["created"]["name"] == "Inspect via gallery"
    workflows = client.get("/api/v1/workflows", headers=headers).json()
    assert any(item["name"] == "Inspect via gallery" for item in workflows)


def test_runbook_template_install_requires_profile(client: TestClient):
    headers = _operator(client)
    response = client.post(
        "/api/v1/ecosystem/templates/runbook:disk-pressure/install",
        headers=headers,
        json={},
    )
    assert response.status_code in {400, 422}
    assert "profile_id" in response.text
    profile = client.post(
        "/api/v1/profiles",
        headers=headers,
        json={
            "display_name": "runbook-host",
            "hostname": "127.0.0.1",
            "port": 22,
            "username": "ops",
            "auth_method": "password",
            "password": "test-only",
            "environment": "lab",
        },
    ).json()
    response = client.post(
        "/api/v1/ecosystem/templates/runbook:disk-pressure/install",
        headers=headers,
        json={"profile_id": profile["id"]},
    )
    assert response.status_code == 201, response.text
    assert response.json()["created"]["title"] == "Disk pressure triage"


def test_v1_import_preview_and_apply(client: TestClient):
    headers = _operator(client)
    preview = client.post(
        "/api/v1/ecosystem/import/v1/preview", headers=headers, json=V1_CONFIG
    ).json()
    assert preview["counts"] == {"profiles": 3, "valid": 2, "invalid": 1}
    assert preview["ok"] is False
    assert any("duplicate" in warning for warning in preview["warnings"])
    serialized = json.dumps(preview)
    assert "secret-one" not in serialized
    assert "secret-sudo" not in serialized
    assert preview["app_settings"]["log_buffer_size"] == 500

    imported = client.post(
        "/api/v1/ecosystem/import/v1", headers=headers, json={"config": V1_CONFIG}
    ).json()
    assert imported["created"] == 2
    profiles = client.get("/api/v1/profiles", headers=headers).json()
    names = {item["display_name"] for item in profiles}
    assert {"legacy-web", "legacy-web-copy"}.issubset(names)


def test_v1_preview_rejects_foreign_payload(client: TestClient):
    headers = _operator(client)
    response = client.post(
        "/api/v1/ecosystem/import/v1/preview", headers=headers, json={"profiles": []}
    )
    assert response.status_code in {400, 422}
    assert "server_profiles" in response.text


def test_demo_fleet_start_and_stop(client: TestClient):
    headers = _operator(client)
    started = client.post(
        "/api/v1/ecosystem/demo/start", headers=headers, json={"hosts": 2}
    ).json()
    assert started["running"] is True
    assert len(started["hosts"]) == 2
    assert all(host["host"] == "127.0.0.1" for host in started["hosts"])
    profiles = client.get("/api/v1/profiles", headers=headers).json()
    demo = [item for item in profiles if "demo" in (item.get("tags") or [])]
    assert len(demo) == 2
    stopped = client.post("/api/v1/ecosystem/demo/stop", headers=headers).json()
    assert stopped["running"] is False
    assert stopped["hosts"] == []
    profiles_after = client.get("/api/v1/profiles", headers=headers).json()
    assert not [item for item in profiles_after if "demo" in (item.get("tags") or [])]


def test_docs_index_search_and_page(client: TestClient):
    headers = _operator(client)
    index = client.get("/api/v1/ecosystem/docs", headers=headers).json()
    assert index
    slugs = {item["slug"] for item in index}
    assert "ARCHITECTURE" in slugs or "architecture" in {slug.lower() for slug in slugs}
    results = client.get("/api/v1/ecosystem/docs/search?q=lease", headers=headers).json()
    assert results
    assert results[0]["snippet"]
    page = client.get("/api/v1/ecosystem/docs/RELIABILITY", headers=headers)
    assert page.status_code in {200, 404}
    if page.status_code == 200:
        assert "Reliability" in page.json()["content"]
    missing = client.get("/api/v1/ecosystem/docs/does-not-exist", headers=headers)
    assert missing.status_code == 404


def test_registry_add_install_and_remove(client: TestClient):
    headers = _operator(client)
    entry = client.post(
        "/api/v1/ecosystem/registry",
        headers=headers,
        json={
            "id": "community-inspect",
            "kind": "template",
            "name": "Community inspect",
            "version": "1.0.0",
            "description": "Inspect a host",
            "tags": ["inspect"],
            "template": {
                "name": "Community inspect",
                "nodes": [
                    {
                        "id": "trigger",
                        "type": "trigger",
                        "position": {"x": 0, "y": 0},
                        "data": {"label": "Start"},
                    },
                    {
                        "id": "inspect",
                        "type": "command",
                        "position": {"x": 200, "y": 0},
                        "data": {"command": "uname -a"},
                    },
                ],
                "edges": [{"id": "e1", "source": "trigger", "target": "inspect"}],
            },
        },
    ).json()
    assert entry["id"] == "community-inspect"
    registry = client.get("/api/v1/ecosystem/registry", headers=headers).json()
    assert any(item["id"] == "community-inspect" for item in registry)
    installed = client.post(
        "/api/v1/ecosystem/registry/community-inspect/install", headers=headers, json={}
    ).json()
    assert installed["kind"] == "template"
    removed = client.delete(
        "/api/v1/ecosystem/registry/community-inspect", headers=headers
    ).json()
    assert removed["removed"] == "community-inspect"


def test_registry_requires_plugin_checksum(client: TestClient):
    headers = _operator(client)
    response = client.post(
        "/api/v1/ecosystem/registry",
        headers=headers,
        json={"kind": "plugin", "name": "Risky", "source_url": "https://example.com/p.py"},
    )
    assert response.status_code in {400, 422}
    assert "checksum" in response.text


def test_walkthroughs_certification_and_benchmarks(client: TestClient):
    headers = _operator(client)
    walkthroughs = client.get("/api/v1/ecosystem/walkthroughs", headers=headers).json()
    assert len(walkthroughs) >= 4
    assert all(item["steps"] for item in walkthroughs)
    certification = client.get("/api/v1/ecosystem/certification", headers=headers).json()
    assert certification["total"] >= 15
    assert len(certification["sections"]) == 4
    benchmarks = client.get("/api/v1/ecosystem/benchmarks", headers=headers).json()
    assert "available" in benchmarks
    overview = client.get("/api/v1/ecosystem/overview", headers=headers).json()
    assert overview["templates"] >= 5
    assert overview["certification_items"] >= 15


def test_startup_cleanup_removes_stale_marker(client: TestClient, config: RuntimeConfig):
    state = client.app.state.servermind
    marker = config.data_dir / "demo.json"
    marker.write_text(
        json.dumps({"started_at": "x", "profiles": ["missing"], "published": ["missing"]}),
        encoding="utf-8",
    )
    result = state.ecosystem.startup_cleanup()
    assert result["cleaned"] == 0
    assert not marker.exists()
