# Reliability and operations

ServerMind treats the control plane as a production service. Reliability features are visible in the console at `/reliability` and through `/api/v1/reliability/*`.

## Supervision (REL-01)

The desktop shell supervises its backend sidecar. If the backend exits unexpectedly, the shell restarts it with the backoff schedule `2s → 5s → 10s`. After three failed attempts it stops retrying, shows a native notification, and offers **Restart now** or **Quit**. The tray menu always exposes **Restart backend** for a manual restart.

Headless installs should run the backend under systemd, NSSM, or another process supervisor; the API reports the expected policy at `GET /api/v1/reliability/status` under `supervisor`.

## Startup reconciliation and crash-safe resume (REL-02, REL-03)

`ReliabilityService.startup_reconcile` runs at boot, after the workflow and lease reconcilers:

- `RUNNING` background jobs owned by a worker from a previous process return to `PENDING`; exhausted jobs are marked `FAILED` instead of running forever.
- `ACTIVE` leases expire, queued lease requests are cancelled, and orphaned tunnels stop (handled by their own reconcilers).
- Workflow executions left `RUNNING` are marked `INTERRUPTED`.
- Dependency checks run and a synthetic sample is recorded.

`POST /api/v1/reliability/resume-interrupted` resumes interrupted executions from their last checkpoint. `reliability_auto_resume` (default off) makes boot resume them automatically. Executions without a checkpoint are reported and skipped; they cannot be resumed safely.

`POST /api/v1/reliability/reconcile` re-runs the job/lease/workflow reconciliation on demand.

## Circuit breakers (REL-04)

Each host has a breaker keyed by hostname. Consecutive command failures open it; the breaker then rejects new commands for `reliability_breaker_cooldown_sec` with `503` and a `retry_after_sec` hint. A success closes it again. Threshold and cooldown are settings.

- `GET /api/v1/reliability/breakers` lists all breakers.
- `GET /api/v1/reliability/breakers?key=host` inspects one.
- `POST /api/v1/reliability/breakers/reset` resets one (`{"key": "host"}`) or all.

## Graceful degradation (REL-05)

Subsystems can report degradation without taking the plane down: an event-delivery failure is counted by the broker (`failed` in broker stats) and never raised to the caller. `record_degradation(component, error)` records a subsystem fault; the status board reports `degraded` while any entry exists. `clear_degradation` removes one or all.

Core operations (leases, commands, files) do not depend on metrics, spans, or notifications succeeding.

## Chaos harness (REL-06)

`GET /api/v1/reliability/chaos` lists scenarios and `POST /api/v1/reliability/chaos/{id}` runs one:

| Scenario | Injection | Pass condition |
|---|---|---|
| `backend-restart` | creates a job orphaned by a crashed worker, then reconciles | the job returns to `PENDING` |
| `ssh-timeout` | fails a host enough times to open its breaker | breaker state is `OPEN` |
| `event-drop` | fills a bounded subscriber queue | delivery never raises and drops are counted |
| `backup-corruption` | creates a verified backup, tampers a copy, compares checksums | tampered copy no longer matches |

The harness cleans up after itself and writes an audit entry per run.

## Runbooks (REL-07)

Known failure signatures map to safe automated diagnostics plus operator guidance. `POST /api/v1/reliability/runbooks/{signature}` runs the diagnostics (dependency checks, open breakers, schema version, safe/blackout window counts) and returns each step with a pass flag and notes. Runbooks never change credentials, trust host keys, or restart deployments.

## Restore drills (REL-08)

A drill restores a verified backup to a staging copy and re-verifies integrity; it never activates the copy. Drills are available on demand (`POST /api/v1/reliability/restore-drill`) and run on a schedule controlled by `reliability_restore_drill_hours`, with the last drill and next due time shown in the status board. `DELETE /api/v1/reliability/restore-drill/copy` removes the staging copy.

## Synthetic monitoring and status board (REL-09, REL-10)

A background thread samples dependencies every `reliability_synthetic_interval_sec`, including database reachability, free disk, SSH runtime, worker count, and event-drop ratio. The bounded history is returned by `GET /api/v1/reliability/history`; `GET /api/v1/reliability/status` combines the latest sample, dependency checks, breakers, degradations, error budgets, supervision policy, and drill schedule.

## Dependency checks (REL-11)

`GET /api/v1/reliability/dependencies` runs the checks on demand and at startup: database `SELECT 1`, free disk above 1 GB, SSH runtime availability, worker threads, and event-bus drop ratio (degraded above 10%).

## Error-budget alerts (REL-12)

`GET /api/v1/reliability/error-budgets` evaluates SLOs and reports any whose remaining budget is below `error_budget_alert_percent`. Crossing the threshold emits a `reliability.alert` event once (not every poll) and writes an audit entry; alerts appear on the status board and in the console.

## Settings

| Setting | Default | Purpose |
|---|---|---|
| `reliability_breaker_failures` | `5` | Consecutive failures before a host circuit opens |
| `reliability_breaker_cooldown_sec` | `60` | Seconds before a half-open retry |
| `reliability_synthetic_interval_sec` | `300` | Synthetic sampling interval |
| `reliability_restore_drill_hours` | `168` | Scheduled drill interval |
| `reliability_auto_resume` | `false` | Resume interrupted workflows at boot |
| `error_budget_alert_percent` | `20` | Error-budget alert threshold |
