# Architecture & Implementation Plan: ServerMind-Native Zero-Downtime Delivery

**Status:** Proposed flagship capability
**Origin:** The operator's original zero-downtime CI/CD concept
**Supersedes:** the standalone Woodpecker-based draft of this document
**Target:** ServerMind v2.x, integrated into the existing workflow, SSH, lease, and audit subsystems

---

## 1. Executive Summary & Core Philosophy

This document describes how to deliver applications to bare-metal Linux servers with **zero cost, zero containers, near-zero downtime, and one-second rollbacks** — using ServerMind itself as the pipeline engine.

The philosophy is unchanged from the operator's original concept:

> **"Build heavy locally, switch atomically remotely."**

Traditional pipelines either rent cloud runners or pull source onto the production host and compile in place. Compiling on a production VPS causes CPU and memory spikes that degrade live users and produce `502 Bad Gateway` windows during restarts. ServerMind removes that whole class of problem by keeping heavy work on the operator's machine and sending only a finished, immutable artifact to the target.

What changes in this version is **who orchestrates the pipeline**:

- No Woodpecker installation.
- No separate deployment scripts checked into each application repository.
- No ad-hoc `scp` plus `ssh` shell chains.
- No second source of truth for release history.

ServerMind already owns the SSH runtime, the workflow engine, the artifact store, the audit trail, the event stream, and the operator console. The deployment pipeline becomes a **native workflow** executed by those components, recorded in the same database, and visible in the same UI.

### Outcomes

| Outcome | Target |
|---|---|
| Operational cost | $0 in runners and vendor minutes |
| Container overhead | None; no daemon, no image layers |
| Downtime during switch | Under 50 ms of routing change; zero dropped in-flight requests when the supervisor supports graceful reload |
| Rollback time | About one second, no rebuild |
| Release identity | Every live release is hash-addressed and recorded |
| Audit | Every build, transfer, switch, health check, and rollback is one correlated trail |
| Agent compatibility | Agents can drive deploys through MCP only when the operator grants the capability |

---

## 2. What Changes From the Standalone Draft

| Concern | Original standalone draft | ServerMind-native design |
|---|---|---|
| Pipeline runner | Woodpecker CI with the local backend | ServerMind workflow engine |
| Trigger | Git webhook through a tunnel, or `woodpecker-cli` | Manual, MCP, CLI, signed webhook, or schedule |
| Build host | Operator workstation | Operator machine, via the existing local build executor |
| Transfer | `scp` in a shell step | ServerMind SFTP runtime with progress events |
| Orchestration | Inline shell in a pipeline step | Typed workflow nodes with conditions, retries, and compensation |
| Secrets | Pipeline secrets store | ServerMind credential store and runtime secret references |
| Release history | Files on disk and CI logs | First-class release registry in the ServerMind database |
| Audit | CI logs plus server logs | One correlated audit trail across build, transfer, switch, and rollback |
| Approvals | None | Optional operator approval gate with a two-person rule |
| Agent access | Not applicable | Scoped MCP deploy tools, gated by operator grant and target lease |
| Rollback | Manual `ln -sfn` plus reload | One action in the console, CLI, or MCP, with health verification |
| Multi-target rollout | One target per pipeline | Parallel fan-out with per-target isolation and halt policy |

The original safety rules — immutable releases, shared persistent state, atomic symlink switch, graceful reload, retained releases, expand-and-contract migrations — are all preserved. They are simply expressed as ServerMind primitives instead of shell glue.

---

## 3. System Architecture & Data Flow

