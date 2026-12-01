# MCP Integration

ServerMind exposes one universal MCP server. Any MCP-compatible client can use it.

- **Streamable HTTP:** `http://127.0.0.1:47831/mcp`
- **stdio bridge:** `servermind-mcp --api-key <key> --url http://127.0.0.1:47831`
- **Authentication:** `Authorization: Bearer smk_...`
- **Session model:** stateless per request. Many agents can connect concurrently.
- **Isolation:** each agent key owns its leases. One agent cannot execute on another agent's lease.

## Capability discovery

Every key has a **role profile** and an effective scope bundle. Profiles are presets; a `custom` profile uses exactly the scopes assigned to the key.

| Profile | Intended use | Highlights |
|---|---|---|
| `observer` | Read-only inspection | servers, files, stats, logs, diagnostics |
| `operator` | Default working profile | claims, commands, files, services status, tunnels, approvals |
| `deployer` | Build and delivery | commands, files, directory sync, service reload |
| `incident_responder` | Diagnose and stabilise | logs, stats, terminal, tunnels, service control |
| `custom` | Hand-picked scopes | exactly what the operator granted |

Call `get_capabilities` first. It returns the profile, scopes, allowed tools, limits, approval mode, argument policies, and agent-specific instructions. If a client did not receive per-agent instructions during initialize, this tool and the `servermind://capabilities` resource are the fallback and the source of truth.

`get_tool_catalog` returns the machine-readable contract for every tool, including version, scopes, output schema, dry-run support, and deprecation fields. `list_error_codes` returns every error code with a remediation hint.

## Tool catalogue

### Identity and discovery

| Tool | Purpose |
|---|---|
| `get_capabilities` | Profile, scopes, tools, limits, policies, guidance |
| `get_tool_catalog` | Versioned tool contracts and output schemas |
| `list_error_codes` | Error catalogue with remediation |
| `get_agent_diagnostics` | Key health, budgets, leases, tunnels, approvals, context |
| `list_servers` | Published servers and unpublished profiles, with paging |
| `request_server_access` | Ask the operator to publish a profile |
| `list_access_requests` | Your access requests |

### Leases

| Tool | Purpose |
|---|---|
| `claim_server` | Claim a lease; supports shared reads, queues, preemption, break-glass, pools, and intent |
| `heartbeat_lease` | Refresh a lease heartbeat and grace window |
| `renew_lease` | Extend a lease |
| `release_lease` | Release early and close its agent-scoped tunnels |
| `get_lease_status` | Lease state, TTL, capabilities, and connection health |
| `list_my_leases` | All leases owned by your key |
| `join_lease_queue` | Join the FIFO, priority, and fair-share wait queue |
| `list_lease_queue` | Your queue position and estimated wait |
| `cancel_queue_entry` | Cancel one of your waiting entries |
| `claim_lease_bundle` | Claim several servers atomically, or none |
| `release_lease_bundle` | Release a whole bundle |
| `reserve_server` | Reserve a future maintenance window |
| `list_reservations` | Your scheduled and active reservations |
| `cancel_reservation` | Cancel a reservation |
| `request_lease_handoff` | Ask the operator to transfer your lease |
| `complete_lease_handoff` | Complete an approved handoff |
| `get_lease_analytics` | Utilization, wait, contention, and heatmap analytics |
| `list_server_pools` | Pools, members, and capacity |
| `get_fleet_health` | Health scores, trust badges, and risk factors |
| `list_server_groups` | Groups and their members |
| `get_server_runbooks` | Runbooks attached to a published server |

### Commands

| Tool | Purpose |
|---|---|
| `execute_command` | One command, with dry-run, risk gating, progress, idempotency |
| `execute_script` | Multi-line script in one SSH call |
| `explain_command` | Risk score, factors, explanation, safer alternative |
| `sample_command_review` | Ask the client model to review a command; deterministic fallback |
| `batch_execute` | Ordered steps against one lease, stop-on-error |

### Files

| Tool | Purpose |
|---|---|
| `file_list` | Remote directory listing |
| `file_stat` | Remote path metadata |
| `file_read` | Read a file with a byte limit and truncation metadata |
| `file_search` | Filename glob and optional content regex |
| `upload_file` | SFTP upload with path policy and progress |
| `sync_directory` | Directory sync with excludes, checksum mode, and an explicit plan |

### Tunnels and services

| Tool | Purpose |
|---|---|
| `start_tunnel` | Local port forward scoped to your lease; closes on release |
| `list_tunnels` | Your tunnels |
| `stop_tunnel` | Close one of your tunnels |
| `service_action` | Inspect or control an allowlisted systemd unit |

### Terminal, stats, logs

