"""Server profile service: encrypted credentials, CRUD, key storage."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from sqlalchemy import func
from sqlalchemy.orm import Session

from servermind.core.errors import ProfileInUseError, ProfileNotFoundError, ValidationError
from servermind.core.security import SecretBox
from servermind.db.models import PublishedServer, ServerProfile
from servermind.db.session import session_scope
from servermind.ssh.types import ConnectionProfile

AUTH_METHODS = {"ppk", "password"}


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
            sort_order=int(data.get("sort_order", 0)),
        )
        if auth_method == "ppk" and not profile.ppk_file_path:
            raise ValidationError("ppk_file_path is required for key authentication")
        if auth_method == "password" and not profile.password_enc:
            raise ValidationError("password is required for password authentication")
        self._validate_ranges(profile)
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
                "sort_order",
            }
            for key, value in data.items():
                if key in {"password", "sudo_password", "passphrase"}:
                    setattr(profile, f"{key}_enc", self.box.encrypt(value))
                elif key in editable:
                    if key == "hostname":
                        value = _validate_hostname(value)
                    elif key == "port":
                        value = _validate_port(value)
                    elif key == "auth_method":
                        value = _validate_auth(value)
                    elif key == "server_class":
                        value = (str(value or "unclassified").strip()[:32]) or "unclassified"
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
            if profile.auth_method == "ppk" and not profile.ppk_file_path:
                raise ValidationError("ppk_file_path is required for key authentication")
            if profile.auth_method == "password" and not profile.password_enc:
                raise ValidationError("password is required for password authentication")
            self._validate_ranges(profile)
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
                sort_order=(db.query(func.max(ServerProfile.sort_order)).scalar() or 0) + 1,
            )
            db.add(copy)
            db.flush()
            return self.to_public(copy)
