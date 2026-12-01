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
| `servermind/services/` | Profiles, agents, published servers, leases, scheduling rules, access, commands, uploads, tunnels, settings, workflows, analytics, audit, approvals, context, federation, idempotency |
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

## Deployment runtime

Schema version 7 adds deployment targets, channels, releases, runs, steps, locks, approvals, schedules, rollouts, and webhooks.

- The controller packages a local source tree into a deterministic archive, records a manifest, signs the checksum with a local HMAC key, and stores the artifact in the shared artifact store.
- A run acquires one target lock, then executes the phase list: preflight, quality gate, build, package, transfer, verify, stage, dependencies, migrations, switch, reload, health, smoke suite, promote, prune, and notify.
- Target operations live behind a small agent protocol. Production uses an SSH implementation; tests use a simulated target with the same semantics.
- The switch is an atomic symlink replacement. A health failure restores the previous release and reloads it only when the migration plan is reversible; otherwise the run stops with an explicit escalation.
- Release diffs compare file hashes, migrations, dependencies, and environment keys. The migration planner flags destructive patterns before the switch.
- Schedules, rollouts, and signed webhooks start the same controller, so every trigger shares locks, approvals, audit, and event vocabulary.
- The workflow engine exposes deployment nodes for package, verify, stage, switch, reload, health, deploy, rollback, and prune. A seeded zero-downtime template composes the common path.

