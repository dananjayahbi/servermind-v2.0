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
| POST | `/workflows/{id}/publish` |
| GET | `/workflows/{id}/versions` |
| GET | `/workflows/{id}/versions/{version}` |
| POST | `/workflows/{id}/versions/{version}/restore` |
| GET | `/workflows/{id}/executions` |
| GET | `/executions` |
| GET/DELETE | `/executions/{id}` |
| POST | `/executions/{id}/cancel` |
| POST | `/executions/{id}/pause` |
| POST | `/executions/{id}/resume` |
| POST | `/executions/{id}/step` |
| POST | `/executions/{id}/resume-from-checkpoint` |
| POST | `/executions/{id}/replay` |
| GET | `/executions/{id}/diff/{other_id}` |
| GET | `/workflow-approvals` |
| POST | `/executions/{id}/approvals/{node_id}` |
| GET/POST | `/workflow-secrets` |
| PUT/DELETE | `/workflow-secrets/{id}` |
| GET/POST | `/workflow-http-auth` |
| DELETE | `/workflow-http-auth/{id}` |
| GET/POST | `/workflow-snippets` |
| DELETE | `/workflow-snippets/{id}` |
| GET | `/workflow-triggers` |
| POST | `/workflows/{id}/triggers` |
| PUT/DELETE | `/workflow-triggers/{id}` |
| POST | `/workflow-triggers/{id}/fire` |
| POST | `/workflows/{id}/webhook/{token}` (no operator auth; token-bound) |

Run requests accept `dry_run`, `version`, `use_draft`, `step_mode`, and `limits`. Workflows carry typed `inputs`, an `outputs` contract, `limits`, and a `concurrency_group`. Secrets are referenced as `{{secret.NAME}}` and are never returned by the API.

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

## Fleet management

| Method | Path | Notes |
|---|---|---|
| GET | `/fleet/overview` | Health, maintenance, alerts, expiring credentials |
| GET | `/fleet/health?environment=` | Fleet and per-server health scores |
| GET | `/fleet/servers/{profile_id}/health` | One server's health factors |
| GET/POST | `/fleet/groups` | Server groups |
| PUT/DELETE | `/fleet/groups/{id}` | Update or remove a group |
| PUT | `/fleet/groups/{id}/members` | Replace group membership |
| POST | `/fleet/bulk` | Reviewable bulk operations |
| POST | `/fleet/imports/preview` | Parse SSH config, Ansible, or CSV |
| GET | `/fleet/imports` | Import history |
| GET | `/fleet/imports/{id}` | One parsed import |
| POST | `/fleet/imports/{id}/commit` | Create profiles from a preview |
| GET/POST | `/fleet/discovery` | Discovery jobs (created as `PENDING_APPROVAL`) |
| POST | `/fleet/discovery/{id}/approve` | Explicit approval gate |
| POST | `/fleet/discovery/{id}/run` | Scan an approved job |
| POST | `/fleet/discovery/{id}/promote` | Turn findings into profiles |
| POST | `/profiles/{id}/preflight` | DNS, TCP, auth, sudo, disk, clock, host key |
| POST | `/profiles/{id}/maintenance` | Enable or clear maintenance |
| POST | `/profiles/{id}/credential/rotate` | Rotate credentials and expiry |
| GET/POST | `/profiles/{id}/runbooks` | Per-server runbooks |
| PUT/DELETE | `/fleet/runbooks/{id}` | Update or remove a runbook |
| GET/POST | `/fleet/blueprints` | Repeatable provisioning baselines |
| PUT/DELETE | `/fleet/blueprints/{id}` | Update or remove a blueprint |
| POST | `/profiles/{id}/blueprints/apply` | Plan or apply a blueprint |
| GET | `/fleet/topology` | Nodes, edges, groups |
| GET | `/fleet/topology/{profile_id}/blast-radius` | Dependants and depth |
| POST | `/fleet/topology/edges` | Add a dependency or route |
| DELETE | `/fleet/topology/edges/{id}` | Remove an edge |
| POST | `/profiles/{id}/inventory` | Capture packages and services |
| GET | `/profiles/{id}/inventory` | Inventory history |
| GET | `/profiles/{id}/inventory/latest` | Latest packages and services |
| GET/PUT | `/profiles/{id}/desired-state` | Declared baseline |
| POST | `/profiles/{id}/drift/check` | Compare actual state to baseline |
| GET/POST | `/fleet/alert-rules` | Metric threshold rules |
| PUT/DELETE | `/fleet/alert-rules/{id}` | Update or remove a rule |
| GET | `/fleet/alerts?status=` | Fired alerts |
| POST | `/fleet/alerts/{id}/acknowledge` | Acknowledge an alert |
| POST | `/fleet/metrics/snapshot` | Sample metrics and evaluate rules |
| GET/POST | `/fleet/certificates` | Register or list SSH certificates |
| POST | `/profiles/{id}/certificate` | Issue a short-lived certificate |
| POST | `/fleet/certificates/{id}/revoke` | Revoke a certificate |
| GET | `/fleet/recordings` | Command transcripts |
| GET | `/fleet/recordings/{id}` | Transcript detail |
| POST | `/fleet/recordings/{id}/close` | Close a transcript |
| GET | `/fleet/host-keys` | Host-key trust records |
| POST | `/fleet/host-keys/{id}/approve` | Approve a changed key |
| POST | `/fleet/host-keys/{id}/reject` | Reject a changed key |
| GET | `/fleet/addresses` | Resolved-address drift |
| POST | `/fleet/addresses/check` | Resolve all profiles now |
| POST | `/profiles/{id}/address/acknowledge` | Accept a new address |
| GET | `/fleet/decommissions` | Lifecycle jobs |
| POST | `/profiles/{id}/decommission` | Start drain/archive/revoke/delete |
| POST | `/fleet/decommissions/{id}/advance` | Advance one stage |
| POST | `/fleet/decommissions/{id}/cancel` | Cancel before deletion |