| Tool | Purpose |
|---|---|
| `send_terminal_input` | Persistent shell input for stateful sessions |
| `get_server_stats` | CPU, memory, disk, load, uptime, network |
| `read_logs` | Your audit trail, with paging |

### Approvals, context, federation

| Tool | Purpose |
|---|---|
| `request_approval` | Ask the operator, or let the client user approve via elicitation |
| `check_approval` | Check an approval request |
| `set_workspace_context` | Persist label, task, notes, metadata |
| `get_workspace_context` | Read persisted context |
| `clear_workspace_context` | Delete persisted context |
| `list_gateways` | Local and peer gateways |
| `call_peer_tool` | Call an allowlisted tool on a peer gateway |
| `list_workflows` | Published workflows and their input contracts |
| `run_workflow` | Start a published workflow with an active lease, with dry run |

### Observability

| Tool | Purpose |
|---|---|
| `list_traces` | Recent traces with duration, status, component, and correlation id |
| `get_trace` | Ordered span waterfall for one trace |
| `search_correlation` | Follow one correlation id across audit, commands, leases, workflows, and spans |
| `tail_server_logs` | Read journald, file, or container logs on a leased server |

Trace tools need the `observability:read` scope. `tail_server_logs` needs `logs:read` plus a lease with the `observe` capability.

### Deployments

| Tool | Purpose |
|---|---|
| `list_deploy_targets` | Targets the operator has enabled for agent deployment |
| `preview_deployment` | Validate a release and show the phases without executing |
| `start_deployment` | Start a deploy on a granted target with a deploy-capable lease |
| `get_deployment` | Read phase status, health results, and failure reasons |
| `list_releases` | Retained releases and their manifests |
| `rollback_deployment` | Restore a retained release under the same guards |

Deployment reads require `deploy:read`; start and rollback require `deploy:execute`. The target must have `allow_agent_deploy` enabled, the agent must be in the target grant list when one is set, and a published target also requires an active lease with the `deploy` capability. Agents cannot create or archive targets, force a rollback, break a lock, or approve their own deployment.

## Safety controls

### Dry run

Every mutating tool that can be planned supports `dry_run=true`: commands, scripts, uploads, directory sync, tunnels, services, batches, and peer calls. A dry run still checks the lease, scopes, path policy, and service allowlist, but performs no mutation.

### Approvals

Risky commands are scored from 0 to 100. A score at or above the operator's threshold returns `APPROVAL_REQUIRED` unless the key is allowed to auto-approve.

- `approval_mode: "review"` (default) waits for the operator.
- `approval_mode: "auto"` or the `approvals:auto` scope proceeds without review.
- An approval is single-use, bound to the requesting agent, and bound to the exact command or arguments. A different command with the same approval id is rejected.
- Over stdio, `request_approval` uses MCP elicitation to ask the client user directly when the client advertises the capability. Over stateless HTTP, it falls back to the operator queue.

### Idempotency

Every mutating tool accepts `idempotency_key`. Repeating the same key with the same arguments returns the original result with `_meta.idempotent_replay: true`. Reusing a key with different arguments returns `IDEMPOTENCY_KEY_REUSED`.

### Argument policy

Operators can attach per-key `argument_policies`, for example denied command patterns, allowed remote prefixes, allowed local prefixes, allowed service units, and allowed peer names. Global deny patterns and the service allowlist apply to every key.

### Budgets

Each key has a per-minute request limit, a concurrent-call limit, and an output byte budget. Results that exceed the output budget are trimmed with explicit `_meta.truncation` metadata rather than silently cut.

### Pagination and truncation

List tools accept `page` and `page_size`, and return `_meta.pagination` with totals and a next page. File reads and command output report byte counts, limits, and whether the result was truncated.

## Resources and prompts

Resources provide read-only context without spending tool calls:

- `servermind://capabilities`
- `servermind://inventory`
- `servermind://leases`
- `servermind://lease-queue`
- `servermind://reservations`
- `servermind://audit/recent`
- `servermind://errors`
- `servermind://tool-catalog`
- `servermind://runbooks`
- `servermind://release-notes`

Prompts provide guided workflows: `safe_deployment`, `incident_triage`, `server_health_check`, `lease_handoff`, `file_sync`, and `review_command`.

## Federation

An operator can put one gateway in front of several ServerMind instances with `<data_dir>/peers.json`:

```json
{
  "enabled": true,
  "peers": [
    {
      "name": "lab",
      "url": "http://192.168.1.20:47831",
      "api_key_env": "SERVERMIND_LAB_KEY",
      "allowed_tools": ["list_servers", "get_server_stats", "read_logs"],
      "allow_mutating": false
    }
  ]
}
```

