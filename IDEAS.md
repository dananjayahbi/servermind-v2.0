# ServerMind — Expansion & Feature Catalogue

**Purpose:** a single place to collect every credible way to make ServerMind deeper, safer, and more useful — without losing the properties that make it good: local-first, operator-controlled, agent-safe, fast, and calm.

**How to read this:** each domain has a short premise, then a table of ideas with stable IDs. IDs are meant to be referenced in issues, plans, and discussions. The last sections turn the catalogue into a sequence and state what I would build first.

**Status:** living document. Nothing here is committed scope. `PLAN.md` remains the committed v2.0 baseline.

---

## 0. The North Star

ServerMind should become the **control plane between intent and infrastructure**:

- A human states intent once — a workflow, a deployment, a policy.
- Many agents execute that intent in parallel, each inside an exclusive, auditable boundary.
- Nothing reaches a server that the operator did not deliberately expose.
- Every action is reproducible, reversible, and explainable after the fact.

The current v2.0 already has the hardest primitive right: **exclusive leases on operator-published servers**. Almost every idea below is a way to compound that primitive rather than work around it.

---

## 1. Flagship Direction (Cited)

> **DEP-00 — Operator's native zero-downtime CI/CD architecture.**
> This is the operator's own concept and the main capability the system should grow into. The canonical specification lives in [`REFERENCES/zero_downtime_native_ci_cd_architecture.md`](REFERENCES/zero_downtime_native_ci_cd_architecture.md), rewritten to be ServerMind-native.
> Core idea: build and test heavy artifacts on the operator's machine, transfer immutable releases, and switch a `current` symlink atomically on the target with a graceful service reload — near-zero downtime, one-second rollback, no Docker, no paid runners.

Everything in the Deployment & Release Engineering domain below is intended to support that cited idea, not replace it.

---

## 2. Agent & MCP Surface

**Premise:** the MCP gateway is the product's front door for agents. Today it is a clean, flat tool list. The next step is a contract that stays safe as agents become more autonomous and tasks become longer than a single tool call.

| ID | Idea | What it unlocks |
|---|---|---|
| AGT-01 | Tool profiles bundled per agent role: observer, operator, deployer, incident responder | Least privilege without hand-picking 20 scopes per key |
| AGT-02 | Per-agent instructions and capability manifest returned at initialize | Agents discover what they may do instead of guessing |
| AGT-03 | Streaming progress notifications for long commands, uploads, and deploys | No more timeouts that hide real progress |
| AGT-04 | Async job model: submit, poll, cancel, list for long-running work | Agents can start a 40-minute deploy and keep working |
| AGT-05 | Idempotency keys on every mutating tool | Safe retries after a dropped connection |
| AGT-06 | Typed output schemas for every tool result | Reliable parsing and fewer hallucinated fields |
| AGT-07 | Dry-run and plan mode for commands, workflows, and deployments | See the blast radius before touching a server |
| AGT-08 | Command explain tool: what it does, what it touches, how risky it is | Human and agent review before execution |
| AGT-09 | MCP resources for inventories, runbooks, release notes, and logs | Read-only context without burning tool calls |
| AGT-10 | MCP prompts for guided runbooks and incident playbooks | Consistent agent behaviour across clients |
| AGT-11 | Elicitation and sampling for human-in-the-loop approvals | The protocol itself can ask the operator |
| AGT-12 | Per-agent rate, concurrency, and output budgets | One noisy agent cannot starve the rest |
| AGT-13 | Tool allowlists plus argument-level policies (host, path, command pattern) | Policy that is finer than a scope string |
| AGT-14 | Batch tool calls scoped to a single lease | Multi-step operations without interleaving |
| AGT-15 | Read-only SFTP tools: list, stat, read, search | Agents can inspect before they modify |
| AGT-16 | Directory sync tool with excludes and checksum mode | Efficient, repeatable artifact pushes |
| AGT-17 | Agent-scoped tunnels and port forwards with automatic teardown | Debugging without manual cleanup |
| AGT-18 | Service management tools restricted to a declared unit allowlist | Restart a known service, not the machine |
| AGT-19 | Agent self-diagnostics: scopes, quotas, leases, connectivity | Agents can fix their own setup problems |
| AGT-20 | Machine-readable error catalogue with remediation hints | Fewer dead ends, better autonomous recovery |
| AGT-21 | MCP federation: one gateway in front of several ServerMind instances | A single endpoint for a home lab plus remote boxes |
| AGT-22 | Workspace or task context object passed across tool calls | Continuity for stdio clients that cannot hold state |
| AGT-23 | Result pagination and explicit truncation contracts | Large logs without breaking clients |
| AGT-24 | Tool versioning with deprecation windows | Clients can upgrade without a flag day |

**Shipped in the MCP platform batch:** AGT-01 through AGT-03 and AGT-05 through AGT-24. AGT-04 (async job submit/poll/cancel) remains open because long-running work is currently driven by leases and progress notifications.

---

## 3. Leasing & Scheduling

**Premise:** exclusive leases solved correctness. The next layer is fairness, predictability, and throughput when many agents want few servers.

