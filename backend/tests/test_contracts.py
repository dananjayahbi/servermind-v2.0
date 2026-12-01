from __future__ import annotations

import json
import sys
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from servermind.core.config import RuntimeConfig
from servermind.main import create_app

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "sdk" / "python"))
from servermind_sdk import AgentClient, NotFoundError, ServerMindClient, ServerMindError  # noqa: E402


@pytest.fixture()
def client(config: RuntimeConfig):
    app = create_app(config)
    with TestClient(app) as test_client:
        yield test_client


def _operator(client: TestClient) -> dict[str, str]:
    token = client.get("/api/v1/auth/session").json()["token"]
    return {"Authorization": f"Bearer {token}"}


def _fixture(name: str) -> dict:
    return json.loads((Path(__file__).parent / "fixtures" / name).read_text(encoding="utf-8"))


def test_openapi_contains_published_contract(client: TestClient):
    document = client.get("/api/openapi.json").json()
    paths = document["paths"]
    expected = {
        "/api/v1/health": {"get"},
        "/api/v1/auth/session": {"get"},
        "/api/v1/version": {"get"},
        "/api/v1/agent/ops": {"post"},
        "/api/v1/workflows": {"get", "post"},
        "/api/v1/executions": {"get"},
        "/api/v1/deployments/overview": {"get"},
        "/api/v1/data/overview": {"get"},
        "/api/v1/data/backups": {"get", "post"},
        "/api/v1/plugins": {"get"},
        "/api/v1/integrations/github/webhook": {"post"},
        "/api/v1/integrations/github": {"get"},
        "/api/v1/files/{connection_id}/list": {"get"},
        "/api/v1/files/{connection_id}/read": {"get"},
        "/api/v1/files/{connection_id}/write": {"put"},
    }
    for path, methods in expected.items():
        assert path in paths, path
        assert methods <= {method.lower() for method in paths[path]}, path
    for path, methods in paths.items():
        for method, operation in methods.items():
            if method not in {"get", "post", "put", "patch", "delete"}:
                continue
            assert operation.get("operationId"), f"{method.upper()} {path} has no operationId"
            assert operation.get("responses"), f"{method.upper()} {path} has no responses"


def test_version_and_deprecation_headers(client: TestClient):
    headers = _operator(client)
    response = client.get("/api/v1/version", headers=headers)
    assert response.status_code == 200
    assert response.headers["X-ServerMind-API-Version"] == "1"
    body = response.json()
    assert body["api_version"] == "1"
    assert "1" in body["supported_versions"]
    deprecated = client.get("/api/v1/analytics/legacy-summary", headers=headers)
    assert deprecated.status_code == 200
    assert deprecated.headers["Deprecation"] == "true"
    assert deprecated.headers["Sunset"]
    assert deprecated.headers["X-ServerMind-Deprecation"]


def test_error_envelope_matches_fixture(client: TestClient):
    response = client.get("/api/v1/profiles")
    assert response.status_code == 401
    payload = response.json()
    fixture = _fixture("error.json")
    assert set(payload["error"]) >= set(fixture["error"])
    assert payload["error"]["code"]


def test_published_fixtures_match_live_shapes(client: TestClient):
    headers = _operator(client)
    session = _fixture("session.json")
    assert "token" in session and "app_version" in session
    health = _fixture("health.json")
    live_health = client.get("/api/v1/health").json()
    assert set(health) <= set(live_health)
    overview_fixture = _fixture("data_overview.json")
    live_overview = client.get("/api/v1/data/overview", headers=headers).json()
    assert set(overview_fixture) <= set(live_overview)
    assert overview_fixture["schema"].keys() <= live_overview["schema"].keys()


def test_generated_sdk_endpoint_maps_cover_openapi(client: TestClient):
    document = client.get("/api/openapi.json").json()
    python_generated = (ROOT / "sdk" / "python" / "servermind_sdk" / "generated.py").read_text(
        encoding="utf-8"
    )
    typescript_generated = (ROOT / "sdk" / "typescript" / "src" / "generated.ts").read_text(
        encoding="utf-8"
    )
    for path in ("/api/v1/health", "/api/v1/data/overview", "/api/v1/plugins"):
        assert path in python_generated
        assert path in typescript_generated
    operation_count = sum(
        1
        for methods in document["paths"].values()
        for method in methods
        if method in {"get", "post", "put", "patch", "delete"}
    )
    assert operation_count > 200


def test_python_sdk_typed_errors_and_retries():
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.path)
        if request.url.path == "/api/v1/auth/session":
            return httpx.Response(200, json={"token": "test-token"})
        if request.url.path == "/api/v1/health":
            return httpx.Response(200, json={"status": "ok", "version": "2.0.0"})
        if request.url.path == "/api/v1/profiles":
            return httpx.Response(
                404,
                json={
                    "error": {
                        "code": "NOT_FOUND",
                        "message": "missing",
                        "details": {"id": "x"},
                    }
                },
            )
        return httpx.Response(404, json={"error": {"code": "NOT_FOUND", "message": "no"}})

    client = ServerMindClient(
        "http://testserver",
        token="test-token",
        transport=httpx.MockTransport(handler),
        retries=0,
    )
    assert client.health()["status"] == "ok"
    with pytest.raises(NotFoundError) as exc:
        client.list_profiles()
    assert exc.value.code == "NOT_FOUND"
    assert exc.value.status == 404
    assert isinstance(exc.value, ServerMindError)
    assert seen == ["/api/v1/health", "/api/v1/profiles"]


def test_python_agent_sdk_uses_agent_ops_contract():
    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        assert request.headers["authorization"] == "Bearer smk_test"
        if body["method"] == "get_capabilities":
            return httpx.Response(
                200,
                json={"agent": {"name": "sdk-agent"}, "profile": {"name": "observer"}},
            )
        return httpx.Response(200, json={"servers": [{"alias": "sandbox-1"}]})

    agent = AgentClient(
        "smk_test",
        "http://testserver",
        transport=httpx.MockTransport(handler),
        retries=0,
    )
    assert agent.capabilities()["agent"]["name"] == "sdk-agent"
    assert agent.list_servers()[0]["alias"] == "sandbox-1"
