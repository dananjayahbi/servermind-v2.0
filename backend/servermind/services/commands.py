"""Command execution orchestration and host statistics collection."""

from __future__ import annotations

import logging
import shlex
from datetime import UTC, datetime
from typing import Any

from servermind.core import telemetry
from servermind.core.errors import (
    CommandTimeoutError,
    ServerUnavailableError,
    ValidationError,
)
from servermind.core.events import EVENT, EventBroker
from servermind.db.models import CommandRecord, ServerMetric
from servermind.db.session import session_scope
from servermind.services.audit import AuditService
from servermind.services.leases import LeaseService
from servermind.services.published import PublishedService
from servermind.services.settings import SettingsService
from servermind.ssh.runtime import SSHRuntime
from servermind.ssh.types import CommandRequest

logger = logging.getLogger(__name__)

MAX_COMMAND_CHARS = 200_000

_STATS_SCRIPT = r"""
echo "CPUIDLE $(awk '/^cpu / {idle=$5; total=0; for(i=2;i<=NF;i++) total+=$i; print idle" "total}' /proc/stat)"
sleep 1
echo "CPUIDLE2 $(awk '/^cpu / {idle=$5; total=0; for(i=2;i<=NF;i++) total+=$i; print idle" "total}' /proc/stat)"
echo "MEM $(awk '/^MemTotal/{t=$2}/^MemAvailable/{a=$2}END{print t" "a}' /proc/meminfo)"
echo "DISK $(df -Pk / | awk 'NR==2{print $2" "$3" "$5}')"
echo "LOAD $(cat /proc/loadavg | awk '{print $1" "$2" "$3}')"
echo "UPTIME $(uptime -p 2>/dev/null || uptime)"
echo "OS $(grep PRETTY_NAME /etc/os-release 2>/dev/null | cut -d= -f2 | tr -d '\"' || uname -s)"
echo "KERNEL $(uname -r)"
echo "USERS $(who 2>/dev/null | wc -l)"
echo "PROCS $(ls /proc 2>/dev/null | grep -c '^[0-9]')"
echo "CORES $(nproc 2>/dev/null || echo 1)"
echo "NET $(cat /proc/net/dev 2>/dev/null | awk 'NR>2 && !/lo:/{rx+=$2; tx+=$10} END{print rx" "tx}')"
"""


def _parse_stats(output: str) -> dict[str, Any]:
    lines: dict[str, str] = {}
    for line in output.splitlines():
        if " " in line:
            key, value = line.split(" ", 1)
            lines[key] = value.strip()

    stats: dict[str, Any] = {}

    first = lines.get("CPUIDLE", "").split()
    second = lines.get("CPUIDLE2", "").split()
    if len(first) >= 2 and len(second) >= 2:
        idle1, total1 = int(first[0]), int(first[1])
        idle2, total2 = int(second[0]), int(second[1])
        d_idle, d_total = idle2 - idle1, total2 - total1
        stats["cpu_percent"] = round((1 - d_idle / d_total) * 100, 1) if d_total > 0 else 0.0

    mem = lines.get("MEM", "").split()
    if len(mem) >= 2:
        total_kb, avail_kb = int(mem[0]), int(mem[1])
        stats["mem_total_mb"] = round(total_kb / 1024, 1)
        stats["mem_used_mb"] = round((total_kb - avail_kb) / 1024, 1)
        stats["mem_percent"] = round((total_kb - avail_kb) / total_kb * 100, 1) if total_kb else 0.0

    disk = lines.get("DISK", "").split()
    if len(disk) >= 3:
        stats["disk_total_gb"] = round(int(disk[0]) / 1024 / 1024, 1)
        stats["disk_used_gb"] = round(int(disk[1]) / 1024 / 1024, 1)
        stats["disk_percent"] = round(float(disk[2].replace("%", "")), 1)

    load = lines.get("LOAD", "").split()
    if len(load) >= 3:
        stats["load_1"] = float(load[0])
        stats["load_5"] = float(load[1])
        stats["load_15"] = float(load[2])

    stats["uptime"] = lines.get("UPTIME", "").removeprefix("up ")
    stats["os_name"] = lines.get("OS", "")
    stats["kernel"] = lines.get("KERNEL", "")
    stats["logged_users"] = int(lines.get("USERS", "0") or 0)
    stats["processes"] = int(lines.get("PROCS", "0") or 0)
    stats["cpu_cores"] = int(lines.get("CORES", "1") or 1)
    net = lines.get("NET", "").split()
    if len(net) >= 2:
        stats["rx_bytes"] = int(net[0])
        stats["tx_bytes"] = int(net[1])
    else:
        stats["rx_bytes"] = 0
        stats["tx_bytes"] = 0
    return stats