| ID | Idea | What it unlocks |
|---|---|---|
| LSE-01 | Wait queues with FIFO, priority, and fair-share scheduling | Predictable access instead of retry storms |
| LSE-02 | Reservations and scheduled leases | Plan a maintenance window in advance |
| LSE-03 | Atomic lease bundles across several servers | Multi-tier work without partial claims |
| LSE-04 | Shared read-only leases for observation | One writer, many safe observers |
| LSE-05 | Operator-approved lease handoff between agents | Shift changes without losing context |
| LSE-06 | Preemption with checkpoint and resume | Urgent work can interrupt batch work |
| LSE-07 | Quotas per agent, role, and team | Capacity planning and abuse control |
| LSE-08 | Per-class TTL policies (prod shorter, lab longer) | Policy matched to risk |
| LSE-09 | Heartbeat renewal with a grace window | Fewer accidental expiries |
| LSE-10 | Lease intent annotations: task, ticket, expected duration | The operator knows why a server is busy |
| LSE-11 | Dead-agent detection and fast reclaim | No server stuck behind a crashed client |
| LSE-12 | Queue position and wait estimate in `list_servers` | Agents can choose to wait or move on |
| LSE-13 | Server pools and slot groups | Treat ten identical hosts as one capacity pool |
| LSE-14 | Affinity and anti-affinity rules | Reuse warm hosts or spread load deliberately |
| LSE-15 | Maintenance calendars and blackout windows | Deployments respect business hours |
| LSE-16 | Lease capability scopes: commands, files, deploy, terminal | A lease no longer implies every power |
| LSE-17 | Break-glass leases with mandatory justification | Emergency access that is still accountable |
| LSE-18 | Lease analytics: utilization, wait time, contention heatmap | Decide when to publish more capacity |

**Shipped:** LSE-01 through LSE-18. Safe hours and blackout windows stay disabled until the operator configures at least one window. Quotas default to unlimited. LSE-04 keeps one exclusive writer and allows many read-only observers.

---

## 4. Fleet & Server Management

**Premise:** a control plane becomes more valuable as the fleet grows. Profiles are the seed; inventory, topology, and lifecycle are the tree.

| ID | Idea | What it unlocks |
|---|---|---|
| FLT-01 | Import from `~/.ssh/config`, Ansible inventory, and CSV | Onboarding in minutes, not evenings |
| FLT-02 | Network discovery with an explicit approval step | Find forgotten hosts without silently trusting them |
| FLT-03 | Server groups, tags, and bulk operations | Fleet-scale actions that stay reviewable |
| FLT-04 | Bastion and ProxyJump chains | Reach private networks without exposing them |
| FLT-05 | Credential expiry tracking and rotation reminders | Fewer surprise lockouts |
| FLT-06 | Host-key change detection with a trust workflow | Security signal instead of a scary prompt |
| FLT-07 | Connection preflight: DNS, TCP, auth, sudo, disk, clock | Diagnose before publishing |
| FLT-08 | Per-server runbooks attached to the profile | Operational knowledge lives with the host |
| FLT-09 | Health score and trust badges per server | Quick triage across a large fleet |
| FLT-10 | Maintenance mode that pauses claims and deploys | Planned work without racing agents |
| FLT-11 | Server blueprints for repeatable provisioning | New host, same known-good baseline |
| FLT-12 | Fleet topology map with dependency edges | See blast radius before a change |
| FLT-13 | Installed package and service inventory snapshots | Answer "what is on this box" instantly |
| FLT-14 | Drift detection against a desired-state snapshot | Catch undocumented changes |
| FLT-15 | Scheduled metric snapshots and trend alerts | Capacity problems surface early |
| FLT-16 | Short-lived SSH certificates instead of static keys | Stronger auth with automatic expiry |
| FLT-17 | Explicit agent-forwarding policy per profile | Prevent key leakage through hops |
| FLT-18 | Jump-host session recording | Accountability across the chain |
| FLT-19 | Decommission workflow: drain, archive, revoke, delete | Clean lifecycle, no orphaned access |
| FLT-20 | Environment labels (prod, staging, dev) with policy guards | Impossible to deploy to prod by accident |
| FLT-21 | Address-change detection for dynamic hosts | DNS drift does not silently break trust |

**Shipped:** FLT-01 through FLT-21. Imports and discovery are preview/approval gated, maintenance blocks new claims and mutating actions, environment guards require approval for production by default, and recording is on by default. Discovery is private-range-only unless the operator changes the setting.

---

## 5. Deployment & Release Engineering

**Premise:** this is the flagship. DEP-00 is the cited operator idea; the rest are the supports that make it trustworthy at fleet scale.

