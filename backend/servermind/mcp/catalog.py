"""Static MCP capability catalogue.

This module is the single source of truth for:

* agent role profiles and their scope bundles
* tool contracts, versions, and deprecation metadata
* machine-readable output schemas
* the error catalogue with remediation hints

It contains no runtime state, so it can safely be imported by the HTTP server,
the stdio bridge, tests, and documentation generators.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

CATALOG_VERSION = "2.5.0"

# ---------------------------------------------------------------------------
# Scopes
# ---------------------------------------------------------------------------

SCOPE_DESCRIPTIONS: dict[str, str] = {
    "servers:read": "See published servers and unpublished profiles",
    "access:request": "Ask the operator to publish a profile",
    "leases:claim": "Claim, renew, inspect, and list exclusive leases",
    "leases:release": "Release a lease early",
    "leases:observe": "Claim read-only shared leases for observation",
    "leases:queue": "Join, inspect, and cancel wait-queue entries",
    "leases:reserve": "Create and manage scheduled lease reservations",
    "leases:handoff": "Request and complete operator-approved lease handoffs",
    "leases:break_glass": "Request justified break-glass leases during an incident",
    "leases:analytics": "Read lease utilization, wait, and contention analytics",
    "commands:execute": "Run commands and scripts on a leased server",
    "files:read": "List, stat, read, and search files on a leased server",
    "files:upload": "Upload files and synchronise directories",
    "logs:read": "Read the caller's audit events",
    "stats:read": "Read host statistics",
    "terminal:input": "Write to the lease's persistent shell",
    "services:read": "Inspect allowlisted system services",
    "services:manage": "Start, stop, restart, or reload allowlisted services",
    "tunnels:manage": "Open and close agent-scoped local port forwards",
    "approvals:request": "Request operator approval for risky actions",
    "approvals:auto": "Proceed on risky actions without operator review",
    "context:write": "Persist workspace and task context",
    "diagnostics:read": "Inspect own capabilities, budgets, and connectivity",
    "federation:call": "Call read-only tools on operator-approved peer gateways",
    "federation:mutate": "Call mutating tools on operator-approved peer gateways",
    "workflows:run": "List and run published automation workflows on a published target",
    "observability:read": "Read traces and correlate activity by correlation id",
    "deploy:read": "Inspect deployment targets, releases, and run timelines",
    "deploy:execute": "Start and roll back deployments on operator-enabled targets",
}

DEFAULT_SCOPES = [
    "servers:read",
    "access:request",
    "leases:claim",
    "leases:release",
    "leases:queue",
    "leases:reserve",
    "leases:handoff",
    "commands:execute",
    "files:upload",
    "logs:read",
    "stats:read",
    "terminal:input",
]

ALL_SCOPES = set(SCOPE_DESCRIPTIONS)

LEASE_CAPABILITY_DESCRIPTIONS: dict[str, str] = {
    "commands": "Run commands and scripts on the leased server",
    "files": "List, read, upload, and synchronise files",
    "deploy": "Change services, open tunnels, and ship artifacts",
    "terminal": "Write to the lease's persistent shell",
    "observe": "Read stats, logs, and other observation data",
}

# ---------------------------------------------------------------------------
# Role profiles
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Profile:
    name: str
    label: str
    description: str
    scopes: tuple[str, ...]
    guidance: str


PROFILES: dict[str, Profile] = {
    "observer": Profile(
        name="observer",
        label="Observer",
        description="Read-only visibility into servers, files, stats, and its own audit trail.",
        scopes=(
            "servers:read",
            "logs:read",
            "stats:read",
            "files:read",
            "leases:observe",
            "leases:release",
            "diagnostics:read",
            "observability:read",
        ),
        guidance=(
            "You may inspect servers and files and hold read-only shared leases so you can "
            "watch a server another agent is working on. You cannot claim exclusive leases, run "
            "commands, upload, or change anything."
        ),
    ),
    "operator": Profile(
        name="operator",
        label="Operator",
        description="The default working profile: discover, claim, run commands, upload, and inspect.",
        scopes=(
            *DEFAULT_SCOPES,
            "leases:observe",
            "files:read",
            "services:read",
            "tunnels:manage",
            "approvals:request",
            "context:write",
            "diagnostics:read",
            "federation:call",
            "leases:break_glass",
            "leases:analytics",
            "workflows:run",
            "observability:read",
            "deploy:read",
        ),
        guidance=(
            "Claim a server before acting on it. Prefer dry_run for unfamiliar or destructive "
            "commands. Risky actions may return APPROVAL_REQUIRED; use request_approval and wait "
            "for the operator, unless your key is configured for automatic approval."
        ),
    ),
    "deployer": Profile(
        name="deployer",
        label="Deployer",
        description="Build and delivery work: commands, files, directory sync, and service reloads.",
        scopes=(
            *DEFAULT_SCOPES,
            "leases:observe",
            "files:read",
            "services:read",
            "services:manage",
            "approvals:request",
            "context:write",
            "diagnostics:read",
            "federation:call",
            "workflows:run",
            "deploy:read",
            "deploy:execute",
        ),
        guidance=(
            "You exist to ship and verify releases. Always dry_run a deployment plan first, "
            "verify checksums, and use service reload rather than restart when the stack supports "
            "it. Never modify a server you have not leased."
        ),
    ),
    "incident_responder": Profile(
        name="incident_responder",
        label="Incident responder",
        description="Diagnose and stabilise: logs, stats, terminal, tunnels, and service control.",
        scopes=(
            *DEFAULT_SCOPES,
            "leases:observe",
            "leases:break_glass",
            "leases:analytics",
            "files:read",
            "services:read",
            "services:manage",
            "tunnels:manage",
            "approvals:request",
            "context:write",
            "diagnostics:read",
            "federation:call",
            "observability:read",
        ),
        guidance=(
            "Prioritise diagnosis over mutation. Capture evidence, explain commands before running "
            "them, and prefer the least invasive recovery action. Record findings in the workspace "
            "context so the next responder can continue."
        ),
    ),
    "custom": Profile(
        name="custom",
        label="Custom",
        description="Explicit scopes chosen by the operator; no role preset is applied.",
        scopes=tuple(DEFAULT_SCOPES),
        guidance="Your capabilities are exactly the scopes and tool allowlist assigned to your key.",
    ),
}

DEFAULT_PROFILE = "operator"


def profile_for(name: str | None) -> Profile:
    return PROFILES.get(name or DEFAULT_PROFILE, PROFILES[DEFAULT_PROFILE])


# ---------------------------------------------------------------------------
# Tool contracts
# ---------------------------------------------------------------------------


def _meta_schema() -> dict[str, Any]:
    return {
        "type": "object",
        "description": "ServerMind response metadata.",
        "properties": {
            "tool": {"type": "string"},
            "version": {"type": "string"},
            "catalog_version": {"type": "string"},
            "request_id": {"type": "string"},
            "generated_at": {"type": "string", "format": "date-time"},
            "profile": {"type": "string"},
            "pagination": {
                "type": "object",
                "properties": {
                    "total": {"type": "integer"},
                    "page": {"type": "integer"},
                    "page_size": {"type": "integer"},
                    "has_more": {"type": "boolean"},
                    "next_page": {"type": ["integer", "null"]},
                    "next_cursor": {"type": ["string", "null"]},
                },
            },
            "truncation": {
                "type": "object",
                "properties": {
                    "truncated": {"type": "boolean"},
                    "original_bytes": {"type": "integer"},
                    "returned_bytes": {"type": "integer"},
                    "limit_bytes": {"type": "integer"},
                },
            },
            "idempotent_replay": {"type": "boolean"},
            "approval": {"type": ["object", "null"]},
            "context": {"type": ["object", "null"]},
            "hints": {"type": "array", "items": {"type": "string"}},
        },
        "additionalProperties": True,
    }


def _out(properties: dict[str, Any], required: list[str] | None = None) -> dict[str, Any]:
    merged = {"_meta": _meta_schema(), **properties}
    return {
        "type": "object",
        "properties": merged,
        "required": required or [],
        "additionalProperties": True,
    }


@dataclass(frozen=True, slots=True)
class ToolSpec:
    name: str
    summary: str
    scopes: tuple[str, ...]
    category: str
    version: str = "2.3.0"
    mutating: bool = False
    idempotent: bool = True
    supports_dry_run: bool = False
    deprecated: bool = False
    replaced_by: str | None = None
    sunset_after: str | None = None
    output_schema: dict[str, Any] = field(default_factory=lambda: _out({}))


TOOL_SPECS: dict[str, ToolSpec] = {}


def _spec(
    name: str,
    summary: str,
    scopes: tuple[str, ...],
    category: str,
    *,
    mutating: bool = False,
    dry_run: bool = False,
    output: dict[str, Any] | None = None,
    deprecated: bool = False,
    replaced_by: str | None = None,
    sunset_after: str | None = None,
) -> None:
    TOOL_SPECS[name] = ToolSpec(
        name=name,
        summary=summary,
        scopes=scopes,
        category=category,
        mutating=mutating,
        supports_dry_run=dry_run,
        deprecated=deprecated,
        replaced_by=replaced_by,
        sunset_after=sunset_after,
        output_schema=output or _out({}),
    )


# Discovery and identity -----------------------------------------------------
_spec(
    "get_capabilities",
    "Return the calling agent's profile, scopes, tools, limits, policies, and guidance.",
    (),
    "identity",
    output=_out(
        {
            "agent": {"type": "object"},
            "profile": {"type": "object"},
            "scopes": {"type": "array", "items": {"type": "string"}},
            "tools": {"type": "array", "items": {"type": "object"}},
            "limits": {"type": "object"},
            "policies": {"type": "object"},
            "guidance": {"type": "string"},
            "instructions": {"type": "string"},
            "fallback": {"type": "boolean"},
        }
    ),
)
_spec(
    "get_tool_catalog",
    "List every tool contract with version, scopes, schemas, and deprecation metadata.",
    (),
    "identity",
    output=_out({"catalog_version": {"type": "string"}, "tools": {"type": "array"}}),
)
_spec(
    "list_error_codes",
    "Return the machine-readable error catalogue with remediation hints.",
    (),
    "identity",
    output=_out({"errors": {"type": "array", "items": {"type": "object"}}}),
)
_spec(
    "get_agent_diagnostics",
    "Check own key health, budgets, leases, tunnels, connectivity, and allowed tools.",
    ("diagnostics:read",),
    "identity",
    output=_out({"agent": {"type": "object"}, "checks": {"type": "array"}, "summary": {"type": "object"}}),
)
_spec(
    "get_server_memory",
    "Read this agent's scratchpad for one published server.",
    ("context:write",),
    "ai",
    output=_out({"published_server_id": {"type": "string"}, "entries": {"type": "array"}}),
)
_spec(
    "set_server_memory",
    "Write a namespaced scratchpad value for one published server.",
    ("context:write",),
    "ai",
    mutating=True,
    output=_out({"key": {"type": "string"}, "value": {"type": "object"}}),
)
_spec(
    "chat_ops",
    "Translate a short operational request into allowed tool calls, or execute them under policy.",
    ("context:write",),
    "ai",
    mutating=True,
    dry_run=True,
    output=_out({"message": {"type": "string"}, "steps": {"type": "array"}, "results": {"type": "array"}}),
)
_spec(
    "list_servers",
    "List published servers and unpublished profiles with availability and queue information.",
    ("servers:read",),
    "discovery",
    output=_out(
        {
            "published_servers": {"type": "array"},
            "unpublished_profiles": {"type": "array"},
            "hint": {"type": "string"},
        }
    ),
)
_spec(
    "request_server_access",
    "Ask the operator to publish a profile for agent access.",
    ("access:request",),
    "discovery",
    mutating=True,
    output=_out({"id": {"type": "string"}, "status": {"type": "string"}, "message": {"type": "string"}}),
)
_spec(
    "list_access_requests",
    "List the caller's access requests and their status.",
    ("access:request",),
    "discovery",
    output=_out({"requests": {"type": "array"}}),
)

# Leases ---------------------------------------------------------------------
_spec(
    "claim_server",
    "Claim an exclusive, shared read-only, queued, preempting, or break-glass lease.",
    (),
    "leases",
    mutating=True,
    output=_out(
        {
            "id": {"type": "string"},
            "status": {"type": "string"},
            "server_alias": {"type": "string"},
            "mode": {"type": "string"},
            "capabilities": {"type": "array", "items": {"type": "string"}},
            "priority": {"type": "integer"},
            "queued": {"type": "boolean"},
            "position": {"type": "integer"},
            "estimated_wait_sec": {"type": "integer"},
            "preempted_lease_id": {"type": "string"},
        }
    ),
)
_spec(
    "renew_lease",
    "Extend an owned lease.",
    ("leases:claim",),
    "leases",
    mutating=True,
    output=_out({"id": {"type": "string"}, "expires_at": {"type": "string"}}),
)
_spec(
    "heartbeat_lease",
    "Send a heartbeat to refresh an owned lease and its grace window.",
    (),
    "leases",
    mutating=True,
    output=_out({"id": {"type": "string"}, "heartbeat_at": {"type": "string"}}),
)
_spec(
    "release_lease",
    "Release an owned lease early and tear down its scoped tunnels.",
    (),
    "leases",
    mutating=True,
    output=_out({"id": {"type": "string"}, "status": {"type": "string"}}),
)
_spec(
    "get_lease_status",
    "Inspect lease state, TTL, capabilities, intent, and connection health.",
    (),
    "leases",
    output=_out(
        {
            "id": {"type": "string"},
            "status": {"type": "string"},
            "connection_state": {"type": "string"},
        }
    ),
)
_spec(
    "list_my_leases",
    "List every lease owned by the calling agent.",
    (),
    "leases",
    output=_out({"leases": {"type": "array"}}),
)
_spec(
    "join_lease_queue",
    "Join the fair-share wait queue for a busy server or pool.",
    ("leases:queue",),
    "leases",
    mutating=True,
    output=_out(
        {
            "id": {"type": "string"},
            "position": {"type": "integer"},
            "queue_length": {"type": "integer"},
            "estimated_wait_sec": {"type": "integer"},
        }
    ),
)
_spec(
    "list_lease_queue",
    "List your queue entries with position and estimated wait.",
    ("leases:queue",),
    "leases",
    output=_out({"entries": {"type": "array"}}),
)
_spec(
    "cancel_queue_entry",
    "Cancel one of your waiting queue entries.",
    ("leases:queue",),
    "leases",
    mutating=True,
    output=_out({"id": {"type": "string"}, "status": {"type": "string"}}),
)
_spec(
    "claim_lease_bundle",
    "Claim several servers atomically; nothing is claimed if any server is busy.",
    ("leases:claim",),
    "leases",
    mutating=True,
    output=_out(
        {
            "bundle_id": {"type": "string"},
            "status": {"type": "string"},
            "leases": {"type": "array"},
        }
    ),
)
_spec(
    "release_lease_bundle",
    "Release every active lease in one of your bundles.",
    ("leases:release",),
    "leases",
    mutating=True,
    output=_out({"bundle_id": {"type": "string"}, "status": {"type": "string"}}),
)
_spec(
    "reserve_server",
    "Reserve a server for a future maintenance window.",
    ("leases:reserve",),
    "leases",
    mutating=True,
    output=_out(
        {
            "id": {"type": "string"},
            "status": {"type": "string"},
            "starts_at": {"type": "string"},
            "ends_at": {"type": "string"},
        }
    ),
)
_spec(
    "list_reservations",
    "List your scheduled and active reservations.",
    ("leases:reserve",),
    "leases",
    output=_out({"reservations": {"type": "array"}}),
)
_spec(
    "cancel_reservation",
    "Cancel one of your reservations.",
    ("leases:reserve",),
    "leases",
    mutating=True,
    output=_out({"id": {"type": "string"}, "status": {"type": "string"}}),
)
_spec(
    "request_lease_handoff",
    "Ask the operator to hand your lease to another agent.",
    ("leases:handoff",),
    "leases",
    mutating=True,
    output=_out({"approval_id": {"type": "string"}, "status": {"type": "string"}}),
)
_spec(
    "complete_lease_handoff",
    "Complete an approved lease handoff.",
    ("leases:handoff",),
    "leases",
    mutating=True,
    output=_out({"id": {"type": "string"}, "agent_id": {"type": "string"}}),
)
_spec(
    "get_lease_analytics",
    "Read utilization, wait-time, contention, and heatmap analytics.",
    ("leases:analytics",),
    "leases",
    output=_out(
        {
            "window_days": {"type": "integer"},
            "summary": {"type": "object"},
            "heatmap": {"type": "array"},
            "utilization": {"type": "array"},
        }
    ),
)
_spec(
    "list_server_pools",
    "List server pools and their capacity.",
    ("servers:read",),
    "discovery",
    output=_out({"pools": {"type": "array"}}),
)
_spec(
    "get_fleet_health",
    "Read the fleet health score, trust badges, and per-server factors.",
    ("servers:read",),
    "discovery",
    output=_out(
        {
            "average_score": {"type": "number"},
            "counts": {"type": "object"},
            "servers": {"type": "array"},
        }
    ),
)
_spec(
    "list_server_groups",
    "List operator-defined server groups and their members.",
    ("servers:read",),
    "discovery",
    output=_out({"groups": {"type": "array"}}),
)
_spec(
    "get_server_runbooks",
    "Read the runbooks attached to a published server.",
    ("servers:read",),
    "discovery",
    output=_out({"server": {"type": "string"}, "runbooks": {"type": "array"}}),
)

# Commands -------------------------------------------------------------------
_spec(
    "execute_command",
    "Run one command on a leased server.",
    ("commands:execute",),
    "commands",
    mutating=True,
    dry_run=True,
    output=_out(
        {
            "command_id": {"type": "string"},
            "status": {"type": "string"},
            "exit_code": {"type": ["integer", "null"]},
            "stdout": {"type": "string"},
            "stderr": {"type": "string"},
            "truncated": {"type": "boolean"},
            "duration_ms": {"type": "integer"},
        }
    ),
)
_spec(
    "execute_script",
    "Run a multi-line script on a leased server in one SSH call.",
    ("commands:execute",),
    "commands",
    mutating=True,
    dry_run=True,
    output=_out(
        {
            "command_id": {"type": "string"},
            "status": {"type": "string"},
            "exit_code": {"type": ["integer", "null"]},
            "stdout": {"type": "string"},
            "stderr": {"type": "string"},
        }
    ),
)
_spec(
    "explain_command",
    "Classify a command's risk, effects, and safer alternatives without running it.",
    ("commands:execute",),
    "commands",
    output=_out(
        {
            "command": {"type": "string"},
            "risk_score": {"type": "integer"},
            "risk_level": {"type": "string"},
            "read_only": {"type": "boolean"},
            "factors": {"type": "array"},
            "explanation": {"type": "string"},
            "requires_approval": {"type": "boolean"},
            "safe_alternative": {"type": ["string", "null"]},
        }
    ),
)
_spec(
    "sample_command_review",
    "Ask the client's model to review a command, falling back to deterministic risk analysis.",
    ("commands:execute",),
    "commands",
    output=_out(
        {
            "command": {"type": "string"},
            "source": {"type": "string"},
            "review": {"type": ["string", "null"]},
            "risk": {"type": ["object", "null"]},
        }
    ),
)
_spec(
    "batch_execute",
    "Run an ordered batch of allowed steps against one lease, with optional continue-on-error.",
    ("commands:execute",),
    "commands",
    mutating=True,
    dry_run=True,
    output=_out({"lease_id": {"type": "string"}, "steps": {"type": "array"}, "stopped_at": {"type": ["integer", "null"]}}),
)

# Files ----------------------------------------------------------------------
_spec(
    "file_list",
    "List a remote directory on a leased server.",
    ("files:read",),
    "files",
    output=_out({"path": {"type": "string"}, "entries": {"type": "array"}, "count": {"type": "integer"}}),
)
_spec(
    "file_stat",
    "Read metadata for one remote path.",
    ("files:read",),
    "files",
    output=_out({"path": {"type": "string"}, "kind": {"type": "string"}, "size": {"type": "integer"}}),
)
_spec(
    "file_read",
    "Read a remote text file with an explicit byte limit and truncation metadata.",
    ("files:read",),
    "files",
    output=_out({"path": {"type": "string"}, "content": {"type": "string"}, "encoding": {"type": "string"}}),
)
_spec(
    "file_search",
    "Search a remote directory tree by filename glob or content pattern.",
    ("files:read",),
    "files",
    output=_out({"root": {"type": "string"}, "matches": {"type": "array"}, "count": {"type": "integer"}}),
)
_spec(
    "upload_file",
    "Upload a local file to a leased server over SFTP.",
    ("files:upload",),
    "files",
    mutating=True,
    dry_run=True,
    output=_out({"success": {"type": "boolean"}, "remote_path": {"type": "string"}, "bytes_transferred": {"type": "integer"}}),
)
_spec(
    "sync_directory",
    "Synchronise a local directory to a remote directory with excludes and checksum mode.",
    ("files:upload",),
    "files",
    mutating=True,
    dry_run=True,
    output=_out(
        {
            "local_path": {"type": "string"},
            "remote_path": {"type": "string"},
            "planned": {"type": "array"},
            "uploaded": {"type": "array"},
            "skipped": {"type": "integer"},
            "deleted": {"type": "array"},
        }
    ),
)

# Tunnels --------------------------------------------------------------------
_spec(
    "start_tunnel",
    "Open a local port forward scoped to the caller's lease; it closes on release.",
    ("tunnels:manage",),
    "tunnels",
    mutating=True,
    dry_run=True,
    output=_out({"id": {"type": "string"}, "local_port": {"type": "integer"}, "url": {"type": "string"}}),
)
_spec(
    "list_tunnels",
    "List tunnels owned by the caller.",
    ("tunnels:manage",),
    "tunnels",
    output=_out({"tunnels": {"type": "array"}}),
)
_spec(
    "stop_tunnel",
    "Close one of the caller's tunnels.",
    ("tunnels:manage",),
    "tunnels",
    mutating=True,
    output=_out({"id": {"type": "string"}, "status": {"type": "string"}}),
)

# Services -------------------------------------------------------------------
_spec(
    "service_action",
    "Inspect or control an allowlisted system service on a leased server.",
    ("services:read",),
    "services",
    mutating=True,
    dry_run=True,
    output=_out(
        {
            "unit": {"type": "string"},
            "action": {"type": "string"},
            "allowed": {"type": "boolean"},
            "result": {"type": ["object", "null"]},
        }
    ),
)

# Terminal, stats, logs ------------------------------------------------------
_spec(
    "send_terminal_input",
    "Send a line to the lease's persistent shell.",
    ("terminal:input",),
    "terminal",
    mutating=True,
    output=_out({"lease_id": {"type": "string"}, "status": {"type": "string"}, "output": {"type": "string"}}),
)
_spec(
    "get_server_stats",
    "Read CPU, memory, disk, load, uptime, process, and network statistics.",
    ("stats:read",),
    "stats",
    output=_out({"cpu_percent": {"type": "number"}, "mem_percent": {"type": "number"}}),
)
_spec(
    "read_logs",
    "Read the caller's recent audit events with pagination and truncation.",
    ("logs:read",),
    "logs",
    output=_out({"items": {"type": "array"}, "total": {"type": "integer"}}),
)

# Approvals ------------------------------------------------------------------
_spec(
    "request_approval",
    "Request operator approval for a risky action, or auto-approve when permitted.",
    ("approvals:request",),
    "approvals",
    mutating=True,
    output=_out({"id": {"type": "string"}, "status": {"type": "string"}, "auto_approved": {"type": "boolean"}}),
)
_spec(
    "check_approval",
    "Check the status of an approval request you created.",
    ("approvals:request",),
    "approvals",
    output=_out({"id": {"type": "string"}, "status": {"type": "string"}}),
)

# Context --------------------------------------------------------------------
_spec(
    "set_workspace_context",
    "Persist a label, task, notes, and metadata for continuity across stateless calls.",
    ("context:write",),
    "context",
    mutating=True,
    output=_out({"context": {"type": "object"}}),
)
_spec(
    "get_workspace_context",
    "Read the caller's persisted workspace context.",
    (),
    "context",
    output=_out({"context": {"type": ["object", "null"]}}),
)
_spec(
    "clear_workspace_context",
    "Delete the caller's persisted workspace context.",
    ("context:write",),
    "context",
    mutating=True,
    output=_out({"cleared": {"type": "boolean"}}),
)

# Workflows ------------------------------------------------------------------
_spec(
    "list_workflows",
    "List published automation workflows and their input contracts.",
    ("workflows:run",),
    "workflows",
    output=_out({"workflows": {"type": "array"}}),
)
_spec(
    "run_workflow",
    "Start a published workflow using an active lease on the target; dry_run returns the plan.",
    ("workflows:run",),
    "workflows",
    mutating=True,
    dry_run=True,
    output=_out({"id": {"type": "string"}, "status": {"type": "string"}, "outputs": {"type": "object"}}),
)

# Observability --------------------------------------------------------------
_spec(
    "list_traces",
    "List recent traces with duration, status, component, agent, and correlation id.",
    ("observability:read",),
    "observability",
    output=_out({"traces": {"type": "array"}}),
)
_spec(
    "get_trace",
    "Return every span in one trace as an ordered waterfall.",
    ("observability:read",),
    "observability",
    output=_out({"trace_id": {"type": "string"}, "spans": {"type": "array"}}),
)
_spec(
    "search_correlation",
    "Follow one correlation id across audit events, commands, leases, workflows, and spans.",
    ("observability:read",),
    "observability",
    output=_out(
        {
            "correlation_id": {"type": "string"},
            "audit": {"type": "array"},
            "commands": {"type": "array"},
            "traces": {"type": "array"},
        }
    ),
)
_spec(
    "tail_server_logs",
    "Read recent journald, file, or container logs on a leased server.",
    ("logs:read",),
    "observability",
    output=_out({"lines": {"type": "array"}, "count": {"type": "integer"}}),
)

# Deployments ----------------------------------------------------------------
_spec(
    "list_deploy_targets",
    "List deployment targets the operator has enabled for agent deployment.",
    ("deploy:read",),
    "deploy",
    output=_out({"targets": {"type": "array"}}),
)
_spec(
    "preview_deployment",
    "Validate a target and release and return the planned phases without executing.",
    ("deploy:read",),
    "deploy",
    dry_run=True,
    output=_out(
        {
            "phases": {"type": "array"},
            "diff": {"type": "object"},
            "migration_plan": {"type": "object"},
            "ready": {"type": "boolean"},
            "blockers": {"type": "array"},
        }
    ),
)
_spec(
    "start_deployment",
    "Start a deployment on an operator-enabled target; requires a deploy-capable lease.",
    ("deploy:execute",),
    "deploy",
    mutating=True,
    dry_run=True,
    output=_out(
        {
            "run": {"type": "object"},
            "correlation_id": {"type": "string"},
            "status": {"type": "string"},
            "phase": {"type": "string"},
        }
    ),
)
_spec(
    "get_deployment",
    "Read a deployment run's phase timeline, health results, and failure reason.",
    ("deploy:read",),
    "deploy",
    output=_out(
        {
            "run": {"type": "object"},
            "steps": {"type": "array"},
            "health": {"type": "object"},
        }
    ),
)
_spec(
    "list_releases",
    "List retained, hash-addressed releases for a deployment target.",
    ("deploy:read",),
    "deploy",
    output=_out({"releases": {"type": "array"}}),
)
_spec(
    "rollback_deployment",
    "Roll a target back to a retained release after the same lease and grant checks.",
    ("deploy:execute",),
    "deploy",
    mutating=True,
    output=_out(
        {"run": {"type": "object"}, "status": {"type": "string"}, "release_id": {"type": "string"}}
    ),
)

# Federation -----------------------------------------------------------------
_spec(
    "list_gateways",
    "List the local gateway and operator-approved peer gateways.",
    ("federation:call",),
    "federation",
    output=_out({"gateways": {"type": "array"}}),
)
_spec(
    "call_peer_tool",
    "Call an allowlisted tool on an operator-approved peer ServerMind gateway.",
    ("federation:call",),
    "federation",
    mutating=True,
    dry_run=True,
    output=_out({"peer": {"type": "string"}, "tool": {"type": "string"}, "result": {"type": ["object", "null"]}}),
)


def tool_names() -> list[str]:
    return sorted(TOOL_SPECS)


def tools_for_scopes(scopes: list[str] | tuple[str, ...]) -> list[str]:
    granted = set(scopes)
    return sorted(
        name for name, spec in TOOL_SPECS.items() if set(spec.scopes).issubset(granted)
    )


def public_tool_catalog() -> dict[str, Any]:
    return {
        "catalog_version": CATALOG_VERSION,
        "tools": [
            {
                "name": spec.name,
                "summary": spec.summary,
                "version": spec.version,
                "scopes": list(spec.scopes),
                "category": spec.category,
                "mutating": spec.mutating,
                "supports_dry_run": spec.supports_dry_run,
                "deprecated": spec.deprecated,
                "replaced_by": spec.replaced_by,
                "sunset_after": spec.sunset_after,
                "output_schema": spec.output_schema,
            }
            for spec in (TOOL_SPECS[name] for name in tool_names())
        ],
    }


# ---------------------------------------------------------------------------
# Error catalogue
# ---------------------------------------------------------------------------

ERROR_CATALOGUE: dict[str, dict[str, Any]] = {
    "VALIDATION_ERROR": {
        "description": "An argument is missing, malformed, or outside an allowed range.",
        "remediation": "Fix the argument and retry. Inspect the tool contract with get_tool_catalog.",
        "retryable": True,
        "category": "input",
    },
    "FORBIDDEN": {
        "description": "The agent key is valid but lacks a required scope or profile capability.",
        "remediation": "Ask the operator to grant the missing scope or change the key profile.",
        "retryable": False,
        "category": "authorization",
    },
    "TOOL_NOT_ALLOWED": {
        "description": "The tool is not enabled by the key's profile, scopes, or allowlist.",
        "remediation": "Call get_capabilities to see allowed tools, then ask the operator for access.",
        "retryable": False,
        "category": "authorization",
    },
    "ARGUMENT_POLICY_DENIED": {
        "description": "The arguments violate a per-agent policy such as a denied command pattern.",
        "remediation": "Adjust the command or path, or request an operator policy change.",
        "retryable": False,
        "category": "policy",
    },
    "AGENT_KEY_INVALID": {
        "description": "The supplied bearer key is missing or unknown.",
        "remediation": "Create or rotate an agent key in the ServerMind console.",
        "retryable": False,
        "category": "authentication",
    },
    "AGENT_REVOKED": {
        "description": "The key was revoked or has expired.",
        "remediation": "Ask the operator to issue a new key.",
        "retryable": False,
        "category": "authentication",
    },
    "RATE_LIMITED": {
        "description": "The per-minute request budget for this key is exhausted.",
        "remediation": "Wait for the retry_after_seconds value, then retry.",
        "retryable": True,
        "category": "budget",
    },
    "CONCURRENCY_LIMITED": {
        "description": "The key already has the maximum number of concurrent tool calls.",
        "remediation": "Wait for in-flight calls to finish, or ask for a higher concurrency budget.",
        "retryable": True,
        "category": "budget",
    },
    "OUTPUT_BUDGET_EXCEEDED": {
        "description": "The result exceeded the key's output budget and was truncated.",
        "remediation": "Request less data with limits, pagination, or a narrower path.",
        "retryable": True,
        "category": "budget",
    },
    "LEASE_REQUIRED": {
        "description": "The operation requires an active lease but none was supplied.",
        "remediation": "Call claim_server and pass the returned lease_id.",
        "retryable": True,
        "category": "lease",
    },
    "LEASE_NOT_FOUND": {
        "description": "No lease exists with that id.",
        "remediation": "List leases with list_my_leases.",
        "retryable": False,
        "category": "lease",
    },
    "LEASE_EXPIRED": {
        "description": "The lease is no longer active because it expired or was revoked.",
        "remediation": "Claim the server again if it is still available.",
        "retryable": True,
        "category": "lease",
    },
    "LEASE_NOT_OWNED": {
        "description": "The lease belongs to a different agent.",
        "remediation": "Only the owning agent can act on a lease. Claim your own server.",
        "retryable": False,
        "category": "lease",
    },
    "LEASE_CAPABILITY_DENIED": {
        "description": "The lease does not include the capability this operation needs.",
        "remediation": "Claim a lease with the required capabilities, or use a read-only tool.",
        "retryable": False,
        "category": "lease",
    },
    "LEASE_QUOTA_EXCEEDED": {
        "description": "The agent, role, or team lease quota is exhausted.",
        "remediation": "Release a lease, cancel a queued entry, or ask for a higher quota.",
        "retryable": True,
        "category": "lease",
    },
    "LEASE_OUTSIDE_SAFE_WINDOW": {
        "description": "The request is outside the operator's configured safe hours.",
        "remediation": "Retry inside a safe window, or use a justified break-glass lease.",
        "retryable": True,
        "category": "lease",
    },
    "LEASE_RESERVATION_CONFLICT": {
        "description": "A higher-priority reservation starts soon and holds this server.",
        "remediation": "Wait for the reservation window, or ask the operator for a reservation.",
        "retryable": True,
        "category": "lease",
    },
    "LEASE_BUNDLE_FAILED": {
        "description": "The atomic bundle could not be claimed because at least one server was busy.",
        "remediation": "Retry when every server in the bundle is free, or claim them individually.",
        "retryable": True,
        "category": "lease",
    },
    "QUEUE_ENTRY_NOT_FOUND": {
        "description": "No queue entry exists with that id.",
        "remediation": "Call list_lease_queue to see your waiting entries.",
        "retryable": False,
        "category": "lease",
    },
    "SERVER_POOL_NOT_FOUND": {
        "description": "No server pool exists with that name or id.",
        "remediation": "Call list_server_pools to see the configured pools.",
        "retryable": False,
        "category": "lease",
    },
    "SERVER_POOL_EMPTY": {
        "description": "The server pool has no enabled members or no free slot.",
        "remediation": "Ask the operator to add members or increase the pool capacity.",
        "retryable": True,
        "category": "lease",
    },
    "SERVER_IN_MAINTENANCE": {
        "description": "The server is in an operator maintenance window and cannot be claimed or changed.",
        "remediation": "Wait for the maintenance window to end, or ask the operator to clear it.",
        "retryable": True,
        "category": "server",
    },
    "ENVIRONMENT_GUARD_BLOCKED": {
        "description": "The environment guard blocks this action or requires explicit approval.",
        "remediation": "Request approval, use an allowed profile, or ask the operator to relax the guard.",
        "retryable": False,
        "category": "policy",
    },
    "HOST_KEY_APPROVAL_REQUIRED": {
        "description": "The host presented a changed key and needs operator trust review.",
        "remediation": "The operator must approve or reject the new host key in the Fleet console.",
        "retryable": False,
        "category": "security",
    },
    "DISCOVERY_APPROVAL_REQUIRED": {
        "description": "A discovery job cannot run before explicit operator approval.",
        "remediation": "Ask the operator to approve the discovery job.",
        "retryable": False,
        "category": "policy",
    },
    "IMPORT_PARSE_FAILED": {
        "description": "The import content could not be parsed.",
        "remediation": "Check the source format and preview the import again.",
        "retryable": True,
        "category": "input",
    },
    "BLUEPRINT_FAILED": {
        "description": "A server blueprint could not be planned or applied.",
        "remediation": "Inspect the step results and the target connection.",
        "retryable": True,
        "category": "fleet",
    },
    "CERTIFICATE_FAILED": {
        "description": "SSH certificate issuance, registration, or revocation failed.",
        "remediation": "Check the CA key path, ssh-keygen availability, and certificate files.",
        "retryable": False,
        "category": "security",
    },
    "DECOMMISSION_FAILED": {
        "description": "The decommission workflow could not advance.",
        "remediation": "Inspect the current stage and remove dependants before deleting.",
        "retryable": False,
        "category": "fleet",
    },
    "CREDENTIAL_EXPIRED": {
        "description": "The stored credential has expired.",
        "remediation": "Rotate the credential for the profile.",
        "retryable": False,
        "category": "security",
    },
    "FLEET_CONFLICT": {
        "description": "A fleet inventory object conflicts with existing state.",
        "remediation": "Refresh the fleet view and retry with unique names.",
        "retryable": True,
        "category": "fleet",
    },
    "SERVER_BUSY": {        "description": "Another agent holds the exclusive lease.",
        "remediation": "Wait for release or expiry, then retry; check queue information in list_servers.",
        "retryable": True,
        "category": "lease",
    },
    "SERVER_UNAVAILABLE": {
        "description": "The published server is offline, reconnecting, or missing its connection.",
        "remediation": "Ask the operator to check the server, then retry.",
        "retryable": True,
        "category": "server",
    },
    "SSH_CONNECTION_FAILED": {
        "description": "The SSH transport could not be established.",
        "remediation": "Verify the host, port, network, and credentials with the operator.",
        "retryable": True,
        "category": "ssh",
    },
    "SSH_AUTH_FAILED": {
        "description": "SSH authentication was rejected.",
        "remediation": "Ask the operator to verify or rotate the credential.",
        "retryable": False,
        "category": "ssh",
    },
    "HOST_KEY_MISMATCH": {
        "description": "The server presented a different host key than the pinned one.",
        "remediation": "Stop. The operator must verify the host identity before trusting it.",
        "retryable": False,
        "category": "security",
    },
    "COMMAND_TIMEOUT": {
        "description": "The command exceeded its timeout.",
        "remediation": "Retry with a longer timeout or run a narrower command.",
        "retryable": True,
        "category": "command",
    },
    "COMMAND_FAILED": {
        "description": "The command ran but returned a failure status or non-zero exit code.",
        "remediation": "Inspect stderr and exit_code, then adjust the command.",
        "retryable": True,
        "category": "command",
    },
    "UPLOAD_FAILED": {
        "description": "The SFTP transfer did not complete.",
        "remediation": "Check disk space and permissions on the target, then retry.",
        "retryable": True,
        "category": "files",
    },
    "FILE_NOT_FOUND": {
        "description": "The requested remote path does not exist.",
        "remediation": "Use file_list to inspect the parent directory.",
        "retryable": False,
        "category": "files",
    },
    "FILE_TOO_LARGE": {
        "description": "The file exceeds the configured read or upload limit.",
        "remediation": "Read a range or raise the operator-configured limit.",
        "retryable": False,
        "category": "files",
    },
    "PATH_NOT_ALLOWED": {
        "description": "The local path is outside the operator's allowed upload roots.",
        "remediation": "Move the file under an allowed root or ask the operator to extend it.",
        "retryable": False,
        "category": "files",
    },
    "SYNC_FAILED": {
        "description": "Directory synchronisation stopped before completing.",
        "remediation": "Inspect the per-file results, fix the failing entry, and retry.",
        "retryable": True,
        "category": "files",
    },
    "TUNNEL_FAILED": {
        "description": "The local port forward could not be opened.",
        "remediation": "Choose another local port and confirm the remote service is reachable.",
        "retryable": True,
        "category": "tunnels",
    },
    "SERVICE_NOT_ALLOWED": {
        "description": "The service unit or action is not on the operator allowlist.",
        "remediation": "Ask the operator to add the unit to the service allowlist.",
        "retryable": False,
        "category": "services",
    },
    "APPROVAL_REQUIRED": {
        "description": "The action is risky and the key is configured to require operator review.",
        "remediation": "Call request_approval, then retry with the approved approval_id.",
        "retryable": True,
        "category": "approval",
    },
    "APPROVAL_NOT_FOUND": {
        "description": "No approval exists with that id for this agent.",
        "remediation": "Call request_approval to create one.",
        "retryable": False,
        "category": "approval",
    },
    "APPROVAL_EXPIRED": {
        "description": "The approval expired before it was used.",
        "remediation": "Request a new approval.",
        "retryable": True,
        "category": "approval",
    },
    "APPROVAL_REJECTED": {
        "description": "The operator rejected the approval request.",
        "remediation": "Do not retry the same action; revise it or ask for guidance.",
        "retryable": False,
        "category": "approval",
    },
    "APPROVAL_ALREADY_USED": {
        "description": "The approval was already consumed by an earlier action.",
        "remediation": "Request a fresh approval for the new action.",
        "retryable": False,
        "category": "approval",
    },
    "IDEMPOTENCY_KEY_REUSED": {
        "description": "The same idempotency key was reused with different arguments.",
        "remediation": "Use a new idempotency key for a different request.",
        "retryable": False,
        "category": "idempotency",
    },
    "FEDERATION_DISABLED": {
        "description": "No peer gateways are configured, or federation is disabled.",
        "remediation": "Ask the operator to configure peers and grant federation:call.",
        "retryable": False,
        "category": "federation",
    },
    "PEER_NOT_FOUND": {
        "description": "The named peer gateway is not configured.",
        "remediation": "Call list_gateways to see configured peers.",
        "retryable": False,
        "category": "federation",
    },
    "PEER_TOOL_NOT_ALLOWED": {
        "description": "The peer does not allow that tool for this gateway link.",
        "remediation": "Use a tool on the peer's allowlist, or ask the operator to extend it.",
        "retryable": False,
        "category": "federation",
    },
    "INTERNAL_ERROR": {
        "description": "An unexpected server error occurred.",
        "remediation": "Retry once; if it persists, report it with the request_id to the operator.",
        "retryable": True,
        "category": "server",
    },
    "UNAVAILABLE": {
        "description": "The backend is temporarily unreachable or shutting down.",
        "remediation": "Wait and retry, or check ServerMind health.",
        "retryable": True,
        "category": "server",
    },
}


def public_error_catalogue() -> dict[str, Any]:
    return {
        "errors": [
            {"code": code, **details} for code, details in sorted(ERROR_CATALOGUE.items())
        ]
    }