def _record_command(
    *,
    result,
    request: CommandRequest,
    connection_id: str,
    published_server_id: str | None,
    lease_id: str | None,
    agent_id: str | None,
) -> None:
    try:
        with session_scope() as db:
            db.add(
                CommandRecord(
                    command_id=result.command_id,
                    connection_id=connection_id,
                    published_server_id=published_server_id,
                    lease_id=lease_id,
                    agent_id=agent_id,
                    actor_type=request.actor_type,
                    mode=request.mode,
                    command_preview=request.command_text[:500],
                    status=result.status,
                    exit_code=result.exit_code,
                    duration_ms=result.duration_ms,
                    stdout_bytes=len(result.stdout.encode("utf-8", errors="replace")),
                    stderr_bytes=len(result.stderr.encode("utf-8", errors="replace")),
                    truncated=result.truncated,
                )
            )
    except Exception:
        logger.exception("Failed to persist command record")


class CommandService:
    def __init__(
        self,
        *,
        runtime: SSHRuntime,
        leases: LeaseService,
        published: PublishedService,
        broker: EventBroker,
        audit: AuditService,
        settings: SettingsService,
        fleet=None,
    ) -> None:
        self.runtime = runtime
        self.leases = leases
        self.published = published
        self.broker = broker
        self.audit = audit
        self.settings = settings
        self.fleet = fleet

    def _record_session(
        self,
        *,
        connection,
        request: CommandRequest,
        result,
        actor_name: str | None,
        agent_id: str | None,
        published_server_id: str | None,
        lease_id: str | None,
    ) -> None:
        if self.fleet is None:
            return
        try:
            profile_id = getattr(getattr(connection, "profile", None), "id", None)
            if profile_id is None and published_server_id:
                server = next(
                    (
                        item
                        for item in self.published.list()
                        if item["id"] == published_server_id
                    ),
                    None,
                )
                profile_id = server["profile_id"] if server else None
            self.fleet.record_command(
                connection_id=getattr(connection, "id", None),
                profile_id=profile_id,
                published_server_id=published_server_id,
                lease_id=lease_id,
                actor_type=request.actor_type,
                actor_name=actor_name,
                agent_id=agent_id,
                command=request.command_text,
                result=result.to_dict(),
                jump_path=list(getattr(getattr(connection, "profile", None), "jump_path", []) or []),
            )
        except Exception:
            logger.debug("Session recording failed", exc_info=True)

    def _timeout(self, requested: int | None) -> int:
        default = int(self.settings.get("default_command_timeout_sec", 300))
        value = int(requested if requested is not None else default)
        return max(1, min(value, 86400))

    def _breaker_key(self, connection: Any) -> str:
        profile = getattr(connection, "profile", None)
        if isinstance(profile, dict):
            return str(profile.get("hostname") or connection.id)
        return str(getattr(profile, "hostname", None) or connection.id)

    def _breaker_guard(self, connection: Any) -> Any:
        reliability = getattr(self, "reliability", None)
        if reliability is None:
            return None
        key = self._breaker_key(connection)
        reliability.breakers.assert_allowed(key)
        return key

    def _breaker_record(self, key: Any, result: Any) -> None:
        reliability = getattr(self, "reliability", None)
        if reliability is None or key is None:
            return
        success = result.status == "COMPLETED" and result.exit_code in (None, 0)
        reliability.breakers.record(
            key, success=success, error=None if success else f"exit {result.exit_code}"
        )

    def execute_agent(
        self,
        *,
        agent,
        lease_id: str,
        command: str,
        timeout_sec: int | None = None,
        script: bool = False,
    ) -> dict[str, Any]:
        if not command or not command.strip():
            raise ValidationError("command is required")
        if len(command) > MAX_COMMAND_CHARS:
            raise ValidationError(f"command exceeds {MAX_COMMAND_CHARS} characters")
        lease = self.leases.require(agent, lease_id)
        connection = self.runtime.require(lease["connection_id"])
        if connection.state != "CONNECTED":
            raise ServerUnavailableError(
                f"Server is not connected (state: {connection.state})",
                details={"connection_id": connection.id, "state": connection.state},
            )
        breaker_key = self._breaker_guard(connection)
        timeout = self._timeout(timeout_sec)
        request = CommandRequest(
            command_text=command,
            actor_type="AGENT",
            actor_id=agent.id,
            actor_name=agent.name,
            mode="SCRIPT" if script else "EXEC",
            timeout_sec=timeout,
            lease_id=lease_id,
            published_server_id=lease["published_server_id"],
        )
        self.audit.emit(
            category="COMMAND",
            level="INFO",
            action="command.started",
            message=f"Agent '{agent.name}' running {'script' if script else 'command'} on "
            f"'{lease['server_alias']}'",
            actor_type="AGENT",
            actor_id=agent.id,
            actor_name=agent.name,
            agent_id=agent.id,
            lease_id=lease_id,
            published_server_id=lease["published_server_id"],
            connection_id=connection.id,
            correlation_id=request.command_id,
            payload={"mode": request.mode, "preview": command[:300], "timeout_sec": timeout},
        )
        self.broker.publish(
            EVENT["COMMAND"],
            {
                "action": "started",
                "command_id": request.command_id,
                "connection_id": connection.id,
                "lease_id": lease_id,
                "agent_name": agent.name,
                "command": command[:1000],
                "mode": request.mode,
            },
        )
        with telemetry.span(
            "ssh.execute",
            component="ssh",
            kind="client",
            correlation_id=request.command_id,
            actor_type="AGENT",
            actor_name=agent.name,
            agent_id=agent.id,
            lease_id=lease_id,
            published_server_id=lease["published_server_id"],
            attributes={"command.mode": request.mode, "command.length": len(command)},
        ) as span_state:
            result = connection.execute_script(request) if script else connection.execute(request)
            span_state["attributes"]["exit_code"] = result.exit_code
            span_state["attributes"]["duration_ms"] = result.duration_ms
            span_state["attributes"]["status"] = result.status
            if result.status in {"ERROR", "TIMED_OUT"} or result.exit_code not in (None, 0):
                span_state["status"] = "ERROR"
        self._breaker_record(breaker_key, result)
        if result.status == "TIMED_OUT":
            level = "WARNING"
        elif result.status == "ERROR" or (result.exit_code not in (None, 0)):
            level = "ERROR"
        else:
            level = "INFO"
        self.audit.emit(
            category="COMMAND",
            level=level,
            action="command.finished",
            message=f"Command {result.status.lower()} (exit {result.exit_code}, {result.duration_ms}ms)",
            actor_type="AGENT",
            actor_id=agent.id,
            actor_name=agent.name,
            agent_id=agent.id,
            lease_id=lease_id,
            published_server_id=lease["published_server_id"],
            connection_id=connection.id,
            correlation_id=request.command_id,
            payload={
                "status": result.status,
                "exit_code": result.exit_code,
                "duration_ms": result.duration_ms,
                "stdout_bytes": len(result.stdout),
                "stderr_bytes": len(result.stderr),
                "truncated": result.truncated,
            },
        )
        _record_command(
            result=result,
            request=request,
            connection_id=connection.id,
            published_server_id=lease["published_server_id"],
            lease_id=lease_id,
            agent_id=agent.id,
        )
        self._record_session(
            connection=connection,
            request=request,
            result=result,
            actor_name=agent.name,
            agent_id=agent.id,
            published_server_id=lease["published_server_id"],
            lease_id=lease_id,
        )
        self.broker.publish(
            EVENT["COMMAND"],
            {
                "action": "finished",
                "command_id": request.command_id,
                "connection_id": connection.id,
                "lease_id": lease_id,
                "status": result.status,
                "exit_code": result.exit_code,
                "duration_ms": result.duration_ms,
            },
        )
        return {
            **result.to_dict(),
            "lease": {
                "id": lease_id,
                "expires_at": lease["expires_at"],
                "ttl_seconds": lease["ttl_seconds"],
                "server_alias": lease["server_alias"],
            },
        }

    def execute_operator(
        self,
        *,
        connection_id: str,
        command: str,
        timeout_sec: int | None = None,
        script: bool = False,
        actor_name: str = "operator",
    ) -> dict[str, Any]:
        if not command or not command.strip():
            raise ValidationError("command is required")
        connection = self.runtime.require(connection_id)
        if connection.state != "CONNECTED":
            raise ServerUnavailableError(
                f"Connection is not available (state: {connection.state})",
                details={"connection_id": connection_id, "state": connection.state},
            )
        breaker_key = self._breaker_guard(connection)
        timeout = self._timeout(timeout_sec)
        request = CommandRequest(
            command_text=command,
            actor_type="OPERATOR",
            actor_name=actor_name,
            mode="SCRIPT" if script else "EXEC",
            timeout_sec=timeout,
        )
        self.audit.emit(
            category="COMMAND",
            level="INFO",
            action="command.started",
            message=f"Operator running {'script' if script else 'command'}",
            actor_type="OPERATOR",
            actor_name=actor_name,
            connection_id=connection_id,
            correlation_id=request.command_id,
            payload={"mode": request.mode, "preview": command[:300], "timeout_sec": timeout},
        )
        with telemetry.span(
            "ssh.execute",
            component="ssh",
            kind="client",
            correlation_id=request.command_id,
            actor_type="OPERATOR",
            actor_name=actor_name,
            attributes={"command.mode": request.mode, "command.length": len(command)},
        ) as span_state:
            result = connection.execute_script(request) if script else connection.execute(request)
            span_state["attributes"]["exit_code"] = result.exit_code
            span_state["attributes"]["duration_ms"] = result.duration_ms
            span_state["attributes"]["status"] = result.status
            if result.status in {"ERROR", "TIMED_OUT"} or result.exit_code not in (None, 0):
                span_state["status"] = "ERROR"
        self._breaker_record(breaker_key, result)
        if result.status == "TIMED_OUT":
            level = "WARNING"
        elif result.status == "ERROR" or (result.exit_code not in (None, 0)):
            level = "ERROR"
        else:
            level = "INFO"
        self.audit.emit(
            category="COMMAND",
            level=level,
            action="command.finished",
            message=f"Command {result.status.lower()} (exit {result.exit_code}, {result.duration_ms}ms)",
            actor_type="OPERATOR",
            actor_name=actor_name,
            connection_id=connection_id,
            correlation_id=request.command_id,
            payload={"status": result.status, "exit_code": result.exit_code},
        )
        _record_command(
            result=result,
            request=request,
            connection_id=connection_id,
            published_server_id=None,
            lease_id=None,
            agent_id=None,
        )
        self._record_session(
            connection=connection,
            request=request,
            result=result,
            actor_name=actor_name,
            agent_id=None,
            published_server_id=None,
            lease_id=None,
        )
        return result.to_dict()

    # ------------------------------------------------------------------
    # Statistics
    # ------------------------------------------------------------------
    def _collect_stats(self, connection_id: str, published_server_id: str | None) -> dict[str, Any]:
        connection = self.runtime.require(connection_id)
        if connection.state != "CONNECTED":
            raise ServerUnavailableError(
                f"Connection is not available (state: {connection.state})",
                details={"connection_id": connection_id, "state": connection.state},
            )
        command = f"bash -c {shlex.quote(_STATS_SCRIPT)}"
        request = CommandRequest(
            command_text=command,
            actor_type="OPERATOR",
            actor_name="stats",
            mode="EXEC",
            timeout_sec=20,
        )
        result = connection.execute(request)
        if result.status != "COMPLETED":
            raise CommandTimeoutError(
                "Could not collect server statistics",
                details={"status": result.status, "stderr": result.stderr[:1000]},
            )
        stats = _parse_stats(result.stdout)
        stats["collected_at"] = datetime.now(UTC).isoformat()
        if published_server_id:
            try:
                with session_scope() as db:
                    db.add(
                        ServerMetric(
                            published_server_id=published_server_id,
                            connection_id=connection_id,
                            cpu_percent=float(stats.get("cpu_percent", 0)),
                            mem_percent=float(stats.get("mem_percent", 0)),
                            mem_used_mb=float(stats.get("mem_used_mb", 0)),
                            mem_total_mb=float(stats.get("mem_total_mb", 0)),
                            disk_percent=float(stats.get("disk_percent", 0)),
                            disk_used_gb=float(stats.get("disk_used_gb", 0)),
                            disk_total_gb=float(stats.get("disk_total_gb", 0)),
                            load_1=float(stats.get("load_1", 0)),
                            load_5=float(stats.get("load_5", 0)),
                            load_15=float(stats.get("load_15", 0)),
                            rx_bytes=int(stats.get("rx_bytes", 0)),
                            tx_bytes=int(stats.get("tx_bytes", 0)),
                            uptime=stats.get("uptime"),
                            os_name=stats.get("os_name"),
                            kernel=stats.get("kernel"),
                            processes=int(stats.get("processes", 0)),
                            cpu_cores=int(stats.get("cpu_cores", 1)),
                        )
                    )
            except Exception:
                logger.exception("Failed to store metric sample")
        stats["connection_id"] = connection_id
        stats["published_server_id"] = published_server_id
        return stats

    def stats_for_agent(self, *, agent, lease_id: str) -> dict[str, Any]:
        lease = self.leases.require(agent, lease_id)
        return self._collect_stats(lease["connection_id"], lease["published_server_id"])

    def stats_for_connection(self, connection_id: str) -> dict[str, Any]:
        published_id = None
        for server in self.published.list():
            if server["connection_id"] == connection_id:
                published_id = server["id"]
                break
        return self._collect_stats(connection_id, published_id)