| ID | Idea | What it unlocks |
|---|---|---|
| DEP-00 | **Operator's native zero-downtime CI/CD** — see the canonical reference document | Build locally, ship atomically, roll back in a second |
| DEP-01 | First-class release registry with artifact hash, commit, build metadata, and provenance | Every running release is identifiable |
| DEP-02 | Deployment targets as entities separate from profiles and leases | Deployment policy does not live in shell scripts |
| DEP-03 | Promote the same artifact across staging and production | No rebuild, no drift between environments |
| DEP-04 | Health-gated promotion with automatic rollback | Bad releases never stay live |
| DEP-05 | Canary and blue-green strategies | Smaller blast radius for risky changes |
| DEP-06 | Approval gates with optional two-person rule | High-risk deploys need a human |
| DEP-07 | Release diff: files, migrations, dependency changes, env keys | Understand the change before switching |
| DEP-08 | Migration planner that flags unsafe expand-and-contract patterns | Prevents code-rollback traps |
| DEP-09 | Drift detection between declared and actual target layout | The target does not silently diverge |
| DEP-10 | Off-peak scheduling and deployment calendars | Deploy when it is safe, not when it is convenient |
| DEP-11 | Parallel fleet rollout with halt-on-failure policy | Many servers, one decision point |
| DEP-12 | Deployment locks independent of lease TTL | Slow deploys cannot be interrupted by expiry |
| DEP-13 | Build cache and dependency-diff awareness | Fast pipelines that skip unnecessary installs |
| DEP-14 | Artifact signing and checksum verification at both ends | Tamper evidence in transit and at rest |
| DEP-15 | Generated release notes from commits and workflow logs | Communication is part of deployment |
| DEP-16 | Rollback to any retained release from the UI, CLI, or MCP | Recovery is a button, not a ritual |
| DEP-17 | Post-deploy smoke suite with per-stack presets | Verify behaviour, not just a 200 |
| DEP-18 | Environment parity checks before promotion | Catch missing variables and services |
| DEP-19 | Coordinated secret rotation during deploy | Rotate without a second outage |
| DEP-20 | Deploy webhooks and chat notifications | Everyone knows what shipped |
| DEP-21 | Retention and garbage collection policies per target | Disk usage stays flat |
| DEP-22 | Zero-downtime presets for Next.js, FastAPI, Django, Laravel, and Node | Correct reload semantics per stack |
| DEP-23 | Release pinning and freeze windows | Stop movement during an incident |
| DEP-24 | Multi-tenant release channels | Different tenants can run different versions deliberately |

**Shipped:** DEP-01 through DEP-24. Targets declare layout, supervisor, health gate, retention, channels, and approval policy. Releases are immutable, signed, manifest-backed, diffable, promotion-safe, cache-aware, and retained per target. The native pipeline runs preflight through the atomic switch, graceful reload, deep health gate, smoke suite, promotion, prune, and notification, rolls back on health failure, and stops before irreversible migrations. Locks are lease-independent, schedules and canary-first rollouts are operator-controlled, drift and parity checks compare intent with reality, and MCP deploy tools require a deploy scope, target grant, and lease.

**Shipped:** DAT-01 through DAT-12. SQLite remains the default; PostgreSQL is available behind the same SQLAlchemy repository layer through `SERVERMIND_DATABASE_URL`. The data plane adds a transactional domain-event outbox with HMAC-signed webhook delivery, retries, dead-letter replay, verified WAL-safe backups, WAL point-in-time recovery, per-table retention with compressed cold archives, versioned migration history with rollback notes, key-ring rotation with in-place re-encryption, isolated workspaces, portable export/import bundles, an analytics read replica, and startup refusal when the database schema is newer than the application. The console adds a Data & recovery workspace.

**Shipped:** ECO-01 through ECO-10. The console now has an Ecosystem workspace with a cross-kind template gallery (workflow, deployment, runbook, example), a guided v1.0 import that validates and previews without leaking secrets, a loopback demo fleet, searchable docs, storyboarded walkthroughs, a checksum-verified community registry, and an operator certification checklist. The repository adds a realistic reference app, a separate-process benchmark suite with published local results, and a showcase document.

**Shipped:** REL-01 through REL-12. The desktop shell now supervises its backend with 2s/5s/10s backoff and a tray restart. The backend reconciles orphaned jobs, leases, tunnels, and interrupted runs at boot, resumes checkpoints on demand or automatically, keeps per-host circuit breakers in the command path, isolates event-delivery failures, records subsystem degradations, runs a real fault-injection chaos harness, executes safe runbook diagnostics, schedules verified restore drills, samples synthetic health into a bounded history, checks dependencies at startup and on demand, and alerts on SLO error budgets. The console adds a Reliability workspace.

**Shipped:** SCL-01 through SCL-12. The API now uses a durable background-job queue with a configurable worker pool, queue backend selection (database/in-process/Redis), admission counters, TTL response caching, bounded output spill-to-disk, connection-pool stats, fair-scheduling visibility, monthly metric rollups, event-bus counters/filters, stateless gateway metadata, and a repeatable concurrency load harness. The console adds a Scale workspace.

**Shipped:** COL-01 through COL-10. Collaboration now includes comments on runs/releases/incidents/sessions, shift handoff notes with acknowledgement, presence heartbeats, scoped expiring share links, quorum approval votes, on-call rotations with escalation, incident channels tied to runs, team workspace grants, audit review sign-off, and postmortem templates linked to audit timelines. The console adds a Collaboration workspace and a read-only shared-view page.

**Shipped:** AIN-01 through AIN-16. Local, evidence-first assistance now includes natural-language workflow drafts, command risk explanation with side effects and reversibility, incident triage grounded in audit/deploy/workflow evidence, log anomaly detection, runbook synthesis from repeated successful commands, policy-bound self-healing with four autonomy levels, per-server agent memory, semantic search over audit/workflow/release history, deploy risk scoring, topology change-impact analysis, release notes and postmortems, chat-ops planning/execution through MCP, deterministic evaluation suites, tool-contract regression checks, and a decision trace for every suggestion or action. No external model is called.

**Shipped:** DSK-01 through DSK-13. Desktop distribution now has signing hooks for all three platforms, staged auto-updates, tray status and quick actions, native notifications, launch at login, remote backend mode, offline read-only shell, multiple windows, `servermind://` deep links, portable data beside the executable, opt-in local crash diagnostics, and a headless server command.

