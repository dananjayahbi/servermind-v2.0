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

## Data and persistence

All data routes require the operator token.

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/v1/data/overview` | Database, schema, backups, WAL, outbox, workspaces, replica |
| GET | `/api/v1/data/database` | Active dialect, driver, redacted URL, pool |
| GET | `/api/v1/data/compatibility` | Startup compatibility decision |
| GET | `/api/v1/data/migrations` | Applied history, pending versions, rollback notes |
| GET | `/api/v1/data/tables` | Row counts per table |
| POST | `/api/v1/data/vacuum` | Compact a SQLite database |
| GET | `/api/v1/data/backups` | Backup records and verification results |
| POST | `/api/v1/data/backups` | Create and optionally verify a backup |
| GET | `/api/v1/data/backups/{id}/download` | Download the backup file |
| POST | `/api/v1/data/backups/{id}/verify` | Re-run checksum and integrity verification |
| POST | `/api/v1/data/backups/{id}/restore` | Stage or activate a verified restore |
| DELETE | `/api/v1/data/backups/{id}` | Delete a backup and its file |
| GET | `/api/v1/data/wal` | WAL bases and recovery points |
| POST | `/api/v1/data/wal/archive` | Capture a base snapshot and WAL frame |
| POST | `/api/v1/data/wal/restore` | Reconstruct a database at an ISO timestamp |
| GET | `/api/v1/data/retention` | Per-table policies with current row counts |
| PUT | `/api/v1/data/retention/{table}` | Update days, max rows, archive-first, enabled |
| POST | `/api/v1/data/retention/run` | Preview or apply retention |
| GET | `/api/v1/data/retention/runs` | Retention run history |
| GET | `/api/v1/data/archives` | Cold archive manifests |
| POST | `/api/v1/data/archives` | Archive rows before a timestamp |
| POST | `/api/v1/data/archives/{id}/restore` | Restore archived rows |
| POST | `/api/v1/data/archives/prune` | Remove old archive bundles |
| GET | `/api/v1/data/events` | Domain outbox entries |
| GET | `/api/v1/data/events/stats` | Pending, failed, delivered, dead, and top types |
| POST | `/api/v1/data/events` | Append an idempotent domain event |
| POST | `/api/v1/data/events/dispatch` | Deliver pending events now |
| POST | `/api/v1/data/events/replay` | Reset events for at-least-once replay |
| POST | `/api/v1/data/events/{id}/retry` | Retry one event |
| GET/POST | `/api/v1/data/subscriptions` | List or create HMAC-signed webhooks |
| PUT/DELETE | `/api/v1/data/subscriptions/{id}` | Update or remove a subscription |
| GET | `/api/v1/data/keys` | Key ring, rotation jobs, decryptability |
| GET | `/api/v1/data/keys/verify` | Verify every encrypted value |
| POST | `/api/v1/data/keys/rotate` | Rotate and re-encrypt in place |
| GET/POST | `/api/v1/data/workspaces` | List or create isolated workspaces |
| PUT | `/api/v1/data/workspaces/{id}` | Rename or describe a workspace |
| POST | `/api/v1/data/workspaces/{id}/activate` | Queue a workspace for the next start |
| DELETE | `/api/v1/data/workspaces/{id}` | Remove a registry entry or its files |
| POST | `/api/v1/data/workspaces/{id}/export` | Write a portable workspace bundle |
| POST | `/api/v1/data/workspaces/import` | Import a bundle as a new workspace |
| GET | `/api/v1/data/transfers` | Export and import artifacts |
| GET | `/api/v1/data/transfers/{id}/download` | Download a transfer bundle |
| GET | `/api/v1/data/replica` | Analytics replica status |
| POST | `/api/v1/data/replica/refresh` | Rebuild a SQLite replica from the primary |
| POST | `/api/v1/data/replica/test` | Verify replica connectivity |

Restores require `confirm: true` while `data_require_confirm_restore` is enabled. Workspace activation is recorded immediately but takes effect on the next process start, because a running process cannot safely swap its database and key ring in place.

## Scale and performance

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/v1/scale/overview` | Workers, jobs, cache, admission, connections, events, gateway, partitions |
| GET | `/api/v1/scale/jobs` | List background jobs |
| GET | `/api/v1/scale/jobs/{id}` | Job status, result, error |
| POST | `/api/v1/scale/jobs` | Enqueue a durable job |
| POST | `/api/v1/scale/cache/clear` | Clear the hot-read cache |
| GET | `/api/v1/scale/events` | Broker delivered/dropped counters and filters |
| GET | `/api/v1/scale/connections` | SSH connection pool stats |
| GET | `/api/v1/scale/gateway` | Stateless gateway instance metadata |
| GET | `/api/v1/scale/fairness` | Waiting counts per agent |
| GET | `/api/v1/scale/admission` | Admission and budget counters |
| GET | `/api/v1/scale/partitions` | Monthly rollups |
| POST | `/api/v1/scale/partitions/rollup` | Build monthly rollups |
| GET | `/api/v1/scale/outputs` | Stored output index |
| GET | `/api/v1/scale/outputs/{id}` | Stored output body |
| POST | `/api/v1/scale/load-test` | Bounded concurrency harness |