```text
+-----------------------------------------------------------------------------+
|                         OPERATOR MACHINE (ServerMind host)                  |
|                                                                             |
|  Trigger: console action | MCP tool | CLI | signed webhook | schedule       |
|                              │                                              |
|                              ▼                                              |
|  +-----------------------------------------------------------------------+  |
|  | ServerMind core                                                       |  |
|  |                                                                       |  |
|  |  Workflow engine ──► local build executor ──► artifact store          |  |
|  |        │                    │                       │                 |  |
|  |        │                    │                       ▼                 |  |
|  |        │                    │              SHA-256 + manifest         |  |
|  |        │                    │                       │                 |  |
|  |        │                    └──────────────► SFTP runtime             |  |
|  |        │                                             │                |  |
|  |        ├──► release registry (SQLite/PostgreSQL)      │                |  |
|  |        ├──► deployment lock + approval gate           │                |  |
|  |        ├──► audit trail + event stream                │                |  |
|  |        └──► health gate + rollback controller         │                |  |
|  +-------------------------------------------------------│---------------+  |
|                                                          │                  |
+----------------------------------------------------------│------------------+
                                                           │ SSH / SFTP
                                                           ▼
+-----------------------------------------------------------------------------+
|                       TARGET LINUX SERVER (NATIVE)                          |
|                                                                             |
|  /var/www/app/                                                              |
|  ├── current ──► releases/20261201_013000      (atomic symlink)             |
|  ├── previous ──► releases/20261130_221500     (instant rollback pointer)   |
|  ├── releases/                                                              |
|  │   ├── 20261130_221500/                                                   |
|  │   └── 20261201_013000/   ◄── extracted artifact + RELEASE metadata       |
|  └── shared/                                                                |
|      ├── .env            (mode 600, owned by deploy user)                    |
|      ├── media/          (persistent tenant uploads)                         |
|      ├── storage/        (logs, caches, generated files)                     |
|      ├── venv/           (shared Python environment, optional)               |
|      └── node_modules/   (shared Node dependencies, optional)                |
|                                                                             |
|  Service supervisor: systemd | Gunicorn | PM2 | Nginx                       |
|  Reload strategy: graceful signal, never a hard kill during a deploy         |
+-----------------------------------------------------------------------------+
```

### Request path in one sentence

A trigger starts a ServerMind workflow; the workflow builds and packages on the operator machine, transfers the artifact over the existing SSH connection, stages it into a new release directory, links shared state, runs migrations, flips the `current` symlink atomically, asks the supervisor to reload gracefully, verifies a deep health endpoint, and only then promotes the release and prunes old ones.

---

## 4. Domain Model Additions

The deployment feature should be expressed as first-class data, not as a folder convention that only scripts understand.

| Entity | Purpose | Relationship to existing model |
|---|---|---|
| DeploymentTarget | Declares how one application is deployed to one server: app root, shared paths, supervisor, health URL, retention, reload strategy | References `ServerProfile` and optionally a `PublishedServer` |
| Release | One immutable artifact: release id, commit, artifact hash, size, build metadata, manifest, status | Produced by a `WorkflowExecution` and stored via `UploadArtifact` conventions |
| DeploymentRun | One attempt to put one release on one target: phase timeline, health results, outcome, operator or agent actor | Specialized view over `WorkflowExecution` |
| DeploymentStep | Per-phase status, duration, output, and failure reason | Mirrors workflow node logs |
| DeploymentLock | Exclusive lock per target for the duration of a deploy | Separate from `Lease`; a lease is about usage, a lock is about mutation |
| Approval | Pending or resolved decision for a gated deploy | Same pattern as `AccessRequest` |
| ReleaseChannel | Optional named stream such as stable, canary, or tenant-specific | Enables staged promotion |

### Invariants

1. A target has at most one active deployment at a time.
2. A release is immutable once created; rebuilding creates a new release id.
3. `current` always points to a release that passed its health gate, unless an operator explicitly forces a failed release.
4. A rollback never deletes the release it rolls back from.
5. Every state transition writes an audit event with the deployment correlation id.
6. Deleting a target never deletes release history silently; it archives or requires explicit confirmation.
7. An agent cannot create, publish, unpublish, or delete a deployment target. Only the operator can.

---

## 5. Target Layout & Release Manifest

The on-disk layout stays deliberately boring, because boring layouts survive incidents.

```text
/var/www/<app>/
├── current      -> releases/<active-release-id>
├── previous     -> releases/<last-known-good-id>
├── releases/
│   ├── <release-id>/
│   │   ├── <application files>
│   │   └── RELEASE.json
│   └── ...
└── shared/
    ├── .env
    ├── media/
    ├── storage/
    ├── venv/
    └── node_modules/
```

### Release identity

A release id should be sortable and collision-resistant, for example `20261201_013000_<short-commit>`. It is generated on the operator machine before transfer so that the same id is used in the database, the artifact name, the target directory, and every audit entry.