**Shipped:** UIX-01 through UIX-22. The console now has an intent-first command center with configurable widgets, a release timeline, activity heatmap, live topology preview, and guided intents; tiled terminal layouts saved locally; a remote file browser/editor with unified diff and audited writes; a typed runbook runner; saved views/filter sets; global object search; keyboard-first navigation with a shortcut sheet; an installable PWA shell with an offline fallback; English/Spanish/Arabic UI with RTL; a first-run onboarding wizard; guided empty states; an acknowledgement-based notification center; side-by-side server/release comparison; a contextual help drawer; an accessibility pass with skip links and focus management; density/motion preferences; three light palettes; and master-detail split views for file and high-volume work.

**Shipped:** INT-01 through INT-18. A single provider catalog covers GitHub, GitLab, and Bitbucket webhooks; Slack, Teams, Discord, Telegram, email, ntfy, generic/n8n, PagerDuty, Opsgenie, and Home Assistant; Jira and Linear; S3-compatible artifacts; Vault, 1Password, and Bitwarden secret resolution; Ansible inventory and guarded playbooks; Terraform state inspection; Grafana provisioning; Cloudflare DNS and tunnel config; read-only Kubernetes and Proxmox inventory; and Kafka or NATS event publishing. Every test, send, and action records a delivery row.

**Shipped:** DEV-01 through DEV-16. Official Python and TypeScript SDKs expose typed errors, idempotency keys, agent-key calls, and the full operational surface. The CLI covers profiles, leases, runs, deploys, logs, doctor, completions, and a local sandbox. OpenAPI exports and generated endpoint maps feed the SDKs. Plugins can register custom workflow nodes and scoped MCP tools through local modules or `servermind.plugins` entry points. Signed webhook deliveries now keep an attempt/dead-letter trail. GitHub App webhooks map repositories and branches to workflows. A Pulumi provider, VS Code extension, published fixtures and contract tests, and reference applications round out the platform.

---

## 6. Workflow Engine

**Premise:** the current engine is a sequential topological runner. Deployments, fleet operations, and agent autonomy all want real orchestration semantics.

| ID | Idea | What it unlocks |
|---|---|---|
| WFL-01 | True parallel branches with explicit fan-out and fan-in | Wall-clock time drops dramatically |
| WFL-02 | Loops, for-each, and matrix expansion | One graph, many targets |
| WFL-03 | Sub-workflows and reusable components | Composition instead of copy-paste |
| WFL-04 | Node-level retries with backoff and jitter | Transient SSH and network failures stop mattering |
| WFL-05 | Per-node and per-run timeouts with cancellation propagation | No runaway jobs |
| WFL-06 | Compensation and rollback steps | Multi-step changes become atomic in intent |
| WFL-07 | Checkpoint and resume | Long jobs survive restarts |
| WFL-08 | Deterministic replay from a checkpoint or node | Debug without re-running side effects |
| WFL-09 | Typed variables with schema validation | Fewer silent string bugs |
| WFL-10 | Secret references resolved at runtime, never stored in the graph | Safer sharing and export |
| WFL-11 | Approval nodes | Human decisions inside automation |
| WFL-12 | Pause, resume, and manual step-through | Operator can take the wheel |
| WFL-13 | Triggers: webhook, cron, git event, file watch, MCP, CLI | Automation starts where the work starts |
| WFL-14 | Conditional edges and a switch node | Real branching, not stop-or-continue |
| WFL-15 | Artifact collection nodes | Outputs become first-class inputs |
| WFL-16 | HTTP request node with auth profiles | Talk to APIs without shelling out |
| WFL-17 | Read-only database query node | Verification and reporting inside a run |
| WFL-18 | Notification node for chat, email, and webhooks | Close the loop |
| WFL-19 | Wait-for-condition node with polling and timeout | Coordinate with external systems |
| WFL-20 | Workflow versioning, drafts, and published versions | Edit safely, run deterministically |
| WFL-21 | Dry-run with mocked nodes | Test the graph before it touches anything |
| WFL-22 | Node template library and snippets | Faster authoring, consistent patterns |
| WFL-23 | Replay and diff two executions | Explain why this run differed |
| WFL-24 | Per-run resource limits and concurrency groups | Protect the host and the targets |
| WFL-25 | Workflow-level inputs and outputs contract | Reusable, callable automation |
| WFL-26 | Loop over server pools with per-target isolation | Fleet operations in one run |

**Shipped:** WFL-01 through WFL-26. The engine executes DAG levels in parallel with conditional edges, retries, timeouts, compensation, checkpoints, replay, approval pauses, typed inputs/outputs, loops and pool loops, sub-workflows, HTTP/database/notification/wait/artifact nodes, versioning, dry runs, snippets, trigger scheduling, and per-run limits.

---

## 7. Observability

**Premise:** the audit log is excellent for "what happened". The next layer answers "how is it behaving", "why is it slow", and "what will break next".

