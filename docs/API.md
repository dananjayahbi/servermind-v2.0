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
| POST | `/agents/{id}/rotate` |
| POST | `/agents/{id}/revoke` |
| DELETE | `/agents/{id}` |

The create and rotate responses include `api_key` exactly once.

## Leases and access

| Method | Path |
|---|---|
| GET | `/leases?status=&agent_id=` |
| GET/DELETE | `/leases/{id}` |
| GET | `/access-requests?status=` |
| POST | `/access-requests/{id}/approve` |
| POST | `/access-requests/{id}/reject` |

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
| GET | `/agent/me` |
| GET | `/agent/servers` |
| GET/POST | `/agent/access-requests` |
| GET/POST | `/agent/leases` |
| GET/DELETE | `/agent/leases/{id}` |
| POST | `/agent/leases/{id}/renew` |
| POST | `/agent/leases/{id}/exec` |
| POST | `/agent/leases/{id}/script` |
| POST | `/agent/leases/{id}/upload` |
| GET | `/agent/leases/{id}/stats` |
| POST | `/agent/leases/{id}/terminal` |
| GET | `/agent/logs` |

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
    "details": {}
  }
}
```

Common statuses: 400, 401, 403, 404, 409, 422, 429, 502, 503, 504.
