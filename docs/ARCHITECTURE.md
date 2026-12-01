# Architecture

## Overview

ServerMind v2.0 is a local control plane composed of:

1. **FastAPI backend** — the only stateful service. It owns SQLite, the SSH runtime, leases, audit, workflows, WebSockets, and the MCP endpoint.
2. **Next.js console** — a client-rendered operator UI. It has no database access and no business logic.
3. **MCP transports** — Streamable HTTP at `/mcp` and a stdio bridge that forwards to the same HTTP API.
4. **Electron shell** — a future desktop wrapper that launches a frozen backend sidecar and loads the exported console.

```
Agents (many)
   │  Streamable HTTP or stdio bridge
   ▼
MCP gateway ── per-request agent key ──┐
                                       ▼
                              FastAPI backend
                       ┌──────────────┼──────────────┐
                       ▼              ▼              ▼
                  SSH runtime     Lease engine    Workflow engine
                       │              │              │
                       └──────────────┼──────────────┘
                                      ▼
                              SQLite (WAL)
                                      │
                                      ▼
                              Operator console
```

## Backend modules

| Path | Responsibility |
|---|---|
| `servermind/main.py` | App factory, middleware, static hosting, lifespan |
| `servermind/app_state.py` | Composition root and startup reconciliation |
| `servermind/core/` | Config, security, events, error taxonomy |
| `servermind/db/` | SQLAlchemy models, engine, migrations, seed |
| `servermind/ssh/` | Connection runtime, PPK, exec, shell, SFTP, keep-alive, reconnect |
| `servermind/services/` | Profiles, agents, published servers, leases, scheduling rules, access, commands, uploads, tunnels, settings, workflows, analytics, audit, approvals, context, federation, idempotency, fleet, observability, deployment, data, backups, retention, event outbox, key rotation, workspaces, integrations, GitHub App, AI assistance |
| `servermind/mcp/` | Tool catalogue, profiles and policy, risk analysis, response shaping, budgets, direct operations, HTTP client, stdio bridge |
| `servermind/workflows/` | Template seed data and async execution engine |
| `servermind/api/` | REST routers, auth dependencies, WebSockets |

## Core concepts

### Profile

Saved SSH target and policy. Credentials are encrypted at rest with a local Fernet key. The API never returns passwords or passphrases; it returns `has_password`, `has_sudo_password`, and `has_passphrase`.

### Published server

A live SSH connection the operator has deliberately exposed to agents. A profile can be published multiple times under different aliases to create isolated slots. Agents can see published servers but cannot create them.

### Lease

An exclusive, time-boxed claim by one agent on one published server. The database enforces at most one `ACTIVE` exclusive lease per published server with a partial unique index; shared read-only observers may coexist with the single writer. Every authorized agent action slides the expiry forward, and a grace window protects short heartbeat gaps. Expired, dead-agent, and reservation-ended leases are swept every five seconds and checked on every operation.

### Lease scheduling

The lease service is the single scheduling authority. It supports:

- FIFO, priority, and fair-share wait queues with queue position and wait estimates.
- Scheduled reservations that activate at their window and can preempt lower-priority work.
- Atomic multi-server bundles that claim all targets or none.
- Preemption with a checkpoint and an automatic resume queue entry for the victim.
- Per-agent, per-role, and per-team quotas; zero or blank means unlimited.
- Per-class TTL policy (production shorter, lab longer).
- Lease intent annotations (`task`, `ticket`, `expected_duration_sec`, `requester`).
- Lease capability scopes: `commands`, `files`, `deploy`, `terminal`, `observe`.
- Break-glass leases with mandatory justification, a hard TTL cap, and audit.
- Server pools with slots plus affinity and anti-affinity tags.
- Safe hours and blackout windows, disabled until the operator configures them.
- Utilization, wait-time, contention, and weekday/hour heatmap analytics.

Agent-scoped tunnels carry their lease and owner, and are torn down when the lease is released, revoked, expired, preempted, or handed off. Workspace context is persisted per agent so stateless MCP calls can share intent. Federation is opt-in through `peers.json` and constrained by a per-peer tool allowlist.

### Agent capability plane