| ID | Idea | What it unlocks |
|---|---|---|
| OBS-01 | OpenTelemetry traces across agent, MCP, workflow, SSH, and target | One trace for one intent |
| OBS-02 | Prometheus metrics endpoint | Standard dashboards and alerting |
| OBS-03 | Per-server log tail and journald aggregation | Debug without opening a second terminal |
| OBS-04 | Incident timeline that merges events, commands, and deploys | Fast, coherent postmortems |
| OBS-05 | Alert rules with chat, email, and webhook channels | Problems find the operator |
| OBS-06 | SLOs and error budgets per service and target | Objective reliability conversations |
| OBS-07 | Anomaly detection on CPU, memory, disk, and command latency | Early warning, not postmortem |
| OBS-08 | Cost and resource attribution per agent and workflow | Know what automation costs |
| OBS-09 | Command latency histograms and p95 dashboards | Tune the runtime with evidence |
| OBS-10 | Lease contention and queue dashboards | Capacity decisions from data |
| OBS-11 | End-to-end correlation search by correlation ID | Follow one request through every layer |
| OBS-12 | Saved searches and live tail filters | Reusable operational views |
| OBS-13 | Session recording and playback | Review exactly what an agent did |
| OBS-14 | Tamper-evident audit with hash chaining | Evidence that survives scrutiny |
| OBS-15 | OTLP and SIEM export | Fit into an existing security stack |
| OBS-16 | Capacity forecasting from historical metrics | Plan before the disk fills |

**Shipped:** OBS-01 through OBS-16. The console adds a live Observability workspace with traces and waterfalls, correlation search, incident timelines, SLO error budgets, anomalies, cost attribution, latency histograms, contention dashboards, saved searches with live tail, recording playback, audit-chain verification and anchors, SIEM/OTLP export, capacity forecasts, and a Prometheus endpoint.

---

## 8. Security, Identity & Compliance

**Premise:** local-first is a strong default, but "enterprise-grade" eventually means multiple humans, stronger identity, and defensible evidence.

| ID | Idea | What it unlocks |
|---|---|---|
| SEC-01 | Multiple operator accounts | More than one human, still accountable |
| SEC-02 | Role-based access control with custom roles | Least privilege for people too |
| SEC-03 | OIDC and SSO login | Central identity, no shared tokens |
| SEC-04 | TOTP and WebAuthn second factor | Stronger operator auth |
| SEC-05 | Secrets vault with references instead of inline values | Rotation without editing workflows |
| SEC-06 | Policy engine for commands and targets | Rules, not tribal knowledge |
| SEC-07 | Command allow, deny, and review lists | Hard boundaries for agents |
| SEC-08 | Dangerous-command confirmation and escalation | A human sees the risky ones |
| SEC-09 | Sudo brokering with per-command grants | Root without handing over root |
| SEC-10 | Session recording with automatic secret redaction | Reviewable without leaking |
| SEC-11 | Tamper-evident, append-only audit | Compliance evidence |
| SEC-12 | Envelope encryption with key rotation | Long-term credential hygiene |
| SEC-13 | Per-agent IP and network allowlists | Contain a leaked key |
| SEC-14 | mTLS for an optional remote-access mode | Safe beyond loopback |
| SEC-15 | Signed plugins and custom tools | Extensibility without supply-chain trust |
| SEC-16 | Artifact and dependency signature checks | Build provenance |
| SEC-17 | Data classification and retention rules | Know what must be deleted and when |
| SEC-18 | Documented break-glass procedure | Emergency access without chaos |
| SEC-19 | Compliance evidence export | Audits become an export, not a project |
| SEC-20 | Upload secret scanning | Catch leaks before they reach a host |
| SEC-21 | Least-privilege database accounts for workflow queries | Read-only means read-only |
| SEC-22 | Sandboxed local builds (WSL or a disposable VM) | Untrusted build scripts cannot touch the host |
| SEC-23 | Prompt-injection defenses: treat tool output as data, never instructions | Agent safety at the protocol boundary |
| SEC-24 | Per-tool output sanitization and size limits | Contain hostile server responses |

---

## 9. Data & Persistence

**Premise:** SQLite is the right default for a local desktop product. Growth should be a choice, not a rewrite.

| ID | Idea | What it unlocks |
|---|---|---|
| DAT-01 | Optional PostgreSQL backend behind the same repository layer | Team and server deployments |
| DAT-02 | Event store with an outbox pattern | Reliable integrations and replay |
| DAT-03 | Scheduled backups with verification | Restore confidence, not just backup files |
| DAT-04 | Point-in-time recovery via WAL archiving | Undo a bad migration |
| DAT-05 | Per-table retention policies | Bounded growth |
| DAT-06 | Versioned schema migrations with rollback notes | Safe upgrades |
| DAT-07 | Encryption key rotation with re-encryption jobs | Long-lived deployments |
| DAT-08 | Multiple workspaces or environments in one install | Separate contexts without separate apps |
| DAT-09 | Full workspace import and export | Portable, reviewable state |
| DAT-10 | Read replica for analytics queries | Heavy charts do not slow operations |
| DAT-11 | Cold archival for old audit and metrics | Keep history without hot storage |
| DAT-12 | Schema compatibility checks at startup | Refuse to run against a newer database |

---

## 10. Developer Platform & Extensibility

**Premise:** the system becomes a platform when other people can build on it without forking it.

