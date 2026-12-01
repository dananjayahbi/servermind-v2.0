from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from servermind.core.config import RuntimeConfig
from servermind.main import create_app
from servermind.mcp.catalog import TOOL_SPECS
from servermind.mcp.custom import CUSTOM_TOOL_SPECS, register_custom_tool
from servermind.workflows.nodes import (
    WorkflowNodeContext,
    get_workflow_node,
    register_workflow_node,
)


@pytest.fixture()
def client(config: RuntimeConfig):
    app = create_app(config)
    with TestClient(app) as test_client:
        yield test_client


def _operator(client: TestClient) -> dict[str, str]:
    token = client.get("/api/v1/auth/session").json()["token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.asyncio
async def test_custom_workflow_node_registry_and_handler():
    async def handler(context, data):
        value = context.interpolate(str(data.get("text") or ""))
        return {"status": "success", "output": value.upper(), "exit_code": 0}

    spec = register_workflow_node(
        "test_uppercase",
        handler,
        label="Test uppercase",
        description="Test node",
    )
    assert spec.type == "test_uppercase"
    assert get_workflow_node("test_uppercase") is spec
    context = WorkflowNodeContext(
        engine=object(),
        node={"type": "test_uppercase", "data": {}},
        execution_id="exec",
        connection_id="conn",
        variables={"name": "world"},
        completed={},
        logs=[],
        dry_run=False,
    )
    result = await handler(context, {"text": "hello {{name}}"})
    assert result["output"] == "HELLO WORLD"


@pytest.mark.asyncio
async def test_plugin_module_registers_node_and_mcp_tool(client: TestClient, tmp_path: Path, monkeypatch):
    module = tmp_path / "sm_test_plugin.py"
    module.write_text(
        """
from servermind.plugins import ServerMindPlugin

async def reverse(context, data):
    text = context.interpolate(str(data.get("text") or ""))
    return {"status": "success", "output": text[::-1], "exit_code": 0}

def echo(ctx, arguments):
    return {"agent": ctx.agent.name, "arguments": arguments}

class TestPlugin(ServerMindPlugin):
    name = "test-plugin"
    version = "1.0.0"
    description = "Test plugin"

    def on_load(self, context):
        context.register_workflow_node("reverse_text", reverse, label="Reverse")
        context.register_mcp_tool(
            "plugin_echo",
            echo,
            summary="Echo arguments",
            scopes=["diagnostics:read"],
        )

PLUGIN = TestPlugin()
""",
        encoding="utf-8",
    )
    monkeypatch.syspath_prepend(str(tmp_path))
    state = client.app.state.servermind
    headers = _operator(client)
    state.settings.update({"plugins_enabled": True, "plugin_modules": ["sm_test_plugin"]})
    status = client.post("/api/v1/plugins/reload", headers=headers).json()
    assert status["mcp_restart_required"] is True
    assert any(plugin["name"] == "test-plugin" for plugin in status["plugins"])
    assert "reverse_text" in {item["type"] for item in status["workflow_nodes"]}
    assert "plugin_echo" in {item["name"] for item in status["mcp_tools"]}
    assert "plugin_echo" in TOOL_SPECS
    assert "plugin_echo" in CUSTOM_TOOL_SPECS

    listed = client.get("/api/v1/plugins", headers=headers).json()
    assert listed["plugins"][0]["workflow_nodes"] == ["reverse_text"]
    assert listed["plugins"][0]["mcp_tools"] == ["plugin_echo"]
    from servermind.mcp.tools import build_http_mcp

    mcp = build_http_mcp(state)
    tool_names = {tool.name for tool in await mcp.list_tools()}
    assert "plugin_echo" in tool_names
    assert "get_capabilities" in tool_names

    node = get_workflow_node("reverse_text")
    assert node is not None
    context = WorkflowNodeContext(
        engine=state.workflow_engine,
        node={"type": "reverse_text", "data": {}},
        execution_id="exec",
        connection_id="",
        variables={},
        completed={},
        logs=[],
        dry_run=False,
    )
    result = node.handler(context, {"text": "abc"})
    if hasattr(result, "__await__"):
        result = await result
    assert result["output"] == "cba"


def test_plugin_custom_tool_runs_through_agent_api(client: TestClient):
    state = client.app.state.servermind

    def echo(ctx, arguments):
        return {"agent": ctx.agent.name, "arguments": arguments}

    register_custom_tool(
        "inline_echo",
        echo,
        summary="Inline echo",
        scopes=["diagnostics:read"],
    )
    agent = state.agents.create(
        name="plugin-agent",
        profile="observer",
        scopes=["diagnostics:read"],
    )
    response = client.post(
        "/api/v1/agent/ops",
        headers={"Authorization": f"Bearer {agent['api_key']}"},
        json={"method": "inline_echo", "args": {"message": "hello"}},
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["tool"] == "inline_echo"
    assert payload["result"]["agent"] == "plugin-agent"
    assert payload["result"]["arguments"] == {"message": "hello"}
    capabilities = client.post(
        "/api/v1/agent/ops",
        headers={"Authorization": f"Bearer {agent['api_key']}"},
        json={"method": "get_capabilities", "args": {}},
    ).json()
    assert "inline_echo" in {tool["name"] for tool in capabilities["tools"]}
