"""Example ServerMind plugin.

Enable it by adding the module path (without ``.py``) to Settings ->
plugins_enabled / plugin_modules, or to the ``plugin_modules`` setting through
the API. The module must be importable by the backend process.
"""

from __future__ import annotations

from typing import Any

from servermind.plugins import PluginContext, ServerMindPlugin
from servermind.workflows.nodes import WorkflowNodeContext


async def uppercase(context: WorkflowNodeContext, data: dict[str, Any]) -> dict[str, Any]:
    text = context.interpolate(str(data.get("text") or context.last_output()))
    value = text.upper()
    if data.get("variable"):
        context.variables[str(data["variable"])] = value
    return {
        "status": "success",
        "output": value,
        "exit_code": 0,
        "command_text": "uppercase",
        "outputs": {str(data.get("variable") or "uppercase"): value},
    }


def echo_context(ctx: Any, arguments: dict[str, Any]) -> dict[str, Any]:
    return {
        "agent": getattr(ctx.agent, "name", None),
        "profile": getattr(ctx.agent, "profile", None),
        "arguments": arguments,
    }


class HelloPlugin(ServerMindPlugin):
    name = "hello-plugin"
    version = "1.0.0"
    description = "Reference plugin: one workflow node and one MCP tool."

    def on_load(self, context: PluginContext) -> None:
        context.register_workflow_node(
            "uppercase",
            uppercase,
            label="Uppercase",
            description="Uppercase the configured text or the previous node output.",
            inputs={"text": {"type": "string"}, "variable": {"type": "string"}},
            outputs={"uppercase": {"type": "string"}},
        )
        context.register_mcp_tool(
            "echo_agent_context",
            echo_context,
            summary="Return the calling agent identity and the supplied arguments.",
            scopes=["diagnostics:read"],
            input_schema={
                "type": "object",
                "properties": {"message": {"type": "string"}},
            },
        )


PLUGIN = HelloPlugin()