### Release manifest

Every release carries a small `RELEASE.json` written at build time and verified on the target:

| Field | Meaning |
|---|---|
| release_id | Canonical identifier used everywhere |
| app | Application name |
| commit | Git commit or equivalent source revision |
| branch | Source branch, if known |
| built_at | Build timestamp in UTC |
| built_by | Operator or agent identity that triggered the build |
| artifact_sha256 | Checksum of the transferred archive |
| artifact_bytes | Archive size |
| runtime | Language and version used for the build |
| dependency_fingerprint | Hash of the lockfile set |
| migration_ids | Migrations included, if any |
| workflow_execution_id | Link back to the run that produced it |
| notes | Optional release summary |

The manifest is what makes drift detection, promotion, and rollback auditable instead of archaeological.

---

## 6. Deployment Lifecycle

Every deployment follows eleven phases. Any failure before the switch leaves live traffic untouched. Any failure after the switch triggers a rollback or a hard stop, depending on migration safety.

### Phase 0 — Preflight

Runs on the target over SSH, before any build:

- Target is reachable and the deploy user can authenticate.
- `sudo -n` works for the narrow reload command, if sudo is needed.
- Disk headroom is at least twice the expected artifact size plus one retained release.
- The target layout exists or can be created safely.
- No deployment lock is held.
- The declared supervisor is present and reports the expected service.
- The health endpoint is reachable from the target itself.
- The release channel is not frozen.

Failure here is cheap and must stop the run immediately.

### Phase 1 — Quality gate

Runs on the operator machine:

- Dependency install from the lockfile.
- Unit and integration tests.
- Linters and type checks.
- Build-time secret scan and artifact policy check.

A failed gate never touches the network.

### Phase 2 — Production build

Runs on the operator machine using the existing local build executor:

- Frontend bundles, server bundles, or compiled binaries.
- Stack-specific output layout, for example Next.js standalone output or a Python wheel set.
- Build cache reuse when the dependency fingerprint is unchanged.
- Cross-platform note: if the target is Linux and the operator machine is Windows, the build must run inside WSL or a local Linux VM. ServerMind should detect and refuse a mismatched build rather than ship a broken artifact.

### Phase 3 — Package and record

- Assemble only runtime files.
- Exclude `.git`, tests, local environment files, editor state, and any file matched by the artifact policy.
- Compress into a deterministic archive.
- Compute the checksum and write the manifest.
- Create the `Release` row and store the artifact through the existing artifact service.

Packaging is where the release becomes immutable.

### Phase 4 — Transfer

- Upload over the existing SFTP runtime to a staging path such as `/tmp/<release-id>.tar.gz`.
- Emit progress events so the console and MCP clients can show real movement.
- Verify the checksum on the target before extraction.
- Delete the temporary archive after successful extraction.

### Phase 5 — Stage

- Create `releases/<release-id>`.
- Extract with ownership and permissions normalized.
- Link shared state into the new release: environment file, media, storage, and optional shared dependency directories.
- Verify that no symlink escapes the app root.
- Write or verify `RELEASE.json`.

The live `current` pointer is still untouched, so users see no change.

### Phase 6 — Dependencies and migrations

- Reinstall dependencies only when the dependency fingerprint changed.
- Prefer shared virtual environments or shared `node_modules` when the stack supports it safely; otherwise install inside the release with a cache.
- Run migrations before the switch, using an expand-and-contract discipline.
- Take a database backup or snapshot when the migration set is non-empty.
- If a migration cannot be made backward compatible, mark the deployment as requiring a maintenance window and stop before the switch.

### Phase 7 — Atomic switch

- Point `previous` at the current release.
- Point `current` at the new release with a single atomic symlink replacement.
- The switch itself is effectively instantaneous and does not copy files.

### Phase 8 — Graceful reload

Reload semantics depend on the stack, and the deployment target declares which one applies:

| Stack | Strategy |
|---|---|
| systemd service | `systemctl reload` where supported, otherwise a controlled restart with socket activation |
| Gunicorn | Send `HUP` to the master so new workers load the new code and old workers drain |
| PM2 | `pm2 reload` in cluster mode so workers are replaced sequentially |
| Nginx | `nginx -s reload` after configuration validation; ensure `open_file_cache` cannot serve stale assets |
| PHP-FPM | Reload the pool and reset OPcache |
| Static site | No service reload; rely on the symlink and cache headers |

