# ServerMind v2.0 — High-Level Plan

**Status:** Approved direction for implementation
**Goal:** A stable, enterprise-grade, local-first SSH control plane that lets many AI agents work on many servers concurrently through MCP, while the human operator keeps exclusive control over which servers are exposed.

---

## 1. Product Definition

ServerMind v2.0 is a local control plane with four surfaces:

1. **Operator Console** — a light-theme Next.js dashboard for managing server profiles, exposing servers, monitoring connections, granting access, running workflows, and reading the audit trail.
2. **Shared Backend** — a FastAPI service that owns SSH sessions, leases, persistence, audit, workflows, and real-time events.
3. **Universal MCP Gateway** — one MCP server exposed over Streamable HTTP and wrapped by a stdio bridge, usable from OpenCode, Claude Code, Cursor, VS Code/Copilot, Codex, and other MCP clients.
4. **Desktop Shell (future)** — an Electron wrapper that launches the FastAPI sidecar and displays the built console. The architecture and build layout are prepared for it from day one.

### Non-negotiable product rules

- Agents **cannot expose a server**. Only the operator can publish a profile to the agent board.
- An agent can see which servers are available, request access, and claim an available server.
- A claimed server is **leased exclusively** to one agent until released, expired, or revoked.
- Many agents can connect to the MCP gateway at the same time; the gateway is stateless per request and authenticates every request.
- One agent must never be able to execute on another agent's lease.
- Everything is loopback-only by default.
- No cloud dependency, no telemetry, no external service required.
- The system must remain usable with 100 concurrent agent clients and many parallel SSH sessions, bounded by host resources rather than architecture.

---

## 2. What v1.0 Already Does (Feature Parity Baseline)

The v2.0 implementation must preserve or intentionally replace every v1.0 capability:

- Saved SSH server profiles (PPK v2/v3, OpenSSH keys, password, sudo password, passphrase).
- Host-key pinning in a private known-hosts store.
- Multiple concurrent SSH sessions with transport and application keep-alive.
- Automatic reconnection with exponential backoff and jitter.
- Exec mode, multi-line script mode, and persistent PTY shell mode.
- Interactive web terminal over WebSocket.
- SFTP uploads with pipelined transfer and progress reporting.
- Local port forwarding / SSH tunnels.
- Live server statistics (CPU, memory, disk, load, uptime, network, processes).
- Audit log: persistent file, in-memory ring, live WebSocket stream, filtering, export.
- Operator dashboard, server profile editor, terminal, statistics, audit, settings.
- Workflows: visual node graph, variables, templates, execution history, terminal mirror, parallel execution.
- Workflow node types: trigger, command, script, write file, upload file, local path upload, local build, set variable, delay, validation, note.
- Application settings and configuration persistence.

### Deliberate v1.0 defects to fix

- Single-process assumptions and fragile shared runtime files.
- A global “active session” model that breaks multi-agent use.
- MCP tools that can expose servers directly.
- No agent identity, no lease ownership, no isolation.
- Global command queue that serializes unrelated servers.
- No real access-control boundary between agents.
- Mixed persistence between a JSON config and a Prisma cache in the UI.
- UI state coupled to a single MCP session.
- Prisma in the Node layer, which is hostile to Electron packaging.
- Ad-hoc workflow execution living in a Next.js API route.
- No universal MCP installation path.
- Weak error taxonomy and inconsistent empty/loading states.

---

## 3. Architectural Decisions

### 3.1 One authoritative backend

FastAPI is the only stateful service. It owns:

- SQLite persistence.
- SSH connection runtime.
- Server publication and leases.
- Command execution and audit.
- Workflows and executions.
- Agent API keys.
- WebSocket event distribution.
- Static hosting of the production console.

The Next.js application is a thin, fully client-rendered operator console. It does not own data or business logic.

### 3.2 No Prisma, no database access from Node

The v2.0 database is owned by Python through SQLAlchemy 2.x with SQLite in WAL mode. This removes the Prisma query-engine and generated-client problems that repeatedly break Electron packaging, and it guarantees one schema and one migration path. The frontend talks only to the FastAPI API.