| ID | Idea | What it unlocks |
|---|---|---|
| DEV-01 | Official Python SDK | Scripting against the full API |
| DEV-02 | Official TypeScript SDK | Integrations and custom consoles |
| DEV-03 | Expanded CLI: profiles, leases, runs, deploys, logs, doctor | Terminal-first operators |
| DEV-04 | OpenAPI-generated clients and typed errors | Correct clients for free |
| DEV-05 | Signed webhooks with retries and dead-letter handling | Reliable event consumers |
| DEV-06 | Python plugin API via entry points | Extend without patching core |
| DEV-07 | Custom workflow node SDK | Domain-specific automation |
| DEV-08 | Custom MCP tool registration | Expose internal capabilities safely |
| DEV-09 | Local development sandbox with a mock SSH fleet | Fast, safe contribution |
| DEV-10 | Terraform or Pulumi provider | Infrastructure-as-code for ServerMind itself |
| DEV-11 | GitHub App for repository-aware workflows | Context where code lives |
| DEV-12 | VS Code extension for lease and run status | Stay in the editor |
| DEV-13 | Shell completions for PowerShell, bash, and zsh | Small, daily quality |
| DEV-14 | API versioning and deprecation policy | Stable integrations |
| DEV-15 | Published test fixtures and contract tests | Third parties can trust the contract |
| DEV-16 | Reference applications and starter templates | Show, don't explain |

---

## 11. Integrations & Automation

**Premise:** ServerMind should be the place work is orchestrated, not another island.

| ID | Idea | What it unlocks |
|---|---|---|
| INT-01 | GitHub, GitLab, and Bitbucket webhooks | Deploy on merge, with policy |
| INT-02 | Slack and Microsoft Teams notifications and approvals | Decisions where people already are |
| INT-03 | Discord and Telegram notifications | Hobby and community setups |
| INT-04 | Jira and Linear issue linking | Trace a change to its reason |
| INT-05 | PagerDuty and Opsgenie escalation | Incident routing |
| INT-06 | Email notifications and digests | Low-friction reporting |
| INT-07 | ntfy and generic push | Self-hosted alerts |
| INT-08 | n8n and generic webhook orchestration | Connect anything |
| INT-09 | Home Assistant actions | Home-lab automation |
| INT-10 | Cloud DNS updates after deploy | Cut over traffic deliberately |
| INT-11 | S3-compatible artifact storage | Off-box release retention |
| INT-12 | Vault, 1Password, and Bitwarden secret backends | One source of truth |
| INT-13 | Ansible inventory and playbook bridge | Coexist with existing ops |
| INT-14 | Terraform state inspection | Understand what a change will touch |
| INT-15 | Grafana dashboard provisioning | Observability without manual setup |
| INT-16 | Cloudflare Tunnel for optional remote access | Reach the plane without opening ports |
| INT-17 | Kubernetes and Proxmox read connectors | Inventory beyond SSH |
| INT-18 | Outbound event bus to Kafka or NATS | Enterprise event pipelines |

---

## 12. Operator Console & UX

**Premise:** the console is where trust is built. Every new capability needs a calm, legible surface, and the light theme stays.

| ID | Idea | What it unlocks |
|---|---|---|
| UIX-01 | Command center landing page with intent-first actions | Start from "what do I want to do" |
| UIX-02 | Fleet topology graph with live state | Understand relationships at a glance |
| UIX-03 | Tiled multi-pane terminal with saved layouts | Parallel work without tab chaos |
| UIX-04 | File browser and editor with diff view | Inspect and fix without leaving the app |
| UIX-05 | Release timeline with promotions and rollbacks | Deployment history that reads well |
| UIX-06 | Runbook runner with typed inputs | Turn procedures into buttons |
| UIX-07 | Saved views and filter sets | Reusable operational lenses |
| UIX-08 | Configurable dashboard widgets | Each operator sees their own signals |
| UIX-09 | Global search across servers, runs, releases, and audit | One entry point to everything |
| UIX-10 | Keyboard-first navigation and shortcuts | Speed for daily users |
| UIX-11 | Installable PWA with read-only offline views | Check status from anywhere |
| UIX-12 | Internationalization and RTL support | Reach beyond one language |
| UIX-13 | First-run onboarding wizard | Value in the first five minutes |
| UIX-14 | Guided empty states with next actions | No dead ends |
| UIX-15 | Notification center with acknowledgement | Nothing important is missed |
| UIX-16 | Activity heatmaps and trend cards | Pattern recognition |
| UIX-17 | Side-by-side comparison of servers and releases | Spot the difference |
| UIX-18 | Contextual help drawer tied to the current screen | Documentation where it is needed |
| UIX-19 | Accessibility audit and screen-reader pass | Usable by more people |
| UIX-20 | Density and motion preferences | Calm for every working style |
| UIX-21 | Additional light palettes within the light-theme family | Personalization without a dark mode |
| UIX-22 | Master-detail split view for high-volume tables | Fewer page transitions |

---

## 13. Desktop & Distribution

**Premise:** the Electron shell is built. Distribution and lifecycle are the next layer.

| ID | Idea | What it unlocks |
|---|---|---|
| DSK-01 | Signed auto-updates with staged rollout | Users stay current safely |
| DSK-02 | Code signing for Windows, macOS, and Linux | No scary warnings |
| DSK-03 | Tray icon with live status and quick actions | Always available, never in the way |
| DSK-04 | Native notifications for leases, failures, and deploys | Timely awareness |
| DSK-05 | Launch at login option | A control plane that is always on |
| DSK-06 | macOS and Linux builds | Beyond one platform |
| DSK-07 | Headless server mode | Run on a home server, connect remotely |
| DSK-08 | Remote backend connection from the desktop shell | Local UI, remote engine |
| DSK-09 | Multiple windows for separate workspaces | Parallel operator contexts |
| DSK-10 | Deep links to servers, runs, and releases | Shareable navigation |
| DSK-11 | Offline read-only mode | Inspect state without a backend |
| DSK-12 | Portable mode with a data directory beside the executable | USB and lab use |
| DSK-13 | Opt-in crash and diagnostic reporting | Fix real problems with consent |

