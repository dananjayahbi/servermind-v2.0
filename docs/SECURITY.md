# Security

ServerMind is designed for a single operator on a single machine. It protects the operator and agents from each other on that machine; it is not a public internet service.

## Threat model

In scope:

- Other local users
- Malicious websites attempting loopback requests or CSRF
- One agent trying to use another agent's server
- An agent trying to expose a server on its own
- Credential leakage through APIs, logs, or events
- Accidental SSH host-key changes
- Untrusted local paths used for uploads

Out of scope by default:

- Remote network attackers
- Multi-tenant cloud isolation
- Compromised OS accounts
- Malicious SSH servers beyond standard host-key verification

## Controls

### Network

- Binds `127.0.0.1` only.
- Validates the `Host` header and rejects non-loopback hosts.
- Validates `Origin` on state-changing requests and WebSockets.
- CORS is restricted to loopback origins and `app://servermind`.
- The MCP endpoint and agent API require a bearer key on every request.

### Operator authentication

- A random operator token is generated per backend process.
- It is written to `runtime.json` with owner-only permissions.
- The console bootstraps the token through a loopback-only, origin-checked endpoint.
- The token is held in memory/sessionStorage, not a long-lived cookie.

### Agent authentication

- Agent keys are `smk_` prefixed random values.
- Only a SHA-256 hash and a 14-character display prefix are stored.
- Keys are shown once at creation or rotation.
- Revocation is immediate and also revokes the agent's active leases.
- Optional expiry.
- Per-key rate limiting (default 600 requests/minute).
- Per-key concurrency and output-byte budgets.
- Role profiles bundle scopes; custom keys use an explicit scope set.
- Tool allowlists can further narrow what a key may call.
- Scopes are stored and enforced by tool availability.

### Authorization

- Only the operator can publish a server.
- Agents can request access, but approval is manual.
- Every command, upload, stats call, and terminal input requires a valid active lease.
- Lease ownership is checked against the authenticated agent id.
- Lease expiry is enforced on every operation and by a five-second sweeper.
- The database enforces one active exclusive lease per published server with a partial unique index; shared read-only observers can coexist with the writer.
- Command and path argument policies are enforced before every mutating operation.
- Lease capabilities narrow a lease to commands, files, deploy, terminal, and observation; every tool checks the capability it needs.
- Safe hours and blackout windows block exclusive claims and mutating actions unless a justified break-glass lease is used.
- Break-glass leases require at least 20 characters of justification, are capped by `lease_break_glass_max_ttl_sec`, and are audited.
- Quotas apply per agent, role, and team; zero or blank means unlimited.
- A dead agent's leases are reclaimed after `lease_dead_agent_sec`, and preempted leases leave a checkpoint plus a resume queue entry.
- Queue entries, reservations, and pools are operator-visible and audited.
- Risky commands require an operator approval unless the key is explicitly allowed to auto-approve.
- Approvals are single-use, expire, and are bound to the exact command or arguments.
- Agent-scoped tunnels are bound to a lease and closed when it ends.
- Service control is denied unless the unit matches the operator's allowlist.
- Mutating tools accept idempotency keys so retries cannot repeat an action.

### Secrets at rest

- SSH passwords, sudo passwords, and key passphrases are encrypted with Fernet.
- The Fernet key is stored in `secret.key` with owner-only permissions.
- The API never returns secret values; it returns presence flags.
- PPK/OpenSSH keys remain in the operator-controlled key directory or an external path.
- Key material is held in memory only for the connection lifetime.

### Secrets in logs

- Audit payloads are recursively redacted for passwords, passphrases, tokens, key hashes, private-key blocks, and `smk_` keys.
- Command previews are redacted and length-limited.
- The runtime token is never logged.

### Uploads

- Artifact uploads are streamed to the data directory with a 2 GiB cap.
- Agent local-path uploads are restricted to configured roots (home and temp by default) plus the ServerMind data directory.
- Path traversal is prevented with basename sanitization and resolved-path checks.
- Remote paths are validated for non-empty values.

### SSH

- Private known-hosts store.
- Trust on first use; changed host keys are rejected.
- Authentication supports PPK v2 (encrypted/unencrypted), PPK v3 unencrypted, OpenSSH/PEM keys, and passwords.
- Host keys are SHA-256 fingerprinted in errors.
- No agent or telemetry connections are made.

## Operational recommendations

