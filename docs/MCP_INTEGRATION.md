# MCP Integration

ServerMind exposes one universal MCP server. Any MCP-compatible client can use it.

- **Streamable HTTP:** `http://127.0.0.1:47831/mcp`
- **stdio bridge:** `servermind-mcp --api-key <key> --url http://127.0.0.1:47831`
- **Authentication:** `Authorization: Bearer smk_...`
- **Session model:** stateless per request. Many agents can connect concurrently.
- **Isolation:** each agent key owns its leases. One agent cannot execute on another agent's lease.

## Tool catalogue

| Tool | Purpose |
|---|---|
| `list_servers` | Published servers plus unpublished profiles available to request |
| `request_server_access` | Ask the operator to publish a profile |
| `list_access_requests` | Check your pending/approved/rejected requests |
| `claim_server` | Acquire an exclusive lease on an available server |
| `renew_lease` | Extend a lease |
| `release_lease` | Release a lease early |
| `get_lease_status` | Inspect your lease and connection health |
| `list_my_leases` | List all leases owned by your key |
| `execute_command` | Run one command with stdout, stderr, and exit code |
| `execute_script` | Run a multi-line bash script in one SSH call |
| `upload_file` | SFTP a local file to the leased server |
| `get_server_stats` | CPU, memory, disk, load, uptime, network |
| `send_terminal_input` | Persistent shell input for stateful sessions |
| `read_logs` | Recent audit events for your agent |

## Agent workflow

1. `list_servers`
2. If the target is published and available: `claim_server`
3. If the target is unpublished: `request_server_access`, then wait for the operator
4. Use the returned `lease_id` for all operations
5. `release_lease` when done, or let the TTL expire

## Errors

| Code | Meaning |
|---|---|
| `AGENT_KEY_INVALID` | Missing or unknown key |
| `AGENT_REVOKED` | Key revoked or expired |
| `LEASE_REQUIRED` | Operation needs a lease id |
| `LEASE_NOT_OWNED` | Lease belongs to another agent |
| `LEASE_EXPIRED` | TTL elapsed or lease released/revoked |
| `SERVER_BUSY` | Another agent holds the lease |
| `SERVER_UNAVAILABLE` | Published server is reconnecting, faulted, or offline |
| `RATE_LIMITED` | Per-key request limit exceeded |

## OpenCode

Add to `opencode.json`:

```json
{
  "$schema": "https://opencode.ai/config.json",
  "mcp": {
    "servermind": {
      "type": "remote",
      "url": "http://127.0.0.1:47831/mcp",
      "enabled": true,
      "headers": {
        "Authorization": "Bearer smk_REPLACE_WITH_YOUR_AGENT_KEY"
      }
    }
  }
}
```

## Claude Code

```bash
claude mcp add --transport http servermind http://127.0.0.1:47831/mcp \
  --header "Authorization: Bearer smk_REPLACE_WITH_YOUR_AGENT_KEY"
```

## Cursor

Add to `.cursor/mcp.json` or `~/.cursor/mcp.json`:

```json
{
  "mcpServers": {
    "servermind": {
      "url": "http://127.0.0.1:47831/mcp",
      "headers": {
        "Authorization": "Bearer smk_REPLACE_WITH_YOUR_AGENT_KEY"
      }
    }
  }
}
```

## VS Code / GitHub Copilot

Add to `.vscode/mcp.json`:

```json
{
  "servers": {
    "servermind": {
      "type": "http",
      "url": "http://127.0.0.1:47831/mcp",
      "headers": {
        "Authorization": "Bearer smk_REPLACE_WITH_YOUR_AGENT_KEY"
      }
    }
  }
}
```

## Claude Desktop or any stdio-only client

```json
{
  "mcpServers": {
    "servermind": {
      "command": "servermind-mcp",
      "args": [
        "--api-key",
        "smk_REPLACE_WITH_YOUR_AGENT_KEY",
        "--url",
        "http://127.0.0.1:47831"
      ]
    }
  }
}
```

The stdio process is a thin bridge. It does not own SSH sessions; the shared backend does. Run one bridge per client and use a distinct key per client.

## Generate configuration

```powershell
servermind install --client opencode --api-key smk_...
servermind install --client claude-code --api-key smk_...
servermind install --client cursor --api-key smk_... --write
```

Available client ids: `opencode`, `claude-code`, `claude-desktop`, `cursor`, `vscode`, `generic-http`, `generic-stdio`.

## Test with the Python SDK

```python
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

async with streamablehttp_client(
    "http://127.0.0.1:47831/mcp",
    headers={"Authorization": "Bearer smk_..."},
) as (read, write, _):
    async with ClientSession(read, write) as session:
        await session.initialize()
        print(await session.list_tools())
        print(await session.call_tool("list_servers", {}))
```

## Concurrency notes

- The gateway is stateless, so 100+ agents can connect without server-side MCP session affinity.
- A published server has one lease. To run 100 agents concurrently, publish enough server slots (a profile can be published more than once under different aliases).
- Each lease maps to one SSH connection; commands on that connection are serialized.
- Different published servers execute in parallel.