Every agent key has a role profile (`observer`, `operator`, `deployer`, `incident_responder`, or `custom`), a scope bundle, an approval mode, a tool allowlist, argument policies, and budgets. The catalogue in `servermind/mcp/catalog.py` is the single source of truth for tool contracts and error remediation. `servermind/mcp/policy.py` enforces tool, scope, path, command, service, and tunnel policy. Mutating tools support dry runs and idempotency keys. Risky commands are scored and either auto-approved by policy or queued for operator review. Approvals are single-use and bound to the exact action arguments.

Agent-scoped tunnels carry their lease and owner, and are torn down when the lease is released, revoked, or expired. Workspace context is persisted per agent so stateless MCP calls can share intent. Federation is opt-in through `peers.json` and constrained by a per-peer tool allowlist.

### Connection runtime

Every live SSH session is an `SSHConnection` with its own:

- state machine (`CONNECTING`, `CONNECTED`, `RECONNECTING`, `FAULT`, `DISCONNECTED`)
- keep-alive engine (transport + application heartbeat)
- reconnect policy with exponential backoff and jitter
- execution lock, so unrelated servers never block each other
- optional web PTY and agent PTY shells

### Workflows

Workflows are stored as JSON graphs and executed by the backend. The runner performs a topological sort, interpolates `{{variables}}`, executes each node, persists node logs, streams progress events, and supports cancellation. Node types: trigger, command, script, write file, upload artifact, local path upload, local build, variable, condition, validation, delay, note.

## Event model

A single WebSocket at `/ws/events` streams:

- `log.entry`
- `connection.state`
- `published.changed`
- `lease.changed`
- `lease.queue`
- `lease.reservation`
- `lease.bundle`
- `server.pool`
- `access.changed`
- `agent.changed`
- `command.changed`
- `workflow.changed`
- `config.changed`
- `upload.progress`

The console subscribes with the operator token and invalidates targeted TanStack Query caches. Polling remains as a fallback for connection lists and health.

## Security boundaries

- Loopback bind and host validation
- Origin checks on state-changing requests and WebSockets
- Operator token for the console
- Hashed agent keys for MCP and agent API
- Lease ownership checks on every agent operation
- Encrypted credential storage
- Private known-hosts store
- Audit redaction
- Per-agent rate limiting

See [SECURITY.md](SECURITY.md).

## Persistence and migrations

SQLite runs in WAL mode with a 15-second busy timeout and foreign keys enabled. The schema is versioned with `PRAGMA user_version`; the database is backed up before an upgrade. Tables include profiles, agents, published servers, leases, lease queues, reservations, bundles, server pools, access requests, audit events, command records, workflows, executions, artifacts, settings, metrics, and tunnels.

## Why no Prisma

Prisma deploys a generated client plus a platform-specific query engine. Under Electron/ASAR that combination regularly fails to package, requires asar unpacking, and adds a second schema/migration system. ServerMind keeps all persistence in Python, so the desktop build contains no Node native modules and no Prisma engine. The console is static files served by the backend.

## Desktop topology

```
Electron main
  ├─ finds a free high port
  ├─ spawns servermind-backend.exe
  │    ├─ data in app.getPath("userData")/data
  │    └─ serves console from resources/console
  └─ BrowserWindow → http://127.0.0.1:<port>/dashboard
```

See [ELECTRON.md](ELECTRON.md).

## Fleet persistence

Schema version 4 adds fleet tables: server groups, runbooks, blueprints, topology edges, inventory snapshots, desired states, metric alert rules and alerts, SSH certificate metadata, host-key records, address records, discovery jobs, import previews, decommission jobs, and session recordings. Server profiles gain environment, bastion, credential/certificate expiry, agent-forwarding, maintenance, and blueprint fields. All migrations are additive and idempotent.

## Workflow runtime

Schema version 5 extends workflows with versions, triggers, typed inputs and outputs, limits, and concurrency groups. Executions persist their graph snapshot, checkpoint, outputs, artifacts, compensations, dry-run mode, trigger, and resource limits. New tables cover workflow versions, triggers, runtime secrets, HTTP auth profiles, node snippets, and node approvals.

The engine executes DAG levels in parallel, follows conditional edges, applies retries and timeouts, runs compensation in reverse order, pauses for approval nodes, writes checkpoints after each node, supports replay without side effects, and isolates each server-pool loop item. Workflow secrets are encrypted with the local secret box; only operator endpoints list names, never values.

