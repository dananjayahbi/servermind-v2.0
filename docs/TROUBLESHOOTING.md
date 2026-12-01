# Troubleshooting

## The console says "backend checking" or stays on skeletons

- Confirm `http://127.0.0.1:47831/api/v1/health` returns 200.
- In development, confirm `SERVERMIND_API_URL` in `frontend/next.config.ts` points at the backend port.
- Check the browser console. A stale tab from v1.0 on the same old port can serve cached JavaScript; hard-reload or use the current port.
- Verify the operator token: `GET /api/v1/auth/session` should return JSON, not 401.

## The static console loads but scripts are blocked

Windows can map `.js` to `text/plain`. v2.0 pins JavaScript MIME types before mounting the static console. If you serve `frontend/out` with another web server, configure `.js` as `text/javascript` and `.mjs` as `text/javascript`.

## MCP returns 401

- The key must start with `smk_`.
- The key must be active and unexpired.
- Rotating a key invalidates the old one immediately.
- The `Authorization` header must be `Bearer <key>`.
- For stdio, pass `--api-key` or set `SERVERMIND_API_KEY`.

## `claim_server` returns `SERVER_BUSY`

Another agent holds the exclusive lease. Retry with `claim_server wait=true` to join the queue, inspect `list_servers` for your queue position and estimate, use a shared read-only lease for observation, or ask the operator to publish another slot or create a pool.

## `SERVER_UNAVAILABLE`

The published server is connecting, reconnecting, faulted, or offline. Check **Sessions** and the server's `last_error`. Reconnect or unpublish/republish.

## SSH connection fails

- Test the profile from **Servers → Test connection**.
- Verify host, port, user, key path, and passphrase.
- PPK v3 encrypted keys are not supported; convert to PPK v2 or an unencrypted key.
- Host-key changes are rejected. Inspect the fingerprint in the error and clear the entry from the v2.0 `known_hosts` only after verifying the server.
- Password auth requires the password to be saved in the profile.

## SFTP upload is slow or fails

- Uploads use SFTP pipelining; very large files still depend on link quality.
- Agent uploads are restricted to `agent_upload_roots`. Add the build directory in **Settings**.
- Ensure the remote directory exists and the SSH user can write to it.

## Workflow is stuck

- Open the execution and inspect the last node log.
- Uploads and long commands have their own timeouts.
- Cancel the execution from the run page. A blocking SSH command may still finish remotely.
- A workflow target must be a connected published server or an operator connection.

## Electron app shows a blank screen

- Check `%APPDATA%\ServerMind\logs\desktop.log`.
- Ensure `backend/dist/servermind-backend/servermind-backend.exe` exists.
- Ensure `frontend/out` exists before running electron-builder.
- Verify the sidecar starts manually with the same `--port` and `--data-dir`.

## Port already in use

ServerMind uses 47831/47832 to avoid common ports. If either is occupied, pass a different backend port:

```powershell
servermind serve --port 47851
```

For development, update `SERVERMIND_API_URL` and `frontend/package.json` dev port together.

## Database locked

SQLite uses WAL and a 15-second busy timeout. Prolonged locks usually mean another process is holding a write transaction or the data directory is on a network share. Keep the data directory on a local disk.

## Reset development state

Stop the backend, then remove:

```powershell
Remove-Item .servermind-dev -Recurse -Force
```

This deletes profiles, agents, workflows, logs, and artifacts. Never do this on a data directory you want to keep.

## Fleet operations

- If discovery cannot be created, confirm the CIDR is private and smaller than the configured host limit.
- If a server cannot be claimed, check maintenance mode on the server card and the safe-window and quota settings.
- If a host-key change blocks a connection, open **Fleet ? Trust**, verify the fingerprint, and approve or reject it.
- If a production action returns approval required, call `request_approval` and retry with the approval id, or ask the operator to relax the environment guard.
- If certificate issuance fails, configure `fleet_ssh_ca_key_path` and confirm `ssh-keygen` is on the host PATH.
- If inventory or drift collection fails, confirm the profile can open an operational SSH connection.

## Workflow automation

- If a webhook trigger returns an invalid-token error, copy the trigger secret from **Workflows ? Automation ? Triggers**.
- If a workflow is stuck in **WAITING_APPROVAL**, open **Automation ? Approvals**; a rejected node fails the run.
- If a run is **INTERRUPTED**, use **Resume from checkpoint** on the execution. Checkpoints are written after each node.
- If **Replay** shows mocked nodes, that is expected: replay reuses recorded outputs and does not repeat side effects.
- If a database-query node is rejected, use a read-only `SELECT`, `WITH`, `PRAGMA`, `SHOW`, or `EXPLAIN` statement.
- If email notifications fail, set `workflow_smtp_host` and store the SMTP password as a workflow secret referenced by `workflow_smtp_password_secret`.

## Observability