### 3.3 Stateless MCP over Streamable HTTP plus a thin stdio bridge

- The canonical MCP endpoint is `/mcp` on the backend.
- It uses Streamable HTTP with stateless request handling, so any number of agents can connect, reconnect, or run in parallel without server-side MCP session affinity.
- Authentication is a per-agent bearer key on every request.
- For clients that only support stdio, a lightweight stdio MCP server forwards the same tool calls to the backend over HTTP using the same key.
- Tool definitions and semantics are identical across both transports.

### 3.4 Publication is an operator action; leases are agent actions

- **Profile** — stored SSH credentials and connection policy.
- **Published server** — a live SSH connection the operator has deliberately made available to agents.
- **Lease** — an exclusive, time-boxed claim by one agent on one published server.
- A published server has at most one active lease.
- Lease renewal is sliding and automatic on successful use.
- Expiry is swept continuously and also checked on every operation.
- The operator can revoke any lease, disconnect any published server, or disable an agent key immediately.

### 3.5 Unify session handling

A single SSH runtime manages every connection:

- Operator-published sessions.
- Operator workflow sessions.
- Terminal-only sessions.

Every connection has its own state machine, keep-alive engine, reconnect policy, command serialization, and optional PTY shell. No global queue, no global “current session”.

### 3.6 Local-first security model

- Bind to loopback only.
- Operator token generated per process and published through a protected runtime file.
- Agent keys stored as one-way hashes, shown once at creation.
- Credentials encrypted at rest with a local key file.
- Strict host-key verification with an application-owned trust store.
- CORS allowlist and origin checks.
- No secrets in logs; redaction filter applied.
- All access decisions are explicit and auditable.

### 3.7 Electron-compatible packaging

- Backend is a Python package with a stable console entry point and can be frozen with PyInstaller in one-folder mode.
- Frontend is a Next.js app that supports a static export for the desktop build, served by the FastAPI backend.
- Desktop build uses query-parameter routes for dynamic screens, so static export needs no per-record pre-rendering.
- Electron main process starts the backend sidecar, waits for health, then loads the backend-served console.
- Runtime data path is configurable; Electron passes an app-specific data directory.
- No Node native modules, no Prisma engine, no Python-in-ASAR problems.

### 3.8 Event-driven UI

The backend publishes every meaningful change over a single WebSocket event stream:

- Log entries.
- Connection state changes.
- Published server changes.
- Lease issued, renewed, expired, revoked.
- Access requests.
- Command lifecycle.
- Workflow execution and node progress.
- Upload progress.

The UI uses live events plus targeted query invalidation; polling is only a fallback.

---

## 4. Repository Shape

```
servermind-v2.0/
├── PLAN.md                     high-level plan (this file)
├── README.md                   quick start and operator guide
├── docs/                       architecture, MCP, security, desktop, API notes
├── backend/                    FastAPI service, SSH runtime, MCP, workflows, tests
├── frontend/                   Next.js operator console
├── desktop/                    Electron shell and packaging configuration
└── scripts/                    development, build, packaging, and release scripts
```

Package boundaries:

- `backend/servermind` is the installable Python package and CLI.
- `frontend` is a standalone Next.js project.
- `desktop` is a standalone Electron project that consumes both build outputs.
- `scripts` contains repeatable development and release entry points.

---

## 5. Backend Domain Model

### 5.1 Entities