A hard kill is a last resort and must be recorded as a degraded deployment.

### Phase 9 — Health gate

The health check must be deeper than a static `200 OK`:

- The process is accepting connections.
- The application reports the expected release id or commit.
- The database responds to a trivial query.
- Required caches or queues respond, if the app depends on them.
- A small set of critical routes returns the expected status.
- Response time is within a declared threshold.

Retry with backoff for a bounded window. A single slow response is not a failure; a consistent failure is.

### Phase 10 — Promote or roll back

- On health success: mark the release promoted, update the channel pointer, emit success events, and notify.
- On health failure: point `current` back to `previous`, reload again, verify the old release is healthy, and mark the deployment failed.
- If the failure happened after an irreversible migration, do not attempt an automatic code rollback. Stop, keep the previous release available, and require an operator decision. This is the one case where "rollback is one second" is not true, and the system must say so plainly.

### Phase 11 — Prune and record

- Retain the configured number of releases, typically five.
- Never prune the active or previous release.
- Record durations, artifact size, health results, and actor in the deployment record.
- Emit a final event and audit entry with the correlation id.

### Phase summary

| Phase | Runs on | ServerMind primitive | On failure |
|---|---|---|---|
| 0 Preflight | Target | SSH exec | Stop before build |
| 1 Quality gate | Operator | Local build executor | Stop before network |
| 2 Build | Operator | Local build executor | Stop |
| 3 Package | Operator | Artifact service plus a packaging node | Stop |
| 4 Transfer | Operator to target | SFTP runtime | Stop, clean staging |
| 5 Stage | Target | SSH exec | Stop, keep current |
| 6 Dependencies and migrations | Target | SSH exec | Stop, keep current |
| 7 Switch | Target | SSH exec | Restore previous pointer |
| 8 Reload | Target | SSH exec | Restore previous pointer and reload |
| 9 Health | Operator or target | Health-check node | Automatic rollback |
| 10 Promote or roll back | Both | Deployment controller | Record and notify |
| 11 Prune | Target | SSH exec | Warn, do not fail the release |

---

## 7. Workflow Blueprint

The deployment is a ServerMind workflow, seeded as a template and editable like any other.

```text
trigger
  └─► preflight (target checks)
        └─► build (local)
              └─► package_artifact (local)
                    └─► transfer (SFTP, progress)
                          └─► verify_checksum (target)
                                └─► stage_release (extract + shared links)
                                      └─► dependencies (conditional)
                                            └─► migrate (conditional, backup first)
                                                  └─► switch_current (atomic)
                                                        └─► reload_service (graceful)
                                                              └─► health_check (deep)
                                                                    ├─ pass ─► promote
                                                                    │            └─► prune
                                                                    │                  └─► notify
                                                                    └─ fail ─► rollback
                                                                                 └─► verify_previous
                                                                                       └─► notify
```

Workflow requirements:

- Sequential ordering is not enough; the failure branch must be explicit compensation, not a `continue_on_error` flag.
- Retries belong on transfer, reload, and health, not on migrations.
- The run must be cancellable before the switch and must refuse cancellation after it until health resolves.
- Progress events should name the phase, not only the node.
- The execution record is the deployment timeline the UI renders.

This blueprint is the concrete reason the workflow engine needs parallel branches, retries, and compensation before the deployment feature can be considered production-grade.

---

## 8. New Primitives Required

The current node set covers commands, scripts, file writes, uploads, local builds, variables, delays, conditions, and validation. Deployment needs a small number of higher-level primitives so that correctness does not depend on a long fragile shell string.

### Workflow nodes

| Node | Purpose |
|---|---|
| package_artifact | Assemble, compress, checksum, and record a release from a build output |
| verify_checksum | Compare the transferred artifact against the recorded hash |
| stage_release | Extract into a new release directory and link shared state |
| service_reload | Apply the declared graceful reload strategy for the target |
| health_check | Run the deep health probe with retries and version assertion |
| switch_current | Atomically move the `current` pointer and preserve `previous` |
| rollback_release | Restore a previous release, reload, and verify |
| prune_releases | Retain the configured release count and remove the rest |
| deploy_release | Optional composite node that wraps the common pipeline for simple cases |