- Run under a dedicated non-admin OS account if possible.
- Keep `SERVERMIND_HOME` on an encrypted disk.
- Use a distinct agent key per client; never share keys.
- Rotate keys when a laptop or client is retired.
- Review the **Access** queue before publishing.
- Use the **Leases** page to revoke suspicious claims.
- Keep SSH users least-privileged on remote hosts.
- Do not expose port 47831 through a router, tunnel, or reverse proxy without adding TLS and an authentication layer. That configuration is unsupported by default.

## Incident response

1. Revoke the agent key in **Agents**.
2. Revoke active leases in **Leases**.
3. Unpublish the affected server.
4. Rotate the agent key and, if needed, the SSH credentials on the target.
5. Review **Audit log** filtered by agent id, lease id, or connection id.
6. Export the audit log for retention.
7. Restart the backend to rotate the operator token.

## Reporting

This is a personal local tool. If it is adapted for a team, add an authentication layer, TLS, per-user accounts, and a security review before exposing it beyond loopback.

## Fleet trust controls

- Imports are previews; nothing is created until the operator commits.
- Discovery jobs are created as `PENDING_APPROVAL`, are private-range-only by default, and never auto-trust findings.
- Host-key changes stop the connection and open a trust review; approving re-pins on the next connection.
- Environment guards require approval for production mutations by default and are enforced in the agent operations layer.
- Session recordings capture command text, exit status, and jump paths; they can be disabled in Settings.
- Decommissioning archives profile, runbook, inventory, desired-state, and topology data before revoking access.

## Workflow trust controls
- Approval nodes pause the execution and require an explicit operator decision.
- Workflow secrets are encrypted at rest and resolved only at runtime; they are never included in the graph or returned by the API.
- HTTP auth profiles are referenced by name and their secret values are never returned.
- Dry runs mark side-effecting nodes as mocked and perform no command, upload, HTTP, database, notification, or sub-workflow execution.
- Replays reuse recorded node outputs and do not repeat side effects.
- Webhook triggers are bound to a generated secret token.

## Observability trust controls

- The Prometheus endpoint is loopback-only and enabled by default; it can be disabled in Settings.
- Trace attributes are redacted by the audit redactor before persistence; command text is never copied into span attributes.
- The audit hash chain is SHA-256 with a sequence and previous-hash link. Anchors record the current head so later deletion or edits are detectable.
- Alert delivery errors are recorded as failed deliveries instead of being swallowed.
- Log tail is operator-only and constrained to journald units, file paths, or container names; agents need a lease with the `observe` capability.
- SIEM export includes the audit sequence and entry hash, so downstream systems can verify the same chain.
- Observability retention is bounded by `observability_trace_retention_days` and the hourly housekeeping sweep.

## Scale and backpressure controls

- Background jobs are durable and operator-enqueued; a job never bypasses the same lease, policy, and approval checks as its direct API counterpart.
- Worker threads execute with the same audit and runtime boundaries; large output is spilled under the per-user data directory.
- The load harness targets the loopback health endpoint only and is bounded by `load_test_max_concurrency`.
- Admission counters and per-agent budget limits are observable; rejected work returns a rate/concurrency error instead of silently queuing forever.
- The MCP gateway is stateless per request; horizontally scaling it still requires the same agent key validation on every instance.

## Reliability and operations controls

- The desktop supervisor restarts only its own sidecar binary; it does not launch arbitrary commands.
- Startup reconciliation never deletes history: orphaned jobs are requeued or failed, interrupted runs are marked, and leases/tunnels are closed with audit entries.
- Automatic workflow resume is off by default and still requires a checkpoint; runs without one are reported, not guessed at.
- Circuit breakers key on hostnames, hold no credentials, and reset only through an operator route.
- Runbooks diagnose; they never rotate credentials, trust host keys, or trigger deployments.
- Restore drills write a staging copy only; activation stays an explicit operator action.
- The error-budget alert channel emits once per crossing to avoid alert storms.
- Chaos injections are local simulations (jobs, breakers, queues, and backup copies) and never touch a real server.

## Collaboration controls

- Share links are bearer tokens scoped to one object, expiring, optionally use-limited, and revocable. Only a hash and prefix are stored.
- The public share resolve endpoint returns a summary only; it does not expose commands, credentials, or full logs.
- Quorum approvals require distinct operator identities; duplicate votes are idempotent. Rejection resolves immediately.
- Comments, handoffs, reviews, and postmortems are audited where they change governance state.
- Presence is advisory and in-process; it must not be used as an authentication signal.
- Team workspace grants do not bypass lease, scope, or environment policy.