## Observability runtime

Schema version 6 adds trace spans, service objectives, saved searches, alert deliveries, audit anchors, the audit hash chain, and alert rule channels.

- HTTP and MCP requests create a root span through middleware. SSH commands and workflow nodes add child spans, sharing a trace through context variables. Spans are written by a background batch writer so a slow database never blocks a request.
- A correlation context variable is set from `X-Correlation-Id` or a generated id, echoed on the response, and attached to audit entries and spans.
- Audit entries are chained with SHA-256. The writer assigns a sequence and previous hash before persistence, and verification recomputes every link and compares operator anchors.
- Prometheus metrics are computed on demand from the live tables. No external collector is required, but the OTLP JSON export can be shipped to one.
- Alert rules may carry chat, email, or webhook channels. Delivery attempts and failures are recorded so silent drops are visible.
- SLO, anomaly, cost, latency, contention, and forecast views read the existing command, lease, metric, workflow, and audit tables instead of introducing a second telemetry store.

## Data platform runtime

SQLite remains the default single-file database. `SERVERMIND_DATABASE_URL` can point the same SQLAlchemy models and repositories at PostgreSQL; SQLite-specific pragmas, partial indexes, WAL archiving, and file backups are guarded by dialect.

Schema compatibility is checked before table creation. If the persisted version is newer than the application's `SCHEMA_VERSION`, startup raises `SCHEMA_TOO_NEW` and refuses to write. Every transition records a name, description, checksum, timestamp, and operator-facing rollback note.

The domain-event outbox is append-only. Broker events for leases, deployments, agents, fleet, workflows, configuration, and federation are queued into `domain_events`; outbound subscriptions receive the raw JSON body with `X-ServerMind-Event`, `X-ServerMind-Delivery`, and an HMAC-SHA256 `X-ServerMind-Signature`. Failures use exponential backoff, move to `DEAD` after the configured attempts, and can be replayed.

Backups use the SQLite online backup API, then verify checksum, size, quick-check integrity, schema version, and table count. Restore always creates a safety backup first and refuses an unverified file. WAL archives keep a base snapshot plus the latest WAL frame; point-in-time recovery reconstructs a copy and verifies it before reporting success.

Retention is per table. A pass previews or applies a cutoff and optional row ceiling, writes a compressed JSONL archive with a checksum before deletion, and records the run. Audit retention delegates deletion to the audit service so hash-chain anchors remain valid.

The encryption key ring keeps a stable root key for artifact signatures and a rotatable primary Fernet key. Rotation promotes a new primary, re-encrypts every column ending in `_enc` plus known secret columns, and keeps retired keys for decryption until verification confirms every value is readable.

Workspaces are independent data directories registered in the base install. Activation writes a restart marker; the next process resolves its whole path set to the selected workspace. Export bundles carry table checksums, schema version, and optional key material. Import validates the format and schema, creates a fresh SQLite workspace, and inserts rows in foreign-key order.

Analytics can read from a configured replica. When the replica is healthy, `AnalyticsService` uses a read-only session; when it is missing or unreachable, reporting falls back to the primary and the UI shows the degraded state.

## Developer platform runtime

The Python and TypeScript SDKs are thin HTTP clients. They discover the operator token when one is not supplied, map the stable error envelope to typed exceptions, retry transient transport/5xx failures, and expose idempotency keys. The TypeScript SDK compiles to ESM; the Python SDK also exposes an async facade and an agent-key client for `/api/v1/agent/ops`.

OpenAPI is exported from the live FastAPI app. A generator writes endpoint maps into both SDKs so path and method drift is visible in review.

Plugins are loaded at startup after the service graph exists and before the MCP server is built. A plugin may register:
- a workflow node via `register_workflow_node`, which the engine dispatches after its built-in node handlers;
- an MCP tool via `register_custom_tool`, which is inserted into the same `TOOL_SPECS` catalogue, so profiles, scope checks, allowlists, and `get_capabilities` treat it like a built-in tool.

Workflow node handlers receive an explicit `WorkflowNodeContext` containing the engine, variables, completed outputs, logs, and interpolation helper. They cannot reach SSH directly; they must use the services on the engine.