- If the Observability page is empty, generate activity through the console or an agent; traces and timelines read real commands, leases, and workflows.
- If `/metrics` returns a disabled message, enable **Prometheus endpoint** in Settings.
- If a trace is missing an SSH child span, confirm the command completed after this version started; older commands are not backfilled.
- If the audit chain reports `entry_hash_mismatch`, treat the database as untrusted, export evidence, and restore from a verified backup.
- If alert deliveries fail, open **Observability ? Reliability** and send a test notification; the delivery history shows the exact channel error.
- If the forecast says "not enough samples", lower `forecast_min_points` or wait for more metric snapshots.
- If log tail fails, confirm the published server is connected and the unit, path, or container exists on the target.

## Ecosystem

- A v1 import preview reports no profiles: confirm the file is a v1 `config.json` with `schema_version`, `app_settings`, and `server_profiles`. v2 workspace bundles use a different format.
- Demo mode does not start: check `ecosystem_demo_enabled`, and whether the loopback ports or the profile aliases are already in use.
- Demo profiles survive a crash: restart the backend; startup cleanup reads `<data_dir>/demo.json` and removes them, or use **Demo → Stop**.
- Docs search is empty: the backend could not find a docs root. Set `ecosystem_docs_dir` or `SERVERMIND_DOCS_DIR`, or place the docs next to the executable.
- A registry plugin install is refused: plugin installation is off by default. Set `ecosystem_plugin_install_enabled` only for a checksum you have reviewed.
- A registry checksum fails: the downloaded bytes do not match `sha256`; re-fetch or update the entry.
- A gallery install fails: the workflow or runbook service rejected the payload (for example a missing `profile_id`); read the error envelope.

## Reliability

- The backend keeps restarting: the desktop supervisor retries three times with 2s/5s/10s backoff, then offers a dialog and tray restart. See the desktop log for the child process exit code.
- Workflows show `INTERRUPTED` after a crash: resume from checkpoint, or enable `reliability_auto_resume` to do it at boot.
- A host rejects commands with `503` and `retry_after_sec`: its circuit breaker is open. Wait for the cooldown or reset it from `/reliability`.
- The status board says `degraded`: inspect the degradations list and dependency checks; a dropped-event ratio above 10% or a subsystem failure will set it.
- A chaos scenario fails: `backend-restart` needs a writable database, `backup-corruption` needs a usable backup, and `event-drop` needs broker stats.
- A restore drill fails: the backup failed verification; run `POST /api/v1/data/backups/{id}/verify` and inspect the checksum/integrity detail.
- Error-budget alerts do not appear: create or evaluate an SLO under `/observability`; alerts fire only when a remaining budget drops below the threshold.

## Scale

- A job stays PENDING: check `worker_threads` and the Scale workspace; workers claim by priority and creation time.
- A job is FAILED: inspect its error; retry by enqueuing a new job. `max_attempts` applies to transient execution failures.
- Cache looks stale: lower `cache_ttl_sec` or clear it from the Scale workspace.
- Load test fails: the harness calls the loopback health endpoint; ensure the backend port is correct and the concurrency is below the cap.
- Output is missing: spill files live under the data directory `artifacts/outputs`; the index is in memory for the current process.
- Fairness is uneven: priority outweighs fair share by design; reduce priorities or wait for recent grant counts to age.
- Partitions are empty: run the monthly rollup first; rollups are derived from command records.

## Collaboration

- A share link returns 404 after revoke or expiry; create a fresh link. The raw token is shown only once.
- Quorum approval stays PENDING: each approval must come from a distinct operator; check `/api/v1/collaboration/approval-votes/{id}`.
- Presence is empty: send a heartbeat from the console or API; entries expire after 90 seconds.
- On-call shows the wrong person: check `starts_at`, `rotation_hours`, and member order; the schedule uses UTC arithmetic.
- An incident thread is missing: open it with `linked_type`/`linked_id`, then add comments with `entity_type=incident`.
- Audit review sign-off is refused: only a review in OPEN state can be signed; list the current state first.
- Postmortem generation is empty: pass a correlation id with matching audit events, or paste content manually.

## Intelligence

- A draft looks generic: put the command in backticks or write “run …”; the parser uses it directly.
- Deploy risk is high: inspect migrations, recent failures, and target health before overriding the recommendation.
- Triage severity is high without a clear cause: open the newest audit evidence and the linked deployment run.
- Self-heal shows no proposals: add an enabled policy with a matching pattern/category and `min_count`.
- Chat-ops execution says lease required: claim first and pass the real lease id; plan mode does not execute.
- Anomaly output is empty: the window needs at least three hourly samples and a category with enough activity.
- Decision traces are missing: confirm `ai_enabled` and check the browser/API request; traces are per call.

## Desktop shell