The composite node is convenience; the granular nodes are the contract.

### Backend services

- **DeploymentService**: target CRUD, lock acquisition, run creation, phase transitions.
- **ReleaseService**: artifact registration, manifest validation, retention, promotion.
- **HealthGate**: probe definitions, retries, version assertion, result recording.
- **RollbackController**: safe reversal, migration-awareness, verification.
- **DeploymentEvents**: phase-level events on the existing event broker.

### API surface

| Area | Operations |
|---|---|
| Targets | list, create, update, archive, test connectivity |
| Releases | list by target, inspect manifest, download artifact metadata |
| Deployments | start, cancel before switch, list, inspect timeline, follow events |
| Rollback | roll back to a release or to `previous` |
| Approvals | list pending, approve, reject with a note |
| Locks | inspect and, for the operator only, break a stale lock |

### MCP surface

New tools, all disabled unless the agent has the deploy scope and the operator has enabled deployment for that target:

| Tool | Purpose |
|---|---|
| list_deploy_targets | See targets the agent is allowed to deploy to |
| preview_deployment | Validate inputs and return the planned phases without executing |
| start_deployment | Start a deploy from an existing release or a fresh build |
| get_deployment | Read phase status, health results, and failures |
| list_releases | Inspect retained releases and their manifests |
| rollback_deployment | Roll back to a known release |

Guardrails:

- An agent still cannot publish, unpublish, or create a target.
- A deploy requires either an active lease on the target's published server or an explicit deploy grant from the operator.
- The deployment lock is owned by the deployment, not by the agent's lease TTL.
- Destructive operations such as forced prune or forced rollback past an irreversible migration are operator-only.

---

## 9. Safety Protocols

### 9.1 One mutating deployment per target

A database-backed deployment lock prevents two runs from staging, switching, or pruning the same target concurrently. The lock is independent of leases, because a lease protects usage and a deploy lock protects mutation. Stale locks are detectable by age and breakable only by the operator, with an audit entry.

### 9.2 Approval gates

Targets can require approval. The request includes the release, the target, the diff summary, and the health plan. A two-person rule can require a second operator identity. Approval decisions are auditable and expire.

### 9.3 Expand-and-contract migrations

During the seconds when old and new workers overlap, both versions query the same database.

- Safe: new tables, nullable columns, concurrent indexes, additive backfills.
- Unsafe: renaming or dropping a column in the same release that stops using it.
- Rule: deploy code that stops reading the old shape first; remove the old shape in a later release.

The migration planner should detect obvious violations and warn before the switch, not after the incident.

### 9.4 Deep health checks

A health endpoint must verify application responsiveness, database connectivity, critical dependencies, and the expected release identity. A static 200 is not a deployment signal.

### 9.5 Automatic rollback with an honest exception

Automatic rollback is correct for application failures and safe migrations. It is wrong after an irreversible schema change. The system must distinguish the two, roll back when it is safe, and stop with a clear operator escalation when it is not.

### 9.6 Least privilege on the target

- A dedicated `deploy` user owns the application tree.
- Passwordless sudo is limited to the exact reload command, for example a single `systemctl reload` entry in `sudoers.d`.
- The environment file is mode `600` and owned by the deploy user.
- The deploy user cannot read unrelated home directories or system secrets.
- SSH keys used for deployment are separate from interactive keys and can be revoked independently.

### 9.7 Secrets never travel in the artifact

The artifact contains code and static assets only. Environment files, credentials, and tenant data live in `shared/` and are linked into the release. The artifact policy should fail the build if a secret pattern is detected.

### 9.8 Safe shell construction

Every remote command is built from typed inputs with quoting, `set -euo pipefail`, and no interpolation of untrusted strings. Paths are validated against the target root. Release ids are generated by the system, never supplied by an agent.

### 9.9 Cache and runtime caveats

- Nginx `open_file_cache` must not serve stale assets across a switch.
- PHP OPcache must be reset on reload.
- Next.js standalone output must include its static and public assets in the artifact.
- Python virtual environments must not be shared across incompatible interpreter versions.
- Long-lived workers must actually reload; a symlink flip alone changes nothing for an already-running process.