| Entity | Purpose |
|---|---|
| ServerProfile | SSH target, credentials reference, keep-alive and reconnect policy |
| PublishedServer | Operator-approved live connection offered to agents |
| Agent | Named API credential with status and last-seen metadata |
| Lease | Exclusive time-boxed agent claim on a published server |
| AccessRequest | Agent request asking the operator to publish a profile |
| AuditEvent | Durable, queryable record of every meaningful action |
| Workflow | Saved node graph, variables, tags, metadata |
| WorkflowExecution | One run, its target, status, node logs, error |
| UploadArtifact | File stored by the operator for workflow use |
| DeploymentTarget | Declared application root, shared paths, supervisor, health gate, retention, and safety policy |
| DeploymentChannel | Named release stream, optionally tenant-scoped, with its own pointer and freeze state |
| DeploymentRelease | Immutable artifact, manifest, provenance, checksum, signature, migrations, and dependency fingerprint |
| DeploymentRun | One correlated attempt to put one release on one target, with phase and outcome |
| DeploymentStep | Per-phase status, duration, output, and failure reason |
| DeploymentLock | Exclusive mutation lock per target, independent of lease TTL |
| DeploymentApproval | Pending or resolved deploy decision, with optional two-person rule |
| DeploymentSchedule | Off-peak window, cron, or one-time deployment calendar |
| DeploymentRollout | Canary-first or parallel fleet rollout with a halt policy |
| DeploymentWebhook | Signed inbound deployment trigger |
| AppSetting | Persisted application configuration |
| ServerMetricSample | Time series used by analytics and sparklines |
| Tunnel | Active local port forward, its owner and endpoint |

### 5.2 Key invariants

- One active lease per published server, enforced in the database and in the service layer.
- A lease belongs to exactly one agent and cannot be transferred.
- Commands require a valid, unexpired lease owned by the caller, or an operator action.
- A profile cannot be deleted while referenced by a live published server.
- A published server cannot exist without a live or reconnecting connection.
- Agent keys are never recoverable after creation.
- Credentials are never returned by any API.
- Every state transition is legal, logged, and evented.

### 5.3 State machines

**Connection:** DISCONNECTED → CONNECTING → CONNECTED → RECONNECTING → CONNECTED or FAULT; explicit disconnect returns to DISCONNECTED.

**Published server:** OFFLINE → CONNECTING → AVAILABLE or FAULT; AVAILABLE can become LEASED; LEASED returns to AVAILABLE on release, expiry, or revoke.

**Lease:** ACTIVE → RELEASED, EXPIRED, or REVOKED. Renewal extends expiry but does not change status.

**Access request:** PENDING → APPROVED or REJECTED; approval may create a published server.

**Workflow execution:** PENDING → RUNNING → SUCCEEDED, FAILED, or CANCELLED.

**Deployment run:** PENDING or BLOCKED → RUNNING → SUCCEEDED, FAILED, ROLLED_BACK, or CANCELLED; a health failure after the switch rolls back automatically unless the migration plan is irreversible.

**Deployment lock:** ACTIVE → RELEASED, EXPIRED, or BROKEN. Only one ACTIVE lock may exist per target.

---

## 6. MCP Contract

### 6.1 Agent-facing tools

| Tool | Purpose |
|---|---|
| list_servers | List published servers, availability, aliases, and current lease ownership summary |
| request_server_access | Ask the operator to publish a profile; creates an access request |
| claim_server | Acquire an exclusive lease on an available published server |
| renew_lease | Extend a lease explicitly |
| release_lease | Release a lease early |
| get_lease_status | Inspect own lease, TTL, and connection health |
| list_my_leases | List all leases owned by the calling agent |
| execute_command | Run one command on a leased server |
| execute_script | Run a multi-line script on a leased server |
| upload_file | Upload a local file to a leased server with progress metadata |
| get_server_stats | Read live system statistics for a leased server |
| send_terminal_input | Send input to the leased server's persistent shell |
| read_logs | Read audit events visible to the calling agent |
| list_deploy_targets | List targets the operator has enabled for agent deployment |
| preview_deployment | Validate a target and release and show the planned phases |
| start_deployment | Start a deploy with a deploy-capable lease and target grant |
| get_deployment | Read phase status, health results, and failures |
| list_releases | Inspect retained releases and manifests |
| rollback_deployment | Restore a retained release under the same guards |

### 6.2 Agent-visible errors

Errors are structured and actionable: invalid key, lease required, lease not owned, lease expired, server busy, server unavailable, command timeout, upload failure, access request rejected, rate limited.

### 6.3 Universal installation

The CLI generates ready-to-use configuration for:

- OpenCode
- Claude Code
- Claude Desktop
- Cursor
- VS Code / GitHub Copilot
- Codex-style clients
- Generic stdio clients
- Generic Streamable HTTP clients

The operator console also provides a “Connect an Agent” page with copyable commands and configuration snippets.

