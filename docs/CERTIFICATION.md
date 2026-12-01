# Operator certification checklist

Work through this before calling an install production-ready. The console version is under
**Ecosystem → Certification** and stores progress in the browser. Each item should have evidence you
can show another operator.

## Security baseline

- [ ] Agent keys are issued per agent and scoped to a tool profile.
- [ ] The operator token is stored outside source control.
- [ ] Known hosts are verified; host-key changes require review.
- [ ] Break-glass leases require a written justification and expire.
- [ ] Approval quorum is configured for risky commands.

**Evidence:** agent list with scopes, secret storage location, a host-key review entry, an approved
break-glass lease, approval policy settings.

## Reliability baseline

- [ ] The backend runs under a supervisor and restarts automatically.
- [ ] A restore drill has completed and its staging copy was removed.
- [ ] Dependency checks are green after a restart.
- [ ] Circuit breakers and degradations are monitored.
- [ ] Error budgets are defined for critical SLOs.

**Evidence:** desktop log or systemd unit, drill result, `/api/v1/reliability/dependencies`, breaker
list, SLO list with remaining budgets.

## Data baseline

- [ ] Backups are verified and retained off the host.
- [ ] Retention policies are set for logs, metrics, and audit.
- [ ] The schema version matches the running build.
- [ ] Key rotation has been exercised once.
- [ ] An export bundle has been produced and restored in staging.

**Evidence:** backup list with verification, retention settings, `/api/v1/data/compatibility`, key
rotation history, workspace export/import.

## Operations baseline

- [ ] Every deployment target has a health check and smoke test.
- [ ] Runbooks exist for the top five failure signatures.
- [ ] The on-call rotation and escalation path are documented.
- [ ] The demo fleet is stopped outside evaluations.
- [ ] Operators can explain lease exclusivity and preemption.

**Evidence:** target definitions, runbook list, on-call rotation, demo status, a short verbal or
written explanation from each operator.

## Sign-off

| Field | Value |
|---|---|
| Install / site | |
| Operator | |
| Date | |
| Reviewed by | |
| Known exceptions | |