## AI assistance controls

- AI assistance is local and deterministic; it does not call an external model or send operational data off-box.
- Every suggestion/action stores an evidence trail and an `AIDecision` record for review.
- Autonomy levels control whether a proposal is suggested, waits for approval, executes a mapped action, or self-heals; they never bypass leases, scopes, environment guards, or command risk gates.
- Agent memory is scoped by agent and published server and uses the `context:write` scope.
- Chat-ops is plan-first; execution requires a concrete lease id and still passes the per-tool policy.
- Deploy-risk and change-impact output is advisory; the deployment pipeline still enforces freshness, approvals, health, and migration safety.

## Console file editing

- Remote file read/write/diff is operator-only, bound to an existing connected SSH session, and recorded in the audit log on every write.
- The editor shows a unified diff before save; binary files are read-only.
- The browser never writes directly to a server; the backend executes SFTP through the existing runtime.

## Integration trust controls

- Provider tokens are workflow secrets referenced by name; the API returns only the secret name and whether it is required.
- Repository webhooks verify a provider-specific signature or token before parsing or dispatch.
- Generic webhooks sign `timestamp + "." + raw body`; consumers must reject missing or stale timestamps.
- S3 requests use SigV4. Terraform only reads state. Ansible runs with `--check` unless the operator explicitly disables it. Kubernetes and Proxmox adapters are read-only.
- Kafka/NATS publishing requires an installed driver and explicit broker configuration; failure is reported with remediation, not silently ignored.
- Integration tests and sends are recorded with status, response code, and latency for review.

## Developer platform trust controls

- Plugins run in-process and are operator-installed local code. Enable only modules you trust; entry-point discovery is opt-in.
- Custom MCP tools can only request existing scopes and still pass the agent profile, tool allowlist, argument policy, and approval gates.
- Custom workflow nodes receive a constrained context; they cannot bypass the SSH runtime or audit path.
- Webhook signatures cover the timestamp and raw body to prevent replay and body substitution. Store consumer secrets as workflow secrets.
- GitHub webhook secrets and App private keys are workflow secrets, never plain settings. Signature verification happens before parsing or dispatch.
- The sandbox binds loopback only and uses an ephemeral host key generated in memory; it never connects to a real host.
- SDK tokens are operator or agent credentials. Do not embed operator tokens in browser code or commit them to a repository.

## Data trust controls

- Credentials and workflow secrets are encrypted with a rotatable Fernet key ring. Rotation re-encrypts every encrypted column and keeps retired keys decryption-only until verification passes.
- Workspace exports exclude key material by default. Including keys is an explicit operator decision and is audited.
- Backups contain encrypted credentials. Treat backup files and export bundles as secrets, and keep them on owner-only storage.
- Outbox deliveries are signed with HMAC-SHA256 over the raw body. Consumers must verify the signature before trusting the payload.
- Restores require explicit confirmation; active restore creates a safety backup first. Unverified backups are refused.
- The database schema version is checked before writes. A database newer than the application is refused rather than silently downgraded.
- Analytics replicas are read-only reporting copies. They must not be used as a write target or as the source of an active workspace.

## Deployment trust controls

- A release artifact contains code and static assets only. `.env`, credentials, and tenant data remain under `shared/` and are linked into the staged release.
- Artifact packaging excludes configured patterns and scans text files for private keys, cloud keys, agent keys, and common secret assignments; a match blocks the release.
- Release ids are generated by ServerMind, target paths are validated as absolute POSIX paths without `..`, and shell arguments are quoted. Agents never supply a remote path or release id directly.
- The artifact checksum is verified after transfer and the manifest is read back before the switch. The registry stores an HMAC signature over the checksum and can re-verify it later.
- One active deployment lock exists per target. Locks expire, are released on every exit path, and can be broken only by the operator with an audit entry.
- A target can require one approval or a two-person rule. The same operator cannot approve twice, and approvals expire.
- Agent deployment is off by default. It requires the `deploy:execute` scope, an enabled target, an optional agent grant list, and a deploy-capable lease when the target is published.
- Agents cannot create, publish, archive, freeze, pin, prune, break a lock, or force a rollback past an unsafe migration.
- Health failure rolls back automatically only when the migration plan is reversible. An irreversible migration stops before the switch and requires an operator decision.
- Deployment webhooks are verified with an HMAC over the raw request body before any run is created.
- Every phase and decision writes an audit event with the deployment correlation id.