---

## 7. Operator Console Design

### 7.1 Visual direction

Light theme only. Warm off-white canvas, white cards, deep teal and coral-orange accents, dark navy data visuals, generous spacing, crisp 1px borders, soft elevation, rounded cards, dense but calm data presentation. Sidebar with grouped navigation and an animated active indicator. The layout follows the supplied reference: fixed left rail, top utility bar, page title with status chips, KPI cards with mini visualizations, large analytical cards, quick-action cluster, and activity feeds.

### 7.2 Primary screens

1. **Overview** — live KPIs, availability, lease pressure, command throughput, recent activity, pending access requests, quick actions.
2. **Servers** — profile CRUD, credential upload, connection policy, publish/unpublish, connection test, per-profile history.
3. **Sessions** — every live connection, state, latency, keep-alive health, lease owner, terminal entry point, disconnect/reconnect.
4. **Access** — pending agent access requests, approve-and-publish, reject, agent context.
5. **Agents** — create/revoke keys, scopes, last seen, active leases, per-agent audit.
6. **Terminal** — xterm.js terminal with session switcher, reconnect, copy, clear.
7. **Workflows** — gallery, builder, run, history, parallel launch.
8. **Analytics** — host metrics, command volume, lease utilization, error rate, sparklines.
9. **Audit** — filterable live log with export and detail drawer.
10. **Deployments** — targets, release registry, live phase timeline, approvals, channels, schedules, rollouts, drift, locks, and one-click rollback.
11. **MCP Setup** — transport choice, per-client snippets, health checks.
12. **Settings** — ports, retention, security, data directory, backups, deployment policy.

### 7.3 Motion and loading

- Page-level fade/slide transitions.
- Staggered card entrances.
- Animated sidebar active pill.
- Number count-up for KPIs.
- Chart line draw and bar growth.
- Hover lift on interactive cards.
- Status pulse for connecting/reconnecting.
- Custom skeletons per surface: KPI cards, server grid, session table, workflow gallery, terminal frame, audit rows, analytics charts.
- Reduced-motion support.
- No layout shift when data arrives.

### 7.4 Accessibility

- Keyboard-operable navigation and dialogs.
- Visible focus rings.
- Semantic headings and landmarks.
- Color is never the only status signal.
- Minimum contrast targets for body and muted text.
- Screen-reader labels for icon-only controls.

---

## 8. Workflow Subsystem

- Workflows are stored and executed by the backend, not by the UI server.
- The UI is a React Flow canvas that edits JSON and calls the workflow API.
- Execution is asynchronous, persisted, and streamed over WebSocket.
- Node execution supports sequential topological order, branch-aware conditions, validation gates, cancellation, and per-node logs.
- Upload nodes use the same SFTP pipelining and progress model as operator uploads.
- Local build and local path upload run on the backend host (the operator machine).
- Parallel runs: one workflow across many sessions, or many workflows across many sessions, with per-run isolation.
- Execution history is durable across restarts.
- Templates are seeded on first run and remain editable copies.

### 8.1 Observability Subsystem

- One trace per intent across HTTP, MCP, SSH, and workflow nodes, with a correlation id echoed to clients.
- Audit entries form a SHA-256 hash chain; operators can anchor the head and verify the chain from the console.
- Prometheus is exposed on loopback for standard scraping, and OTLP JSON plus JSONL/CEF/syslog exports fit existing stacks.
- SLOs, anomaly detection, cost attribution, latency histograms, lease contention, and capacity forecasts are computed from the operational tables rather than a second telemetry database.
- Alert rules can deliver to chat, email, or webhook channels; every attempt and failure is recorded.
- Session recordings can be replayed command by command, and saved searches provide reusable filters with a live tail.

### 8.2 Deployment Subsystem