### 9.10 Idempotency and correlation

Every deployment carries a correlation id. Re-running the same release against the same target is safe and produces a new run with the same artifact hash. Every phase writes an audit event with the correlation id so the console, CLI, and logs can reconstruct the exact sequence.

---

## 10. Multi-Tenant & Production Safety

The original safeguards remain, with ServerMind-native enforcement.

### 10.1 Tenant-safe migrations

Use expand-and-contract. Never combine a destructive schema change with the code that stops using the old shape. The migration planner warns; the approval gate can block.

### 10.2 Tenant data in shared storage

Uploads and tenant-generated files live under `shared/`, never inside a release. A rollback must never orphan or duplicate tenant data. The deployment target declares which paths are persistent and the stage phase links them explicitly.

### 10.3 Health checks that include the tenant path

A health check that only proves the process is alive is insufficient for a multi-tenant application. Include a tenant-aware read path, a database round trip, and a check that the active release id matches the manifest.

### 10.4 Rollout control

For a fleet, deploy to one canary target first. Promote the same artifact to the rest only after the canary passes. Parallel fan-out must have a halt policy: stop the rollout on the first failure, or continue to a bounded percentage, but never silently.

### 10.5 Freeze windows

Targets and channels can be frozen during incidents or business-critical periods. A freeze blocks new deployments but still allows rollback.

---

## 11. Operator Experience

### 11.1 Deployments page

A first-class screen, not a workflow detail hidden in a list:

- Targets with current release, health, last deploy, and drift status.
- A release timeline per target with promotions, rollbacks, and failed attempts.
- One-click deploy from the latest built release.
- One-click rollback to `previous` or any retained release.
- A live phase timeline while a deployment runs.
- A pending-approval queue.
- A diff view for files, migrations, dependencies, and environment keys.
- Links from every phase to its logs and audit entries.

### 11.2 Release detail

Shows the manifest, artifact hash, commit, build duration, target, health results, and the originating workflow execution. This is the page an operator opens during an incident.

### 11.3 Promotion

The same artifact can be promoted from staging to production without rebuilding. Promotion records a new deployment run and reuses the release identity, which is what makes "it worked in staging" meaningful.

### 11.4 Notifications

Deployment started, succeeded, failed, rolled back, and approval required. Channels follow the existing integration layer.

---

## 12. Triggers

| Trigger | Use |
|---|---|
| Console action | Deliberate, reviewed deployment |
| MCP tool | An agent deploys inside an operator-granted boundary |
| CLI | Scripted or terminal-first operation |
| Signed webhook | Deploy on merge or on a tagged release |
| Schedule | Off-peak or recurring deployments |
| Workflow chaining | A build pipeline hands off to a deploy pipeline |

The webhook receiver is local by default. Remote delivery requires an explicit tunnel and is documented as a different security posture, not as the default.

---

## 13. Observability

Deployment-specific signals worth recording:

- Deploy frequency per target and per channel.
- Lead time from build to live.
- Success rate and failure phase distribution.
- Rollback rate and time to recover.
- Health-gate latency and flakiness.
- Artifact size and transfer throughput.
- Release age and retention pressure.
- Drift between the declared target and the observed layout.

Every deployment is a trace: trigger, build, package, transfer, stage, migrate, switch, reload, health, promote. One correlation id links the console timeline, the audit record, the workflow execution, and the target's own logs.

---

## 14. Rollback Runbook

### Preferred path

1. Open the target's release timeline in ServerMind.
2. Select the last known-good release.
3. Choose rollback.
4. ServerMind restores the pointer, reloads the service, and verifies health.
5. Confirm the release id reported by the health endpoint.

### If the application is down and the console is unavailable

Use the CLI against the local backend, or the documented raw shell fallback:

1. List the retained releases on the target.
2. Repoint `current` to the previous release.
3. Reload the service gracefully.
4. Verify the health endpoint reports the expected release.
5. Record the incident and the reason in the audit trail afterwards.

### Migration caveat

Code rollback is safe only when the schema is backward compatible. If an irreversible migration has run, do not roll back blindly. Restore from the pre-migration backup or forward-fix, and record the decision.