- The tray stays after closing the window; use the tray menu to quit. Set `closeToTray` to false in desktop settings if you prefer close-to-quit.
- “No update available” or update errors: set `updateFeed` to a generic feed containing `latest.yml` and signed artifacts. Without a feed, updates are disabled.
- Remote mode loads the URL in `remoteUrl`; nothing is started locally. Use HTTPS off-machine.
- `servermind://` links are registered by the installer. On Linux the desktop file must be installed for the protocol to resolve.
- Portable mode uses `ServerMind-data` beside the executable; the directory must be writable.
- Crash reports are local dumps only and off by default; enable them in Settings → Desktop.
- If the backend is missing, choose the offline shell to inspect cached pages.

## Console and UX

- The onboarding wizard can be reopened by clearing `servermind.onboardingDone` in local storage; it is per browser.
- Preferences (density, motion, palette, language) are local per browser and stored under `servermind.*`.
- PWA install requires a secure context. `127.0.0.1` is treated as secure; `http://<lan-ip>` is not.
- The offline shell only shows cached pages. API and MCP requests are never cached; reconnect to the local backend.
- Tiled terminal panes are separate terminal documents; a disconnected session shows its own state in that pane.
- File editing requires a connected session. Writes are audited; use the diff preview before saving.
- If a shortcut does not fire, focus may be in an input; press Escape first.
- RTL is set on `<html>` when Arabic is selected; a hard refresh resets any stale direction.

## Integrations

- A provider says `incomplete`: enable it and provide every required target/secret; the badge distinguishes off from incomplete.
- A secret is missing: store it as a workflow secret and reference its name, not the token itself.
- Jira returns 401: the secret is the API token and `options.email` must match the Atlassian account.
- S3 returns 403: verify the access key, secret, region, bucket, and endpoint; date skew also breaks SigV4.
- Ansible cannot find the playbook: set `options.playbook_root`, or use an absolute path.
- Kubernetes returns a connection error: check `options.context` and that `kubectl` is on PATH.
- Kafka/NATS publish fails with an install message: install `confluent-kafka` or `nats-py` in the backend environment.
- A webhook is rejected: verify the provider-specific signature/token and use the raw body.
- Failed integration attempts do not retry automatically; fix the provider and run Test or Send again.

## Developer platform

- A plugin did not load: check the module path is importable by the backend process, then inspect the Developers page or `GET /api/v1/plugins` for the load error.
- A custom MCP tool is missing: reload or restart after registering it. A running MCP server keeps its startup tool list.
- A custom tool says `TOOL_NOT_ALLOWED`: the agent's profile, scopes, or tool allowlist does not include it. Update the key policy; do not widen the tool's scopes.
- GitHub returns 403: verify `X-Hub-Signature-256` with the configured webhook secret and use the raw request body.
- A GitHub event is accepted but ignored: no mapping matched. Check `owner/repo`, `owner/repo#branch`, or `owner/repo:event`.
- `servermind doctor` cannot reach the API: the backend is not running on the configured host/port, or the token in `runtime.json` is stale.
- The sandbox refuses SFTP: the subsystem is rooted under the sandbox directory; use absolute paths inside it.
- The TypeScript SDK does not resolve: build `sdk/typescript` first, or use its source through your workspace tooling.

## Data and recovery

- `SCHEMA_TOO_NEW`: the database was written by a newer ServerMind build. Upgrade the application; do not edit `user_version` by hand.
- Backup verification fails: the file changed after creation or the checksum is stale. Create a fresh backup and keep the failed file for forensics.
- Restore refuses to run: only `VERIFIED` backups restore. Run verification, then retry with explicit confirmation.
- Point-in-time recovery has no base: create a WAL base first from the Backups & recovery tab, then retry the timestamp.
- A workspace activation reports `restart_required`: this is expected. Restart the backend or Electron app so the new data directory and key ring load.
- Imported secrets are unreadable: the bundle was exported without keys and the target workspace uses a different key ring. Re-export with keys or re-enter the secrets.
- Outbox events stay `DEAD`: inspect the last error, fix the consumer, then use Retry or Replay. Delivery is at least once; consumers should deduplicate by event id.
- The analytics replica is unreachable: reporting falls back to the primary. Refresh the replica from the Data workspace and confirm the configured path or URL.

## Deployments

- If a build fails, check the stack preset. Next.js and Node presets run a real install/build; point the target at a directory with the expected lockfile or override the build command.
- If packaging reports a possible secret, remove the file from the artifact with an exclude pattern, or adjust the target secret patterns only after review.
- If a deployment is `BLOCKED`, open **Deployments ? Approvals**. A two-person target needs two different operators.
- If a deployment is `DEPLOYMENT_LOCKED`, wait for the active run or ask the operator to break a stale lock from **Schedules & rollout**. Locks expire on their TTL.
- If health fails and the run says `ROLLED_BACK`, the previous release is live again. Inspect the health checks before retrying.
- If the run stops with an unsafe migration, do not force a code rollback. Split the change into an expand release and a later contract release.
- If drift is reported, compare the observed release with the declared current release, then test or redeploy the intended artifact.
- If an agent cannot deploy, confirm the key profile is `deployer`, the target has agent deployment enabled, the grant list includes the agent when set, and the lease has the `deploy` capability.