- A deployment target declares the application root, releases and shared directories, supervisor, healthy endpoint, retention, channels, and approval policy.
- Heavy work stays on the operator machine. The packaged artifact is immutable, checksum-addressed, HMAC-signed, and send over the existing SFTP runtime.
- Phase order is preflight, quality gate, build, package, transfer, verify, stage, dependencies, migrations, atomic switch, graceful reload, health gate, smoke suite, promote, prune, and notify.
- The live `current` pointer is untouched until the artifact is staged and verified. The switch is a single atomic symlink replacement.
- Health failure after the switch restores the previous release and reloads it. An irreversible migration stops before the switch and escalates instead of pretending a code rollback is safe.
- Every target has one mutation lock, independent of lease TTL. Stale locks expire and only the operator can break them, with an audit entry.
- Releases can be promoted to another environment without rebuilding, rolled back to any retained release, pinned per target or channel, and frozen during an incident.
- The migration planner flags destructive expand-and-contract violations, the release diff reports files, migrations, dependencies, and environment keys, and drift detection compares the declared layout with the observed target.
- Deployment calendars, canary-first fleet rollouts, signed webhooks, and chat or email notifications reuse the workflow, fleet, and observability layers.
- Agent deployment is off by default per target, requires a deploy-capable lease or an explicit grant, and never permits target creation, publishing, or forced rollback.

---

## 9. Security Plan

### 9.1 Threat model

Protect against other local users, malicious web pages targeting loopback, accidental cross-agent access, credential leakage in logs, and unapproved SSH exposure. Remote network attackers are out of scope because the service binds to loopback; if a user later opts into remote access, TLS and a reverse proxy become mandatory and are documented as unsupported defaults.

### 9.2 Controls

- Loopback bind and Host/Origin validation.
- Operator bearer token, short-lived per process, runtime file restricted to the owner.
- Agent keys with SHA-256 hashing, prefix lookup, revocation, optional expiry, and last-used tracking.
- Per-request authorization on every agent and operator endpoint.
- Lease ownership checked on every command, upload, terminal write, and stats call.
- Credential encryption at rest with a local Fernet key.
- Strict SSH host-key verification.
- No agent access to profile secrets or SSH key paths.
- Audit redaction for tokens, keys, passwords, and key material.
- Rate limiting per agent key for MCP and command endpoints.
- Request size limits on uploads and MCP bodies.
- Path traversal protection for uploads and artifact storage.
- CSP and security headers on the served console.
- Dependency and secret scanning in the release checklist.
- Deployment artifacts exclude environment files and are scanned for secret patterns before packaging.
- The deploy user owns the application tree, the shared environment file stays mode 600, and sudo is limited to the declared reload command.
- Release ids and remote paths are generated by the system and validated against the target root; agent-supplied shell fragments are never interpolated.
- Agent deployment requires both the deploy scope and a per-target operator grant or a deploy-capable lease.

---

## 10. Reliability Plan

- Per-connection command queues with bounded output and per-command timeouts.
- Connection-level locking so unrelated servers never block each other.
- Keep-alive plus reconnect with jitter; state changes are evented, never silent.
- SQLite WAL, busy timeout, foreign keys, and transactional lease acquisition.
- Idempotent schema migration at startup with backup before upgrade.
- Graceful shutdown: stop accepting work, release shells, close SSH transports, flush audit, close DB.
- Crash recovery: published servers and leases are persisted; on startup the backend reconciles orphaned state.
- Bounded in-memory buffers and rotating file logs.
- Health endpoint with subsystem checks.
- Structured error taxonomy and stable API error codes.
- No fire-and-forget operations that can lose audit records.
- Deployment locks expire on a configured TTL and are released on every exit path; a stale lock is operator-breakable and audited.
- Deployment checkpoints and phase steps are persisted, so a restart leaves an honest record of where a run stopped.

---

## 11. Performance Plan

- Stateless MCP means agents do not hold server resources while idle.
- One event stream per operator UI, not per agent.
- Per-server command queues avoid global head-of-line blocking.
- Thread offloading for all blocking SSH and filesystem work.
- Connection pooling at the HTTP client and DB layers.
- Indexed audit and metric tables for time-range queries.
- Retention policies for audit, metrics, executions, and artifacts.
- Streaming uploads and downloads where practical.
- Frontend code splitting per route; heavy canvas and xterm loaded on demand.
- Query caching and targeted invalidation; avoid full-page polling.
- Virtualized long lists where volume justifies it.