## Ecosystem and adoption

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/v1/ecosystem/overview` | Counts for templates, docs, registry, demo, walkthroughs, benchmarks |
| GET | `/api/v1/ecosystem/templates` | Template gallery (`kind`, `q` filters) |
| POST | `/api/v1/ecosystem/templates/{id}/install` | Install a workflow or runbook template |
| POST | `/api/v1/ecosystem/import/v1/preview` | Validate a v1.0 config and preview profiles (secrets redacted) |
| POST | `/api/v1/ecosystem/import/v1` | Create profiles from a v1.0 config, optional publish |
| GET | `/api/v1/ecosystem/demo` | Demo fleet status |
| POST | `/api/v1/ecosystem/demo/start` | Start a loopback demo fleet |
| POST | `/api/v1/ecosystem/demo/stop` | Stop the demo fleet and remove its profiles |
| GET | `/api/v1/ecosystem/registry` | Community registry entries |
| POST | `/api/v1/ecosystem/registry` | Register a template or plugin |
| DELETE | `/api/v1/ecosystem/registry/{id}` | Remove a local registry entry |
| POST | `/api/v1/ecosystem/registry/{id}/install` | Install a registry template or plugin |
| GET | `/api/v1/ecosystem/walkthroughs` | Storyboarded walkthroughs |
| GET | `/api/v1/ecosystem/walkthroughs/{id}/video` | Optional walkthrough video |
| GET | `/api/v1/ecosystem/docs` | Documentation index |
| GET | `/api/v1/ecosystem/docs/search` | Search documentation |
| GET | `/api/v1/ecosystem/docs/{slug}` | Documentation page |
| GET | `/api/v1/ecosystem/certification` | Operator certification checklist |
| GET | `/api/v1/ecosystem/benchmarks` | Latest benchmark result |

## Reliability and operations

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/v1/reliability/status` | Status board: sample, dependencies, breakers, budgets, drills, supervisor |
| GET | `/api/v1/reliability/dependencies` | Dependency checks on demand |
| GET | `/api/v1/reliability/history` | Bounded synthetic health history |
| POST | `/api/v1/reliability/synthetic` | Record a synthetic sample |
| GET | `/api/v1/reliability/breakers` | List circuit breakers (optionally `?key=`) |
| POST | `/api/v1/reliability/breakers/reset` | Reset one breaker or all |
| POST | `/api/v1/reliability/reconcile` | Reconcile jobs, leases, and workflows |
| POST | `/api/v1/reliability/resume-interrupted` | Resume interrupted workflows from checkpoints |
| GET | `/api/v1/reliability/runbooks` | Failure signatures and runbook guidance |
| POST | `/api/v1/reliability/runbooks/{signature}` | Run automated runbook diagnostics |
| GET | `/api/v1/reliability/chaos` | Chaos scenarios |
| POST | `/api/v1/reliability/chaos/{id}` | Inject a fault and verify recovery |
| POST | `/api/v1/reliability/restore-drill` | Restore a backup to a staging copy and verify |
| DELETE | `/api/v1/reliability/restore-drill/copy` | Remove the staging copy |
| GET | `/api/v1/reliability/error-budgets` | SLO error budgets and alerts |

## Collaboration

| Method | Path | Purpose |
|---|---|---|
| GET/POST | `/api/v1/collaboration/comments` | Comments for one entity |
| POST | `/api/v1/collaboration/comments/{id}/resolve` | Toggle resolved |
| DELETE | `/api/v1/collaboration/comments/{id}` | Delete a comment |
| GET/POST | `/api/v1/collaboration/handoffs` | Shift handoffs |
| POST | `/api/v1/collaboration/handoffs/{id}/ack` | Acknowledge a handoff |
| POST/GET | `/api/v1/collaboration/presence` | Heartbeat or list presence |
| GET/POST | `/api/v1/collaboration/shares` | List or create scoped share links |
| POST | `/api/v1/collaboration/shares/{id}/revoke` | Revoke a link |
| GET | `/api/v1/collaboration/shares/resolve/{token}` | Resolve a share token |
| GET | `/api/v1/collaboration/approval-votes/{approval_id}` | Quorum votes |
| GET/POST | `/api/v1/collaboration/oncall` | On-call schedules |
| GET | `/api/v1/collaboration/oncall/current` | Active rotation members |
| PUT/DELETE | `/api/v1/collaboration/oncall/{id}` | Update or remove a schedule |
| GET/POST | `/api/v1/collaboration/incidents` | Incident channels |
| POST | `/api/v1/collaboration/incidents/{id}/close` | Close an incident |
| GET/POST/PUT/DELETE | `/api/v1/collaboration/teams` | Team workspace grants |
| GET/POST | `/api/v1/collaboration/reviews` | Audit reviews |
| POST | `/api/v1/collaboration/reviews/{id}/sign-off` | Sign off a review |
| GET/POST | `/api/v1/collaboration/postmortem-templates` | Postmortem templates |
| GET/POST | `/api/v1/collaboration/postmortems` | Postmortems |
| POST | `/api/v1/collaboration/postmortems/{id}/sign-off` | Sign off a postmortem |

