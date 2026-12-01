# API Reference (summary)

Base URL: `http://127.0.0.1:47831/api/v1`

Operator requests use `Authorization: Bearer <operator token>`.
Agent requests use `Authorization: Bearer smk_...`.

## Public

| Method | Path | Notes |
|---|---|---|
| GET | `/health` | No auth. Liveness and subsystem counts. |
| GET | `/auth/session` | Loopback + origin guarded. Returns the operator token for the local console. |
| GET | `/auth/me` | Operator. |
| GET | `/system/info` | Operator. |

## Profiles

| Method | Path |
|---|---|
| GET/POST | `/profiles` |
| GET/PUT/DELETE | `/profiles/{id}` |
| PUT | `/profiles/reorder` |
| POST | `/profiles/{id}/duplicate` |
| POST | `/profiles/{id}/test` |
| POST | `/profiles/upload-key` |

Secrets are accepted on create/update but never returned.

## Published servers

| Method | Path |
|---|---|
| GET/POST | `/servers/published` |
| GET/DELETE | `/servers/published/{id}` |
| POST | `/servers/published/{id}/reconnect` |
| GET | `/servers/published/{id}/metrics` |
| POST | `/servers/published/{id}/collect` |

## Connections

| Method | Path |
|---|---|
| GET/POST | `/connections` |
| GET/DELETE | `/connections/{id}` |
| POST | `/connections/{id}/reconnect` |
| POST | `/connections/{id}/exec` |
| GET | `/connections/{id}/stats` |
| POST | `/connections/{id}/terminal` |
| POST | `/connections/{id}/upload` |
| POST | `/connections/{id}/upload-artifact` |

## Agents

| Method | Path |
|---|---|
| GET/POST | `/agents` |
| GET | `/agents/meta` (profiles, scopes, approval modes, tool catalog) |
| PATCH | `/agents/{id}` (profile, approval mode, limits, allowlist, policies) |
| POST | `/agents/{id}/rotate` |
| POST | `/agents/{id}/revoke` |
| DELETE | `/agents/{id}` |

The create and rotate responses include `api_key` exactly once.

## Approvals

| Method | Path |
|---|---|
| GET | `/approvals?status=&agent_id=` |
| GET | `/approvals/{id}` |
| POST | `/approvals/{id}/approve` |
| POST | `/approvals/{id}/reject` |

Approvals are single-use and bound to the requesting agent and the exact action arguments.

## Leases and access

| Method | Path |
|---|---|
| GET | `/leases?status=&agent_id=` |
| GET/DELETE | `/leases/{id}` |
| POST | `/leases/{id}/preempt` |
| POST | `/leases/{id}/handoff` |
| GET | `/leases/counts` |
| GET | `/leases/analytics?days=` |
| GET | `/leases/queue?status=&agent_id=&published_server_id=` |
| DELETE | `/leases/queue/{id}` |
| GET | `/lease-reservations?status=&agent_id=` |
| POST | `/lease-reservations` |
| DELETE | `/lease-reservations/{id}` |
| GET | `/server-pools` |
| POST | `/server-pools` |
| PUT/DELETE | `/server-pools/{id}` |
| GET | `/access-requests?status=` |
| POST | `/access-requests/{id}/approve` |
| POST | `/access-requests/{id}/reject` |

Leases are exclusive by default, with shared read-only observers, wait queues, reservations, atomic bundles, preemption, quotas, safe windows, and lease-level capabilities.

## Logs, settings, analytics

| Method | Path |
|---|---|
| GET | `/logs` (limit, offset, category, level, search, agent_id, since) |
| GET | `/logs/counts` |
| GET | `/logs/export` |
| GET/PUT | `/settings` |
| POST | `/settings/reset` |
| GET | `/analytics/summary` |

## Uploads and tunnels

| Method | Path |
|---|---|
| GET/POST | `/artifacts` |
| DELETE | `/artifacts/{id}` |
| GET | `/uploads/{upload_id}/progress` |
| GET/POST | `/tunnels` |
| DELETE | `/tunnels/{id}` |

## Workflows

| Method | Path |
|---|---|
| GET/POST | `/workflows` |
| GET/PUT/DELETE | `/workflows/{id}` |
| GET | `/workflows/templates` |
| POST | `/workflows/{id}/duplicate` |
| POST | `/workflows/{id}/run` |
| POST | `/workflows/{id}/run-many` |
| GET | `/workflows/{id}/executions` |
| GET | `/executions` |
| GET/DELETE | `/executions/{id}` |
| POST | `/executions/{id}/cancel` |

## Agent API (mirrors MCP)

| Method | Path |
|---|---|
| POST | `/agent/ops` (allowlisted dispatch used by the stdio bridge) |
| GET | `/agent/me` |
| GET | `/agent/capabilities` |
| GET | `/agent/diagnostics` |
| GET | `/agent/tools` |
| GET | `/agent/errors` |
| GET | `/agent/servers` |
| GET/POST | `/agent/access-requests` |
| GET/POST | `/agent/leases` |
| GET/DELETE | `/agent/leases/{id}` |
| POST | `/agent/leases/{id}/renew` |
| POST | `/agent/leases/{id}/heartbeat` |
| POST | `/agent/leases/{id}/exec` |
| POST | `/agent/leases/{id}/script` |
| POST | `/agent/leases/{id}/upload` |
| GET | `/agent/leases/{id}/stats` |
| POST | `/agent/leases/{id}/terminal` |
| GET | `/agent/lease-queue` |
| GET | `/agent/logs` |
| GET | `/agent/tunnels` |
| DELETE | `/agent/tunnels/{id}` |
| GET | `/agent/approvals` |
| GET | `/agent/approvals/{id}` |
| GET | `/agent/context` |

The `/agent/ops` endpoint accepts `{"method": "<operation>", "args": {...}}` and dispatches only an explicit allowlist of agent operations. It applies the same scopes, argument policies, approvals, idempotency, budgets, and output shaping as the MCP transport.

## MCP

| Method | Path |
|---|---|
| POST/GET | `/mcp` (Streamable HTTP) |
| GET | `/api/v1/mcp/info` (operator) |

## WebSockets

| Path | Auth |
|---|---|
| `/ws/events?token=<operator token>` | Operator event stream |
| `/ws/terminal/{connection_id}?token=<operator token>` | Raw PTY |

## Error envelope

```json
{
  "error": {
    "code": "LEASE_NOT_OWNED",
    "message": "This lease belongs to another agent",
    "retryable": false,
    "category": "lease",
    "remediation": "Only the owning agent can act on a lease. Claim your own server.",
    "details": {}
  }
}
```

Common statuses: 400, 401, 403, 404, 409, 422, 428, 429, 502, 503, 504.