**Targets:** API reads under 100 ms locally at p95, command dispatch overhead under 50 ms excluding SSH, first paint under 1.5 s on a normal laptop, and stable operation with 100 connected agents and 20+ simultaneous SSH sessions.

---

## 12. Testing and Quality Gates

- Unit tests: encryption, token hashing, lease invariants, state machines, schema migrations, workflow graph ordering and conditions.
- Integration tests: FastAPI test client with a fake SSH runtime; lease race test with concurrent claims.
- MCP tests: tool listing, auth rejection, claim/execute/release flow over the HTTP transport.
- Frontend checks: TypeScript strict build, lint, production build, route smoke tests.
- Manual acceptance: expose, claim, command, terminal, upload, workflow, revoke, disconnect, restart recovery.
- Packaging check: backend frozen executable starts, serves the built console, MCP endpoint answers.
- Definition of done for every feature: typed API, audit event, UI states, error path, and test coverage.

---

## 13. Delivery Phases

### Phase 0 — Foundation and plan

- Record this plan.
- Establish repository layout, tooling, linting, environment files, and dev scripts.
- Define shared types and error taxonomy.

### Phase 1 — v1.0 parity core

- Persistence layer and migrations.
- Profile management and encrypted credentials.
- SSH runtime with exec, script, shell, keepalive, reconnect, SFTP, tunnels.
- Operator API and WebSocket events.
- Audit logging.
- Light-theme dashboard shell and the primary operator screens.
- Direct parity features: profiles, sessions, terminal, stats, logs, settings.

### Phase 2 — MCP 2.0 and multi-agent leasing

- Agent keys and authentication.
- Published servers and access requests.
- Lease acquisition, renewal, expiry, revocation, and ownership checks.
- Streamable HTTP MCP endpoint and stdio bridge.
- Universal client configuration generator.
- Agent console pages and live lease events.
- Concurrency and isolation tests.

### Phase 2.5 — Fleet operations (shipped)

- Inventory imports, approval-gated discovery, groups, and bulk operations.
- Bastion chains, credential and certificate expiry, host-key trust, preflight.
- Runbooks, health scores, maintenance mode, blueprints, topology, inventory, and drift.
- Metric snapshots and trend alerts, session recordings, decommissioning, environment guards, and address drift.
- Console Fleet workspace and read-only MCP fleet tools.

### Phase 3 — Workflow subsystem (shipped)

- Workflow persistence, builder, templates.
- Backend execution engine with all node types.
- Execution history, live progress, cancellation.
- Parallel execution.
- Artifact uploads and local build integration.
- Parallel DAG levels, conditional branches, retries, timeouts, compensation, checkpoints, replay, approvals, pause/resume/step, typed contracts, runtime secrets, triggers, versioning, dry runs, snippets, execution diff, resource limits, and server-pool loops.

### Phase 3.5 — Deployment and release engineering (shipped)

- Deployment targets, channels, immutable releases, manifests, and provenance.
- Native pipeline from preflight through package, transfer, verify, stage, migrate, atomic switch, reload, health, promote, prune, and notify.
- Health-gated automatic rollback, migration planning, release diff, drift, parity, and retention.
- Approvals with an optional two-person rule, independent deployment locks, freeze windows, pinning, and signed webhooks.
- Off-peak calendars, canary-first and parallel fleet rollouts, secret rotation, and deployment notifications.
- Console Deployments workspace and scope-gated MCP deploy tools.

### Phase 3.6 - Data and persistence (shipped)

- Optional PostgreSQL behind the same repository layer, with SQLite remaining the desktop default.
- Domain-event outbox with signed delivery, retries, dead-letter replay, and delivery health.
- WAL-safe backups, integrity verification, staging or active restore, and point-in-time recovery.
- Per-table retention, compressed cold archives, and restore from archive.
- Versioned migration history with rollback notes and startup compatibility refusal.
- Encryption key-ring rotation with resumable in-place re-encryption across every encrypted column.
- Isolated workspaces, validated import/export bundles, an analytics read replica, and a Data & recovery console workspace.

### Phase 3.7 - Developer platform (shipped)

