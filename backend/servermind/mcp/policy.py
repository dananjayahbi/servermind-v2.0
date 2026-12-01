"""Per-agent capability, argument, and approval policy."""

from __future__ import annotations

import fnmatch
import re
from dataclasses import dataclass, field
from typing import Any

from servermind.core.errors import (
    ArgumentPolicyError,
    ForbiddenError,
    ServiceNotAllowedError,
    ToolNotAllowedError,
)
from servermind.db.models import Agent
from servermind.mcp.catalog import CATALOG_VERSION, Profile, profile_for, tools_for_scopes
from servermind.mcp.risk import CommandRisk, analyze_command
from servermind.services.lease_rules import allowed_capabilities, resolve_quota


@dataclass(slots=True)
class PolicyDecision:
    allowed: bool = True
    requires_approval: bool = False
    reasons: list[str] = field(default_factory=list)
    risk: CommandRisk | None = None


ALWAYS_ALLOWED_TOOLS = {
    "get_capabilities",
    "get_tool_catalog",
    "list_error_codes",
    "get_workspace_context",
}


class AgentPolicy:
    def __init__(self, agent: Agent, settings: Any) -> None:
        self.agent = agent
        self.settings = settings

    # ------------------------------------------------------------------
    # Identity and limits
    # ------------------------------------------------------------------
    @property
    def profile(self) -> Profile:
        return profile_for(self.agent.profile)

    @property
    def scopes(self) -> list[str]:
        return list(self.agent.scopes or [])

    @property
    def approval_mode(self) -> str:
        return (self.agent.approval_mode or "review").lower()

    @property
    def can_auto_approve(self) -> bool:
        return self.approval_mode == "auto" or "approvals:auto" in self.scopes

    @property
    def approval_threshold(self) -> int:
        return int(self.settings.get("approval_risk_threshold", 60))

    @property
    def rate_limit(self) -> int:
        return int(
            self.agent.rate_limit_per_minute
            or self.settings.get("agent_rate_limit_per_minute", 600)
        )

    @property
    def max_concurrent_calls(self) -> int:
        return int(
            self.agent.max_concurrent_calls
            or self.settings.get("agent_concurrency_default", 4)
        )

    @property
    def max_output_bytes(self) -> int:
        return int(
            self.agent.max_output_bytes
            or self.settings.get("agent_output_default_bytes", 1_000_000)
        )

    @property
    def service_allowlist(self) -> list[str]:
        raw = self.settings.get("service_allowlist", [])
        return [str(item) for item in raw if str(item).strip()]

    @property
    def tunnel_allowed_ports(self) -> list[int]:
        raw = self.settings.get("agent_tunnel_allowed_ports", [])
        return [int(item) for item in raw if str(item).strip()]

    # ------------------------------------------------------------------
    # Tool visibility
    # ------------------------------------------------------------------
    def allowed_tools(self) -> list[str]:
        names = tools_for_scopes(self.scopes)
        allowlist = [str(item) for item in (self.agent.tool_allowlist or []) if str(item).strip()]
        if allowlist:
            names = [
                name for name in names if name in allowlist or name in ALWAYS_ALLOWED_TOOLS
            ]
        return names

    def assert_tool(self, tool: str) -> None:
        if tool in ALWAYS_ALLOWED_TOOLS:
            return
        allowed = self.allowed_tools()
        if tool not in allowed:
            spec = None
            try:
                from servermind.mcp.catalog import TOOL_SPECS

                spec = TOOL_SPECS.get(tool)
            except Exception:
                spec = None
            missing = []
            if spec is not None:
                missing = [scope for scope in spec.scopes if scope not in self.scopes]
            raise ToolNotAllowedError(
                f"Tool '{tool}' is not enabled for this agent key",
                details={
                    "tool": tool,
                    "profile": self.profile.name,
                    "required_scopes": list(spec.scopes) if spec else [],
                    "missing_scopes": missing,
                    "allowed_tools": allowed,
                    "remediation": "Call get_capabilities to inspect allowed tools.",
                },
            )

    def assert_scope(self, scope: str) -> None:
        if scope not in self.scopes:
            raise ForbiddenError(
                f"The agent key does not have the '{scope}' scope",
                details={
                    "scope": scope,
                    "profile": self.profile.name,
                    "remediation": "Ask the operator to grant the scope or change the profile.",
                },
            )

    def assert_scope_any(self, *scopes: str) -> None:
        if not any(scope in self.scopes for scope in scopes):
            raise ForbiddenError(
                f"The agent key needs one of: {', '.join(scopes)}",
                details={
                    "required_any": list(scopes),
                    "profile": self.profile.name,
                    "remediation": "Ask the operator to grant one of these scopes.",
                },
            )

    # ------------------------------------------------------------------
    # Argument policy
    # ------------------------------------------------------------------
    def _rules(self, tool: str) -> dict[str, Any]:
        policies = self.agent.argument_policies or {}
        value = policies.get(tool)
        return value if isinstance(value, dict) else {}

    def check_command(self, command: str, *, tool: str = "execute_command") -> PolicyDecision:
        decision = PolicyDecision()
        risk = analyze_command(command, approval_threshold=self.approval_threshold)
        decision.risk = risk
        global_deny = [
            str(item)
            for item in (self.settings.get("agent_command_deny_patterns", []) or [])
            if str(item).strip()
        ]
        rules = self._rules(tool) or self._rules(
            "execute_script" if tool == "execute_command" else "execute_command"
        )
        deny = global_deny + [str(item) for item in rules.get("deny_patterns", [])]
        for pattern in deny:
            try:
                if re.search(pattern, command, re.IGNORECASE):
                    raise ArgumentPolicyError(
                        "The command matches a denied pattern",
                        details={
                            "pattern": pattern,
                            "remediation": "Choose a different command or ask the operator.",
                        },
                    )
            except re.error:
                continue
        allow = [str(item) for item in rules.get("allow_patterns", [])]
        if allow and not any(
            _safe_match(pattern, command, regex=True) for pattern in allow
        ):
            raise ArgumentPolicyError(
                "The command does not match any allowed pattern",
                details={"allowed_patterns": allow},
            )
        review = [str(item) for item in rules.get("require_approval_patterns", [])]
        if any(_safe_match(pattern, command, regex=True) for pattern in review):
            decision.requires_approval = True
            decision.reasons.append("command_matches_review_pattern")
        if risk.requires_approval:
            decision.requires_approval = True
            decision.reasons.append(f"risk_{risk.level}")
        if not self.can_auto_approve and decision.requires_approval:
            decision.allowed = False
        return decision

    def check_remote_path(self, tool: str, path: str | None) -> None:
        if not path:
            return
        rules = self._rules(tool)
        denied = [str(item) for item in rules.get("denied_remote_prefixes", [])]
        for prefix in denied:
            if path.startswith(prefix):
                raise ArgumentPolicyError(
                    "The remote path is denied by policy",
                    details={"path": path, "prefix": prefix},
                )
        allowed = [str(item) for item in rules.get("allowed_remote_prefixes", [])]
        if allowed and not any(path.startswith(prefix) for prefix in allowed):
            raise ArgumentPolicyError(
                "The remote path is outside the allowed prefixes",
                details={"path": path, "allowed_prefixes": allowed},
            )

    def check_local_path(self, tool: str, path: str | None) -> None:
        if not path:
            return
        rules = self._rules(tool)
        allowed = [str(item) for item in rules.get("allowed_local_prefixes", [])]
        if allowed and not any(path.startswith(prefix) for prefix in allowed):
            raise ArgumentPolicyError(
                "The local path is outside the allowed prefixes",
                details={"path": path, "allowed_prefixes": allowed},
            )

    def check_arguments(self, tool: str, arguments: dict[str, Any]) -> PolicyDecision:
        decision = PolicyDecision()
        if tool in {"execute_command", "execute_script"}:
            command = arguments.get("command") or arguments.get("script") or ""
            return self.check_command(str(command), tool=tool)
        if tool == "batch_execute":
            for step in arguments.get("steps") or []:
                if not isinstance(step, dict):
                    continue
                if step.get("tool") in {"execute_command", "execute_script"}:
                    inner = self.check_command(
                        str(step.get("command") or step.get("script") or ""),
                        tool=str(step.get("tool")),
                    )
                    if not inner.allowed:
                        decision.allowed = False
                        decision.requires_approval = True
                        decision.reasons.extend(inner.reasons)
            return decision
        if tool in {"upload_file", "sync_directory"}:
            self.check_local_path(tool, arguments.get("local_path"))
            self.check_remote_path(tool, arguments.get("remote_path") or arguments.get("remote_dir"))
            return decision
        if tool in {"file_list", "file_stat", "file_read", "file_search"}:
            self.check_remote_path(tool, arguments.get("path") or arguments.get("root"))
            return decision
        if tool == "service_action":
            unit = str(arguments.get("unit") or "")
            if not self.service_allowed(unit):
                raise ServiceNotAllowedError(
                    f"Service '{unit}' is not on the operator allowlist",
                    details={
                        "unit": unit,
                        "allowlist": self.service_allowlist,
                        "remediation": "Ask the operator to add the unit to service_allowlist.",
                    },
                )
            rules = self._rules(tool)
            agent_units = [str(item) for item in rules.get("allowed_units", [])]
            if agent_units and not any(fnmatch.fnmatch(unit, pattern) for pattern in agent_units):
                raise ServiceNotAllowedError(
                    f"Service '{unit}' is not allowed for this agent",
                    details={"unit": unit, "allowed_units": agent_units},
                )
            return decision
        if tool == "start_tunnel":
            port = arguments.get("remote_port")
            if port is not None and not self.tunnel_allowed(int(port)):
                raise ArgumentPolicyError(
                    f"Remote port {port} is not allowed for agent tunnels",
                    details={"port": int(port), "allowed_ports": self.tunnel_allowed_ports},
                )
            return decision
        return decision

    # ------------------------------------------------------------------
    # Domain allowlists
    # ------------------------------------------------------------------
    def service_allowed(self, unit: str) -> bool:
        allowlist = self.service_allowlist
        if not allowlist:
            return False
        return any(fnmatch.fnmatch(unit, pattern) for pattern in allowlist)

    def tunnel_allowed(self, remote_port: int) -> bool:
        allowed = self.tunnel_allowed_ports
        return not allowed or remote_port in allowed

    # ------------------------------------------------------------------
    # Public manifest
    # ------------------------------------------------------------------
    def manifest(self, *, include_tools: bool = True) -> dict[str, Any]:
        from servermind.mcp.catalog import TOOL_SPECS

        tools = []
        for name in self.allowed_tools():
            spec = TOOL_SPECS.get(name)
            if spec is None:
                continue
            tools.append(
                {
                    "name": spec.name,
                    "summary": spec.summary,
                    "scopes": list(spec.scopes),
                    "mutating": spec.mutating,
                    "supports_dry_run": spec.supports_dry_run,
                    "deprecated": spec.deprecated,
                }
            )
        data = {
            "catalog_version": CATALOG_VERSION,
            "agent": {
                "id": self.agent.id,
                "name": self.agent.name,
                "profile": self.profile.name,
                "approval_mode": self.approval_mode,
                "auto_approve": self.can_auto_approve,
            },
            "profile": {
                "name": self.profile.name,
                "label": self.profile.label,
                "description": self.profile.description,
            },
            "team": getattr(self.agent, "team", None) or "",
            "scopes": self.scopes,
            "limits": {
                "rate_limit_per_minute": self.rate_limit,
                "max_concurrent_calls": self.max_concurrent_calls,
                "max_output_bytes": self.max_output_bytes,
                "approval_risk_threshold": self.approval_threshold,
                "max_tunnels": int(self.settings.get("agent_max_tunnels_per_agent", 4)),
                "lease_quota": resolve_quota(self.settings, self.agent),
            },
            "policies": {
                "tool_allowlist": list(self.agent.tool_allowlist or []),
                "argument_policies": dict(self.agent.argument_policies or {}),
                "service_allowlist": self.service_allowlist,
                "tunnel_allowed_ports": self.tunnel_allowed_ports,
                "lease_capabilities": allowed_capabilities(self.agent),
            },
            "guidance": self.profile.guidance,
            "instructions": self.agent.instructions or "",
            "fallback": not bool(self.agent.instructions),
        }
        if include_tools:
            data["tools"] = tools
        return data


def _safe_match(pattern: str, value: str, *, regex: bool = False) -> bool:
    if regex:
        try:
            return re.search(pattern, value, re.IGNORECASE) is not None
        except re.error:
            return False
    return fnmatch.fnmatch(value, pattern)