Webhook delivery is part of the data outbox. Each subscription delivery records an attempt row with status, HTTP code, duration, and error. The event remains the retry unit: exponential backoff, dead-letter after the configured attempts, and replay from the console/API. Signatures cover `timestamp + "." + raw body`.

GitHub webhooks are verified with `X-Hub-Signature-256`; the webhook secret and App private key are resolved from encrypted workflow secrets. A mapping selects a workflow by `owner/repo`, branch, and event; missing mappings are accepted and recorded as ignored.

The sandbox is a loopback-only Paramiko server with a generated host key, password auth, a small exec interpreter, and an SFTP subsystem rooted in a sandbox directory. It never opens a remote connection.

The CLI uses the same HTTP API and operator token as the console. `doctor` checks the local paths, dependencies, API health, schema compatibility, and plugin count. Shell completions are generated for PowerShell, bash, and zsh.

## Scale runtime

Background work is durable: `/api/v1/scale/jobs` writes a `background_jobs` row, and a pool of worker threads claims rows by priority and creation time. The queue backend setting names the intended implementation; the database table remains the visible source of truth. Jobs execute workflow runs, deployments, backups, or callbacks and record attempts, worker, result, and error.

The event broker is bounded per subscriber and now supports topic filters plus delivered/dropped counters. The MCP HTTP endpoint remains stateless per request, so multiple instances can sit behind a loopback reverse proxy with shared agent keys; the gateway endpoint exposes the instance id.

Admission is visible through the budget manager's per-agent active/limit snapshot and accepted/rejected counters. Output spill writes large payloads under `artifacts/outputs`; the TTL cache is deliberately small. Monthly metric rollups keep reporting fast without scanning raw command rows, and the load harness exercises a bounded concurrency against the local health endpoint.

## Ecosystem runtime

The ecosystem service is a thin composition layer over existing services. Gallery installs call the workflow and fleet services, so validation and audit are identical to a hand-created object. The v1 importer validates the v1 config shape, redacts secrets in previews, and creates profiles through the profile service (which encrypts credentials). Demo mode starts loopback Paramiko hosts, publishes them through the published-server service, and records a marker file so the next boot can remove leftovers. Docs are read from the first available root (settings, environment, repository, packaged resources, data directory) and searched in memory. The registry is a JSON file merged with bundled entries; plugin installs verify a SHA-256 checksum before writing into `<data_dir>/plugins`, which the plugin loader imports on start and reload. The benchmark suite runs a separate backend process so its numbers are not distorted by client threads sharing the app's GIL.

## Reliability runtime

Reliability is split into three layers. The desktop shell supervises the backend process and restarts it with backoff. The backend reconciles ghost state at boot: orphaned background jobs return to the queue, leases and tunnels are closed, and interrupted workflows are marked `INTERRUPTED` so they can resume from their checkpoint. A dedicated scheduler thread samples dependencies and health, evaluates SLO error budgets, and runs scheduled restore drills; all samples stay in a bounded in-memory history.

Per-host circuit breakers sit in the command path: repeated failures open a host breaker, which rejects commands with a retry hint until the cooldown elapses. Event delivery is failure-isolated so a broken subscriber or persister never breaks a publisher, and subsystem faults are recorded as degradations that the status board exposes without stopping core work. The chaos harness injects real faults (orphaned job, open circuit, queue overflow, tampered backup) and asserts the recovery path, and runbooks run safe diagnostics without mutating credentials, trust, or deployments.

## Collaboration runtime

Comments, handoffs, shares, on-call, incidents, teams, reviews, and postmortems are SQLAlchemy entities in the same SQLite/PostgreSQL database. They use the shared audit and broker path.

Share links store only a SHA-256 hash and an 8-character prefix; the raw token is returned once. Resolution checks revocation, expiry, and max uses, then increments the use count. The resolve route is token-scoped so a read-only viewer does not need the operator token, but it exposes only the scope summary.

Approval quorum adds `required_approvals` to `approval_requests` and a unique per-approval voter `approval_votes`. `resolve` records an approve vote, keeps the request `PENDING` below quorum, and only transitions to `APPROVED` at quorum; a rejection resolves immediately.