- Official Python and TypeScript SDKs with typed errors, idempotency keys, agent-key calls, and async support.
- Expanded CLI for profiles, leases, runs, deploys, logs, doctor, completions, and a local mock SSH/SFTP sandbox.
- OpenAPI export and generated endpoint maps for both SDKs.
- Local plugins and `servermind.plugins` entry points that register custom workflow nodes and scoped MCP tools.
- Signed webhook delivery attempts, retries, dead-letter replay, and a delivery audit trail.
- GitHub App webhook mapping with repository, branch, and event selectors.
- Pulumi provider, VS Code extension, published fixtures and contract tests, and reference applications.

### Phase 3.8 - Integrations (shipped)

- One operator-configured provider catalog with encrypted secret references and delivery history.
- Repository webhooks for GitHub, GitLab, and Bitbucket.
- Chat, email, push, and incident providers: Slack, Teams, Discord, Telegram, ntfy, generic webhook, PagerDuty, Opsgenie, Home Assistant.
- Issue creation for Jira and Linear.
- S3-compatible artifact upload with SigV4 and secret backends for Vault, 1Password, and Bitwarden.
- Operations bridges: Ansible inventory/playbook, Terraform state inspection, Grafana provisioning, Cloudflare DNS/tunnel, read-only Kubernetes and Proxmox inventory, and Kafka/NATS event publishing.
- Integrations console with configure, test, send, and activity views.

### Phase 3.9 - Operator experience (shipped)

- Intent-first command center with configurable widgets, heatmaps, release timeline, topology preview, and onboarding.
- Tiled terminal layouts, remote file browser/editor with diff, runbook runner, and side-by-side comparison.
- Saved views, global object search, keyboard-first navigation, and a shortcut sheet.
- Installable PWA shell with an offline fallback, contextual help, and a notification center with acknowledgement.
- English/Spanish/Arabic UI with RTL, density and motion preferences, three light palettes, accessibility pass, and master-detail split views.

### Phase 3.10 - Desktop distribution (shipped)

- Signed-build pipeline hooks for Windows, macOS, and Linux; unsigned local builds remain explicit.
- Staged auto-updates with a configurable generic feed and rollout bucket.
- Tray status and quick actions, native notifications, launch at login, and close-to-tray.
- Remote backend mode, offline read-only shell, multiple windows, and `servermind://` deep links.
- Portable data directory beside the executable and opt-in local crash diagnostics.
- Headless `servermind headless` mode for a home server, loopback-only by default.

### Phase 3.11 - AI-native assistance (shipped)

- Local, deterministic assistance grounded in audit, deployment, workflow, metric, and topology evidence.
- Natural-language workflow drafts, command explanation, incident triage, anomaly detection, and runbook synthesis.
- Policy-bound self-healing with suggest, approve, execute, and self_heal levels.
- Per-server agent memory, semantic search, deploy risk scoring, and change-impact analysis.
- Release notes, postmortems, chat-ops through MCP, evaluation suites, tool-contract regression checks, and decision traces.

### Phase 3.12 - Collaboration (shipped)

- Comments on runs, releases, incidents, and sessions; shift handoff notes with acknowledgement.
- Presence heartbeats, scoped expiring share links, and a read-only shared-view page.
- Quorum approvals with per-operator votes, on-call rotations, and escalation policies.
- Incident channels linked to runs/deployments, team workspace grants, audit review sign-off, and postmortem templates tied to timelines.

### Phase 3.13 - Scale and performance (shipped)

- Durable background jobs with a configurable worker pool and queue backend abstraction.
- Connection-pool stats, per-agent admission/backpressure visibility, and fair-scheduling reporting.
- Bounded output spill-to-disk, TTL response cache, event-bus counters/filters, and stateless gateway metadata.
- Monthly metric rollups for partitioned reporting and a repeatable concurrency load harness.

### Phase 3.14 - Reliability and operations (shipped)