---

## 15. Implementation Phases

### M0 — Data and registry

- Deployment target, release, run, step, lock, and approval entities.
- Release manifest format and validation.
- Artifact registration through the existing upload service.
- Audit and event vocabulary for deployment phases.

### M1 — Pipeline execution

- Packaging, checksum, staging, switch, reload, health, and prune primitives.
- Seeded zero-downtime workflow template.
- Progress events at phase granularity.
- Target preflight checks.

### M2 — Operator surface

- Deployments page, release timeline, run detail, diff view.
- Manual deploy, rollback, and cancel-before-switch.
- Approval queue and freeze windows.
- CLI commands.

### M3 — Safety automation

- Automatic rollback on health failure.
- Migration planner with expand-and-contract warnings.
- Deployment lock with stale detection.
- Drift detection and retention enforcement.

### M4 — Fleet and agents

- Parallel rollout with halt policy and canary-first ordering.
- Promotion of the same artifact across environments.
- MCP deploy tools with scope, lease, and target grants.
- Notification integrations.

### M5 — Hardening

- Failure injection tests for every phase.
- Backup and restore verification around migrations.
- Performance validation with large artifacts and many targets.
- Documentation, runbooks, and acceptance review.

---

## 16. Test Plan

All verification is local. No production server is contacted.

- A loopback SSH server with a temporary application root, fake shared directories, and a fake reload command.
- A fake health endpoint that can be told to succeed, fail, or report the wrong release id.
- Tests for: successful deploy, failed quality gate, failed transfer, failed extraction, failed migration, failed reload, failed health with automatic rollback, irreversible migration stop, concurrent deploy lock, retention pruning, and rollback verification.
- Assertions on the symlink target, the retained release count, the manifest contents, the audit correlation id, and the final reported release.
- A packaging test that confirms excluded files and secrets never enter the artifact.
- A restart test that confirms release history and target state survive a backend restart.

---

## 17. Risks & Mitigations

| Risk | Mitigation |
|---|---|
| Symlink switch is atomic but the running process keeps old code | Declare and verify a real reload strategy per stack; health check asserts the new release id |
| Irreversible migration makes rollback unsafe | Migration planner, backup before migration, explicit stop instead of blind rollback |
| Shared dependency directories become incompatible | Fingerprint dependencies, install into the release when unsafe to share |
| Stale Nginx or OPcache serves old assets | Documented cache invalidation and reload presets per stack |
| Windows operator builds a Linux artifact incorrectly | Detect target platform and require WSL or a local Linux build environment |
| Deployment lock left behind by a crash | Age-based stale detection with operator-only break and audit |
| Large artifacts exhaust target disk | Preflight headroom check, retention policy, bounded parallel rollout |
| Agent triggers a destructive deploy | Deploy scope, target grant, optional approval, operator-only force operations |
| Health check is too shallow | Required version assertion, dependency checks, and a critical-route probe |
| Pipeline logic becomes one fragile shell string | Typed nodes with explicit phases, retries, and compensation |

---

## 18. Implementation Checklist

- [ ] **Target preparation:** create the application root with `releases/` and `shared/`; move the environment file and persistent data into `shared/`.
- [ ] **Service preparation:** point the supervisor and reverse proxy at `current`; verify that graceful reload works without dropping connections.
- [ ] **Deploy identity:** create a dedicated deploy user, a dedicated SSH key, and a narrow sudoers entry for the reload command only.
- [ ] **ServerMind target:** register the deployment target, declare shared paths, supervisor, health URL, retention, and reload strategy.
- [ ] **Artifact policy:** define includes, excludes, and secret patterns; verify the archive contents.
- [ ] **Pipeline:** instantiate the zero-downtime template and run it against the staging target.
- [ ] **Failure drills:** break the build, the transfer, the migration, the reload, and the health check on purpose; confirm the live release stays healthy or rolls back correctly.
- [ ] **Rollback drill:** roll back and measure the time from decision to verified previous release.
- [ ] **Retention:** confirm old releases prune without touching `current`, `previous`, or shared data.
- [ ] **Audit review:** confirm one correlation id reconstructs the entire deployment.
- [ ] **Production rollout:** canary one target, observe, then promote the same artifact to the rest.