Presence is an in-process heartbeat map with a 90-second cutoff. It is intentionally not persisted; it helps operators see who is active, not who is authenticated.

On-call rotation is deterministic from `starts_at`, `rotation_hours`, and the ordered member list. Audit reviews collect entry ids and sign-off; postmortems can be generated by the AI timeline service or written manually.

## AI-native runtime

The AI service is deliberately not an external model client. It reads operational tables and produces evidence-first output:

- workflow drafts are a deterministic parse of the request into a trigger, command, validation, and artifact node;
- command explanations reuse the same risk scorer as approvals and add side-effect/reversibility language;
- triage reads audit warnings, failed deployments, failed workflows, leases, and the latest metric sample;
- anomaly detection uses hourly category z-scores with a minimum sample size;
- runbook synthesis clusters repeated successful command records;
- deploy risk reads release migrations/file count/dependencies and recent target failures;
- change impact uses the fleet topology and bastion edges;
- semantic search is a local token overlap over audit, workflow execution, and release history;
- release notes and postmortems render markdown from the release diff and audit evidence.

Every method writes an `AIDecision` row with input, evidence, output, policy, autonomy, and status. The UI exposes the trace; the API exposes it at `/api/v1/ai/decisions`.

Autonomy is a policy input, not an execution bypass. Self-heal proposals can execute only explicitly mapped actions; leases, scopes, environment guards, and approvals still apply. Agent memory is scoped by agent and published server; chat-ops is plan-first and executes only allowed tools with a concrete lease id.

## Integration runtime

Integrations share one catalog and one configuration shape: `enabled`, `target`, `secret_name`, and free-form `options`. `secret_name` points at an encrypted workflow secret, so tokens never enter settings JSON or API responses.

Tests, sends, and actions all pass through the same attempt wrapper, which records provider id, action, status, HTTP code, duration, and error in `integration_deliveries`. Provider adapters are isolated behind `_adapter`; adding a provider is a catalog entry plus one adapter branch.

Notification adapters cover Slack/Teams/Discord payloads, Telegram bot messages, ntfy raw text, email through the existing SMTP settings, PagerDuty/Opgenie incident payloads, Home Assistant service calls, and a generic signed webhook. The generic webhook signs `timestamp + "." + raw body`, matching the outbox contract.

Repository webhooks are separate from the outbox: GitHub uses the GitHub App service; GitLab uses `X-Gitlab-Token`; Bitbucket uses HMAC over the raw body. All three map repository/branch/event selectors to a workflow and run it with repository variables.

Operational adapters are deliberately read-only or guarded: Kubernetes and Proxmox only read inventory; Ansible runs with `--check` by default; Terraform only reads state; Grafana only provisions a known dashboard; Cloudflare updates DNS or emits tunnel configuration; S3 uses SigV4; Vault uses KV v2; 1Password and Bitwarden go through their CLIs. Kafka/NATS are optional drivers and report a remediation when the library is absent.

Secret backends are consulted after local workflow secrets, so existing secrets keep working and operators can opt into Vault/1Password/Bitwarden per name.

## Deployment runtime

Schema version 7 adds deployment targets, channels, releases, runs, steps, locks, approvals, schedules, rollouts, and webhooks.

- The controller packages a local source tree into a deterministic archive, records a manifest, signs the checksum with a local HMAC key, and stores the artifact in the shared artifact store.
- A run acquires one target lock, then executes the phase list: preflight, quality gate, build, package, transfer, verify, stage, dependencies, migrations, switch, reload, health, smoke suite, promote, prune, and notify.
- Target operations live behind a small agent protocol. Production uses an SSH implementation; tests use a simulated target with the same semantics.
- The switch is an atomic symlink replacement. A health failure restores the previous release and reloads it only when the migration plan is reversible; otherwise the run stops with an explicit escalation.
- Release diffs compare file hashes, migrations, dependencies, and environment keys. The migration planner flags destructive patterns before the switch.
- Schedules, rollouts, and signed webhooks start the same controller, so every trigger shares locks, approvals, audit, and event vocabulary.
- The workflow engine exposes deployment nodes for package, verify, stage, switch, reload, health, deploy, rollback, and prune. A seeded zero-downtime template composes the common path.