- Desktop supervisor with backoff restart and a manual tray restart.
- Boot reconciliation for orphaned jobs, leases, tunnels, and interrupted runs, with checkpoint resume.
- Per-host circuit breakers, failure-isolated event delivery, and subsystem degradation reporting.
- Fault-injection chaos harness, safe automated runbooks, and scheduled verified restore drills.
- Synthetic self-monitoring with bounded history, dependency checks, and SLO error-budget alerts.

### Phase 3.15 - Ecosystem and adoption (shipped)

- Template gallery across workflows, deployment recipes, runbooks, and examples.
- Guided v1.0 import with validation, redacted preview, and explicit publishing.
- Loopback demo fleet with automatic cleanup.
- Searchable in-console docs, walkthroughs, and a checksum-verified community registry.
- Reference application, benchmark suite with published local results, showcase, and certification checklist.

### Phase 3.16 - Operator learning (shipped)

- A one-directional Help workspace that teaches the whole system from first profile to fleet operations.
- Thirty-one page-linked lessons with a reason, numbered steps, success checks, and practical cautions.
- A page-by-page guide for every console workspace and tickable playbooks for common jobs.
- Per-browser progress with resume, reset, reduced-motion support, and deep links into the documentation set.

### Phase 4 - Analytics, polish, and hardening

- Metrics sampling and analytics charts.
- Custom skeletons and motion pass.
- Accessibility pass.
- Rate limiting, retention, backup and restore.
- Security review and redaction audit.
- Performance validation.

### Phase 5 — Desktop readiness

- Static frontend export.
- Backend static hosting.
- Electron main/preload, sidecar lifecycle, single-instance lock, crash recovery.
- electron-builder configuration and PyInstaller build script.
- Desktop smoke test.

### Phase 6 — Release readiness

- Documentation set: quick start, operator guide, MCP integration, security, desktop, troubleshooting.
- Migration notes from v1.0.
- Release checklist and versioning.

---

## 14. Risks and Mitigations

| Risk | Mitigation |
|---|---|
| MCP SDK API changes across versions | Pin a tested SDK range, isolate MCP adapters, contract-test both transports |
| SQLite write contention under many agents | WAL mode, short transactions, busy timeout, indexed writes, batched audit |
| SSH library thread-safety limits | One connection per session, per-session command serialization, no shared channels |
| Lease races | Database uniqueness plus transactional service logic plus concurrency test |
| Agent keys leaking into configs | Hashed at rest, prefix display only, revoke instantly, redaction in logs |
| Credential leakage | Encrypted at rest, never returned, redaction, no secret in events |
| Electron + Python packaging | Sidecar architecture, one-folder PyInstaller build, no Prisma, explicit data directory |
| Frontend static export limits | Query-parameter routes, client-only data fetching, no server-only features |
| Long-running workflows blocking the API | Background executor, per-run task, cancellation token, progress events |
| UI complexity | Shared design tokens, reusable primitives, skeleton variants, strict types |
| Backward compatibility | v1.0 remains untouched as reference until v2.0 is accepted |

---

## 15. Acceptance Criteria

The v2.0 baseline is accepted when:

1. An operator can create a profile, publish it, and see it as available.
2. A second agent key can be created and used from OpenCode and Claude Code without interfering with the first.
3. An agent cannot publish a server, cannot claim a busy server, and cannot execute on another agent's lease.
4. Two agents can work on two published servers simultaneously; 100 MCP clients can connect and list servers concurrently.
5. Lease expiry and revocation cut off access immediately.
6. Commands, scripts, terminal input, uploads, stats, and workflows behave as specified.
7. Every action appears in the audit log with actor, target, outcome, and correlation ID.
8. The console has no generic dark-theme remnants, no unstyled loading states, and no layout shift.
9. The backend and frontend build cleanly, tests pass, and a restart preserves profiles, published intent, leases, workflows, and settings consistently.
10. The desktop shell can launch the backend sidecar and the built console.

---

## 16. Explicit Non-Goals for v2.0

- Multi-user cloud tenancy and remote internet exposure.
- OAuth identity provider integration.
- Mobile application.
- Kubernetes orchestration.
- Agent-to-agent messaging.
- A plugin marketplace.
- Replacing the operator's SSH server hardening.

These are deferred, not rejected; the boundaries above are designed so they can be added without rewriting the core.
