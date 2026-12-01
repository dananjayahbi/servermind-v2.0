"""Client integration snippets shared by the API and CLI."""

from __future__ import annotations

import json
from typing import Any

KEY_PLACEHOLDER = "smk_REPLACE_WITH_YOUR_AGENT_KEY"
STDIO_COMMAND = "servermind-mcp"


def build_client_snippets(mcp_url: str, api_key: str | None = None) -> list[dict[str, Any]]:
    key = api_key or KEY_PLACEHOLDER
    auth = f"Bearer {key}"

    opencode = {
        "$schema": "https://opencode.ai/config.json",
        "mcp": {
            "servermind": {
                "type": "remote",
                "url": mcp_url,
                "enabled": True,
                "headers": {"Authorization": auth},
            }
        },
    }
    claude_desktop = {
        "mcpServers": {
            "servermind": {
                "command": STDIO_COMMAND,
                "args": ["--api-key", key, "--url", mcp_url.removesuffix("/mcp")],
            }
        }
    }
    cursor = {
        "mcpServers": {
            "servermind": {
                "url": mcp_url,
                "headers": {"Authorization": auth},
            }
        }
    }
    vscode = {
        "servers": {
            "servermind": {
                "type": "http",
                "url": mcp_url,
                "headers": {"Authorization": auth},
            }
        }
    }
    generic_http = {
        "transport": "streamable-http",
        "url": mcp_url,
        "headers": {"Authorization": auth},
    }
    generic_stdio = {
        "command": STDIO_COMMAND,
        "args": ["--api-key", key, "--url", mcp_url.removesuffix("/mcp")],
    }

    return [
        {
            "id": "opencode",
            "name": "OpenCode",
            "transport": "streamable-http",
            "description": "Add this to opencode.json (project or global config).",
            "snippet": json.dumps(opencode, indent=2),
            "command": None,
            "file": "opencode.json",
        },
        {
            "id": "claude-code",
            "name": "Claude Code",
            "transport": "streamable-http",
            "description": "Run this once in a terminal. Requires a recent Claude Code release.",
            "snippet": (
                f"claude mcp add --transport http servermind {mcp_url} "
                f'--header "Authorization: Bearer {key}"'
            ),
            "command": (
                f"claude mcp add --transport http servermind {mcp_url} "
                f'--header "Authorization: Bearer {key}"'
            ),
            "file": None,
        },
        {
            "id": "claude-desktop",
            "name": "Claude Desktop",
            "transport": "stdio",
            "description": "Add to claude_desktop_config.json, then restart Claude Desktop.",
            "snippet": json.dumps(claude_desktop, indent=2),
            "command": None,
            "file": "claude_desktop_config.json",
        },
        {
            "id": "cursor",
            "name": "Cursor",
            "transport": "streamable-http",
            "description": "Add to .cursor/mcp.json in the project or ~/.cursor/mcp.json globally.",
            "snippet": json.dumps(cursor, indent=2),
            "command": None,
            "file": ".cursor/mcp.json",
        },
        {
            "id": "vscode",
            "name": "VS Code / Copilot",
            "transport": "streamable-http",
            "description": "Add to .vscode/mcp.json and start the server from the MCP panel.",
            "snippet": json.dumps(vscode, indent=2),
            "command": None,
            "file": ".vscode/mcp.json",
        },
        {
            "id": "generic-http",
            "name": "Generic Streamable HTTP",
            "transport": "streamable-http",
            "description": "Use these values with any client that supports MCP Streamable HTTP.",
            "snippet": json.dumps(generic_http, indent=2),
            "command": None,
            "file": None,
        },
        {
            "id": "generic-stdio",
            "name": "Generic stdio",
            "transport": "stdio",
            "description": "Use this command for clients that only launch subprocess MCP servers.",
            "snippet": json.dumps(generic_stdio, indent=2),
            "command": f"{STDIO_COMMAND} --api-key {key} --url {mcp_url.removesuffix('/mcp')}",
            "file": None,
        },
    ]