---

## 14. AI-Native Capabilities

**Premise:** the system exists for agents. The differentiated AI features are the ones that make autonomy safe and legible, not the ones that add a chatbot.

| ID | Idea | What it unlocks |
|---|---|---|
| AIN-01 | Natural language to workflow draft | Authoring for non-programmers |
| AIN-02 | Command risk scoring with a plain-language explanation | Informed approval |
| AIN-03 | Incident triage assistant grounded in audit and metrics | Faster diagnosis |
| AIN-04 | Log anomaly summarization with links to raw evidence | Signal from noise |
| AIN-05 | Runbook synthesis from repeated successful runs | Institutional memory |
| AIN-06 | Policy-bound self-healing with explicit autonomy levels | Safe automation, not blind automation |
| AIN-07 | Per-server agent memory and scratchpad | Continuity across sessions |
| AIN-08 | Semantic search over audit and run history | Ask "has this happened before" |
| AIN-09 | Deploy risk prediction from change and history | Better timing decisions |
| AIN-10 | Change impact analysis from topology and dependencies | Know what a change touches |
| AIN-11 | Auto-generated release notes and postmortems | Less writing, more accuracy |
| AIN-12 | Chat-ops through the MCP gateway | Operate conversationally, with leases |
| AIN-13 | Agent evaluation harness with scenario suites | Measure agent quality objectively |
| AIN-14 | Prompt and tool regression tests | Catch contract drift |
| AIN-15 | Autonomy levels: suggest, approve, execute, self-heal | A dial, not a switch |
| AIN-16 | Explanation traces for every automated decision | Accountability for AI actions |

---

## 15. Collaboration & Governance

**Premise:** even a single-operator install eventually has collaborators, successors, or an auditor.

| ID | Idea | What it unlocks |
|---|---|---|
| COL-01 | Comments on runs, releases, and incidents | Context stays attached to evidence |
| COL-02 | Handoff notes between agents and operators | Clean shift changes |
| COL-03 | Presence and live cursors on shared terminals | Real collaboration |
| COL-04 | Scoped share links for a session or run | Show, don't screenshot |
| COL-05 | Approval workflows with quorum | High-risk changes need agreement |
| COL-06 | On-call schedules and escalation policies | Operational ownership |
| COL-07 | Incident channels linked to runs | One thread per incident |
| COL-08 | Team workspaces with shared inventories | Multi-team installs |
| COL-09 | Audit review mode with sign-off | Periodic access review |
| COL-10 | Postmortem templates linked to timelines | Learning becomes routine |

---

## 16. Scale & Performance

**Premise:** the architecture is designed for 100 agents. These ideas keep that true as features accumulate.

| ID | Idea | What it unlocks |
|---|---|---|
| SCL-01 | Background worker processes for workflows and deploys | The API stays responsive |
| SCL-02 | Queue backend abstraction: in-process, Redis, PostgreSQL | Scale without a rewrite |
| SCL-03 | Per-host SSH connection pooling and channel multiplexing | Fewer handshakes, lower latency |
| SCL-04 | Sharded or bounded event bus | Many subscribers without fan-out storms |
| SCL-05 | Admission control and backpressure on command queues | Graceful behaviour under load |
| SCL-06 | Streaming output with hard caps and spill-to-disk | Large output without memory spikes |
| SCL-07 | Horizontally scalable MCP gateway | More agents than one process can hold |
| SCL-08 | Query and response caching for hot reads | Snappy console under load |
| SCL-09 | A repeatable 100-agent load-test harness | Prove the claim every release |
| SCL-10 | Fair scheduling across agents | No starvation under contention |
| SCL-11 | Partitioned audit and metric storage | Fast queries at millions of rows |
| SCL-12 | Compression and batching for WebSocket events | Lower CPU and bandwidth |

---

## 17. Reliability & Operations

**Premise:** a control plane must be more reliable than the things it controls.

| ID | Idea | What it unlocks |
|---|---|---|
| REL-01 | Supervisor and self-restart for the backend sidecar | Recover from crashes automatically |
| REL-02 | Crash-safe workflow resume from checkpoints | Long jobs survive restarts |
| REL-03 | Startup reconciliation for orphaned leases, runs, and tunnels | No ghost state after a crash |
| REL-04 | Per-host circuit breakers | One bad server cannot stall the fleet |
| REL-05 | Graceful degradation when metrics or events fail | Core operations keep working |
| REL-06 | Chaos testing harness with fault injection | Confidence in failure paths |
| REL-07 | Automated runbooks for known failure signatures | Faster recovery |
| REL-08 | Scheduled restore drills with verification | Backups that actually work |
| REL-09 | Synthetic monitoring of the plane itself | Detect self-failure early |
| REL-10 | Internal status board and health history | One place to check |
| REL-11 | Dependency health checks at startup and on demand | Clear diagnosis |
| REL-12 | Error budget alerts tied to SLOs | Reliability has a budget |

---

## 18. Ecosystem & Adoption

**Premise:** features do not compound if nobody can discover or reuse them.