Peers are opt-in, namespaced by `call_peer_tool`, and constrained by the peer's tool allowlist. Calling a mutating peer tool additionally requires `federation:mutate`. Peer keys are never returned by the API.

## Tool versioning

Every tool has a catalog version. Contracts include `deprecated`, `replaced_by`, and `sunset_after` fields. Clients should read `get_tool_catalog` and tolerate new optional fields. Breaking changes are introduced as a new tool name, not by silently changing an existing contract.

## Agent workflow

1. `list_servers`
2. If the target is published and available: `claim_server`
3. If the target is unpublished: `request_server_access`, then wait for the operator
4. Use the returned `lease_id` for all operations
5. `release_lease` when done, or let the TTL expire

## Errors

Errors are machine-readable and include `retryable`, `category`, and a `remediation` hint. The full list is available from `list_error_codes` and the `servermind://errors` resource.

| Code | Meaning |
|---|---|
| `AGENT_KEY_INVALID` | Missing or unknown key |
| `AGENT_REVOKED` | Key revoked or expired |
| `TOOL_NOT_ALLOWED` | Tool not enabled by profile, scope, or allowlist |
| `ARGUMENT_POLICY_DENIED` | Command or path violates a per-key policy |
| `APPROVAL_REQUIRED` | Risky action needs an approval or auto-approval |
| `APPROVAL_REJECTED` | Operator or client rejected the action, or arguments differ |
| `APPROVAL_EXPIRED` | Approval expired, is still pending, or is not usable |
| `APPROVAL_ALREADY_USED` | Approval was already consumed |
| `IDEMPOTENCY_KEY_REUSED` | Same key used with different arguments |
| `CONCURRENCY_LIMITED` | Key already has the maximum calls in flight |
| `OUTPUT_BUDGET_EXCEEDED` | Result was trimmed to the key's output budget |
| `LEASE_REQUIRED` | Operation needs a lease id |
| `LEASE_NOT_OWNED` | Lease belongs to another agent |
| `LEASE_EXPIRED` | TTL elapsed or lease released/revoked |
| `LEASE_CAPABILITY_DENIED` | The lease lacks the capability the tool needs |
| `LEASE_QUOTA_EXCEEDED` | Agent, role, or team quota is exhausted |
| `LEASE_OUTSIDE_SAFE_WINDOW` | Outside configured safe hours or inside a blackout |
| `LEASE_RESERVATION_CONFLICT` | A higher-priority reservation starts soon |
| `LEASE_BUNDLE_FAILED` | At least one server in an atomic bundle was busy |
| `QUEUE_ENTRY_NOT_FOUND` | No queue entry with that id |
| `SERVER_POOL_NOT_FOUND` | No pool with that name or id |
| `SERVER_POOL_EMPTY` | The pool has no eligible members or slots |
| `SERVER_BUSY` | Another agent holds the exclusive lease |
| `SERVER_UNAVAILABLE` | Published server is reconnecting, faulted, or offline |
| `SERVICE_NOT_ALLOWED` | Unit or action is not on the allowlist |
| `PATH_NOT_ALLOWED` | Remote path traversal or local path outside allowed roots |
| `FILE_TOO_LARGE` | Read exceeds the configured byte limit |
| `RATE_LIMITED` | Per-key request limit exceeded |
| `FEDERATION_DISABLED` | No peers configured or federation disabled |
| `PEER_TOOL_NOT_ALLOWED` | Peer does not allow that tool |

Tool errors raised through MCP are JSON documents in the `isError` content, so clients can parse the same code, message, remediation, and details as the REST envelope.

## Plugin tools

Plugins can add tools to the live MCP catalogue with `register_custom_tool`. A custom tool requests existing scopes, appears in `get_capabilities` and `get_tool_catalog`, and is subject to the agent profile, tool allowlist, and argument policy. Install the plugin module, enable it in Settings → Developer platform, and restart the backend so the MCP server exposes the new tool name.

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
- A published server has one exclusive writer lease plus any number of shared read-only observers. To run 100 agents concurrently on the same host profile, publish more slots or use a server pool; use the wait queue instead of retry storms.
- Each lease maps to one SSH connection; commands on that connection are serialized.
- Shared read-only leases carry only `observe` and `files` capabilities; they cannot run commands, deploy, or type into the terminal.
- Break-glass leases require a justification and are capped by `lease_break_glass_max_ttl_sec`.
- Different published servers execute in parallel.
- Each key has a concurrent-call budget, a per-minute request budget, and an output byte budget.
- Long commands, uploads, syncs, and batches emit MCP progress notifications when the client supplies a progress token.
- Over stateless HTTP, server-initiated elicitation is not available; approvals fall back to the operator console. Over stdio, elicitation works because the session is persistent.
