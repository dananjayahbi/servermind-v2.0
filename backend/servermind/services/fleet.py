"""Fleet inventory, lifecycle, and trust services.

This service is the operator-facing counterpart to the lease scheduler. It owns
server groups, imports, discovery, bastions, runbooks, health, maintenance,
blueprints, topology, inventory, drift, metric alerts, certificates,
recordings, decommissioning, environment guards, and address drift.

Agents never publish or mutate inventory; every method here is operator-only
unless explicitly documented otherwise.
"""

from __future__ import annotations

import csv
import io
import ipaddress
import json
import logging
import re
import shlex
import shutil
import socket
import subprocess
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import uuid4

from sqlalchemy import func
from sqlalchemy.orm import Session

from servermind.core.errors import (
    BlueprintError,
    CertificateError,
    ConflictError,
    DecommissionError,
    DiscoveryApprovalRequiredError,
    EnvironmentGuardError,
    ImportParseError,
    NotFoundError,
    ProfileNotFoundError,
    ServerMaintenanceError,
    ValidationError,
)
from servermind.core.events import EventBroker
from servermind.db.models import (
    AddressRecord,
    Agent,
    DecommissionJob,
    DesiredState,
    DiscoveryJob,
    FleetImport,
    HostKeyRecord,
    InventorySnapshot,
    Lease,
    MetricAlert,
    MetricAlertRule,
    PublishedServer,
    ServerBlueprint,
    ServerGroup,
    ServerMetric,
    ServerProfile,
    ServerRunbook,
    SessionRecording,
    SshCertificate,
    TopologyEdge,
)
from servermind.db.session import session_scope
from servermind.services.audit import AuditService
from servermind.services.settings import SettingsService
from servermind.ssh.connection import establish_connection, fingerprint
from servermind.ssh.types import ConnectionProfile

logger = logging.getLogger(__name__)

ENVIRONMENTS = ("prod", "staging", "dev", "lab")
GROUP_COLORS = {"teal", "coral", "violet", "mint", "sky", "amber"}
BULK_ACTIONS = {
    "maintenance_on",
    "maintenance_off",
    "tag_add",
    "tag_remove",
    "environment_set",
    "publish",
    "unpublish",
    "snapshot",
    "drift_check",
    "address_check",
    "decommission",
    "delete",
}
ALERT_METRICS = {
    "cpu_percent",
    "mem_percent",
    "disk_percent",
    "load_1",
    "load_5",
    "load_15",
    "disk_used_gb",
    "mem_used_mb",
    "processes",
}
ALERT_OPERATORS = {">", ">=", "<", "<="}
SEVERITIES = {"info", "warning", "critical"}


def _iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC).isoformat()


def _aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value


def _clean_tags(values: Any) -> list[str]:
    if not isinstance(values, list):
        return []
    return sorted({str(value).strip() for value in values if str(value).strip()})


def _clean_ids(values: Any) -> list[str]:
    if not isinstance(values, list):
        return []
    return sorted({str(value).strip() for value in values if str(value).strip()})


def _slug(value: str, fallback: str = "server") -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return cleaned or fallback


def _safe_name(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]", "_", value)


def _parse_datetime(value: Any) -> datetime | None:
    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        parsed = value
    else:
        try:
            parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValidationError("timestamp must be ISO-8601") from exc
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed


class FleetService:
    def __init__(
        self,
        *,
        profiles,
        published,
        runtime,
        broker: EventBroker,
        audit: AuditService,
        settings: SettingsService,
        data_root: Path,
        known_hosts_path: Path,
        commands=None,
        leases=None,
    ) -> None:
        self.profiles = profiles
        self.published = published
        self.runtime = runtime
        self.broker = broker
        self.audit = audit
        self.settings = settings
        self.data_root = data_root
        self.known_hosts_path = known_hosts_path
        self.commands = commands
        self.leases = leases
        self.alert_dispatcher: Callable[..., Any] | None = None
        self._lock = threading.RLock()
        self._connect: Callable[[ConnectionProfile, Path], Any] = establish_connection

    # ------------------------------------------------------------------
    # Shared helpers
    # ------------------------------------------------------------------
    @property
    def archives_dir(self) -> Path:
        path = self.data_root / "archives"
        path.mkdir(parents=True, exist_ok=True)
        return path

    def _audit(
        self,
        action: str,
        message: str,
        *,
        level: str = "INFO",
        category: str = "FLEET",
        actor: str = "operator",
        profile_id: str | None = None,
        payload: dict[str, Any] | None = None,
    ) -> None:
        self.audit.emit(
            category=category,
            level=level,
            action=action,
            message=message,
            actor_type="OPERATOR",
            actor_name=actor,
            profile_id=profile_id,
            payload=payload,
        )

    def _profile(self, db: Session, profile_id: str) -> ServerProfile:
        row = db.get(ServerProfile, profile_id)
        if row is None:
            raise ProfileNotFoundError(profile_id)
        return row

    def _published_for(self, db: Session, profile_id: str) -> PublishedServer | None:
        return (
            db.query(PublishedServer)
            .filter(PublishedServer.profile_id == profile_id)
            .order_by(PublishedServer.created_at.desc())
            .first()
        )

    def _environment(self, profile: ServerProfile) -> str:
        return getattr(profile, "environment", None) or "dev"

    def _profile_summary(self, profile: ServerProfile) -> dict[str, Any]:
        return {
            "id": profile.id,
            "display_name": profile.display_name,
            "hostname": profile.hostname,
            "username": profile.username,
            "environment": self._environment(profile),
            "server_class": profile.server_class or "unclassified",
            "tags": list(profile.tags or []),
            "maintenance_mode": bool(getattr(profile, "maintenance_mode", False)),
            "bastion_profile_id": getattr(profile, "bastion_profile_id", None),
        }

    # ------------------------------------------------------------------
    # FLT-01: import from ssh config, Ansible inventory, CSV
    # ------------------------------------------------------------------
    def preview_import(
        self,
        *,
        source: str,
        content: str,
        filename: str | None = None,
        actor: str = "operator",
    ) -> dict[str, Any]:
        source = (source or "").strip().lower()
        if source not in {"ssh_config", "ansible", "csv"}:
            raise ValidationError("source must be ssh_config, ansible, or csv")
        if not content or not content.strip():
            raise ValidationError("Import content is empty")
        try:
            entries = self._parse_import(source, content)
        except ImportParseError:
            raise
        except Exception as exc:
            raise ImportParseError(f"Could not parse {source} input: {exc}") from exc
        max_rows = int(self.settings.get("fleet_import_max_rows", 500))
        if len(entries) > max_rows:
            raise ImportParseError(f"Import has {len(entries)} rows; the limit is {max_rows}")

        with session_scope() as db:
            existing = {
                (row.hostname.lower(), int(row.port), row.username.lower())
                for row in db.query(ServerProfile).all()
            }
            names = {row.display_name.lower() for row in db.query(ServerProfile).all()}
            for entry in entries:
                key = (
                    entry["hostname"].lower(),
                    int(entry["port"]),
                    entry["username"].lower(),
                )
                entry["duplicate"] = key in existing
                entry["name_conflict"] = entry["display_name"].lower() in names
                entry["valid"] = bool(entry["hostname"] and entry["username"])
            summary = {
                "total": len(entries),
                "valid": sum(1 for entry in entries if entry["valid"]),
                "duplicates": sum(1 for entry in entries if entry["duplicate"]),
                "invalid": sum(1 for entry in entries if not entry["valid"]),
                "groups": sorted({entry.get("group") for entry in entries if entry.get("group")}),
            }
            row = FleetImport(
                source=source,
                filename=filename,
                status="PREVIEW",
                entries=entries,
                summary=summary,
            )
            db.add(row)
            db.flush()
            result = self._import_public(row)
        self._audit(
            "fleet.import_previewed",
            f"Parsed {summary['total']} server(s) from {source}",
            actor=actor,
            payload={"import_id": result["id"], **summary},
        )
        return result

    def _parse_import(self, source: str, content: str) -> list[dict[str, Any]]:
        if source == "ssh_config":
            return self._parse_ssh_config(content)
        if source == "ansible":
            return self._parse_ansible(content)
        return self._parse_csv(content)

    def _entry(
        self,
        *,
        display_name: str,
        hostname: str,
        port: Any = 22,
        username: str = "root",
        auth_method: str = "ppk",
        ppk_file_path: str | None = None,
        environment: str = "dev",
        tags: list[str] | None = None,
        server_class: str = "unclassified",
        bastion_alias: str | None = None,
        group: str | None = None,
    ) -> dict[str, Any]:
        try:
            clean_port = int(port or 22)
        except (TypeError, ValueError):
            clean_port = 22
        if not 1 <= clean_port <= 65535:
            clean_port = 22
        environment = str(environment or "dev").lower()
        if environment not in ENVIRONMENTS:
            environment = "dev"
        return {
            "display_name": (display_name or hostname or "server")[:80],
            "hostname": (hostname or "").strip()[:255],
            "port": clean_port,
            "username": (username or "root").strip()[:80],
            "auth_method": auth_method if auth_method in {"ppk", "password", "certificate"} else "ppk",
            "ppk_file_path": ppk_file_path,
            "environment": environment,
            "tags": _clean_tags(tags or []),
            "server_class": (server_class or "unclassified")[:32],
            "bastion_alias": bastion_alias,
            "group": group,
            "valid": bool(hostname and username),
        }

    def _parse_ssh_config(self, content: str) -> list[dict[str, Any]]:
        entries: list[dict[str, Any]] = []
        current: dict[str, Any] | None = None
        aliases: list[str] = []
        for raw in content.splitlines():
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            parts = line.split(None, 1)
            if len(parts) != 2:
                continue
            key, value = parts[0].lower(), parts[1].strip()
            if key == "host":
                if current is not None:
                    self._flush_ssh_host(entries, aliases, current)
                aliases = [item for item in value.split() if item and not any(ch in item for ch in "*?!")]
                current = {}
            elif current is not None:
                if key == "hostname":
                    current["hostname"] = value
                elif key == "user":
                    current["username"] = value
                elif key == "port":
                    current["port"] = value
                elif key == "identityfile":
                    current["ppk_file_path"] = str(
                        Path(value.strip('"')).expanduser().as_posix()
                    )
                elif key == "proxyjump":
                    current["bastion_alias"] = value.split(",")[0].strip()
        if current is not None:
            self._flush_ssh_host(entries, aliases, current)
        return entries

    def _flush_ssh_host(
        self, entries: list[dict[str, Any]], aliases: list[str], current: dict[str, Any]
    ) -> None:
        if not aliases:
            return
        for alias in aliases:
            entries.append(
                self._entry(
                    display_name=alias,
                    hostname=current.get("hostname") or alias,
                    port=current.get("port", 22),
                    username=current.get("username", "root"),
                    auth_method="ppk",
                    ppk_file_path=current.get("ppk_file_path"),
                    tags=["imported", "ssh-config"],
                    bastion_alias=current.get("bastion_alias"),
                )
            )

    def _parse_ansible(self, content: str) -> list[dict[str, Any]]:
        stripped = content.lstrip()
        if stripped.startswith("all:") or "\n  hosts:" in content or "\n  children:" in content:
            return self._parse_ansible_yaml(content)
        return self._parse_ansible_ini(content)

    def _parse_ansible_ini(self, content: str) -> list[dict[str, Any]]:
        entries: list[dict[str, Any]] = []
        group: str | None = None
        for raw in content.splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or line.startswith(";"):
                continue
            if line.startswith("[") and line.endswith("]"):
                group = line[1:-1].split(":")[0].strip() or None
                continue
            tokens = line.split()
            if not tokens:
                continue
            host = tokens[0]
            if host in {"localhost", "127.0.0.1", "::1"} and group in {None, "all"}:
                pass
            variables: dict[str, str] = {}
            for token in tokens[1:]:
                if "=" in token:
                    key, value = token.split("=", 1)
                    variables[key.strip()] = value.strip()
            hostname = variables.get("ansible_host") or host
            entries.append(
                self._entry(
                    display_name=host,
                    hostname=hostname,
                    port=variables.get("ansible_port", 22),
                    username=variables.get("ansible_user", variables.get("ansible_ssh_user", "root")),
                    auth_method="ppk",
                    ppk_file_path=variables.get("ansible_ssh_private_key_file"),
                    tags=["imported", "ansible"] + ([group] if group else []),
                    bastion_alias=variables.get("ansible_ssh_common_args"),
                    group=group,
                )
            )
        return entries

    def _parse_ansible_yaml(self, content: str) -> list[dict[str, Any]]:
        entries: list[dict[str, Any]] = []
        group: str | None = None
        in_hosts = False
        hosts_indent = 0
        host: dict[str, Any] | None = None
        host_indent = 0
        host_name: str | None = None

        def flush() -> None:
            nonlocal host, host_name
            if host is None or not host_name:
                host = None
                host_name = None
                return
            entries.append(
                self._entry(
                    display_name=host_name,
                    hostname=host.get("ansible_host") or host_name,
                    port=host.get("ansible_port", 22),
                    username=host.get("ansible_user", host.get("ansible_ssh_user", "root")),
                    ppk_file_path=host.get("ansible_ssh_private_key_file"),
                    tags=["imported", "ansible"] + ([group] if group else []),
                    group=group,
                )
            )
            host = None
            host_name = None

        for raw in content.splitlines():
            if not raw.strip() or raw.lstrip().startswith("#"):
                continue
            indent = len(raw) - len(raw.lstrip())
            line = raw.strip()
            if line.startswith("- "):
                line = line[2:].strip()
            if line.endswith(":"):
                name = line[:-1].strip()
                if name in {"all", "children", "hosts", "vars"}:
                    in_hosts = name == "hosts"
                    hosts_indent = indent
                    group = group if name in {"hosts", "vars"} else None
                    continue
                if in_hosts and indent > hosts_indent:
                    flush()
                    host_name = name
                    host = {}
                    host_indent = indent
                    continue
                if indent <= 2:
                    flush()
                    group = name
                    in_hosts = False
                continue
            if in_hosts and host is not None and indent > host_indent and ":" in line:
                key, value = line.split(":", 1)
                host[key.strip()] = value.strip().strip('"').strip("'")
            elif in_hosts and ":" in line and indent >= hosts_indent:
                key, value = line.split(":", 1)
                # Inline mapping form: hostname: {ansible_host: 10.0.0.5}
                name = key.strip().strip('"').strip("'")
                if not name:
                    continue
                flush()
                inline = value.strip()
                host_name = name
                host = {}
                if inline.startswith("{") and inline.endswith("}"):
                    for pair in inline[1:-1].split(","):
                        if ":" in pair:
                            k, v = pair.split(":", 1)
                            host[k.strip()] = v.strip().strip('"').strip("'")
        flush()
        return entries

    def _parse_csv(self, content: str) -> list[dict[str, Any]]:
        reader = csv.DictReader(io.StringIO(content))
        if not reader.fieldnames:
            raise ImportParseError("CSV needs a header row")
        aliases = {
            "display_name": {"display_name", "name", "alias", "label"},
            "hostname": {"hostname", "host", "ip", "address"},
            "port": {"port", "ssh_port"},
            "username": {"username", "user"},
            "auth_method": {"auth_method", "auth"},
            "ppk_file_path": {"ppk_file_path", "key", "identity_file"},
            "environment": {"environment", "env"},
            "tags": {"tags"},
            "server_class": {"server_class", "class"},
            "bastion_alias": {"bastion", "bastion_alias", "proxy_jump", "jump"},
            "group": {"group"},
        }
        lookup: dict[str, str] = {}
        for field, names in aliases.items():
            for header in reader.fieldnames:
                if header and header.strip().lower() in names:
                    lookup[field] = header
                    break
        if "hostname" not in lookup:
            raise ImportParseError("CSV needs a host/hostname/ip/address column")
        entries: list[dict[str, Any]] = []
        for raw in reader:
            hostname = (raw.get(lookup["hostname"]) or "").strip()
            if not hostname:
                continue
            tags_raw = raw.get(lookup.get("tags", ""), "") or ""
            tags = [item.strip() for item in re.split(r"[;,|]", tags_raw) if item.strip()]
            entries.append(
                self._entry(
                    display_name=(raw.get(lookup.get("display_name", ""), "") or hostname).strip(),
                    hostname=hostname,
                    port=raw.get(lookup.get("port", ""), 22) or 22,
                    username=(raw.get(lookup.get("username", ""), "") or "root").strip(),
                    auth_method=(raw.get(lookup.get("auth_method", ""), "") or "ppk").strip(),
                    ppk_file_path=(raw.get(lookup.get("ppk_file_path", ""), "") or "").strip() or None,
                    environment=(raw.get(lookup.get("environment", ""), "") or "dev").strip(),
                    tags=tags,
                    server_class=(raw.get(lookup.get("server_class", ""), "") or "unclassified").strip(),
                    bastion_alias=(raw.get(lookup.get("bastion_alias", ""), "") or "").strip() or None,
                    group=(raw.get(lookup.get("group", ""), "") or "").strip() or None,
                )
            )
        return entries

    def _import_public(self, row: FleetImport) -> dict[str, Any]:
        return {
            "id": row.id,
            "source": row.source,
            "filename": row.filename,
            "status": row.status,
            "entries": list(row.entries or []),
            "summary": dict(row.summary or {}),
            "created_at": _iso(row.created_at),
            "committed_at": _iso(row.committed_at),
        }

    def list_imports(self, limit: int = 50) -> list[dict[str, Any]]:
        with session_scope() as db:
            rows = db.query(FleetImport).order_by(FleetImport.created_at.desc()).limit(limit).all()
            return [self._import_public(row) for row in rows]

    def get_import(self, import_id: str) -> dict[str, Any]:
        with session_scope() as db:
            row = db.get(FleetImport, import_id)
            if row is None:
                raise NotFoundError("Import not found", details={"import_id": import_id})
            return self._import_public(row)

    def commit_import(
        self,
        import_id: str,
        *,
        include_duplicates: bool = False,
        create_groups: bool = True,
        actor: str = "operator",
    ) -> dict[str, Any]:
        with session_scope() as db:
            row = db.get(FleetImport, import_id)
            if row is None:
                raise NotFoundError("Import not found", details={"import_id": import_id})
            if row.status == "COMMITTED":
                raise ConflictError("This import was already committed")
            entries = list(row.entries or [])
            aliases = {entry["display_name"]: entry for entry in entries if entry.get("display_name")}
            created: list[dict[str, Any]] = []
            skipped: list[dict[str, Any]] = []
            errors: list[dict[str, Any]] = []
            group_members: dict[str, list[str]] = {}
            for entry in entries:
                if not entry.get("valid", True):
                    errors.append({"display_name": entry.get("display_name"), "error": "invalid row"})
                    continue
                if entry.get("duplicate") and not include_duplicates:
                    skipped.append(
                        {
                            "display_name": entry.get("display_name"),
                            "reason": "duplicate hostname/port/user",
                        }
                    )
                    continue
                try:
                    data = {
                        "display_name": entry["display_name"],
                        "hostname": entry["hostname"],
                        "port": entry["port"],
                        "username": entry["username"],
                        "auth_method": entry["auth_method"],
                        "ppk_file_path": entry.get("ppk_file_path"),
                        "environment": entry.get("environment", "dev"),
                        "tags": entry.get("tags", []),
                        "server_class": entry.get("server_class", "unclassified"),
                    }
                    bastion_alias = entry.get("bastion_alias")
                    if bastion_alias:
                        bastion = aliases.get(bastion_alias)
                        if bastion:
                            existing = (
                                db.query(ServerProfile)
                                .filter(ServerProfile.hostname == bastion["hostname"])
                                .first()
                            )
                            if existing is not None:
                                data["bastion_profile_id"] = existing.id
                    if data["auth_method"] == "password":
                        data["auth_method"] = "ppk"
                    if not data.get("ppk_file_path") and data["auth_method"] == "ppk":
                        errors.append(
                            {
                                "display_name": entry["display_name"],
                                "error": "ppk_file_path is required for key auth",
                            }
                        )
                        continue
                    profile = self.profiles.create(data, db=db)
                    created.append(profile)
                    if create_groups and entry.get("group"):
                        group_members.setdefault(entry["group"], []).append(profile["id"])
                except Exception as exc:
                    errors.append({"display_name": entry.get("display_name"), "error": str(exc)})
            for group_name, member_ids in group_members.items():
                group = db.query(ServerGroup).filter(ServerGroup.name == group_name).first()
                if group is None:
                    group = ServerGroup(name=group_name[:80], description="Imported from fleet import")
                    db.add(group)
                    db.flush()
                group.member_ids = sorted(set(list(group.member_ids or []) + member_ids))
            row.status = "COMMITTED"
            row.committed_at = datetime.now(UTC)
            row.summary = {
                **(row.summary or {}),
                "created": len(created),
                "skipped": len(skipped),
                "errors": len(errors),
            }
            result = {
                "id": row.id,
                "status": row.status,
                "created": created,
                "skipped": skipped,
                "errors": errors,
                "groups": sorted(group_members),
            }
            db.flush()
        self._audit(
            "fleet.import_committed",
            f"Imported {len(created)} profile(s) from {row.source}",
            actor=actor,
            payload={"import_id": import_id, "created": len(created), "skipped": len(skipped)},
        )
        self.broker.publish("fleet.import", {"action": "committed", "import_id": import_id})
        return result

    # ------------------------------------------------------------------
    # FLT-02: network discovery with explicit approval
    # ------------------------------------------------------------------
    def _validate_cidr(self, cidr: str) -> tuple[ipaddress._BaseNetwork, list[str]]:
        try:
            network = ipaddress.ip_network(cidr, strict=False)
        except ValueError as exc:
            raise ValidationError("cidr must be a valid IPv4 or IPv6 network") from exc
        if network.version != 4:
            raise ValidationError("Discovery currently supports IPv4 networks only")
        if self.settings.get("fleet_discovery_private_only", True) and not network.is_private:
            raise ValidationError("Discovery is limited to private networks by default")
        max_hosts = int(self.settings.get("fleet_discovery_max_hosts", 1024))
        if network.num_addresses > max_hosts:
            raise ValidationError(
                f"Discovery is limited to {max_hosts} addresses; this network has {network.num_addresses}"
            )
        hosts = [str(host) for host in network.hosts()]
        if not hosts and network.num_addresses == 1:
            hosts = [str(network.network_address)]
        return network, hosts

    def create_discovery(
        self,
        *,
        cidr: str,
        ports: list[int] | None = None,
        note: str | None = None,
        actor: str = "operator",
    ) -> dict[str, Any]:
        _, hosts = self._validate_cidr(cidr)
        cleaned_ports: list[int] = []
        for value in ports or self.settings.get("fleet_discovery_ports", [22]):
            try:
                port = int(value)
            except (TypeError, ValueError) as exc:
                raise ValidationError("ports must be numbers") from exc
            if not 1 <= port <= 65535:
                raise ValidationError("ports must be between 1 and 65535")
            cleaned_ports.append(port)
        with session_scope() as db:
            row = DiscoveryJob(
                cidr=cidr,
                ports=sorted(set(cleaned_ports)),
                status="PENDING_APPROVAL",
                meta={"note": note, "host_count": len(hosts)},
            )
            db.add(row)
            db.flush()
            result = self._discovery_public(row)
        self._audit(
            "fleet.discovery_requested",
            f"Requested discovery of {cidr} ({len(hosts)} addresses)",
            actor=actor,
            payload={"discovery_id": result["id"], "cidr": cidr, "ports": cleaned_ports},
        )
        return result

    def _discovery_public(self, row: DiscoveryJob) -> dict[str, Any]:
        return {
            "id": row.id,
            "cidr": row.cidr,
            "ports": list(row.ports or []),
            "status": row.status,
            "found": list(row.found or []),
            "error": row.error,
            "meta": dict(row.meta or {}),
            "approved_at": _iso(row.approved_at),
            "approved_by": row.approved_by,
            "started_at": _iso(row.started_at),
            "completed_at": _iso(row.completed_at),
            "created_at": _iso(row.created_at),
        }

    def list_discoveries(self, limit: int = 50) -> list[dict[str, Any]]:
        with session_scope() as db:
            rows = (
                db.query(DiscoveryJob)
                .order_by(DiscoveryJob.created_at.desc())
                .limit(limit)
                .all()
            )
            return [self._discovery_public(row) for row in rows]

    def approve_discovery(self, discovery_id: str, *, actor: str = "operator") -> dict[str, Any]:
        with session_scope() as db:
            row = db.get(DiscoveryJob, discovery_id)
            if row is None:
                raise NotFoundError("Discovery job not found", details={"discovery_id": discovery_id})
            if row.status not in {"PENDING_APPROVAL", "APPROVED"}:
                raise ConflictError(f"Discovery job is {row.status}")
            row.status = "APPROVED"
            row.approved_at = datetime.now(UTC)
            row.approved_by = actor
            db.flush()
            result = self._discovery_public(row)
        self._audit(
            "fleet.discovery_approved",
            f"Approved discovery of {row.cidr}",
            actor=actor,
            payload={"discovery_id": discovery_id},
        )
        return result

    def _probe_host(self, host: str, ports: list[int], timeout_ms: int) -> dict[str, Any] | None:
        open_ports: list[int] = []
        for port in ports:
            try:
                with socket.create_connection((host, port), timeout=max(0.05, timeout_ms / 1000)):
                    open_ports.append(port)
            except OSError:
                continue
        if not open_ports:
            return None
        try:
            name = socket.gethostbyaddr(host)[0]
        except OSError:
            name = None
        return {"hostname": host, "address": host, "reverse_dns": name, "ports": open_ports}

    def run_discovery(self, discovery_id: str, *, actor: str = "operator") -> dict[str, Any]:
        with session_scope() as db:
            row = db.get(DiscoveryJob, discovery_id)
            if row is None:
                raise NotFoundError("Discovery job not found", details={"discovery_id": discovery_id})
            if row.status != "APPROVED":
                raise DiscoveryApprovalRequiredError(
                    "Discovery must be approved before it runs",
                    details={"discovery_id": discovery_id, "status": row.status},
                )
            row.status = "RUNNING"
            row.started_at = datetime.now(UTC)
            cidr = row.cidr
            ports = list(row.ports or [22])
        _, hosts = self._validate_cidr(cidr)
        timeout_ms = int(self.settings.get("fleet_discovery_timeout_ms", 800))
        found: list[dict[str, Any]] = []
        error: str | None = None
        try:
            with ThreadPoolExecutor(max_workers=min(32, max(1, len(hosts)))) as pool:
                for result in pool.map(
                    lambda host: self._probe_host(host, ports, timeout_ms), hosts
                ):
                    if result:
                        found.append(result)
        except Exception as exc:
            error = str(exc)
        with session_scope() as db:
            row = db.get(DiscoveryJob, discovery_id)
            if row is not None:
                row.found = sorted(found, key=lambda item: item["address"])
                row.status = "FAILED" if error else "COMPLETED"
                row.error = error
                row.completed_at = datetime.now(UTC)
                db.flush()
                result = self._discovery_public(row)
        self._audit(
            "fleet.discovery_completed",
            f"Discovery of {cidr} found {len(found)} host(s)",
            level="WARNING" if error else "INFO",
            actor=actor,
            payload={"discovery_id": discovery_id, "found": len(found), "error": error},
        )
        self.broker.publish("fleet.discovery", {"action": "completed", "job": result})
        return result

    def promote_discovery(
        self,
        discovery_id: str,
        *,
        addresses: list[str] | None = None,
        username: str = "root",
        environment: str = "dev",
        tags: list[str] | None = None,
        actor: str = "operator",
    ) -> dict[str, Any]:
        with session_scope() as db:
            row = db.get(DiscoveryJob, discovery_id)
            if row is None:
                raise NotFoundError("Discovery job not found", details={"discovery_id": discovery_id})
            selected = set(addresses or [item["address"] for item in row.found or []])
            created: list[dict[str, Any]] = []
            skipped: list[dict[str, Any]] = []
            for item in row.found or []:
                if item.get("address") not in selected:
                    continue
                hostname = item.get("address")
                existing = (
                    db.query(ServerProfile)
                    .filter(ServerProfile.hostname == hostname)
                    .first()
                )
                if existing is not None:
                    skipped.append({"hostname": hostname, "reason": "already known"})
                    continue
                try:
                    profile = self.profiles.create(
                        {
                            "display_name": (item.get("reverse_dns") or hostname)[:80],
                            "hostname": hostname,
                            "port": (item.get("ports") or [22])[0],
                            "username": username,
                            "auth_method": "ppk",
                            "environment": environment,
                            "tags": _clean_tags(tags or ["discovered"]),
                        },
                        db=db,
                    )
                    created.append(profile)
                except Exception as exc:
                    skipped.append({"hostname": hostname, "reason": str(exc)})
        self._audit(
            "fleet.discovery_promoted",
            f"Promoted {len(created)} discovered host(s) into inventory",
            actor=actor,
            payload={"discovery_id": discovery_id, "created": len(created)},
        )
        return {"discovery_id": discovery_id, "created": created, "skipped": skipped}

    # ------------------------------------------------------------------
    # FLT-03: groups, tags, and bulk operations
    # ------------------------------------------------------------------
    def _group_public(self, row: ServerGroup, db: Session) -> dict[str, Any]:
        member_ids = list(row.member_ids or [])
        members = []
        if member_ids:
            rows = db.query(ServerProfile).filter(ServerProfile.id.in_(member_ids)).all()
            members = [self._profile_summary(profile) for profile in rows]
        return {
            "id": row.id,
            "name": row.name,
            "description": row.description,
            "color": row.color,
            "tags": list(row.tags or []),
            "member_ids": member_ids,
            "members": members,
            "member_count": len(member_ids),
            "created_at": _iso(row.created_at),
            "updated_at": _iso(row.updated_at),
        }

    def list_groups(self) -> list[dict[str, Any]]:
        with session_scope() as db:
            rows = db.query(ServerGroup).order_by(ServerGroup.name).all()
            return [self._group_public(row, db) for row in rows]

    def create_group(self, data: dict[str, Any], *, actor: str = "operator") -> dict[str, Any]:
        name = str(data.get("name") or "").strip()
        if not name:
            raise ValidationError("name is required")
        with session_scope() as db:
            if db.query(ServerGroup).filter(func.lower(ServerGroup.name) == name.lower()).first():
                raise ConflictError(f"A group named '{name}' already exists")
            color = str(data.get("color") or "teal").lower()
            row = ServerGroup(
                name=name[:80],
                description=data.get("description") or None,
                color=color if color in GROUP_COLORS else "teal",
                member_ids=_clean_ids(data.get("member_ids") or []),
                tags=_clean_tags(data.get("tags") or []),
            )
            db.add(row)
            db.flush()
            result = self._group_public(row, db)
        self._audit("fleet.group_created", f"Created server group '{name}'", actor=actor, payload={"group_id": result["id"]})
        return result

    def update_group(self, group_id: str, data: dict[str, Any], *, actor: str = "operator") -> dict[str, Any]:
        with session_scope() as db:
            row = db.get(ServerGroup, group_id)
            if row is None:
                raise NotFoundError("Group not found", details={"group_id": group_id})
            if "name" in data:
                name = str(data.get("name") or "").strip()
                if not name:
                    raise ValidationError("name cannot be blank")
                duplicate = (
                    db.query(ServerGroup)
                    .filter(func.lower(ServerGroup.name) == name.lower(), ServerGroup.id != group_id)
                    .first()
                )
                if duplicate:
                    raise ConflictError(f"A group named '{name}' already exists")
                row.name = name[:80]
            if "description" in data:
                row.description = data.get("description") or None
            if "color" in data:
                color = str(data.get("color") or "teal").lower()
                row.color = color if color in GROUP_COLORS else "teal"
            if "member_ids" in data:
                row.member_ids = _clean_ids(data.get("member_ids") or [])
            if "tags" in data:
                row.tags = _clean_tags(data.get("tags") or [])
            db.flush()
            result = self._group_public(row, db)
        self._audit("fleet.group_updated", f"Updated server group '{result['name']}'", actor=actor, payload={"group_id": group_id})
        return result

    def delete_group(self, group_id: str, *, actor: str = "operator") -> None:
        with session_scope() as db:
            row = db.get(ServerGroup, group_id)
            if row is None:
                raise NotFoundError("Group not found", details={"group_id": group_id})
            name = row.name
            db.delete(row)
        self._audit("fleet.group_deleted", f"Deleted server group '{name}'", actor=actor, payload={"group_id": group_id})

    def set_group_members(self, group_id: str, member_ids: list[str], *, actor: str = "operator") -> dict[str, Any]:
        return self.update_group(group_id, {"member_ids": member_ids}, actor=actor)

    def bulk(
        self,
        *,
        profile_ids: list[str],
        action: str,
        params: dict[str, Any] | None = None,
        actor: str = "operator",
    ) -> dict[str, Any]:
        action = (action or "").strip().lower()
        if action not in BULK_ACTIONS:
            raise ValidationError(f"action must be one of: {', '.join(sorted(BULK_ACTIONS))}")
        ids = _clean_ids(profile_ids)
        if not ids:
            raise ValidationError("profile_ids cannot be empty")
        if len(ids) > 200:
            raise ValidationError("Bulk operations are limited to 200 profiles")
        params = params or {}
        batch_id = str(uuid4())
        results: list[dict[str, Any]] = []
        for profile_id in ids:
            try:
                result = self._bulk_one(profile_id, action, params, actor=actor)
                results.append({"profile_id": profile_id, "ok": True, "result": result})
            except Exception as exc:
                results.append({"profile_id": profile_id, "ok": False, "error": str(exc)})
        ok = sum(1 for item in results if item["ok"])
        self._audit(
            "fleet.bulk_operation",
            f"Bulk {action} completed for {ok}/{len(results)} profile(s)",
            level="WARNING" if ok != len(results) else "INFO",
            actor=actor,
            payload={"batch_id": batch_id, "action": action, "profile_ids": ids},
        )
        self.broker.publish("fleet.bulk", {"action": action, "batch_id": batch_id, "ok": ok, "total": len(results)})
        return {"batch_id": batch_id, "action": action, "ok": ok, "total": len(results), "results": results}

    def _bulk_one(self, profile_id: str, action: str, params: dict[str, Any], *, actor: str) -> Any:
        if action == "maintenance_on":
            return self.set_maintenance(
                profile_id,
                enabled=True,
                until=params.get("until"),
                note=params.get("note"),
                actor=actor,
            )
        if action == "maintenance_off":
            return self.set_maintenance(profile_id, enabled=False, actor=actor)
        if action in {"tag_add", "tag_remove"}:
            tags = _clean_tags(params.get("tags") or [])
            if not tags:
                raise ValidationError("tags are required")
            return self._edit_profile_tags(profile_id, tags, add=action == "tag_add", actor=actor)
        if action == "environment_set":
            environment = str(params.get("environment") or "").lower()
            if environment not in ENVIRONMENTS:
                raise ValidationError(f"environment must be one of: {', '.join(ENVIRONMENTS)}")
            return self._edit_profile_field(profile_id, {"environment": environment}, actor=actor)
        if action == "publish":
            with session_scope() as db:
                existing = self._published_for(db, profile_id)
            if existing is not None:
                return {"alias": existing.alias, "status": existing.status, "skipped": True}
            return self.published.publish(profile_id=profile_id, auto_start=bool(params.get("auto_start", True)), actor_name=actor)
        if action == "unpublish":
            with session_scope() as db:
                existing = self._published_for(db, profile_id)
            if existing is None:
                return {"skipped": True, "reason": "not published"}
            self.published.unpublish(existing.id, actor_name=actor, reason="bulk_unpublish")
            return {"unpublished": existing.id}
        if action == "snapshot":
            return self.capture_inventory(profile_id, kinds=params.get("kinds") or ["packages", "services"], actor=actor)
        if action == "drift_check":
            return self.check_drift(profile_id, actor=actor)
        if action == "address_check":
            return self.check_address(profile_id, actor=actor)
        if action == "decommission":
            return self.start_decommission(profile_id, reason=params.get("reason"), actor=actor)
        if action == "delete":
            self.profiles.delete(profile_id)
            return {"deleted": profile_id}
        raise ValidationError(f"Unsupported action: {action}")

    def _edit_profile_tags(self, profile_id: str, tags: list[str], *, add: bool, actor: str) -> dict[str, Any]:
        with session_scope() as db:
            profile = self._profile(db, profile_id)
            current = set(profile.tags or [])
            profile.tags = sorted(current | set(tags)) if add else sorted(current - set(tags))
            db.flush()
            result = self.profiles.to_public(profile)
        self._audit("fleet.tags_updated", f"{'Added' if add else 'Removed'} tags on '{result['display_name']}'", actor=actor, profile_id=profile_id, payload={"tags": tags})
        return result

    def _edit_profile_field(self, profile_id: str, values: dict[str, Any], *, actor: str) -> dict[str, Any]:
        result = self.profiles.update(profile_id, values)
        self._audit("fleet.profile_updated", f"Updated '{result['display_name']}'", actor=actor, profile_id=profile_id, payload={"keys": sorted(values)})
        return result

    # ------------------------------------------------------------------
    # FLT-07: connection preflight (DNS, TCP, auth, sudo, disk, clock)
    # ------------------------------------------------------------------
    @staticmethod
    def _run_client_command(client: Any, command: str, timeout: int = 20) -> dict[str, Any]:
        _stdin, stdout, stderr = client.exec_command(command, timeout=timeout)
        out = stdout.read().decode("utf-8", errors="replace") if hasattr(stdout, "read") else str(stdout)
        err = stderr.read().decode("utf-8", errors="replace") if hasattr(stderr, "read") else str(stderr)
        try:
            code = stdout.channel.recv_exit_status()  # type: ignore[union-attr]
        except Exception:
            code = 0 if not err else 1
        return {"stdout": out, "stderr": err, "exit_code": code}

    def preflight(self, profile_id: str, *, actor: str = "operator") -> dict[str, Any]:
        with session_scope() as db:
            profile = self._profile(db, profile_id)
            summary = self._profile_summary(profile)
        connection_profile = self.profiles.resolve_connection_profile(profile_id)
        timeout_sec = int(self.settings.get("fleet_preflight_timeout_sec", 20))
        checks: list[dict[str, Any]] = []

        addresses: list[str] = []
        try:
            infos = socket.getaddrinfo(connection_profile.hostname, connection_profile.port, proto=socket.IPPROTO_TCP)
            addresses = sorted({str(info[4][0]) for info in infos})
            checks.append({"id": "dns", "label": "DNS", "status": "ok", "detail": ", ".join(addresses)})
        except OSError as exc:
            checks.append({"id": "dns", "label": "DNS", "status": "failed", "detail": str(exc)})

        try:
            with socket.create_connection(
                (connection_profile.hostname, connection_profile.port), timeout=timeout_sec
            ):
                checks.append(
                    {
                        "id": "tcp",
                        "label": "TCP",
                        "status": "ok",
                        "detail": f"{connection_profile.hostname}:{connection_profile.port} reachable",
                    }
                )
        except OSError as exc:
            checks.append({"id": "tcp", "label": "TCP", "status": "failed", "detail": str(exc)})

        credential = self.credential_status(profile)
        checks.append(
            {
                "id": "credential",
                "label": "Credential",
                "status": "ok" if credential["status"] == "ok" else "warn",
                "detail": credential["detail"],
            }
        )
        checks.append(
            {
                "id": "agent_forwarding",
                "label": "Agent forwarding",
                "status": "ok" if connection_profile.agent_forwarding != "enabled" else "warn",
                "detail": connection_profile.agent_forwarding,
            }
        )
        if connection_profile.jump_profiles:
            checks.append(
                {
                    "id": "bastion",
                    "label": "Bastion chain",
                    "status": "ok",
                    "detail": " → ".join(connection_profile.jump_path),
                }
            )

        client = None
        host_key: dict[str, Any] | None = None
        try:
            client = self._connect(connection_profile, self.known_hosts_path)
            checks.append({"id": "auth", "label": "Authentication", "status": "ok", "detail": "SSH session established"})
            transport = client.get_transport() if hasattr(client, "get_transport") else None
            key = transport.get_remote_server_key() if transport else None
            host_key = self._record_host_key(
                profile,
                fingerprint(key) if key else None,
                key.get_name() if key else None,
                actor=actor,
            )
            checks.append(
                {
                    "id": "host_key",
                    "label": "Host key",
                    "status": "ok" if host_key["status"] == "trusted" else "warn",
                    "detail": host_key.get("fingerprint") or "not reported",
                }
            )
            try:
                sudo = self._run_client_command(client, "sudo -n true", timeout=timeout_sec)
                if sudo["exit_code"] == 0:
                    detail = "passwordless sudo available"
                    status = "ok"
                elif connection_profile.sudo_password:
                    detail = "sudo password configured (not exercised)"
                    status = "ok"
                else:
                    detail = "sudo requires a password"
                    status = "warn"
                checks.append({"id": "sudo", "label": "Sudo", "status": status, "detail": detail})
            except Exception as exc:
                checks.append({"id": "sudo", "label": "Sudo", "status": "warn", "detail": str(exc)})

            disk = self._run_remote(client, "df -Pk / | awk 'NR==2{print $2, $3, $5}'", timeout_sec)
            if disk["exit_code"] == 0 and disk["stdout"].strip():
                parts = disk["stdout"].split()
                percent = parts[2] if len(parts) >= 3 else "?"
                try:
                    status = "ok" if float(str(percent).replace("%", "")) < 85 else "warn"
                except ValueError:
                    status = "warn"
                checks.append({"id": "disk", "label": "Disk", "status": status, "detail": f"{percent} used"})
            else:
                checks.append({"id": "disk", "label": "Disk", "status": "warn", "detail": disk["stderr"] or "no output"})

            clock = self._run_remote(client, "date -u +%s", timeout_sec)
            if clock["exit_code"] == 0 and clock["stdout"].strip().isdigit():
                remote = int(clock["stdout"].strip())
                local = int(datetime.now(UTC).timestamp())
                skew = abs(local - remote)
                checks.append(
                    {
                        "id": "clock",
                        "label": "Clock",
                        "status": "ok" if skew <= 120 else "warn",
                        "detail": f"{skew}s skew",
                    }
                )
            else:
                checks.append({"id": "clock", "label": "Clock", "status": "warn", "detail": clock["stderr"] or "no output"})
        except Exception as exc:
            checks.append({"id": "auth", "label": "Authentication", "status": "failed", "detail": str(exc)})
        finally:
            if client is not None and hasattr(client, "close"):
                try:
                    client.close()
                except Exception:
                    pass

        address_record = None
        try:
            address_record = self.check_address(profile_id, actor=actor)
        except Exception:
            logger.debug("Address check failed for %s", profile_id, exc_info=True)

        ok = sum(1 for check in checks if check["status"] == "ok")
        warnings = sum(1 for check in checks if check["status"] == "warn")
        failed = sum(1 for check in checks if check["status"] == "failed")
        result = {
            "profile_id": profile_id,
            "profile": summary,
            "checks": checks,
            "summary": {"ok": ok, "warnings": warnings, "failed": failed},
            "host_key": host_key,
            "addresses": addresses,
            "address_change": address_record,
            "jump_path": connection_profile.jump_path,
            "generated_at": datetime.now(UTC).isoformat(),
        }
        self._audit(
            "fleet.preflight_completed",
            f"Preflight for '{summary['display_name']}': {ok} ok, {warnings} warning(s), {failed} failed",
            level="WARNING" if failed else "INFO",
            actor=actor,
            profile_id=profile_id,
            payload={"summary": result["summary"], "addresses": addresses},
        )
        return result

    def _run_remote(self, client: Any, command: str, timeout: int) -> dict[str, Any]:
        return self._run_client_command(client, command, timeout)

    # ------------------------------------------------------------------
    # FLT-06: host-key trust workflow
    # ------------------------------------------------------------------
    def _host_key_public(self, row: HostKeyRecord) -> dict[str, Any]:
        return {
            "id": row.id,
            "hostname": row.hostname,
            "port": row.port,
            "key_type": row.key_type,
            "fingerprint": row.fingerprint,
            "previous_fingerprint": row.previous_fingerprint,
            "status": row.status,
            "first_seen": _iso(row.first_seen),
            "last_seen": _iso(row.last_seen),
            "changed_at": _iso(row.changed_at),
            "approved_at": _iso(row.approved_at),
            "approved_by": row.approved_by,
            "meta": dict(row.meta or {}),
        }

    def _record_host_key(
        self,
        profile: ServerProfile,
        fingerprint_value: str | None,
        key_type: str | None,
        *,
        actor: str = "operator",
    ) -> dict[str, Any]:
        now = datetime.now(UTC)
        with session_scope() as db:
            row = (
                db.query(HostKeyRecord)
                .filter(
                    HostKeyRecord.hostname == profile.hostname,
                    HostKeyRecord.port == profile.port,
                )
                .first()
            )
            if row is None:
                row = HostKeyRecord(
                    hostname=profile.hostname,
                    port=profile.port,
                    key_type=key_type,
                    fingerprint=fingerprint_value,
                    status="trusted",
                    first_seen=now,
                    last_seen=now,
                    meta={"profile_id": profile.id},
                )
                db.add(row)
            else:
                if fingerprint_value and row.fingerprint and row.fingerprint != fingerprint_value:
                    row.previous_fingerprint = row.fingerprint
                    row.fingerprint = fingerprint_value
                    row.status = "changed"
                    row.changed_at = now
                    row.meta = {**dict(row.meta or {}), "profile_id": profile.id}
                elif fingerprint_value:
                    row.fingerprint = fingerprint_value
                row.key_type = key_type or row.key_type
                row.last_seen = now
                row.meta = {**dict(row.meta or {}), "profile_id": profile.id}
            db.flush()
            result = self._host_key_public(row)
        if result["status"] == "changed":
            self._audit(
                "fleet.host_key_changed",
                f"Host key changed for {profile.hostname}; trust review required",
                level="WARNING",
                category="SECURITY",
                actor=actor,
                profile_id=profile.id,
                payload={"previous": result["previous_fingerprint"], "presented": result["fingerprint"]},
            )
            self.broker.publish("fleet.host_key", {"action": "changed", "host_key": result})
        return result

    def record_host_key_for_profile(
        self,
        profile_id: str,
        fingerprint_value: str | None,
        key_type: str | None,
        *,
        actor: str = "system",
    ) -> dict[str, Any]:
        with session_scope() as db:
            profile = self._profile(db, profile_id)
            result = self._record_host_key(
                profile, fingerprint_value, key_type, actor=actor
            )
        return result

    def note_host_key_mismatch(
        self, profile_id: str, details: dict[str, Any], *, actor: str = "system"
    ) -> dict[str, Any]:
        with session_scope() as db:
            profile = self._profile(db, profile_id)
            hostname = details.get("hostname") or profile.hostname
            port = int(details.get("port") or profile.port)
            presented = details.get("presented")
            row = (
                db.query(HostKeyRecord)
                .filter(HostKeyRecord.hostname == hostname, HostKeyRecord.port == port)
                .first()
            )
            now = datetime.now(UTC)
            if row is None:
                row = HostKeyRecord(
                    hostname=hostname,
                    port=port,
                    key_type=details.get("key_type"),
                    fingerprint=presented,
                    status="changed",
                    first_seen=now,
                    last_seen=now,
                    changed_at=now,
                    meta={"profile_id": profile_id, "stored": details.get("stored")},
                )
                db.add(row)
            else:
                row.previous_fingerprint = details.get("stored") or row.fingerprint
                row.fingerprint = presented or row.fingerprint
                row.key_type = details.get("key_type") or row.key_type
                row.status = "changed"
                row.changed_at = now
                row.last_seen = now
                row.meta = {**dict(row.meta or {}), "profile_id": profile_id, "stored": details.get("stored")}
            db.flush()
            result = self._host_key_public(row)
        self._audit(
            "fleet.host_key_mismatch",
            f"Host key mismatch for {hostname}; SSH connection refused pending trust review",
            level="ERROR",
            category="SECURITY",
            actor=actor,
            profile_id=profile_id,
            payload={"presented": presented, "stored": details.get("stored")},
        )
        self.broker.publish("fleet.host_key", {"action": "mismatch", "host_key": result})
        return result

    def list_host_keys(self, status: str | None = None) -> list[dict[str, Any]]:
        with session_scope() as db:
            query = db.query(HostKeyRecord)
            if status:
                query = query.filter(HostKeyRecord.status == status.upper())
            rows = query.order_by(HostKeyRecord.changed_at.desc(), HostKeyRecord.hostname).all()
            return [self._host_key_public(row) for row in rows]

    def _remove_known_host(self, hostname: str, port: int) -> None:
        path = self.known_hosts_path
        if not path.exists():
            return
        try:
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            return
        targets = {hostname, f"[{hostname}]:{port}"}
        kept = []
        for line in lines:
            parts = line.split()
            if parts and not any(target in parts[0].split(",") for target in targets):
                kept.append(line)
        try:
            path.write_text("\n".join(kept) + ("\n" if kept else ""), encoding="utf-8")
        except OSError:
            logger.warning("Could not rewrite known_hosts for %s", hostname, exc_info=True)

    def approve_host_key(self, record_id: str, *, actor: str = "operator") -> dict[str, Any]:
        with session_scope() as db:
            row = db.get(HostKeyRecord, record_id)
            if row is None:
                raise NotFoundError("Host key record not found", details={"host_key_id": record_id})
            row.status = "trusted"
            row.approved_at = datetime.now(UTC)
            row.approved_by = actor
            row.previous_fingerprint = None
            db.flush()
            result = self._host_key_public(row)
        self._remove_known_host(row.hostname, row.port)
        self._audit(
            "fleet.host_key_approved",
            f"Approved new host key for {row.hostname}; the next connection re-pins it",
            category="SECURITY",
            actor=actor,
            payload={"host_key_id": record_id, "fingerprint": row.fingerprint},
        )
        self.broker.publish("fleet.host_key", {"action": "approved", "host_key": result})
        return result

    def reject_host_key(self, record_id: str, *, actor: str = "operator", note: str | None = None) -> dict[str, Any]:
        with session_scope() as db:
            row = db.get(HostKeyRecord, record_id)
            if row is None:
                raise NotFoundError("Host key record not found", details={"host_key_id": record_id})
            row.status = "revoked"
            row.meta = {**dict(row.meta or {}), "rejected_by": actor, "note": note}
            db.flush()
            result = self._host_key_public(row)
        self._audit(
            "fleet.host_key_rejected",
            f"Rejected new host key for {row.hostname}",
            level="WARNING",
            category="SECURITY",
            actor=actor,
            payload={"host_key_id": record_id, "note": note},
        )
        self.broker.publish("fleet.host_key", {"action": "rejected", "host_key": result})
        return result

    # ------------------------------------------------------------------
    # FLT-08: per-server runbooks
    # ------------------------------------------------------------------
    def _runbook_public(self, row: ServerRunbook) -> dict[str, Any]:
        return {
            "id": row.id,
            "profile_id": row.profile_id,
            "title": row.title,
            "kind": row.kind,
            "content": row.content,
            "tags": list(row.tags or []),
            "sort_order": row.sort_order,
            "created_at": _iso(row.created_at),
            "updated_at": _iso(row.updated_at),
        }

    def list_runbooks(self, profile_id: str) -> list[dict[str, Any]]:
        with session_scope() as db:
            self._profile(db, profile_id)
            rows = (
                db.query(ServerRunbook)
                .filter(ServerRunbook.profile_id == profile_id)
                .order_by(ServerRunbook.sort_order, ServerRunbook.created_at)
                .all()
            )
            return [self._runbook_public(row) for row in rows]

    def create_runbook(self, profile_id: str, data: dict[str, Any], *, actor: str = "operator") -> dict[str, Any]:
        title = str(data.get("title") or "").strip()
        if not title:
            raise ValidationError("title is required")
        content = str(data.get("content") or "")
        max_chars = int(self.settings.get("fleet_runbook_max_chars", 20000))
        if len(content) > max_chars:
            raise ValidationError(f"Runbook content exceeds {max_chars} characters")
        with session_scope() as db:
            self._profile(db, profile_id)
            row = ServerRunbook(
                profile_id=profile_id,
                title=title[:160],
                kind=str(data.get("kind") or "note")[:32],
                content=content,
                tags=_clean_tags(data.get("tags") or []),
                sort_order=int(data.get("sort_order", 0)),
            )
            db.add(row)
            db.flush()
            result = self._runbook_public(row)
        self._audit("fleet.runbook_created", f"Added runbook '{title}'", actor=actor, profile_id=profile_id)
        return result

    def update_runbook(self, runbook_id: str, data: dict[str, Any], *, actor: str = "operator") -> dict[str, Any]:
        with session_scope() as db:
            row = db.get(ServerRunbook, runbook_id)
            if row is None:
                raise NotFoundError("Runbook not found", details={"runbook_id": runbook_id})
            if "title" in data:
                title = str(data.get("title") or "").strip()
                if not title:
                    raise ValidationError("title cannot be blank")
                row.title = title[:160]
            if "kind" in data:
                row.kind = str(data.get("kind") or "note")[:32]
            if "content" in data:
                content = str(data.get("content") or "")
                max_chars = int(self.settings.get("fleet_runbook_max_chars", 20000))
                if len(content) > max_chars:
                    raise ValidationError(f"Runbook content exceeds {max_chars} characters")
                row.content = content
            if "tags" in data:
                row.tags = _clean_tags(data.get("tags") or [])
            if "sort_order" in data:
                row.sort_order = int(data.get("sort_order", 0))
            db.flush()
            result = self._runbook_public(row)
        self._audit("fleet.runbook_updated", f"Updated runbook '{result['title']}'", actor=actor, profile_id=result["profile_id"])
        return result

    def delete_runbook(self, runbook_id: str, *, actor: str = "operator") -> None:
        with session_scope() as db:
            row = db.get(ServerRunbook, runbook_id)
            if row is None:
                raise NotFoundError("Runbook not found", details={"runbook_id": runbook_id})
            profile_id = row.profile_id
            title = row.title
            db.delete(row)
        self._audit("fleet.runbook_deleted", f"Deleted runbook '{title}'", actor=actor, profile_id=profile_id)

    # ------------------------------------------------------------------
    # FLT-05 / FLT-16: credential and certificate expiry
    # ------------------------------------------------------------------
    def credential_status(self, profile: ServerProfile, *, now: datetime | None = None) -> dict[str, Any]:
        now = now or datetime.now(UTC)
        warn_days = int(self.settings.get("fleet_credential_warn_days", 14))
        expires = _aware(getattr(profile, "credential_expires_at", None))
        if expires is None:
            return {"status": "unknown", "days_left": None, "detail": "no expiry recorded"}
        days = (expires - now).total_seconds() / 86400
        if days <= 0:
            return {"status": "expired", "days_left": 0, "detail": f"expired {abs(int(days))} day(s) ago"}
        if days <= warn_days:
            return {"status": "expiring", "days_left": int(days), "detail": f"expires in {int(days)} day(s)"}
        return {"status": "ok", "days_left": int(days), "detail": f"expires in {int(days)} day(s)"}

    def certificate_status(self, profile: ServerProfile, *, now: datetime | None = None) -> dict[str, Any]:
        now = now or datetime.now(UTC)
        warn_days = int(self.settings.get("fleet_certificate_warn_days", 7))
        expires = _aware(getattr(profile, "certificate_expires_at", None))
        if not getattr(profile, "certificate_path", None):
            return {"status": "none", "days_left": None, "detail": "no certificate"}
        if expires is None:
            return {"status": "unknown", "days_left": None, "detail": "expiry not recorded"}
        days = (expires - now).total_seconds() / 86400
        if days <= 0:
            return {"status": "expired", "days_left": 0, "detail": f"expired {abs(int(days))} day(s) ago"}
        if days <= warn_days:
            return {"status": "expiring", "days_left": int(days), "detail": f"expires in {int(days)} day(s)"}
        return {"status": "ok", "days_left": int(days), "detail": f"expires in {int(days)} day(s)"}

    def rotate_credential(
        self,
        profile_id: str,
        data: dict[str, Any],
        *,
        expires_at: Any = None,
        actor: str = "operator",
    ) -> dict[str, Any]:
        values = {key: data[key] for key in ("password", "sudo_password", "passphrase", "ppk_file_path") if key in data}
        if not values:
            raise ValidationError("Provide a new password, sudo password, passphrase, or key path")
        if expires_at is not None:
            values["credential_expires_at"] = expires_at
        result = self.profiles.update(profile_id, values)
        self._audit(
            "fleet.credential_rotated",
            f"Rotated credentials for '{result['display_name']}'",
            category="SECURITY",
            actor=actor,
            profile_id=profile_id,
        )
        return result

    def expiring_credentials(self, days: int | None = None) -> list[dict[str, Any]]:
        window = int(days if days is not None else self.settings.get("fleet_credential_warn_days", 14))
        cutoff = datetime.now(UTC) + timedelta(days=window)
        with session_scope() as db:
            rows = (
                db.query(ServerProfile)
                .filter(ServerProfile.credential_expires_at.isnot(None))
                .all()
            )
            items = []
            for profile in rows:
                expires = _aware(profile.credential_expires_at)
                if expires is None or expires > cutoff:
                    continue
                telemetry = self.credential_status(profile)
                items.append({**self._profile_summary(profile), **telemetry, "expires_at": _iso(expires)})
            items.sort(key=lambda item: item["expires_at"] or "")
            return items

    # ------------------------------------------------------------------
    # FLT-09: health score and trust badges
    # ------------------------------------------------------------------
    def health_for_profile(self, profile_id: str) -> dict[str, Any]:
        now = datetime.now(UTC)
        with session_scope() as db:
            profile = self._profile(db, profile_id)
            published = self._published_for(db, profile_id)
            metric = (
                db.query(ServerMetric)
                .filter(ServerMetric.published_server_id == published.id)
                .order_by(ServerMetric.ts.desc())
                .first()
                if published is not None
                else None
            )
            host_key = (
                db.query(HostKeyRecord)
                .filter(
                    HostKeyRecord.hostname == profile.hostname,
                    HostKeyRecord.port == profile.port,
                )
                .first()
            )
            desired = db.get(DesiredState, profile_id)
            address = db.get(AddressRecord, profile_id)
            active_lease = (
                db.query(Lease)
                .filter(Lease.published_server_id == published.id, Lease.status == "ACTIVE")
                .count()
                if published is not None
                else 0
            )
            summary = self._profile_summary(profile)
            credential = self.credential_status(profile, now=now)
            certificate = self.certificate_status(profile, now=now)
            maintenance = self._maintenance_active(profile, now=now)
            host_key_status = host_key.status if host_key else "unknown"
            address_changed = bool(address and address.changed)
            drift_status = desired.status if desired else "UNKNOWN"
            score = 100
            factors: list[dict[str, Any]] = []

            def factor(key: str, label: str, penalty: int, tone: str, detail: str) -> None:
                nonlocal score
                score -= penalty
                factors.append({"key": key, "label": label, "penalty": penalty, "tone": tone, "detail": detail})

            if published is None:
                factor("published", "Not published", 10, "muted", "Agents cannot reach this profile")
            elif published.status in {"OFFLINE", "FAULT"}:
                factor("connection", "Connection unhealthy", 30, "danger", published.last_error or published.status)
            elif published.status in {"CONNECTING", "RECONNECTING"}:
                factor("connection", "Connection unstable", 12, "warning", published.status)
            else:
                factors.append({"key": "connection", "label": "Connected", "penalty": 0, "tone": "mint", "detail": published.status})
            if metric is not None:
                if metric.cpu_percent >= 90:
                    factor("cpu", "CPU saturated", 10, "warning", f"{metric.cpu_percent}%")
                if metric.mem_percent >= 90:
                    factor("memory", "Memory pressure", 10, "warning", f"{metric.mem_percent}%")
                if metric.disk_percent >= 90:
                    factor("disk", "Disk almost full", 15, "danger", f"{metric.disk_percent}%")
                elif metric.disk_percent >= 80:
                    factor("disk", "Disk filling", 5, "warning", f"{metric.disk_percent}%")
            if credential["status"] == "expired":
                factor("credential", "Credential expired", 25, "danger", credential["detail"])
            elif credential["status"] == "expiring":
                factor("credential", "Credential expiring", 10, "warning", credential["detail"])
            if certificate["status"] == "expired":
                factor("certificate", "Certificate expired", 20, "danger", certificate["detail"])
            elif certificate["status"] == "expiring":
                factor("certificate", "Certificate expiring", 8, "warning", certificate["detail"])
            if host_key_status == "changed":
                factor("host_key", "Host key changed", 20, "danger", "Trust review required")
            elif host_key_status in {"unknown", "revoked"}:
                factor("host_key", "Host key not verified", 5, "warning", host_key_status)
            if drift_status == "DRIFT":
                factor("drift", "Configuration drift", 15, "warning", "Desired state differs")
            if address_changed:
                factor("address", "Address changed", 10, "warning", "Dynamic host address drift")

            score = max(0, min(100, score))
            grade = "A" if score >= 90 else "B" if score >= 75 else "C" if score >= 60 else "D"
            badges: list[dict[str, Any]] = [
                {"key": "environment", "label": self._environment(profile), "tone": "coral" if self._environment(profile) == "prod" else "teal"},
            ]
            if maintenance:
                badges.append({"key": "maintenance", "label": "maintenance", "tone": "amber"})
            if host_key_status == "changed":
                badges.append({"key": "host_key", "label": "host key changed", "tone": "danger"})
            if credential["status"] in {"expired", "expiring"}:
                badges.append({"key": "credential", "label": credential["status"], "tone": "danger" if credential["status"] == "expired" else "amber"})
            if certificate["status"] in {"expired", "expiring"}:
                badges.append({"key": "certificate", "label": "cert expired" if certificate["status"] == "expired" else "cert expiring", "tone": "danger" if certificate["status"] == "expired" else "amber"})
            if drift_status == "DRIFT":
                badges.append({"key": "drift", "label": "drift", "tone": "amber"})
            if address_changed:
                badges.append({"key": "address", "label": "address changed", "tone": "amber"})
            if profile.blueprint_id:
                badges.append({"key": "blueprint", "label": "blueprinted", "tone": "mint"})
            else:
                badges.append({"key": "blueprint", "label": "unmanaged", "tone": "muted"})
            if active_lease:
                badges.append({"key": "lease", "label": f"{active_lease} lease(s)", "tone": "sky"})
            return {
                **summary,
                "score": score,
                "grade": grade,
                "status": "healthy" if score >= 90 else "watch" if score >= 75 else "degraded" if score >= 60 else "critical",
                "badges": badges,
                "factors": factors,
                "published": (
                    {
                        "id": published.id,
                        "alias": published.alias,
                        "status": published.status,
                        "last_error": published.last_error,
                    }
                    if published
                    else None
                ),
                "metric": (
                    {
                        "cpu_percent": metric.cpu_percent,
                        "mem_percent": metric.mem_percent,
                        "disk_percent": metric.disk_percent,
                        "load_1": metric.load_1,
                        "ts": _iso(metric.ts),
                    }
                    if metric
                    else None
                ),
                "credential": credential,
                "certificate": certificate,
                "host_key": {"status": host_key_status, "fingerprint": host_key.fingerprint if host_key else None},
                "drift": {"status": drift_status, "checked_at": _iso(desired.last_checked_at) if desired else None},
                "address": {"changed": address_changed, "addresses": list(address.addresses or []) if address else []},
                "maintenance": maintenance,
                "active_leases": int(active_lease),
                "checked_at": now.isoformat(),
            }

    def fleet_health(self, *, environment: str | None = None) -> dict[str, Any]:
        with session_scope() as db:
            query = db.query(ServerProfile)
            if environment:
                query = query.filter(ServerProfile.environment == environment)
            profiles = query.order_by(ServerProfile.display_name).all()
            ids = [profile.id for profile in profiles]
        servers = [self.health_for_profile(profile_id) for profile_id in ids]
        counts: dict[str, int] = {"healthy": 0, "watch": 0, "degraded": 0, "critical": 0}
        for server in servers:
            counts[server["status"]] = counts.get(server["status"], 0) + 1
        average = round(sum(server["score"] for server in servers) / len(servers), 1) if servers else 0
        return {
            "average_score": average,
            "counts": counts,
            "servers": servers,
            "generated_at": datetime.now(UTC).isoformat(),
        }

    # ------------------------------------------------------------------
    # FLT-10: maintenance mode
    # ------------------------------------------------------------------
    @staticmethod
    def _maintenance_active(profile: ServerProfile, *, now: datetime | None = None) -> bool:
        if not getattr(profile, "maintenance_mode", False):
            return False
        until = _aware(getattr(profile, "maintenance_until", None))
        if until is None:
            return True
        return until > (now or datetime.now(UTC))

    def set_maintenance(
        self,
        profile_id: str,
        *,
        enabled: bool,
        until: Any = None,
        note: str | None = None,
        actor: str = "operator",
    ) -> dict[str, Any]:
        values: dict[str, Any] = {
            "maintenance_mode": bool(enabled),
            "maintenance_until": until if enabled else None,
            "maintenance_note": (note or None) if enabled else None,
        }
        result = self.profiles.update(profile_id, values)
        self.publish_maintenance_state(profile_id)
        self._audit(
            "fleet.maintenance_enabled" if enabled else "fleet.maintenance_disabled",
            f"Maintenance {'enabled' if enabled else 'disabled'} for '{result['display_name']}'",
            actor=actor,
            profile_id=profile_id,
            payload={"until": values["maintenance_until"], "note": note},
        )
        return result

    def publish_maintenance_state(self, profile_id: str) -> None:
        try:
            with session_scope() as db:
                published = self._published_for(db, profile_id)
                if published is not None:
                    self.published.refresh_status(published.id)
        except Exception:
            logger.debug("Could not refresh published status after maintenance change", exc_info=True)

    def assert_not_in_maintenance(self, profile: ServerProfile) -> None:
        if self._maintenance_active(profile):
            raise ServerMaintenanceError(
                f"'{profile.display_name}' is in maintenance mode",
                details={
                    "profile_id": profile.id,
                    "maintenance_until": _iso(profile.maintenance_until),
                    "note": profile.maintenance_note,
                    "remediation": "Retry after the maintenance window or ask the operator to end it.",
                },
            )

    # ------------------------------------------------------------------
    # FLT-20: environment labels and policy guards
    # ------------------------------------------------------------------
    def environment_guard(
        self, profile: ServerProfile, action: str
    ) -> dict[str, Any]:
        environment = self._environment(profile)
        guards = self.settings.get("fleet_environment_guards", {}) or {}
        guard = guards.get(environment) or {}
        blocked = [str(item).lower() for item in guard.get("blocked_actions", [])]
        if "all" in blocked or action.lower() in blocked:
            raise EnvironmentGuardError(
                f"Action '{action}' is blocked on {environment} servers",
                details={"profile_id": profile.id, "environment": environment, "action": action},
            )
        allowed_profiles = [str(item) for item in guard.get("allowed_profiles", []) if str(item)]
        return {
            "environment": environment,
            "require_approval": bool(guard.get("require_approval", False)),
            "allowed_profiles": allowed_profiles,
            "blocked_actions": blocked,
        }

    def assert_agent_environment(
        self,
        profile_id: str,
        *,
        action: str,
        agent: Agent | Any | None = None,
        approved: bool = False,
    ) -> None:
        with session_scope() as db:
            profile = self._profile(db, profile_id)
            guard = self.environment_guard(profile, action)
            if (
                guard["allowed_profiles"]
                and agent is not None
                and getattr(agent, "profile", None) not in guard["allowed_profiles"]
            ):
                raise EnvironmentGuardError(
                    f"The {guard['environment']} environment only allows profiles: "
                    f"{', '.join(guard['allowed_profiles'])}",
                    details={"profile_id": profile_id, "environment": guard["environment"]},
                )
            if guard["require_approval"] and not approved:
                raise EnvironmentGuardError(
                    f"{guard['environment']} changes require explicit operator approval",
                    details={
                        "profile_id": profile_id,
                        "environment": guard["environment"],
                        "action": action,
                        "requires_approval": True,
                    },
                )

    def environment_guard_for_published(self, published_id: str, action: str) -> dict[str, Any]:
        with session_scope() as db:
            published = db.get(PublishedServer, published_id)
            if published is None:
                raise NotFoundError("Published server not found", details={"published_server_id": published_id})
            profile = db.get(ServerProfile, published.profile_id)
            if profile is None:
                raise ProfileNotFoundError(published.profile_id)
            return {**self.environment_guard(profile, action), "profile_id": profile.id}

    def assert_published_writable(
        self, published_id: str, *, break_glass: bool = False
    ) -> None:
        if break_glass:
            return
        with session_scope() as db:
            published = db.get(PublishedServer, published_id)
            if published is None:
                return
            profile = db.get(ServerProfile, published.profile_id)
            if profile is not None:
                self.assert_not_in_maintenance(profile)


    # ------------------------------------------------------------------
    # FLT-11: server blueprints
    # ------------------------------------------------------------------
    def _blueprint_public(self, row: ServerBlueprint) -> dict[str, Any]:
        return {
            "id": row.id,
            "name": row.name,
            "description": row.description,
            "spec": dict(row.spec or {}),
            "version": row.version,
            "last_applied_at": _iso(row.last_applied_at),
            "created_at": _iso(row.created_at),
            "updated_at": _iso(row.updated_at),
        }

    def list_blueprints(self) -> list[dict[str, Any]]:
        with session_scope() as db:
            rows = db.query(ServerBlueprint).order_by(ServerBlueprint.name).all()
            return [self._blueprint_public(row) for row in rows]

    def create_blueprint(self, data: dict[str, Any], *, actor: str = "operator") -> dict[str, Any]:
        name = str(data.get("name") or "").strip()
        if not name:
            raise ValidationError("name is required")
        spec = self._normalize_blueprint_spec(data.get("spec") or {})
        with session_scope() as db:
            if db.query(ServerBlueprint).filter(func.lower(ServerBlueprint.name) == name.lower()).first():
                raise ConflictError(f"A blueprint named '{name}' already exists")
            row = ServerBlueprint(
                name=name[:120],
                description=data.get("description") or None,
                spec=spec,
            )
            db.add(row)
            db.flush()
            result = self._blueprint_public(row)
        self._audit("fleet.blueprint_created", f"Created blueprint '{name}'", actor=actor, payload={"blueprint_id": result["id"]})
        return result

    def update_blueprint(self, blueprint_id: str, data: dict[str, Any], *, actor: str = "operator") -> dict[str, Any]:
        with session_scope() as db:
            row = db.get(ServerBlueprint, blueprint_id)
            if row is None:
                raise NotFoundError("Blueprint not found", details={"blueprint_id": blueprint_id})
            if "name" in data:
                name = str(data.get("name") or "").strip()
                if not name:
                    raise ValidationError("name cannot be blank")
                duplicate = (
                    db.query(ServerBlueprint)
                    .filter(func.lower(ServerBlueprint.name) == name.lower(), ServerBlueprint.id != blueprint_id)
                    .first()
                )
                if duplicate:
                    raise ConflictError(f"A blueprint named '{name}' already exists")
                row.name = name[:120]
            if "description" in data:
                row.description = data.get("description") or None
            if "spec" in data:
                row.spec = self._normalize_blueprint_spec(data.get("spec") or {})
                row.version += 1
            db.flush()
            result = self._blueprint_public(row)
        self._audit("fleet.blueprint_updated", f"Updated blueprint '{result['name']}'", actor=actor, payload={"blueprint_id": blueprint_id})
        return result

    def delete_blueprint(self, blueprint_id: str, *, actor: str = "operator") -> None:
        with session_scope() as db:
            row = db.get(ServerBlueprint, blueprint_id)
            if row is None:
                raise NotFoundError("Blueprint not found", details={"blueprint_id": blueprint_id})
            name = row.name
            db.delete(row)
        self._audit("fleet.blueprint_deleted", f"Deleted blueprint '{name}'", actor=actor, payload={"blueprint_id": blueprint_id})

    def _normalize_blueprint_spec(self, spec: Any) -> dict[str, Any]:
        if not isinstance(spec, dict):
            raise ValidationError("spec must be an object")
        packages = [str(item).strip() for item in spec.get("packages", []) if str(item).strip()]
        services = [str(item).strip() for item in spec.get("services", []) if str(item).strip()]
        directories = [str(item).strip() for item in spec.get("directories", []) if str(item).strip()]
        files = []
        for item in spec.get("files", []) or []:
            if not isinstance(item, dict) or not item.get("path"):
                raise ValidationError("files entries need a path")
            files.append({"path": str(item["path"]), "content": str(item.get("content") or "")})
        commands = [str(item) for item in spec.get("commands", []) if str(item).strip()]
        return {
            "packages": packages,
            "services": services,
            "directories": directories,
            "files": files,
            "commands": commands,
            "package_manager": str(spec.get("package_manager") or "apt-get"),
        }

    def plan_blueprint(self, blueprint: ServerBlueprint) -> list[dict[str, Any]]:
        spec = self._normalize_blueprint_spec(blueprint.spec or {})
        steps: list[dict[str, Any]] = []
        index = 0

        def add(kind: str, description: str, command: str | None = None, risky: bool = False) -> None:
            nonlocal index
            index += 1
            steps.append(
                {
                    "index": index,
                    "kind": kind,
                    "description": description,
                    "command": command,
                    "risky": risky,
                }
            )

        manager = spec["package_manager"]
        if manager not in {"apt-get", "apt", "dnf", "yum", "zypper", "apk"}:
            manager = "apt-get"
        if spec["packages"]:
            if manager in {"apt-get", "apt"}:
                command = "apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y " + " ".join(shlex.quote(p) for p in spec["packages"])
            elif manager in {"dnf", "yum"}:
                command = f"{manager} install -y " + " ".join(shlex.quote(p) for p in spec["packages"])
            elif manager == "zypper":
                command = "zypper --non-interactive install " + " ".join(shlex.quote(p) for p in spec["packages"])
            else:
                command = "apk add --no-cache " + " ".join(shlex.quote(p) for p in spec["packages"])
            add("packages", f"Install {len(spec['packages'])} package(s)", command, risky=True)
        for directory in spec["directories"]:
            add("directory", f"Create {directory}", f"mkdir -p {shlex.quote(directory)}")
        for item in spec["files"]:
            add("file", f"Write {item['path']}", None)
        for service in spec["services"]:
            add("service", f"Enable and start {service}", f"systemctl enable --now {shlex.quote(service)}", risky=True)
        for command in spec["commands"]:
            add("command", command[:120], command, risky=True)
        return steps

    def apply_blueprint(
        self,
        profile_id: str,
        blueprint_id: str,
        *,
        dry_run: bool = True,
        approved: bool = False,
        actor: str = "operator",
    ) -> dict[str, Any]:
        with session_scope() as db:
            profile = self._profile(db, profile_id)
            blueprint = db.get(ServerBlueprint, blueprint_id)
            if blueprint is None:
                raise NotFoundError("Blueprint not found", details={"blueprint_id": blueprint_id})
            plan = self.plan_blueprint(blueprint)
            if self._maintenance_active(profile):
                raise ServerMaintenanceError(f"'{profile.display_name}' is in maintenance mode")
            if (
                not dry_run
                and self.settings.get("fleet_blueprint_apply_requires_approval", True)
                and not approved
            ):
                raise BlueprintError(
                    "Blueprint application requires explicit confirmation",
                    details={"profile_id": profile_id, "blueprint_id": blueprint_id},
                )
        results: list[dict[str, Any]] = []
        if dry_run:
            for step in plan:
                results.append({**step, "status": "planned"})
        else:
            if self.commands is None:
                raise BlueprintError("Command execution is not available")
            connection_id = self._connection_id_for(profile_id)
            for step in plan:
                if step["kind"] == "file":
                    path = step["description"].removeprefix("Write ")
                    spec_files = {item["path"]: item["content"] for item in (blueprint.spec or {}).get("files", [])}
                    content = spec_files.get(path, "")
                    command = f"mkdir -p $(dirname {shlex.quote(path)}) && printf %s {shlex.quote(content)} > {shlex.quote(path)}"
                else:
                    command = step.get("command")
                if not command:
                    results.append({**step, "status": "skipped"})
                    continue
                try:
                    run = self.commands.execute_operator(
                        connection_id=connection_id,
                        command=command,
                        timeout_sec=int(self.settings.get("default_command_timeout_sec", 300)),
                        actor_name=actor,
                    )
                    results.append(
                        {
                            **step,
                            "status": "ok" if run.get("exit_code") in (0, None) else "failed",
                            "exit_code": run.get("exit_code"),
                            "stdout": (run.get("stdout") or "")[:2000],
                            "stderr": (run.get("stderr") or "")[:2000],
                        }
                    )
                    if run.get("exit_code") not in (0, None):
                        break
                except Exception as exc:
                    results.append({**step, "status": "failed", "error": str(exc)})
                    break
            with session_scope() as db:
                row = db.get(ServerBlueprint, blueprint_id)
                if row is not None:
                    row.last_applied_at = datetime.now(UTC)
                profile = db.get(ServerProfile, profile_id)
                if profile is not None:
                    profile.blueprint_id = blueprint_id
        self._audit(
            "fleet.blueprint_applied" if not dry_run else "fleet.blueprint_planned",
            f"{'Applied' if not dry_run else 'Planned'} blueprint '{blueprint.name}' on '{profile.display_name}'",
            level="WARNING" if any(item.get("status") == "failed" for item in results) else "INFO",
            actor=actor,
            profile_id=profile_id,
            payload={"blueprint_id": blueprint_id, "dry_run": dry_run, "steps": len(results)},
        )
        return {
            "profile_id": profile_id,
            "blueprint": self._blueprint_public(blueprint),
            "dry_run": dry_run,
            "steps": results,
            "ok": all(item.get("status") in {"planned", "ok", "skipped"} for item in results),
        }

    # ------------------------------------------------------------------
    # FLT-12: fleet topology and blast radius
    # ------------------------------------------------------------------
    def _edge_public(self, row: TopologyEdge) -> dict[str, Any]:
        return {
            "id": row.id,
            "source_profile_id": row.source_profile_id,
            "target_profile_id": row.target_profile_id,
            "kind": row.kind,
            "label": row.label,
            "meta": dict(row.meta or {}),
        }

    def list_edges(self) -> list[dict[str, Any]]:
        with session_scope() as db:
            rows = db.query(TopologyEdge).order_by(TopologyEdge.created_at).all()
            return [self._edge_public(row) for row in rows]

    def create_edge(self, data: dict[str, Any], *, actor: str = "operator") -> dict[str, Any]:
        source = str(data.get("source_profile_id") or "")
        target = str(data.get("target_profile_id") or "")
        if not source or not target:
            raise ValidationError("source_profile_id and target_profile_id are required")
        if source == target:
            raise ValidationError("A server cannot depend on itself")
        with session_scope() as db:
            self._profile(db, source)
            self._profile(db, target)
            duplicate = (
                db.query(TopologyEdge)
                .filter(
                    TopologyEdge.source_profile_id == source,
                    TopologyEdge.target_profile_id == target,
                    TopologyEdge.kind == str(data.get("kind") or "depends_on"),
                )
                .first()
            )
            if duplicate:
                raise ConflictError("That topology edge already exists")
            row = TopologyEdge(
                source_profile_id=source,
                target_profile_id=target,
                kind=str(data.get("kind") or "depends_on")[:32],
                label=(str(data.get("label")) if data.get("label") else None),
                meta=data.get("meta") or {},
            )
            db.add(row)
            db.flush()
            result = self._edge_public(row)
        self._audit("fleet.edge_created", "Added a topology edge", actor=actor, payload=result)
        return result

    def delete_edge(self, edge_id: str, *, actor: str = "operator") -> None:
        with session_scope() as db:
            row = db.get(TopologyEdge, edge_id)
            if row is None:
                raise NotFoundError("Topology edge not found", details={"edge_id": edge_id})
            db.delete(row)
        self._audit("fleet.edge_deleted", "Removed a topology edge", actor=actor, payload={"edge_id": edge_id})

    def topology(self) -> dict[str, Any]:
        with session_scope() as db:
            profiles = db.query(ServerProfile).order_by(ServerProfile.display_name).all()
            edges = db.query(TopologyEdge).all()
            nodes = [
                {
                    **self._profile_summary(profile),
                    "maintenance": self._maintenance_active(profile),
                    "published": bool(
                        db.query(PublishedServer)
                        .filter(PublishedServer.profile_id == profile.id)
                        .count()
                    ),
                }
                for profile in profiles
            ]
            edge_list = [self._edge_public(edge) for edge in edges]
            for profile in profiles:
                bastion = getattr(profile, "bastion_profile_id", None)
                if bastion:
                    edge_list.append(
                        {
                            "id": f"bastion:{profile.id}",
                            "source_profile_id": profile.id,
                            "target_profile_id": bastion,
                            "kind": "bastion",
                            "label": "via bastion",
                            "meta": {},
                        }
                    )
            groups = db.query(ServerGroup).all()
            group_list = [
                {"id": group.id, "name": group.name, "member_ids": list(group.member_ids or [])}
                for group in groups
            ]
        return {"nodes": nodes, "edges": edge_list, "groups": group_list, "generated_at": datetime.now(UTC).isoformat()}

    def blast_radius(self, profile_id: str) -> dict[str, Any]:
        with session_scope() as db:
            profiles = {row.id: row for row in db.query(ServerProfile).all()}
            if profile_id not in profiles:
                raise ProfileNotFoundError(profile_id)
            edges = db.query(TopologyEdge).all()
            dependents: dict[str, set[str]] = {}
            for edge in edges:
                dependents.setdefault(edge.target_profile_id, set()).add(edge.source_profile_id)
            for profile in profiles.values():
                bastion = getattr(profile, "bastion_profile_id", None)
                if bastion:
                    dependents.setdefault(bastion, set()).add(profile.id)
            affected: list[dict[str, Any]] = []
            seen = {profile_id}
            frontier = [(profile_id, 0)]
            while frontier:
                current, depth = frontier.pop(0)
                for child in sorted(dependents.get(current, set())):
                    if child in seen:
                        continue
                    seen.add(child)
                    row = profiles.get(child)
                    affected.append(
                        {
                            "profile_id": child,
                            "display_name": row.display_name if row else child,
                            "environment": self._environment(row) if row else None,
                            "depth": depth + 1,
                        }
                    )
                    frontier.append((child, depth + 1))
            origin = profiles[profile_id]
            return {
                "profile": self._profile_summary(origin),
                "affected": sorted(affected, key=lambda item: (item["depth"], item["display_name"])),
                "affected_count": len(affected),
            }

    # ------------------------------------------------------------------
    # FLT-13 / FLT-14: inventory snapshots and drift
    # ------------------------------------------------------------------
    def _connection_id_for(self, profile_id: str) -> str:
        with session_scope() as db:
            published = self._published_for(db, profile_id)
            if published is not None:
                connection = self.runtime.get(published.connection_id)
                if connection is not None and connection.state == "CONNECTED":
                    return published.connection_id
        connection_profile = self.profiles.resolve_connection_profile(profile_id)
        connection = self.runtime.create(connection_profile, kind="operator", auto_start=True)
        if hasattr(connection, "start"):
            try:
                connection.start()
            except Exception:
                logger.debug("Operational connection start failed", exc_info=True)
        return connection.id

    def _capture_inventory(self, profile_id: str, kinds: list[str]) -> dict[str, list[dict[str, Any]]]:
        if self.commands is None:
            raise ValidationError("Command execution is not available")
        connection_id = self._connection_id_for(profile_id)
        script = r"""
echo __PACKAGES__
(dpkg-query -W -f='${Package}\t${Version}\n' 2>/dev/null || rpm -qa --qf '%{NAME}\t%{VERSION}-%{RELEASE}\n' 2>/dev/null || true)
echo __SERVICES__
(systemctl list-units --type=service --all --no-legend --no-pager --plain 2>/dev/null | awk '{print $1"\t"$3"\t"$4}' || true)
(systemctl list-unit-files --type=service --no-legend --no-pager 2>/dev/null | awk -v OFS='\t' '{print $1"\t"$2"\t"$2}' || true)
"""
        run = self.commands.execute_operator(
            connection_id=connection_id,
            command=script,
            timeout_sec=int(self.settings.get("default_command_timeout_sec", 300)),
            actor_name="fleet-inventory",
        )
        if run.get("exit_code") not in (0, None):
            raise ValidationError(
                "Inventory collection failed",
                details={"stderr": (run.get("stderr") or "")[:1000]},
            )
        stdout = run.get("stdout") or ""
        packages: list[dict[str, Any]] = []
        services: list[dict[str, Any]] = []
        section = None
        service_seen: set[str] = set()
        for line in stdout.splitlines():
            if line.strip() == "__PACKAGES__":
                section = "packages"
                continue
            if line.strip() == "__SERVICES__":
                section = "services"
                continue
            if not line.strip():
                continue
            parts = line.split("\t")
            if section == "packages" and len(parts) >= 2:
                packages.append({"name": parts[0].strip(), "version": parts[1].strip()})
            elif section == "services":
                name = parts[0].strip()
                if not name or name in service_seen:
                    continue
                service_seen.add(name)
                active = parts[1].strip() if len(parts) > 1 else "unknown"
                enabled = parts[2].strip() if len(parts) > 2 else "unknown"
                services.append({"name": name, "active": active, "enabled": enabled})
        output: dict[str, list[dict[str, Any]]] = {}
        if "packages" in kinds:
            output["packages"] = sorted(packages, key=lambda item: item["name"])
        if "services" in kinds:
            output["services"] = sorted(services, key=lambda item: item["name"])
        return output

    def capture_inventory(
        self,
        profile_id: str,
        *,
        kinds: list[str] | None = None,
        actor: str = "operator",
    ) -> dict[str, Any]:
        selected = [kind for kind in (kinds or ["packages", "services"]) if kind in {"packages", "services"}]
        if not selected:
            raise ValidationError("kinds must include packages or services")
        with session_scope() as db:
            profile = self._profile(db, profile_id)
            published = self._published_for(db, profile_id)
            published_id = published.id if published else None
        data = self._capture_inventory(profile_id, selected)
        now = datetime.now(UTC)
        with session_scope() as db:
            for kind, items in data.items():
                db.add(
                    InventorySnapshot(
                        profile_id=profile_id,
                        published_server_id=published_id,
                        kind=kind,
                        items=items,
                        captured_at=now,
                    )
                )
        self._audit(
            "fleet.inventory_captured",
            f"Captured {', '.join(selected)} inventory for '{profile.display_name}'",
            actor=actor,
            profile_id=profile_id,
            payload={kind: len(items) for kind, items in data.items()},
        )
        return {"profile_id": profile_id, "captured_at": now.isoformat(), "kinds": data}

    def _snapshot_public(self, row: InventorySnapshot) -> dict[str, Any]:
        return {
            "id": row.id,
            "profile_id": row.profile_id,
            "kind": row.kind,
            "items": list(row.items or []),
            "count": len(row.items or []),
            "source": row.source,
            "captured_at": _iso(row.captured_at),
        }

    def list_inventory(self, profile_id: str, *, kind: str | None = None, limit: int = 20) -> list[dict[str, Any]]:
        with session_scope() as db:
            self._profile(db, profile_id)
            query = db.query(InventorySnapshot).filter(InventorySnapshot.profile_id == profile_id)
            if kind:
                query = query.filter(InventorySnapshot.kind == kind)
            rows = query.order_by(InventorySnapshot.captured_at.desc()).limit(limit).all()
            return [self._snapshot_public(row) for row in rows]

    def latest_inventory(self, profile_id: str) -> dict[str, Any]:
        with session_scope() as db:
            self._profile(db, profile_id)
            result: dict[str, Any] = {"profile_id": profile_id, "packages": None, "services": None}
            for kind in ("packages", "services"):
                row = (
                    db.query(InventorySnapshot)
                    .filter(
                        InventorySnapshot.profile_id == profile_id,
                        InventorySnapshot.kind == kind,
                    )
                    .order_by(InventorySnapshot.captured_at.desc())
                    .first()
                )
                result[kind] = self._snapshot_public(row) if row else None
            return result

    def set_desired_state(self, profile_id: str, spec: dict[str, Any], *, actor: str = "operator") -> dict[str, Any]:
        if not isinstance(spec, dict):
            raise ValidationError("spec must be an object")
        cleaned = {
            "packages": {str(k): (str(v) if v not in (None, "") else None) for k, v in (spec.get("packages") or {}).items()},
            "absent_packages": [str(item) for item in spec.get("absent_packages", []) if str(item)],
            "services": {str(k): str(v) for k, v in (spec.get("services") or {}).items()},
            "files": [
                {"path": str(item["path"]), "sha256": str(item.get("sha256") or "")}
                for item in spec.get("files", []) or []
                if isinstance(item, dict) and item.get("path")
            ],
            "ports": sorted({int(port) for port in spec.get("ports", []) if str(port).isdigit()}),
        }
        with session_scope() as db:
            self._profile(db, profile_id)
            row = db.get(DesiredState, profile_id)
            if row is None:
                row = DesiredState(profile_id=profile_id, spec=cleaned)
                db.add(row)
            else:
                row.spec = cleaned
                row.status = "UNKNOWN"
                row.drift = []
            db.flush()
            result = self._desired_public(row)
        self._audit("fleet.desired_state_set", "Updated the desired-state baseline", actor=actor, profile_id=profile_id)
        return result

    def _desired_public(self, row: DesiredState) -> dict[str, Any]:
        return {
            "profile_id": row.profile_id,
            "spec": dict(row.spec or {}),
            "status": row.status,
            "drift": list(row.drift or []),
            "last_checked_at": _iso(row.last_checked_at),
            "updated_at": _iso(row.updated_at),
        }

    def get_desired_state(self, profile_id: str) -> dict[str, Any] | None:
        with session_scope() as db:
            self._profile(db, profile_id)
            row = db.get(DesiredState, profile_id)
            return self._desired_public(row) if row else None

    def check_drift(self, profile_id: str, *, actor: str = "operator") -> dict[str, Any]:
        with session_scope() as db:
            profile = self._profile(db, profile_id)
            desired = db.get(DesiredState, profile_id)
            if desired is None:
                raise NotFoundError("No desired state is configured for this profile")
            spec = dict(desired.spec or {})
            name = profile.display_name
        current = self._capture_inventory(profile_id, ["packages", "services"])
        drift: list[dict[str, Any]] = []
        installed = {item["name"]: item["version"] for item in current.get("packages", [])}
        for package, expected_version in (spec.get("packages") or {}).items():
            if package not in installed:
                drift.append({"kind": "package", "name": package, "issue": "missing", "expected": expected_version, "actual": None})
            elif expected_version and installed[package] != expected_version:
                drift.append({"kind": "package", "name": package, "issue": "version", "expected": expected_version, "actual": installed[package]})
        for package in spec.get("absent_packages") or []:
            if package in installed:
                drift.append({"kind": "package", "name": package, "issue": "should_be_absent", "actual": installed[package]})
        service_state = {item["name"]: item for item in current.get("services", [])}
        for service, expectation in (spec.get("services") or {}).items():
            item = service_state.get(service)
            if item is None:
                drift.append({"kind": "service", "name": service, "issue": "missing", "expected": expectation})
                continue
            if expectation in {"active", "running"} and item.get("active") != "active":
                drift.append({"kind": "service", "name": service, "issue": "inactive", "expected": expectation, "actual": item.get("active")})
            if expectation in {"enabled", "disabled"} and item.get("enabled") != expectation:
                drift.append({"kind": "service", "name": service, "issue": "enabled_state", "expected": expectation, "actual": item.get("enabled")})
        if spec.get("files") and self.commands is not None:
            try:
                connection_id = self._connection_id_for(profile_id)
                script = "; ".join(f"sha256sum {shlex.quote(item['path'])}" for item in spec["files"])
                run = self.commands.execute_operator(connection_id=connection_id, command=script, timeout_sec=60, actor_name="fleet-drift")
                hashes: dict[str, str] = {}
                for line in (run.get("stdout") or "").splitlines():
                    parts = line.split()
                    if len(parts) >= 2:
                        hashes[parts[1]] = parts[0]
                for item in spec["files"]:
                    actual = hashes.get(item["path"])
                    if actual != item["sha256"]:
                        drift.append({"kind": "file", "name": item["path"], "issue": "hash", "expected": item["sha256"], "actual": actual})
            except Exception as exc:
                drift.append({"kind": "file", "name": "*", "issue": "unchecked", "detail": str(exc)})
        status = "IN_SYNC" if not drift else "DRIFT"
        now = datetime.now(UTC)
        with session_scope() as db:
            row = db.get(DesiredState, profile_id)
            if row is not None:
                row.status = status
                row.drift = drift
                row.last_checked_at = now
        self._audit(
            "fleet.drift_checked",
            f"Drift check for '{name}': {'in sync' if not drift else f'{len(drift)} difference(s)'}",
            level="WARNING" if drift else "INFO",
            actor=actor,
            profile_id=profile_id,
            payload={"status": status, "items": len(drift)},
        )
        return {"profile_id": profile_id, "status": status, "drift": drift, "checked_at": now.isoformat()}

    # ------------------------------------------------------------------
    # FLT-15: scheduled metric snapshots and trend alerts
    # ------------------------------------------------------------------
    @staticmethod
    def _clean_channels(value: Any) -> list[dict[str, Any]]:
        if not isinstance(value, list):
            return []
        cleaned = []
        for entry in value:
            if not isinstance(entry, dict):
                continue
            kind = str(entry.get("kind") or "webhook").lower()
            if kind not in {"webhook", "slack", "discord", "teams", "email"}:
                raise ValidationError(
                    "channel kind must be webhook, slack, discord, teams, or email"
                )
            cleaned.append(
                {
                    "kind": kind,
                    "target": str(entry.get("target") or "").strip()[:500],
                    "enabled": bool(entry.get("enabled", True)),
                }
            )
        return cleaned

    def _rule_public(self, row: MetricAlertRule) -> dict[str, Any]:
        return {
            "id": row.id,
            "name": row.name,
            "metric": row.metric,
            "operator": row.operator,
            "threshold": row.threshold,
            "severity": row.severity,
            "scope": dict(row.scope or {}),
            "sustained_samples": row.sustained_samples,
            "cooldown_sec": row.cooldown_sec,
            "enabled": row.enabled,
            "channels": list(row.channels or []),
            "last_fired_at": _iso(row.last_fired_at),
            "created_at": _iso(row.created_at),
        }

    def _alert_public(self, row: MetricAlert) -> dict[str, Any]:
        return {
            "id": row.id,
            "rule_id": row.rule_id,
            "published_server_id": row.published_server_id,
            "profile_id": row.profile_id,
            "metric": row.metric,
            "value": row.value,
            "threshold": row.threshold,
            "severity": row.severity,
            "message": row.message,
            "created_at": _iso(row.created_at),
            "acknowledged_at": _iso(row.acknowledged_at),
            "acknowledged_by": row.acknowledged_by,
        }

    def list_alert_rules(self) -> list[dict[str, Any]]:
        with session_scope() as db:
            rows = db.query(MetricAlertRule).order_by(MetricAlertRule.name).all()
            return [self._rule_public(row) for row in rows]

    def create_alert_rule(self, data: dict[str, Any], *, actor: str = "operator") -> dict[str, Any]:
        name = str(data.get("name") or "").strip()
        if not name:
            raise ValidationError("name is required")
        metric = str(data.get("metric") or "cpu_percent")
        operator = str(data.get("operator") or ">")
        severity = str(data.get("severity") or "warning").lower()
        if metric not in ALERT_METRICS:
            raise ValidationError(f"metric must be one of: {', '.join(sorted(ALERT_METRICS))}")
        if operator not in ALERT_OPERATORS:
            raise ValidationError(f"operator must be one of: {', '.join(sorted(ALERT_OPERATORS))}")
        if severity not in SEVERITIES:
            raise ValidationError(f"severity must be one of: {', '.join(sorted(SEVERITIES))}")
        try:
            threshold = float(data.get("threshold", 90))
        except (TypeError, ValueError) as exc:
            raise ValidationError("threshold must be a number") from exc
        scope = data.get("scope") or {}
        if not isinstance(scope, dict):
            raise ValidationError("scope must be an object")
        with session_scope() as db:
            if db.query(MetricAlertRule).filter(func.lower(MetricAlertRule.name) == name.lower()).first():
                raise ConflictError(f"An alert rule named '{name}' already exists")
            row = MetricAlertRule(
                name=name[:120],
                metric=metric,
                operator=operator,
                threshold=threshold,
                severity=severity,
                scope=scope,
                sustained_samples=max(1, min(int(data.get("sustained_samples", 1)), 60)),
                cooldown_sec=max(60, int(data.get("cooldown_sec", 1800))),
                enabled=bool(data.get("enabled", True)),
                channels=self._clean_channels(data.get("channels")),
            )
            db.add(row)
            db.flush()
            result = self._rule_public(row)
        self._audit("fleet.alert_rule_created", f"Created alert rule '{name}'", actor=actor, payload={"rule_id": result["id"]})
        return result

    def update_alert_rule(self, rule_id: str, data: dict[str, Any], *, actor: str = "operator") -> dict[str, Any]:
        with session_scope() as db:
            row = db.get(MetricAlertRule, rule_id)
            if row is None:
                raise NotFoundError("Alert rule not found", details={"rule_id": rule_id})
            for key in ("name", "metric", "operator", "severity"):
                if key in data:
                    setattr(row, key, str(data[key])[:120])
            if "threshold" in data:
                row.threshold = float(data["threshold"])
            if "scope" in data:
                row.scope = data["scope"] or {}
            if "sustained_samples" in data:
                row.sustained_samples = max(1, min(int(data["sustained_samples"]), 60))
            if "cooldown_sec" in data:
                row.cooldown_sec = max(60, int(data["cooldown_sec"]))
            if "enabled" in data:
                row.enabled = bool(data["enabled"])
            if "channels" in data:
                row.channels = self._clean_channels(data["channels"])
            db.flush()
            result = self._rule_public(row)
        self._audit("fleet.alert_rule_updated", f"Updated alert rule '{result['name']}'", actor=actor, payload={"rule_id": rule_id})
        return result

    def delete_alert_rule(self, rule_id: str, *, actor: str = "operator") -> None:
        with session_scope() as db:
            row = db.get(MetricAlertRule, rule_id)
            if row is None:
                raise NotFoundError("Alert rule not found", details={"rule_id": rule_id})
            db.delete(row)
        self._audit("fleet.alert_rule_deleted", "Deleted an alert rule", actor=actor, payload={"rule_id": rule_id})

    def list_alerts(self, *, status: str = "open", limit: int = 100) -> list[dict[str, Any]]:
        with session_scope() as db:
            query = db.query(MetricAlert)
            if status == "open":
                query = query.filter(MetricAlert.acknowledged_at.is_(None))
            elif status == "acknowledged":
                query = query.filter(MetricAlert.acknowledged_at.isnot(None))
            rows = query.order_by(MetricAlert.created_at.desc()).limit(limit).all()
            return [self._alert_public(row) for row in rows]

    def acknowledge_alert(self, alert_id: str, *, actor: str = "operator") -> dict[str, Any]:
        with session_scope() as db:
            row = db.get(MetricAlert, alert_id)
            if row is None:
                raise NotFoundError("Alert not found", details={"alert_id": alert_id})
            row.acknowledged_at = datetime.now(UTC)
            row.acknowledged_by = actor
            db.flush()
            result = self._alert_public(row)
        self._audit("fleet.alert_acknowledged", "Acknowledged a metric alert", actor=actor, payload={"alert_id": alert_id})
        return result

    @staticmethod
    def _compare(value: float, operator: str, threshold: float) -> bool:
        if operator == ">":
            return value > threshold
        if operator == ">=":
            return value >= threshold
        if operator == "<":
            return value < threshold
        if operator == "<=":
            return value <= threshold
        return False

    def evaluate_alerts(self) -> dict[str, int]:
        fired = 0
        pending: list[dict[str, Any]] = []
        now = datetime.now(UTC)
        with session_scope() as db:
            rules = db.query(MetricAlertRule).filter(MetricAlertRule.enabled.is_(True)).all()
            for rule in rules:
                scope = dict(rule.scope or {})
                query = db.query(PublishedServer)
                profile_query = db.query(ServerProfile)
                if scope.get("profile_ids"):
                    profile_query = profile_query.filter(
                        ServerProfile.id.in_([str(item) for item in scope["profile_ids"]])
                    )
                if scope.get("environment"):
                    profile_query = profile_query.filter(
                        ServerProfile.environment == str(scope["environment"])
                    )
                if scope.get("server_class"):
                    profile_query = profile_query.filter(
                        ServerProfile.server_class == str(scope["server_class"])
                    )
                profile_ids = [row.id for row in profile_query.all()]
                if profile_ids:
                    query = query.filter(PublishedServer.profile_id.in_(profile_ids))
                elif scope.get("profile_ids") or scope.get("environment") or scope.get("server_class"):
                    continue
                servers = query.all()
                for server in servers:
                    samples = (
                        db.query(ServerMetric)
                        .filter(ServerMetric.published_server_id == server.id)
                        .order_by(ServerMetric.ts.desc())
                        .limit(max(1, rule.sustained_samples))
                        .all()
                    )
                    if len(samples) < max(1, rule.sustained_samples):
                        continue
                    values = [float(getattr(sample, rule.metric, 0) or 0) for sample in samples]
                    if not all(self._compare(value, rule.operator, rule.threshold) for value in values):
                        continue
                    if rule.last_fired_at:
                        last = _aware(rule.last_fired_at) or now
                        if (now - last).total_seconds() < rule.cooldown_sec:
                            continue
                    existing = (
                        db.query(MetricAlert)
                        .filter(
                            MetricAlert.rule_id == rule.id,
                            MetricAlert.published_server_id == server.id,
                            MetricAlert.acknowledged_at.is_(None),
                        )
                        .first()
                    )
                    if existing is not None:
                        continue
                    profile = db.get(ServerProfile, server.profile_id)
                    alert = MetricAlert(
                        rule_id=rule.id,
                        published_server_id=server.id,
                        profile_id=server.profile_id,
                        metric=rule.metric,
                        value=values[0],
                        threshold=rule.threshold,
                        severity=rule.severity,
                        message=(
                            f"{rule.name}: {server.alias} {rule.metric} is {values[0]} "
                            f"({rule.operator} {rule.threshold})"
                        ),
                    )
                    db.add(alert)
                    db.flush()
                    rule.last_fired_at = now
                    fired += 1
                    pending.append(
                        {
                            "alert_id": alert.id,
                            "rule_id": rule.id,
                            "message": alert.message,
                            "severity": rule.severity,
                            "channels": list(rule.channels or []),
                            "detail": {
                                "server": server.alias,
                                "profile_id": profile.id if profile else None,
                                "metric": rule.metric,
                                "value": values[0],
                            },
                        }
                    )
                    self.broker.publish(
                        "fleet.alert",
                        {
                            "action": "fired",
                            "server": server.alias,
                            "profile_id": profile.id if profile else None,
                            "metric": rule.metric,
                            "value": values[0],
                            "severity": rule.severity,
                        },
                    )
        if fired:
            self._audit(
                "fleet.alerts_fired",
                f"{fired} metric alert(s) fired",
                level="WARNING",
                actor="system",
            )
        if pending and self.alert_dispatcher is not None:
            for item in pending:
                try:
                    self.alert_dispatcher(
                        message=item["message"],
                        channels=item["channels"],
                        alert_id=item["alert_id"],
                        rule_id=item["rule_id"],
                        severity=item["severity"],
                        detail=item["detail"],
                    )
                except Exception:
                    logger.exception("Alert delivery failed for %s", item["alert_id"])
        return {"fired": fired}

    def snapshot_metrics(self) -> dict[str, Any]:
        sampled = 0
        failed = 0
        with session_scope() as db:
            servers = db.query(PublishedServer).all()
            targets = [(row.id, row.alias, row.connection_id) for row in servers]
        if self.commands is None:
            return {"sampled": 0, "failed": 0, "alerts": 0}
        for _published_id, alias, connection_id in targets:
            try:
                self.commands.stats_for_connection(connection_id)
                sampled += 1
            except Exception as exc:
                failed += 1
                logger.debug("Metric snapshot failed for %s: %s", alias, exc)
        alerts = self.evaluate_alerts()
        return {"sampled": sampled, "failed": failed, "alerts": alerts.get("fired", 0)}

    def ensure_defaults(self) -> None:
        defaults = [
            ("Disk almost full", "disk_percent", ">=", 90.0, "critical", 1),
            ("CPU saturated", "cpu_percent", ">=", 90.0, "warning", 2),
            ("Memory pressure", "mem_percent", ">=", 90.0, "warning", 2),
        ]
        with session_scope() as db:
            if db.query(MetricAlertRule).count():
                return
            for name, metric, operator, threshold, severity, samples in defaults:
                db.add(
                    MetricAlertRule(
                        name=name,
                        metric=metric,
                        operator=operator,
                        threshold=threshold,
                        severity=severity,
                        sustained_samples=samples,
                        cooldown_sec=3600,
                    )
                )

    # ------------------------------------------------------------------
    # FLT-16: short-lived SSH certificates
    # ------------------------------------------------------------------
    def _certificate_public(self, row: SshCertificate) -> dict[str, Any]:
        now = datetime.now(UTC)
        valid_before = _aware(row.valid_before)
        days_left = (
            round((valid_before - now).total_seconds() / 86400, 2) if valid_before else None
        )
        return {
            "id": row.id,
            "profile_id": row.profile_id,
            "name": row.name,
            "key_id": row.key_id,
            "principals": list(row.principals or []),
            "certificate_path": row.certificate_path,
            "public_key_path": row.public_key_path,
            "serial": row.serial,
            "valid_after": _iso(row.valid_after),
            "valid_before": _iso(row.valid_before),
            "days_left": days_left,
            "status": row.status,
            "issued_by": row.issued_by,
            "revoked_at": _iso(row.revoked_at),
            "meta": dict(row.meta or {}),
            "created_at": _iso(row.created_at),
        }

    def list_certificates(self, *, profile_id: str | None = None) -> list[dict[str, Any]]:
        with session_scope() as db:
            query = db.query(SshCertificate)
            if profile_id:
                query = query.filter(SshCertificate.profile_id == profile_id)
            rows = query.order_by(SshCertificate.created_at.desc()).all()
            return [self._certificate_public(row) for row in rows]

    def register_certificate(self, data: dict[str, Any], *, actor: str = "operator") -> dict[str, Any]:
        path = str(data.get("certificate_path") or "").strip()
        if not path:
            raise ValidationError("certificate_path is required")
        profile_id = data.get("profile_id") or None
        valid_before = data.get("valid_before")
        with session_scope() as db:
            profile = self._profile(db, profile_id) if profile_id else None
            row = SshCertificate(
                profile_id=profile_id,
                name=str(data.get("name") or Path(path).name)[:160],
                key_id=str(data.get("key_id") or "")[:160],
                principals=[str(item) for item in data.get("principals", []) if str(item)],
                certificate_path=path,
                public_key_path=data.get("public_key_path") or None,
                serial=int(data["serial"]) if data.get("serial") not in (None, "") else None,
                valid_before=_parse_datetime(valid_before) if valid_before else None,
                status="ACTIVE",
                issued_by=actor,
                meta=data.get("meta") or {},
            )
            db.add(row)
            if profile is not None:
                profile.certificate_path = path
                if row.valid_before is not None:
                    profile.certificate_expires_at = row.valid_before
                profile.auth_method = "certificate"
            db.flush()
            result = self._certificate_public(row)
        self._audit(
            "fleet.certificate_registered",
            f"Registered SSH certificate '{result['name']}'",
            category="SECURITY",
            actor=actor,
            profile_id=profile_id,
            payload={"certificate_id": result["id"]},
        )
        return result

    def issue_certificate(
        self,
        profile_id: str,
        *,
        ttl_sec: int | None = None,
        principals: list[str] | None = None,
        actor: str = "operator",
    ) -> dict[str, Any]:
        ca_path = str(self.settings.get("fleet_ssh_ca_key_path", "") or "").strip()
        if not ca_path or not Path(ca_path).expanduser().exists():
            raise CertificateError(
                "No SSH certificate authority is configured",
                details={
                    "setting": "fleet_ssh_ca_key_path",
                    "remediation": "Set the CA private key path in Settings, or register an externally issued certificate.",
                },
            )
        with session_scope() as db:
            profile = self._profile(db, profile_id)
            private_key = profile.ppk_file_path
            username = profile.username
            display = profile.display_name
        if not private_key or not Path(private_key).expanduser().exists():
            raise CertificateError("The profile has no private key file to certify")
        keygen = shutil.which("ssh-keygen")
        if not keygen:
            raise CertificateError("ssh-keygen is not available on this host")
        key_path = Path(private_key).expanduser()
        public_key = Path(str(key_path) + ".pub")
        if not public_key.exists():
            derived = subprocess.run(
                [keygen, "-y", "-f", str(key_path)],
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
            )
            if derived.returncode != 0:
                raise CertificateError(
                    "Could not derive the public key",
                    details={"stderr": derived.stderr[:1000]},
                )
            public_key.write_text(derived.stdout, encoding="utf-8")
        ttl = max(60, min(int(ttl_sec or self.settings.get("fleet_certificate_default_ttl_sec", 3600)), 604800))
        cert_path = Path(str(key_path) + "-cert.pub")
        serial = int(datetime.now(UTC).timestamp()) % 2_000_000_000
        key_id = f"servermind-{profile_id[:8]}-{serial}"
        command = [
            keygen,
            "-s",
            str(Path(ca_path).expanduser()),
            "-I",
            key_id,
            "-n",
            ",".join(principals or [username]),
            "-V",
            f"+{ttl}s",
            "-z",
            str(serial),
            str(public_key),
        ]
        result = subprocess.run(command, capture_output=True, text=True, timeout=60, check=False)
        if result.returncode != 0:
            raise CertificateError(
                "ssh-keygen could not sign the certificate",
                details={"stderr": result.stderr[:1000]},
            )
        now = datetime.now(UTC)
        expires = now + timedelta(seconds=ttl)
        with session_scope() as db:
            profile = self._profile(db, profile_id)
            row = SshCertificate(
                profile_id=profile_id,
                name=f"{display} certificate"[:160],
                key_id=key_id,
                principals=principals or [username],
                certificate_path=str(cert_path),
                public_key_path=str(public_key),
                serial=serial,
                valid_after=now,
                valid_before=expires,
                status="ACTIVE",
                issued_by=actor,
                meta={"ttl_sec": ttl, "ca": Path(ca_path).name},
            )
            db.add(row)
            profile.certificate_path = str(cert_path)
            profile.certificate_expires_at = expires
            profile.auth_method = "certificate"
            db.flush()
            public = self._certificate_public(row)
        self._audit(
            "fleet.certificate_issued",
            f"Issued a {ttl}s SSH certificate for '{display}'",
            category="SECURITY",
            actor=actor,
            profile_id=profile_id,
            payload={"certificate_id": public["id"], "valid_before": public["valid_before"]},
        )
        return public

    def revoke_certificate(self, certificate_id: str, *, actor: str = "operator") -> dict[str, Any]:
        with session_scope() as db:
            row = db.get(SshCertificate, certificate_id)
            if row is None:
                raise NotFoundError("Certificate not found", details={"certificate_id": certificate_id})
            row.status = "REVOKED"
            row.revoked_at = datetime.now(UTC)
            profile = db.get(ServerProfile, row.profile_id) if row.profile_id else None
            if profile is not None and profile.certificate_path == row.certificate_path:
                profile.certificate_expires_at = datetime.now(UTC)
            db.flush()
            result = self._certificate_public(row)
        self._audit(
            "fleet.certificate_revoked",
            f"Revoked SSH certificate '{result['name']}'",
            level="WARNING",
            category="SECURITY",
            actor=actor,
            profile_id=result["profile_id"],
            payload={"certificate_id": certificate_id},
        )
        return result

    # ------------------------------------------------------------------
    # FLT-18: session recordings
    # ------------------------------------------------------------------
    def _recording_public(self, row: SessionRecording, *, include_entries: bool = True) -> dict[str, Any]:
        data = {
            "id": row.id,
            "connection_id": row.connection_id,
            "profile_id": row.profile_id,
            "published_server_id": row.published_server_id,
            "lease_id": row.lease_id,
            "actor_type": row.actor_type,
            "actor_name": row.actor_name,
            "agent_id": row.agent_id,
            "jump_path": list(row.jump_path or []),
            "status": row.status,
            "entry_count": len(row.entries or []),
            "byte_count": row.byte_count,
            "started_at": _iso(row.started_at),
            "ended_at": _iso(row.ended_at),
        }
        if include_entries:
            data["entries"] = list(row.entries or [])
        return data

    def record_command(
        self,
        *,
        connection_id: str | None,
        profile_id: str | None,
        published_server_id: str | None,
        lease_id: str | None,
        actor_type: str,
        actor_name: str | None,
        agent_id: str | None,
        command: str,
        result: dict[str, Any] | None = None,
        jump_path: list[str] | None = None,
    ) -> dict[str, Any] | None:
        if not self.settings.get("fleet_session_recording", True):
            return None
        if not connection_id and not profile_id:
            return None
        result = result or {}
        now = datetime.now(UTC)
        entry = {
            "at": now.isoformat(),
            "command": command[:4000],
            "status": result.get("status"),
            "exit_code": result.get("exit_code"),
            "duration_ms": result.get("duration_ms"),
            "stdout": (result.get("stdout") or "")[:2000],
            "stderr": (result.get("stderr") or "")[:2000],
            "truncated": result.get("truncated", False),
        }
        payload_bytes = len(json.dumps(entry, default=str).encode("utf-8"))
        max_entries = int(self.settings.get("fleet_session_recording_max_entries", 2000))
        with session_scope() as db:
            row = (
                db.query(SessionRecording)
                .filter(
                    SessionRecording.connection_id == connection_id,
                    SessionRecording.status == "ACTIVE",
                    SessionRecording.actor_name == actor_name,
                )
                .order_by(SessionRecording.started_at.desc())
                .first()
                if connection_id
                else None
            )
            if row is None:
                row = SessionRecording(
                    connection_id=connection_id,
                    profile_id=profile_id,
                    published_server_id=published_server_id,
                    lease_id=lease_id,
                    actor_type=actor_type,
                    actor_name=actor_name,
                    agent_id=agent_id,
                    jump_path=list(jump_path or []),
                    status="ACTIVE",
                    entries=[],
                    byte_count=0,
                )
                db.add(row)
            entries = list(row.entries or [])
            entries.append(entry)
            if len(entries) > max_entries:
                entries = entries[-max_entries:]
            row.entries = entries
            row.byte_count = max(0, (row.byte_count or 0) + payload_bytes)
            db.flush()
            return self._recording_public(row, include_entries=False)

    def list_recordings(self, *, actor_name: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
        with session_scope() as db:
            query = db.query(SessionRecording)
            if actor_name:
                query = query.filter(SessionRecording.actor_name == actor_name)
            rows = query.order_by(SessionRecording.started_at.desc()).limit(limit).all()
            return [self._recording_public(row, include_entries=False) for row in rows]

    def get_recording(self, recording_id: str) -> dict[str, Any]:
        with session_scope() as db:
            row = db.get(SessionRecording, recording_id)
            if row is None:
                raise NotFoundError("Recording not found", details={"recording_id": recording_id})
            return self._recording_public(row)

    def close_recording(self, recording_id: str, *, actor: str = "operator") -> dict[str, Any]:
        with session_scope() as db:
            row = db.get(SessionRecording, recording_id)
            if row is None:
                raise NotFoundError("Recording not found", details={"recording_id": recording_id})
            row.status = "CLOSED"
            row.ended_at = datetime.now(UTC)
            db.flush()
            result = self._recording_public(row, include_entries=False)
        self._audit("fleet.recording_closed", "Closed a session recording", actor=actor, payload={"recording_id": recording_id})
        return result

    def delete_recording(self, recording_id: str, *, actor: str = "operator") -> None:
        with session_scope() as db:
            row = db.get(SessionRecording, recording_id)
            if row is None:
                raise NotFoundError("Recording not found", details={"recording_id": recording_id})
            db.delete(row)
        self._audit("fleet.recording_deleted", "Deleted a session recording", level="WARNING", actor=actor, payload={"recording_id": recording_id})

    # ------------------------------------------------------------------
    # FLT-19: decommission lifecycle (drain, archive, revoke, delete)
    # ------------------------------------------------------------------
    def _decommission_public(self, row: DecommissionJob) -> dict[str, Any]:
        return {
            "id": row.id,
            "profile_id": row.profile_id,
            "profile_name": row.profile_name,
            "status": row.status,
            "reason": row.reason,
            "requested_by": row.requested_by,
            "steps": list(row.steps or []),
            "archive_path": row.archive_path,
            "completed_at": _iso(row.completed_at),
            "created_at": _iso(row.created_at),
            "updated_at": _iso(row.updated_at),
        }

    def list_decommissions(self) -> list[dict[str, Any]]:
        with session_scope() as db:
            rows = db.query(DecommissionJob).order_by(DecommissionJob.created_at.desc()).all()
            return [self._decommission_public(row) for row in rows]

    def start_decommission(
        self,
        profile_id: str,
        *,
        reason: str | None = None,
        actor: str = "operator",
    ) -> dict[str, Any]:
        with session_scope() as db:
            profile = self._profile(db, profile_id)
            active = (
                db.query(DecommissionJob)
                .filter(
                    DecommissionJob.profile_id == profile_id,
                    DecommissionJob.status.in_(["DRAINING", "ARCHIVED", "REVOKED"]),
                )
                .first()
            )
            if active is not None:
                raise DecommissionError(
                    "A decommission job is already active for this profile",
                    details={"job_id": active.id, "status": active.status},
                )
            row = DecommissionJob(
                profile_id=profile_id,
                profile_name=profile.display_name,
                status="DRAINING",
                reason=reason or None,
                requested_by=actor,
                steps=[{"stage": "drain", "at": datetime.now(UTC).isoformat(), "detail": "maintenance mode enabled"}],
            )
            db.add(row)
            db.flush()
            result = self._decommission_public(row)
        self.set_maintenance(
            profile_id,
            enabled=True,
            note=reason or "Decommission in progress",
            actor=actor,
        )
        self._audit(
            "fleet.decommission_started",
            f"Started decommission of '{result['profile_name']}'",
            level="WARNING",
            actor=actor,
            profile_id=profile_id,
            payload={"job_id": result["id"], "reason": reason},
        )
        return result

    def _archive_profile(self, profile_id: str, job: DecommissionJob) -> str:
        with session_scope() as db:
            profile = self._profile(db, profile_id)
            runbooks = (
                db.query(ServerRunbook).filter(ServerRunbook.profile_id == profile_id).all()
            )
            inventory = (
                db.query(InventorySnapshot)
                .filter(InventorySnapshot.profile_id == profile_id)
                .order_by(InventorySnapshot.captured_at.desc())
                .limit(10)
                .all()
            )
            desired = db.get(DesiredState, profile_id)
            edges = (
                db.query(TopologyEdge)
                .filter(
                    (TopologyEdge.source_profile_id == profile_id)
                    | (TopologyEdge.target_profile_id == profile_id)
                )
                .all()
            )
            payload = {
                "exported_at": datetime.now(UTC).isoformat(),
                "job": self._decommission_public(job),
                "profile": self.profiles.to_public(profile),
                "runbooks": [self._runbook_public(row) for row in runbooks],
                "inventory": [self._snapshot_public(row) for row in inventory],
                "desired_state": self._desired_public(desired) if desired else None,
                "topology": [self._edge_public(row) for row in edges],
            }
        stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
        target = self.archives_dir / f"{_safe_name(profile.display_name)}-{stamp}.json"
        target.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
        return str(target)

    def advance_decommission(self, job_id: str, *, actor: str = "operator") -> dict[str, Any]:
        with session_scope() as db:
            job = db.get(DecommissionJob, job_id)
            if job is None:
                raise NotFoundError("Decommission job not found", details={"job_id": job_id})
            status = job.status
            profile_id = job.profile_id
            name = job.profile_name
            steps = list(job.steps or [])
        if status == "DRAINING":
            archive_path = self._archive_profile(profile_id, job)
            with session_scope() as db:
                job = db.get(DecommissionJob, job_id)
                job.status = "ARCHIVED"
                job.archive_path = archive_path
                job.steps = [*steps, {"stage": "archive", "at": datetime.now(UTC).isoformat(), "detail": archive_path}]
                db.flush()
                result = self._decommission_public(job)
            self._audit("fleet.decommission_archived", f"Archived '{name}'", actor=actor, profile_id=profile_id, payload={"job_id": job_id, "archive": archive_path})
            return result
        if status == "ARCHIVED":
            with session_scope() as db:
                published = self._published_for(db, profile_id)
                published_id = published.id if published else None
            if published_id:
                self.published.unpublish(published_id, actor_name=actor, reason="decommissioned")
            with session_scope() as db:
                for cert in db.query(SshCertificate).filter(SshCertificate.profile_id == profile_id).all():
                    cert.status = "REVOKED"
                    cert.revoked_at = datetime.now(UTC)
                job = db.get(DecommissionJob, job_id)
                job.status = "REVOKED"
                job.steps = [*list(job.steps or []), {"stage": "revoke", "at": datetime.now(UTC).isoformat(), "detail": "unpublished and revoked leases"}]
                db.flush()
                result = self._decommission_public(job)
            self._audit("fleet.decommission_revoked", f"Revoked access to '{name}'", level="WARNING", actor=actor, profile_id=profile_id, payload={"job_id": job_id})
            return result
        if status == "REVOKED":
            try:
                self.profiles.delete(profile_id)
            except Exception as exc:
                raise DecommissionError(
                    "Profile could not be deleted; unpublish or remove dependants first",
                    details={"profile_id": profile_id, "error": str(exc)},
                ) from exc
            with session_scope() as db:
                job = db.get(DecommissionJob, job_id)
                job.status = "DELETED"
                job.completed_at = datetime.now(UTC)
                job.steps = [*list(job.steps or []), {"stage": "delete", "at": datetime.now(UTC).isoformat(), "detail": "profile removed"}]
                db.flush()
                result = self._decommission_public(job)
            self._audit("fleet.decommission_completed", f"Deleted '{name}'", level="WARNING", actor=actor, payload={"job_id": job_id})
            return result
        raise DecommissionError(f"Decommission job is already {status}")

    def cancel_decommission(self, job_id: str, *, actor: str = "operator") -> dict[str, Any]:
        with session_scope() as db:
            job = db.get(DecommissionJob, job_id)
            if job is None:
                raise NotFoundError("Decommission job not found", details={"job_id": job_id})
            if job.status in {"DELETED", "CANCELLED"}:
                raise DecommissionError(f"Decommission job is {job.status}")
            job.status = "CANCELLED"
            job.completed_at = datetime.now(UTC)
            job.steps = [*list(job.steps or []), {"stage": "cancel", "at": datetime.now(UTC).isoformat(), "detail": "cancelled by operator"}]
            profile_id = job.profile_id
            db.flush()
            result = self._decommission_public(job)
        try:
            self.set_maintenance(profile_id, enabled=False, actor=actor)
        except Exception:
            logger.debug("Could not clear maintenance for %s", profile_id, exc_info=True)
        self._audit("fleet.decommission_cancelled", "Cancelled a decommission job", actor=actor, profile_id=profile_id, payload={"job_id": job_id})
        return result

    # ------------------------------------------------------------------
    # FLT-21: address-change detection
    # ------------------------------------------------------------------
    def _address_public(self, row: AddressRecord, profile: ServerProfile | None = None) -> dict[str, Any]:
        return {
            "profile_id": row.profile_id,
            "profile_name": profile.display_name if profile else None,
            "hostname": profile.hostname if profile else None,
            "addresses": list(row.addresses or []),
            "previous_addresses": list(row.previous_addresses or []),
            "changed": bool(row.changed),
            "last_checked_at": _iso(row.last_checked_at),
            "last_changed_at": _iso(row.last_changed_at),
            "acknowledged_at": _iso(row.acknowledged_at),
            "note": row.note,
        }

    def check_address(self, profile_id: str, *, actor: str = "operator") -> dict[str, Any]:
        with session_scope() as db:
            profile = self._profile(db, profile_id)
            hostname = profile.hostname
            port = profile.port
        try:
            infos = socket.getaddrinfo(hostname, port, proto=socket.IPPROTO_TCP)
            addresses = sorted({str(info[4][0]) for info in infos})
            error = None
        except OSError as exc:
            addresses = []
            error = str(exc)
        now = datetime.now(UTC)
        changed = False
        with session_scope() as db:
            profile = self._profile(db, profile_id)
            row = db.get(AddressRecord, profile_id)
            if row is None:
                row = AddressRecord(
                    profile_id=profile_id,
                    addresses=addresses,
                    previous_addresses=[],
                    changed=False,
                    last_checked_at=now,
                )
                db.add(row)
            else:
                previous = list(row.addresses or [])
                if addresses and previous and set(addresses) != set(previous):
                    row.previous_addresses = previous
                    row.changed = True
                    row.last_changed_at = now
                    row.acknowledged_at = None
                    changed = True
                row.addresses = addresses or previous
                row.last_checked_at = now
            if error:
                row.note = error[:500]
            db.flush()
            result = self._address_public(row, profile)
        if changed:
            self._audit(
                "fleet.address_changed",
                f"Resolved address changed for '{result['profile_name']}'",
                level="WARNING",
                category="SECURITY",
                actor=actor,
                profile_id=profile_id,
                payload={"previous": result["previous_addresses"], "addresses": result["addresses"]},
            )
            self.broker.publish("fleet.address", {"action": "changed", "record": result})
        return result

    def list_address_changes(self, *, only_changed: bool = True) -> list[dict[str, Any]]:
        with session_scope() as db:
            query = db.query(AddressRecord)
            if only_changed:
                query = query.filter(AddressRecord.changed.is_(True))
            rows = query.order_by(AddressRecord.last_changed_at.desc()).all()
            return [
                self._address_public(row, db.get(ServerProfile, row.profile_id))
                for row in rows
            ]

    def acknowledge_address_change(self, profile_id: str, *, actor: str = "operator") -> dict[str, Any]:
        with session_scope() as db:
            row = db.get(AddressRecord, profile_id)
            if row is None:
                raise NotFoundError("No address record for this profile", details={"profile_id": profile_id})
            row.changed = False
            row.acknowledged_at = datetime.now(UTC)
            row.previous_addresses = []
            profile = db.get(ServerProfile, profile_id)
            result = self._address_public(row, profile)
        self._audit("fleet.address_acknowledged", "Acknowledged an address change", actor=actor, profile_id=profile_id)
        return result

    def check_all_addresses(self, *, limit: int = 200) -> dict[str, Any]:
        with session_scope() as db:
            ids = [row.id for row in db.query(ServerProfile).limit(limit).all()]
        checked = 0
        changed = 0
        failed = 0
        for profile_id in ids:
            try:
                record = self.check_address(profile_id)
                checked += 1
                if record["changed"]:
                    changed += 1
            except Exception:
                failed += 1
        return {"checked": checked, "changed": changed, "failed": failed}

    # ------------------------------------------------------------------
    # Overview
    # ------------------------------------------------------------------
    def overview(self) -> dict[str, Any]:
        health = self.fleet_health()
        with session_scope() as db:
            environment_counts: dict[str, int] = {}
            for profile in db.query(ServerProfile).all():
                env = self._environment(profile)
                environment_counts[env] = environment_counts.get(env, 0) + 1
            maintenance = [
                self._profile_summary(profile)
                for profile in db.query(ServerProfile).all()
                if self._maintenance_active(profile)
            ]
            open_alerts = db.query(MetricAlert).filter(MetricAlert.acknowledged_at.is_(None)).count()
            address_changes = db.query(AddressRecord).filter(AddressRecord.changed.is_(True)).count()
            host_key_changes = db.query(HostKeyRecord).filter(HostKeyRecord.status == "changed").count()
            drift = db.query(DesiredState).filter(DesiredState.status == "DRIFT").count()
            pending_discovery = db.query(DiscoveryJob).filter(DiscoveryJob.status == "PENDING_APPROVAL").count()
            active_decommissions = (
                db.query(DecommissionJob)
                .filter(DecommissionJob.status.in_(["DRAINING", "ARCHIVED", "REVOKED"]))
                .count()
            )
            active_certificates = (
                db.query(SshCertificate).filter(SshCertificate.status == "ACTIVE").count()
            )
            open_recordings = (
                db.query(SessionRecording).filter(SessionRecording.status == "ACTIVE").count()
            )
        return {
            "average_score": health["average_score"],
            "health": health["counts"],
            "servers": len(health["servers"]),
            "environments": environment_counts,
            "maintenance": maintenance,
            "open_alerts": open_alerts,
            "address_changes": address_changes,
            "host_key_changes": host_key_changes,
            "drift": drift,
            "pending_discovery": pending_discovery,
            "active_decommissions": active_decommissions,
            "active_certificates": active_certificates,
            "open_recordings": open_recordings,
            "expiring_credentials": self.expiring_credentials(),
            "generated_at": datetime.now(UTC).isoformat(),
        }