| ID | Idea | What it unlocks |
|---|---|---|
| ECO-01 | Template gallery for workflows, deploy recipes, and runbooks | Start from something that works |
| ECO-02 | Guided v1.0 import with validation and preview | Low-risk migration |
| ECO-03 | Demo mode with a fake fleet | Evaluate without touching real hosts |
| ECO-04 | Searchable documentation site | Answers without reading source |
| ECO-05 | Short video walkthroughs | Faster onboarding |
| ECO-06 | Community plugin and template registry | Ecosystem growth |
| ECO-07 | Example repository with realistic scenarios | Learn by copying |
| ECO-08 | Published benchmark suite | Credible performance claims |
| ECO-09 | Showcase deployments and case studies | Proof of what works |
| ECO-10 | Operator certification checklist | Confidence for serious installs |

---

## 19. What I Would Build First, and Why

The catalogue is intentionally wide. The sequence below is chosen for compounding value: each wave makes the next one cheaper.

### Wave 1 — Make the flagship real

1. **DEP-00** native zero-downtime delivery, with DEP-01 release registry, DEP-04 health gate and auto-rollback, DEP-16 rollback, DEP-02 deployment targets.
2. **WFL-01, WFL-04, WFL-06** parallel branches, retries, and compensation — the deploy pipeline needs all three.
3. **AGT-03, AGT-04, AGT-05** progress, async jobs, idempotency — long deploys must be safe to drive from an agent.
4. **UIX-05** release timeline, so the operator can see and trust the new capability.

Why: this turns a strong SSH control plane into a complete delivery plane, and it is the operator's own stated priority.

### Wave 2 — Trust at scale

5. **SEC-01, SEC-02, SEC-06** accounts, roles, and a command policy engine.
6. **OBS-01, OBS-05, OBS-11** traces, alerts, and correlation.
7. **LSE-01 through LSE-18** (shipped): queues, quotas, reservations, pools, capabilities, and lease analytics.
8. **DAT-01, DAT-03** optional PostgreSQL and verified backups.

Why: more autonomy without more accountability is a liability. This wave makes autonomy defensible.

### Wave 3 — Platform leverage

9. **DEV-01, DEV-02, DEV-03, DEV-05** SDKs, CLI depth, signed webhooks.
10. **DEV-06, DEV-07** plugin and custom-node APIs.
11. **INT-01, INT-02** repository and chat integrations.
12. **ECO-01, ECO-03** templates and demo mode.

Why: once the core is trustworthy, integration and extension multiply its reach.

### Wave 4 — Intelligence

13. **AIN-02, AIN-03, AIN-15** risk scoring, triage, and autonomy levels.
14. **AIN-06, AIN-16** policy-bound self-healing with explanation traces.
15. **AIN-13, AIN-14** evaluation and regression suites.

Why: AI features should arrive after the guardrails, not before them.

---

## 20. Scoring Rubric

When choosing between ideas, score each from 1 to 5:

| Dimension | Question |
|---|---|
| Impact | Does this change what users can do, or only how they do it? |
| Leverage | Does it make several other ideas cheaper? |
| Trust | Does it increase safety, auditability, or reversibility? |
| Effort | How much of the core does it touch? (higher is worse) |
| Risk | Could it weaken an existing guarantee? (higher is worse) |

A practical rule: **trust and leverage beat novelty**. A small feature that makes every deployment safer is worth more than a large feature that looks impressive in a demo.

### Top shortlist

| Rank | ID | Why it is high leverage |
|---|---|---|
| 1 | DEP-00 | The operator's flagship; defines the next product chapter |
| 2 | DEP-01 | Makes every release identifiable and reversible |
| 3 | DEP-04 | Converts deployment from hope into a controlled experiment |
| 4 | WFL-01 | Unlocks parallel deploys, fleet operations, and faster runs |
| 5 | WFL-06 | Gives multi-step automation a safe failure story |
| 6 | AGT-04 | Lets agents own long-running work without timeouts |
| 7 | AGT-05 | Makes retries safe, which makes autonomy practical |
| 8 | SEC-06 | Turns ad-hoc rules into enforceable policy |
| 9 | OBS-11 | One correlation ID across every layer is a superpower |
| 10 | LSE-01 | Fairness keeps 100 agents usable, not just connected |
| 11 | DEV-01 | Scriptable access multiplies every API |
| 12 | UIX-05 | Trust is visual; the release timeline makes it legible |

---

## 21. Guardrails

These are not ideas; they are constraints that keep the ideas coherent.

- **Light theme only.** New surfaces extend the warm off-white palette; no dark mode.
- **Agents never publish servers.** Every new agent capability is gated behind operator intent.
- **Local-first by default.** Remote access is opt-in, explicit, and documented as a different security model.
- **No Docker requirement.** Containers may be an optional integration, never a dependency.
- **No mandatory cloud.** Every core capability works offline.
- **Exclusive access stays exclusive.** New sharing modes are explicit read-only or operator-approved variants.
- **Every mutation is auditable and reversible where possible.**
- **No feature may silently weaken lease isolation, credential secrecy, or host-key trust.**
- **The console stays calm.** Dense data, generous spacing, no alarmist color, no layout shift.

---

## 22. Deliberate Non-Goals

Worth writing down so the catalogue does not drift:

- A general-purpose Kubernetes platform.
- A public multi-tenant SaaS with billing.
- A dark-mode "hacker" console.
- An agent marketplace with unvetted tools.
- A replacement for the operator's server hardening.
- A container registry or image builder.

These can be integrations later. They should not become the centre of gravity.