## AI-native assistance

All routes are operator-only unless noted. The service is local and deterministic; see `docs/AI.md`.

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/v1/ai/overview` | Autonomy, policies, recent decision traces |
| POST | `/api/v1/ai/workflows/draft` | Draft a workflow from a request |
| POST | `/api/v1/ai/explain` | Explain command risk, side effects, reversibility |
| GET | `/api/v1/ai/triage` | Grounded incident triage |
| GET | `/api/v1/ai/anomalies` | Hourly log anomaly detection |
| GET | `/api/v1/ai/runbooks/suggest` | Suggest runbooks from repeated commands |
| GET | `/api/v1/ai/self-heal` | Policy matches and proposals |
| GET/PUT | `/api/v1/ai/autonomy` | Read or set autonomy and policies |
| GET/PUT | `/api/v1/ai/memory/{published_server_id}` | Per-server agent memory (operator) |
| GET | `/api/v1/ai/search` | Search audit, workflows, and releases |
| GET | `/api/v1/ai/deploy-risk` | Score one release/target pair |
| GET | `/api/v1/ai/change-impact/{profile_id}` | Topology blast radius |
| GET | `/api/v1/ai/release-notes/{release_id}` | Markdown release notes |
| GET | `/api/v1/ai/postmortem` | Timeline postmortem |
| GET | `/api/v1/ai/evals/run` | Deterministic evaluation suite |
| GET | `/api/v1/ai/regression` | Tool catalog hash baseline |
| GET | `/api/v1/ai/decisions` | Decision trace list |

Agent-facing tools: `get_server_memory`, `set_server_memory`, and `chat_ops` (scope `context:write`).

## Remote files

Operator file access is scoped to an existing connected session and every write is audited.

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/v1/files/{connection_id}/list` | List a remote directory |
| GET | `/api/v1/files/{connection_id}/read` | Read a text or binary file |
| PUT | `/api/v1/files/{connection_id}/write` | Save file content |
| POST | `/api/v1/files/{connection_id}/diff` | Unified diff for a proposed edit |

## Developer platform

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/v1/version` | Application, API, catalog, and SDK policy |
| GET | `/api/v1/deprecations` | Sunset metadata for deprecated routes |
| GET | `/api/v1/plugins` | Loaded plugins, nodes, tools, and errors |
| POST | `/api/v1/plugins/reload` | Re-scan modules and entry points |
| GET | `/api/v1/plugins/nodes` | Custom workflow node contracts |
| GET | `/api/v1/plugins/tools` | Custom MCP tool contracts |
| GET | `/api/v1/integrations/github` | GitHub App status |
| POST | `/api/v1/integrations/github/token` | Mint a GitHub App installation token |
| POST | `/api/v1/integrations/github/webhook` | Signature-verified GitHub events |
| GET | `/api/v1/data/deliveries` | Webhook attempt and dead-letter history |
| POST | `/api/v1/data/deliveries/{id}/replay` | Requeue the delivery's event |

API responses carry `X-ServerMind-API-Version`, `X-ServerMind-API-Status`, and `X-ServerMind-Catalog-Version`. Deprecated routes also return `Deprecation`, `Sunset`, `Link`, and `X-ServerMind-Deprecation`. See `docs/API_VERSIONING.md`.

The official clients live in `sdk/python` and `sdk/typescript`; `scripts/export_openapi.py` writes `contracts/openapi.json`, and `scripts/generate_sdk.py` refreshes the generated endpoint maps. `docs/DEVELOPER_PLATFORM.md` covers plugin authoring, the CLI, the sandbox, and the GitHub integration.

## Integrations

The integration catalog is operator-only. Secrets are referenced by workflow secret name, never returned by the API.

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/v1/integrations` | Catalog with enabled/configured state and last delivery |
| GET | `/api/v1/integrations/deliveries` | Test, send, and action history |
| GET/PUT | `/api/v1/integrations/{id}` | Read or configure one provider |
| POST | `/api/v1/integrations/{id}/test` | Run a safe connection test |
| POST | `/api/v1/integrations/{id}/send` | Send a notification |
| POST | `/api/v1/integrations/{id}/action` | Run a provider action (`issue.create`, `upload`, `inventory`, etc.) |
| POST | `/api/v1/integrations/gitlab/webhook` | GitLab push/MR webhook |
| POST | `/api/v1/integrations/bitbucket/webhook` | Bitbucket Cloud webhook |

Provider IDs: `github-app`, `gitlab`, `bitbucket`, `slack`, `teams`, `discord`, `telegram`, `pagerduty`, `opsgenie`, `email`, `ntfy`, `generic-webhook`, `home-assistant`, `jira`, `linear`, `s3`, `vault`, `onepassword`, `bitwarden`, `ansible`, `terraform`, `grafana`, `cloudflare`, `kubernetes`, `proxmox`, `kafka`, `nats`. See `docs/INTEGRATIONS.md`.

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
