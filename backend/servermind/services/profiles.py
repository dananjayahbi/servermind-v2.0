"""Server profile service: encrypted credentials, CRUD, key storage."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import func
from sqlalchemy.orm import Session

from servermind.core.errors import ProfileInUseError, ProfileNotFoundError, ValidationError
from servermind.core.security import SecretBox
from servermind.db.models import PublishedServer, ServerProfile
from servermind.db.session import session_scope
from servermind.ssh.types import ConnectionProfile

AUTH_METHODS = {"ppk", "password", "certificate"}
ENVIRONMENTS = {"prod", "staging", "dev", "lab"}
AGENT_FORWARDING_POLICIES = {"disabled", "enabled"}


def _normalize_environment(value: Any) -> str:
    environment = str(value or "dev").strip().lower()[:24] or "dev"
    return environment


def _normalize_agent_forwarding(value: Any) -> str:
    policy = str(value or "disabled").strip().lower()[:24] or "disabled"
    if policy not in AGENT_FORWARDING_POLICIES:
        raise ValidationError("agent_forwarding must be disabled or enabled")
    return policy


def _parse_optional_datetime(value: Any) -> Any:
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


def _validate_hostname(hostname: str) -> str:
    hostname = hostname.strip()
    if not hostname or len(hostname) > 255:
        raise ValidationError("hostname is required and must be at most 255 characters")
    if any(ch.isspace() for ch in hostname):
        raise ValidationError("hostname must not contain whitespace")
    return hostname


def _validate_port(port: Any) -> int:
    try:
        value = int(port)
    except (TypeError, ValueError) as exc:
        raise ValidationError("port must be a number") from exc
    if not 1 <= value <= 65535:
        raise ValidationError("port must be between 1 and 65535")
    return value


def _validate_auth(auth_method: str) -> str:
    if auth_method not in AUTH_METHODS:
        raise ValidationError(f"auth_method must be one of: {', '.join(sorted(AUTH_METHODS))}")
    return auth_method


class ProfileService:
    def __init__(self, box: SecretBox, keys_dir: Path) -> None:
        self.box = box
        self.keys_dir = keys_dir
        self.keys_dir.mkdir(parents=True, exist_ok=True)

    def list(self, db: Session | None = None) -> list[dict[str, Any]]:
        if db is not None:
            rows = (
                db.query(ServerProfile)
                .order_by(ServerProfile.sort_order, ServerProfile.created_at)
                .all()
            )
            return [self.to_public(row) for row in rows]
        with session_scope() as session:
            rows = (
                session.query(ServerProfile)
                .order_by(ServerProfile.sort_order, ServerProfile.created_at)
                .all()
            )
            return [self.to_public(row) for row in rows]

    def to_public(self, profile: ServerProfile) -> dict[str, Any]:
        return {
            "id": profile.id,
            "display_name": profile.display_name,
            "hostname": profile.hostname,
            "port": profile.port,
            "username": profile.username,
            "auth_method": profile.auth_method,
            "ppk_file_path": profile.ppk_file_path,
            "has_password": bool(profile.password_enc),
            "has_sudo_password": bool(profile.sudo_password_enc),
            "has_passphrase": bool(profile.passphrase_enc),
            "keepalive_transport_interval": profile.keepalive_transport_interval,
            "keepalive_app_interval": profile.keepalive_app_interval,
            "connection_timeout": profile.connection_timeout,
            "max_reconnect_attempts": profile.max_reconnect_attempts,
            "reconnect_base_delay": profile.reconnect_base_delay,
            "notes": profile.notes,
            "color": profile.color,
            "tags": profile.tags or [],
            "server_class": profile.server_class or "unclassified",
            "environment": getattr(profile, "environment", "dev") or "dev",
            "bastion_profile_id": getattr(profile, "bastion_profile_id", None),
            "credential_expires_at": (
                getattr(profile, "credential_expires_at", None).isoformat()
                if getattr(profile, "credential_expires_at", None)
                else None
            ),
            "credential_rotated_at": (
                getattr(profile, "credential_rotated_at", None).isoformat()
                if getattr(profile, "credential_rotated_at", None)
                else None
            ),
            "certificate_path": getattr(profile, "certificate_path", None),
            "certificate_expires_at": (
                getattr(profile, "certificate_expires_at", None).isoformat()
                if getattr(profile, "certificate_expires_at", None)
                else None
            ),
            "agent_forwarding": getattr(profile, "agent_forwarding", "disabled") or "disabled",
            "maintenance_mode": bool(getattr(profile, "maintenance_mode", False)),
            "maintenance_until": (
                getattr(profile, "maintenance_until", None).isoformat()
                if getattr(profile, "maintenance_until", None)
                else None
            ),
            "maintenance_note": getattr(profile, "maintenance_note", None),
            "blueprint_id": getattr(profile, "blueprint_id", None),
            "decommissioned_at": (
                getattr(profile, "decommissioned_at", None).isoformat()
                if getattr(profile, "decommissioned_at", None)
                else None
            ),
            "sort_order": profile.sort_order,
            "created_at": profile.created_at.isoformat(),
            "updated_at": profile.updated_at.isoformat(),
        }

    def get(self, profile_id: str, db: Session | None = None) -> ServerProfile:
        if db is not None:
            row = db.get(ServerProfile, profile_id)
            if row is None:
                raise ProfileNotFoundError(profile_id)
            return row
        with session_scope() as session:
            row = session.get(ServerProfile, profile_id)
            if row is None:
                raise ProfileNotFoundError(profile_id)
            return row

    def create(self, data: dict[str, Any], *, db: Session | None = None) -> dict[str, Any]:
        display_name = (data.get("display_name") or "").strip()
        if not display_name:
            raise ValidationError("display_name is required")
        username = (data.get("username") or "").strip()
        if not username:
            raise ValidationError("username is required")
        auth_method = _validate_auth(data.get("auth_method") or "ppk")
        profile = ServerProfile(
            display_name=display_name[:80],
            hostname=_validate_hostname(data.get("hostname") or ""),
            port=_validate_port(data.get("port", 22)),
            username=username[:80],
            auth_method=auth_method,
            ppk_file_path=(data.get("ppk_file_path") or None),
            password_enc=self.box.encrypt(data.get("password")),
            sudo_password_enc=self.box.encrypt(data.get("sudo_password")),
            passphrase_enc=self.box.encrypt(data.get("passphrase")),
            keepalive_transport_interval=int(data.get("keepalive_transport_interval", 30)),
            keepalive_app_interval=int(data.get("keepalive_app_interval", 60)),
            connection_timeout=int(data.get("connection_timeout", 30)),
            max_reconnect_attempts=(
                None
                if data.get("max_reconnect_attempts") in (None, "")
                else int(data["max_reconnect_attempts"])
            ),
            reconnect_base_delay=int(data.get("reconnect_base_delay", 5)),
            notes=(data.get("notes") or None),
            color=(data.get("color") or "teal")[:24],
            tags=[str(tag) for tag in (data.get("tags") or [])],
            server_class=(str(data.get("server_class") or "unclassified").strip()[:32])
            or "unclassified",
            environment=_normalize_environment(data.get("environment")),
            bastion_profile_id=(data.get("bastion_profile_id") or None),
            credential_expires_at=_parse_optional_datetime(data.get("credential_expires_at")),
            credential_rotated_at=_parse_optional_datetime(data.get("credential_rotated_at")),
            certificate_path=(data.get("certificate_path") or None),
            certificate_expires_at=_parse_optional_datetime(data.get("certificate_expires_at")),
            agent_forwarding=_normalize_agent_forwarding(data.get("agent_forwarding")),
            maintenance_mode=bool(data.get("maintenance_mode", False)),
            maintenance_until=_parse_optional_datetime(data.get("maintenance_until")),
            maintenance_note=(data.get("maintenance_note") or None),
            blueprint_id=(data.get("blueprint_id") or None),
            sort_order=int(data.get("sort_order", 0)),
        )
        if auth_method in {"ppk", "certificate"} and not profile.ppk_file_path:
            raise ValidationError("ppk_file_path is required for key authentication")
        if auth_method == "certificate" and not profile.certificate_path:
            raise ValidationError("certificate_path is required for certificate authentication")
        if auth_method == "password" and not profile.password_enc:
            raise ValidationError("password is required for password authentication")
        self._validate_ranges(profile)
        self._validate_bastion(db, profile)
        if db is not None:
            db.add(profile)
            db.flush()
            return self.to_public(profile)
        with session_scope() as session:
            session.add(profile)
            session.flush()
            return self.to_public(profile)

    def _validate_ranges(self, profile: ServerProfile) -> None:
        if not 5 <= profile.connection_timeout <= 120:
            raise ValidationError("connection_timeout must be between 5 and 120 seconds")
        if not 5 <= profile.keepalive_transport_interval <= 3600:
            raise ValidationError("keepalive_transport_interval must be between 5 and 3600")
        if not 5 <= profile.keepalive_app_interval <= 3600:
            raise ValidationError("keepalive_app_interval must be between 5 and 3600")
        if not 1 <= profile.reconnect_base_delay <= 120:
            raise ValidationError("reconnect_base_delay must be between 1 and 120")

    def _validate_bastion(self, db: Session | None, profile: ServerProfile) -> None:
        if not profile.bastion_profile_id:
            return
        if profile.bastion_profile_id == profile.id:
            raise ValidationError("A server cannot be its own bastion")
        if db is None:
            return
        seen = {profile.id}
        current = profile.bastion_profile_id
        depth = 0
        while current:
            depth += 1
            if depth > 8:
                raise ValidationError("Bastion chains are limited to 8 hops")
            if current in seen:
                raise ValidationError("Bastion chain contains a cycle")
            seen.add(current)
            hop = db.get(ServerProfile, current)
            if hop is None:
                raise ValidationError(
                    "Bastion profile not found", details={"profile_id": current}
                )
            current = getattr(hop, "bastion_profile_id", None)

    def update(self, profile_id: str, data: dict[str, Any]) -> dict[str, Any]:
        with session_scope() as db:
            profile = db.get(ServerProfile, profile_id)
            if profile is None:
                raise ProfileNotFoundError(profile_id)

            editable = {
                "display_name",
                "hostname",
                "port",
                "username",
                "auth_method",
                "ppk_file_path",
                "keepalive_transport_interval",
                "keepalive_app_interval",
                "connection_timeout",
                "max_reconnect_attempts",
                "reconnect_base_delay",
                "notes",
                "color",
                "tags",
                "server_class",
                "environment",
                "bastion_profile_id",
                "credential_expires_at",
                "credential_rotated_at",
                "certificate_path",
                "certificate_expires_at",
                "agent_forwarding",
                "maintenance_mode",
                "maintenance_until",
                "maintenance_note",
                "blueprint_id",
                "sort_order",
            }
            for key, value in data.items():
                if key in {"password", "sudo_password", "passphrase"}:
                    setattr(profile, f"{key}_enc", self.box.encrypt(value))
                    if value:
                        profile.credential_rotated_at = datetime.now(UTC)
                elif key in editable:
                    if key == "hostname":
                        value = _validate_hostname(value)
                    elif key == "port":
                        value = _validate_port(value)
                    elif key == "auth_method":
                        value = _validate_auth(value)
                    elif key == "server_class":
                        value = (str(value or "unclassified").strip()[:32]) or "unclassified"
                    elif key == "environment":
                        value = _normalize_environment(value)
                    elif key == "agent_forwarding":
                        value = _normalize_agent_forwarding(value)
                    elif key in {"credential_expires_at", "credential_rotated_at", "certificate_expires_at", "maintenance_until"}:
                        value = _parse_optional_datetime(value)
                    elif key == "maintenance_mode":
                        value = bool(value)
                    elif key == "bastion_profile_id":
                        value = value or None
                    elif (
                        key
                        in {
                            "keepalive_transport_interval",
                            "keepalive_app_interval",
                            "connection_timeout",
                            "reconnect_base_delay",
                            "sort_order",
                        }
                        and value is not None
                    ) or (key == "max_reconnect_attempts" and value not in (None, "")):
                        value = int(value)
                    setattr(profile, key, value)
            if profile.auth_method in {"ppk", "certificate"} and not profile.ppk_file_path:
                raise ValidationError("ppk_file_path is required for key authentication")
            if profile.auth_method == "certificate" and not profile.certificate_path:
                raise ValidationError(
                    "certificate_path is required for certificate authentication"
                )
            if profile.auth_method == "password" and not profile.password_enc:
                raise ValidationError("password is required for password authentication")
            self._validate_ranges(profile)
            self._validate_bastion(db, profile)
            db.flush()
            return self.to_public(profile)

    def delete(self, profile_id: str) -> None:
        with session_scope() as db:
            profile = db.get(ServerProfile, profile_id)
            if profile is None:
                raise ProfileNotFoundError(profile_id)
            in_use = (
                db.query(PublishedServer).filter(PublishedServer.profile_id == profile_id).count()
            )
            if in_use:
                raise ProfileInUseError(profile_id)
            db.delete(profile)

    def reorder(self, ordered_ids: list[str]) -> list[dict[str, Any]]:
        with session_scope() as db:
            for index, profile_id in enumerate(ordered_ids):
                profile = db.get(ServerProfile, profile_id)
                if profile:
                    profile.sort_order = index
            rows = db.query(ServerProfile).order_by(ServerProfile.sort_order).all()
            return [self.to_public(row) for row in rows]

    def save_key_file(self, filename: str, content: bytes) -> str:
        safe = re.sub(r"[^A-Za-z0-9._-]", "_", Path(filename).name)
        if not safe:
            safe = "key.ppk"
        target = self.keys_dir / safe
        if target.exists():
            stem, suffix = target.stem, target.suffix
            counter = 1
            while target.exists():
                target = self.keys_dir / f"{stem}-{counter}{suffix}"
                counter += 1
        target.write_bytes(content)
        try:
            target.chmod(0o600)
        except (OSError, NotImplementedError):
            pass
        return str(target)

    def resolve_connection_profile(self, profile_id: str) -> ConnectionProfile:
        with session_scope() as db:
            profile = db.get(ServerProfile, profile_id)
            if profile is None:
                raise ProfileNotFoundError(profile_id)
            hops: list[ConnectionProfile] = []
            chain: list[ServerProfile] = []
            seen = {profile.id}
            current = getattr(profile, "bastion_profile_id", None)
            depth = 0
            while current:
                depth += 1
                if depth > 8:
                    raise ValidationError("Bastion chains are limited to 8 hops")
                if current in seen:
                    raise ValidationError("Bastion chain contains a cycle")
                seen.add(current)
                hop = db.get(ServerProfile, current)
                if hop is None:
                    raise ValidationError(
                        "Bastion profile not found", details={"profile_id": current}
                    )
                chain.append(hop)
                current = getattr(hop, "bastion_profile_id", None)
            hops = [self._as_connection_profile(row) for row in reversed(chain)]
            return self._as_connection_profile(profile, hops)

    def _as_connection_profile(
        self, profile: ServerProfile, hops: list[ConnectionProfile] | None = None
    ) -> ConnectionProfile:
        return ConnectionProfile(
            id=profile.id,
            display_name=profile.display_name,
            hostname=profile.hostname,
            port=profile.port,
            username=profile.username,
            auth_method=profile.auth_method,
            ppk_file_path=profile.ppk_file_path,
            password=self.box.decrypt(profile.password_enc),
            sudo_password=self.box.decrypt(profile.sudo_password_enc),
            passphrase=self.box.decrypt(profile.passphrase_enc),
            keepalive_transport_interval=profile.keepalive_transport_interval,
            keepalive_app_interval=profile.keepalive_app_interval,
            connection_timeout=profile.connection_timeout,
            max_reconnect_attempts=profile.max_reconnect_attempts,
            reconnect_base_delay=profile.reconnect_base_delay,
            notes=profile.notes,
            certificate_path=getattr(profile, "certificate_path", None),
            agent_forwarding=getattr(profile, "agent_forwarding", "disabled"),
            environment=getattr(profile, "environment", "dev"),
            jump_profiles=hops or [],
        )

    def duplicate(self, profile_id: str) -> dict[str, Any]:
        with session_scope() as db:
            profile = db.get(ServerProfile, profile_id)
            if profile is None:
                raise ProfileNotFoundError(profile_id)
            copy = ServerProfile(
                display_name=f"{profile.display_name} (copy)",
                hostname=profile.hostname,
                port=profile.port,
                username=profile.username,
                auth_method=profile.auth_method,
                ppk_file_path=profile.ppk_file_path,
                password_enc=profile.password_enc,
                sudo_password_enc=profile.sudo_password_enc,
                passphrase_enc=profile.passphrase_enc,
                keepalive_transport_interval=profile.keepalive_transport_interval,
                keepalive_app_interval=profile.keepalive_app_interval,
                connection_timeout=profile.connection_timeout,
                max_reconnect_attempts=profile.max_reconnect_attempts,
                reconnect_base_delay=profile.reconnect_base_delay,
                notes=profile.notes,
                color=profile.color,
                tags=list(profile.tags or []),
                server_class=profile.server_class or "unclassified",
                environment=getattr(profile, "environment", "dev"),
                bastion_profile_id=getattr(profile, "bastion_profile_id", None),
                credential_expires_at=getattr(profile, "credential_expires_at", None),
                credential_rotated_at=getattr(profile, "credential_rotated_at", None),
                certificate_path=getattr(profile, "certificate_path", None),
                certificate_expires_at=getattr(profile, "certificate_expires_at", None),
                agent_forwarding=getattr(profile, "agent_forwarding", "disabled"),
                sort_order=(db.query(func.max(ServerProfile.sort_order)).scalar() or 0) + 1,
            )
            db.add(copy)
            db.flush()
            return self.to_public(copy)