Environment guards apply to agent mutations on `prod` by default. Discovery always requires approval; maintenance blocks new claims and mutating actions.

## Observability

| Method | Path | Notes |
|---|---|---|
| GET | `/metrics` | Prometheus scrape text, loopback only |
| GET | `/observability/overview` | Traces, anomalies, SLOs, audit head |
| GET | `/observability/traces` | Filter traces by component, status, agent, correlation |
| GET | `/observability/traces/{trace_id}` | Ordered span waterfall |
| GET | `/observability/trace-stats` | Component/status counts and p95 |
| GET | `/observability/correlations?q=` | Search correlation ids |
| GET | `/observability/correlation/{id}` | Audit, commands, leases, workflows, spans |
| GET | `/observability/timeline` | Merged incident timeline |
| POST | `/observability/log-tail` | Journald, file, or docker log tail |
| GET | `/observability/alerts/deliveries` | Alert channel delivery history |
| POST | `/observability/alerts/test-channel` | Send a test notification |
| GET/POST | `/observability/slos` | Service objectives with live status |
| PUT/DELETE | `/observability/slos/{id}` | Update or remove an SLO |
| GET | `/observability/anomalies` | Z-score outliers and latency drift |
| GET | `/observability/cost` | Cost and resource attribution |
| GET | `/observability/latency` | Percentiles, histograms, and hourly p95 |
| GET | `/observability/contention` | Queue waits, preemption, hold time |
| GET/POST | `/observability/saved-searches` | Reusable filters |
| PUT/DELETE | `/observability/saved-searches/{id}` | Update or remove |
| POST | `/observability/saved-searches/{id}/run` | Execute a saved query |
| GET | `/observability/recordings/{id}/playback` | Session playback and asciicast |
| GET | `/observability/audit/integrity` | Verify the hash chain and anchors |
| POST | `/observability/audit/anchor` | Anchor the current head |
| GET | `/observability/export/siem` | JSONL, CEF, or syslog |
| GET | `/observability/export/otlp` | OTLP JSON traces |
| GET | `/observability/forecast` | Linear capacity forecasts |

## Deployments

| Method | Path | Notes |
|---|---|---|
| GET | `/deployments/overview` | Targets, releases, 24h outcome, drift, freeze |
| GET | `/deployments/presets` | Stack presets for Next.js, FastAPI, Django, Laravel, Node, static |
| GET/POST | `/deployments/targets` | List or create deployment targets |
| GET/PUT/DELETE | `/deployments/targets/{id}` | Inspect, update, or archive a target |
| POST | `/deployments/targets/{id}/test` | Preflight and connectivity checks |
| POST | `/deployments/targets/{id}/freeze` | Freeze or unfreeze a target or channel |
| POST | `/deployments/targets/{id}/pin` | Pin or unpin a release |
| GET | `/deployments/targets/{id}/drift` | Compare declared and observed layout |
| POST | `/deployments/targets/{id}/rollback` | Restore a retained release |
| POST | `/deployments/targets/{id}/prune` | Apply retention and remove old releases |
| POST | `/deployments/targets/{id}/rotate-secrets` | Coordinated env update and reload |
| GET/POST | `/deployments/targets/{id}/channels` | Tenant or staged release channels |
| PUT/DELETE | `/deployments/targets/{id}/channels/{channel_id}` | Update or remove a channel |
| GET/POST | `/deployments/releases` | List or build immutable releases |
| GET | `/deployments/releases/{id}` | Manifest, provenance, migrations, notes |
| POST | `/deployments/releases/{id}/verify` | Recompute checksum and signature |
| GET | `/deployments/releases/diff?left=&right=` | Files, migrations, dependencies, env keys |
| GET | `/deployments/releases/{id}/migration-plan` | Unsafe expand-and-contract detection |
| POST | `/deployments/releases/{id}/promote` | Deploy the same artifact elsewhere |
| GET/POST | `/deployments/runs` | List or start deployment runs |
| GET | `/deployments/runs/{id}` | Phase timeline, health, steps |
| POST | `/deployments/runs/{id}/cancel` | Cancel before the switch |
| POST | `/deployments/preview` | Validate and list planned phases |
| GET | `/deployments/approvals` | Pending and decided deploy approvals |
| POST | `/deployments/approvals/{id}/approve` | Record an approval |
| POST | `/deployments/approvals/{id}/reject` | Reject with a note |
| GET | `/deployments/locks` | Active and historical deploy locks |
| POST | `/deployments/locks/{id}/break` | Operator-only stale lock break |
| GET/POST | `/deployments/schedules` | Off-peak and cron deployment calendars |
| PUT/DELETE | `/deployments/schedules/{id}` | Update or remove a schedule |
| GET/POST | `/deployments/rollouts` | Canary-first or parallel fleet rollouts |
| GET | `/deployments/rollouts/{id}` | Per-target child runs |
| GET | `/deployments/parity?source_target_id=&target_id=` | Environment parity check |
| GET/POST | `/deployments/webhooks` | Signed deployment triggers |
| DELETE | `/deployments/webhooks/{id}` | Remove a webhook |
| POST | `/deployments/webhooks/{name}/receive` | HMAC-verified inbound trigger |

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
