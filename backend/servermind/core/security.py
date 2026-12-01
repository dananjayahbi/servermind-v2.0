"""Security primitives: tokens, hashing, encryption, redaction, host validation."""

from __future__ import annotations

import base64
import hashlib
import hmac
import ipaddress
import json
import os
import re
import secrets
import stat
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from cryptography.fernet import Fernet, InvalidToken, MultiFernet

AGENT_KEY_PREFIX = "smk_"
_SECRET_PATTERNS = [
    re.compile(r"smk_[A-Za-z0-9_\-]{20,}"),
    re.compile(r"(?i)(password|passphrase|secret|token)\s*[=:]\s*[^\s,;]+"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----"),
]


def utcnow() -> datetime:
    return datetime.now(UTC)


def utcnow_iso() -> str:
    return utcnow().isoformat()


def generate_operator_token() -> str:
    return secrets.token_urlsafe(48)


def generate_agent_key() -> str:
    return f"{AGENT_KEY_PREFIX}{secrets.token_urlsafe(32)}"


def agent_key_prefix(key: str) -> str:
    return key[:14]


def hash_agent_key(key: str) -> str:
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


def verify_agent_key(key: str, expected_hash: str) -> bool:
    return hmac.compare_digest(hash_agent_key(key), expected_hash)


def constant_time_equals(left: str | None, right: str | None) -> bool:
    if not left or not right:
        return False
    return hmac.compare_digest(left, right)


def ensure_fernet_key(path: Path) -> Fernet:
    """Load or create an owner-only Fernet key file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        raw = path.read_bytes().strip()
        if raw:
            return Fernet(raw)
    key = Fernet.generate_key()
    path.write_bytes(key)
    try:
        path.chmod(stat.S_IRUSR | stat.S_IWUSR)
    except (AttributeError, NotImplementedError, OSError):
        pass
    return Fernet(key)


def _key_fingerprint(key: bytes) -> str:
    return hashlib.sha256(key).hexdigest()[:16]


class SecretBox:
    """Fernet wrapper with a rotating key ring (DAT-07).

    ``secret.key`` stays the stable root anchor (deployment signatures derive
    from it). The active encryption key lives in ``secret.keyring.json`` so an
    operator can rotate it without invalidating already-signed artefacts.
    """

    def __init__(self, key_path: Path) -> None:
        self._path = key_path
        self._ring_path = key_path.with_name(f"{key_path.name}ring.json")
        self._keys: list[dict[str, Any]] = []
        self._fernet: MultiFernet = MultiFernet([self._root_fernet()])
        self.reload()

    @property
    def keyring_path(self) -> Path:
        return self._ring_path

    def _root_fernet(self) -> Fernet:
        return ensure_fernet_key(self._path)

    def _load_ring(self) -> list[dict[str, Any]]:
        try:
            raw = json.loads(self._ring_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        entries = raw.get("keys") if isinstance(raw, dict) else raw
        if not isinstance(entries, list):
            return []
        cleaned: list[dict[str, Any]] = []
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            key = str(entry.get("key") or "").strip()
            if not key:
                continue
            try:
                raw_key = base64.urlsafe_b64decode(key.encode("ascii"))
            except Exception:
                continue
            cleaned.append(
                {
                    "id": str(entry.get("id") or _key_fingerprint(raw_key)),
                    "key": key,
                    "status": str(entry.get("status") or "RETIRED").upper(),
                    "created_at": str(entry.get("created_at") or utcnow_iso()),
                }
            )
        return cleaned

    def _write_ring(self) -> None:
        payload = {"version": 1, "keys": self._keys}
        write_owner_only(self._ring_path, json.dumps(payload, indent=2))

    def reload(self) -> None:
        self._root_fernet()
        root_key = self._path.read_bytes().strip()
        root_raw = base64.urlsafe_b64decode(root_key)
        root_b64 = root_key.decode("ascii")
        entries = self._load_ring()
        if not entries:
            entries = [
                {
                    "id": _key_fingerprint(root_raw),
                    "key": root_b64,
                    "status": "ACTIVE",
                    "created_at": utcnow_iso(),
                }
            ]
            self._keys = entries
            self._write_ring()
        else:
            # The root key is the canonical bootstrap key. If it is missing
            # from the ring, add it as a retired decrypt-only key so old
            # ciphertext remains readable.
            known = {entry["key"] for entry in entries}
            if root_b64 not in known:
                entries.append(
                    {
                        "id": _key_fingerprint(root_raw),
                        "key": root_b64,
                        "status": "RETIRED",
                        "created_at": utcnow_iso(),
                    }
                )
            primaries = [entry for entry in entries if entry["status"] == "ACTIVE"]
            if not primaries:
                entries[-1]["status"] = "ACTIVE"
            else:
                for entry in primaries[1:]:
                    entry["status"] = "RETIRED"
            self._keys = entries
            self._write_ring()
        ordered = sorted(
            self._keys,
            key=lambda entry: 0 if entry["status"] == "ACTIVE" else 1,
        )
        self._fernet = MultiFernet([Fernet(entry["key"].encode("ascii")) for entry in ordered])

    def encrypt(self, value: str | None) -> str | None:
        if value is None or value == "":
            return None
        return self._fernet.encrypt(value.encode("utf-8")).decode("ascii")

    def decrypt(self, token: str | None) -> str | None:
        if not token:
            return None
        try:
            return self._fernet.decrypt(token.encode("ascii")).decode("utf-8")
        except (InvalidToken, ValueError):
            return None

    def can_decrypt(self, token: str | None) -> bool:
        return self.decrypt(token) is not None

    def fingerprint(self) -> str:
        for entry in self._keys:
            if entry["status"] == "ACTIVE":
                return entry["id"]
        return ""

    def keys_info(self) -> list[dict[str, Any]]:
        return [
            {
                "id": entry["id"],
                "status": entry["status"],
                "primary": entry["status"] == "ACTIVE",
                "created_at": entry["created_at"],
            }
            for entry in self._keys
        ]

    def rotate(self) -> dict[str, Any]:
        """Promote a fresh primary key and keep old keys decrypt-only."""
        previous = self.fingerprint()
        raw = Fernet.generate_key()
        raw_bytes = base64.urlsafe_b64decode(raw)
        for entry in self._keys:
            if entry["status"] == "ACTIVE":
                entry["status"] = "RETIRED"
        self._keys.append(
            {
                "id": _key_fingerprint(raw_bytes),
                "key": raw.decode("ascii"),
                "status": "ACTIVE",
                "created_at": utcnow_iso(),
            }
        )
        self._write_ring()
        self.reload()
        return {
            "previous": previous,
            "current": self.fingerprint(),
            "keys": self.keys_info(),
        }


def redact(value: Any) -> Any:
    """Recursively remove obvious secrets from log payloads."""
    if isinstance(value, str):
        text = value
        for pattern in _SECRET_PATTERNS:
            text = pattern.sub("[REDACTED]", text)
        return text
    if isinstance(value, dict):
        redacted: dict[str, Any] = {}
        for key, item in value.items():
            if any(
                word in key.lower()
                for word in ("password", "passphrase", "secret", "token", "key_hash")
            ):
                redacted[key] = "[REDACTED]"
            else:
                redacted[key] = redact(item)
        return redacted
    if isinstance(value, (list, tuple)):
        return [redact(item) for item in value]
    return value


def write_owner_only(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(content, encoding="utf-8")
    try:
        tmp.chmod(stat.S_IRUSR | stat.S_IWUSR)
    except (AttributeError, NotImplementedError, OSError):
        pass
    os.replace(tmp, path)


def is_loopback_host(host: str | None) -> bool:
    if not host:
        return False
    host = host.strip("[]")
    if host.lower() in {"localhost", "localhost.localdomain"}:
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def origin_is_allowed(origin: str | None, *, extra: set[str] | None = None) -> bool:
    if not origin:
        return True
    allowed = {
        "http://127.0.0.1",
        "http://localhost",
        "http://[::1]",
        "app://servermind",
    }
    if extra:
        allowed |= extra
    parsed = urlparse(origin)
    if not parsed.scheme:
        return False
    normalized = f"{parsed.scheme}://{parsed.netloc}"
    if normalized in allowed:
        return True
    # Any loopback port is allowed for the local console.
    return parsed.scheme in {"http", "https"} and is_loopback_host(parsed.hostname)


def mask_secret(value: str | None) -> str | None:
    if not value:
        return None
    if len(value) <= 8:
        return "•" * len(value)
    return f"{value[:3]}{'•' * 8}{value[-3:]}"


def b64decode_text(value: str) -> str:
    return base64.b64decode(value.encode("ascii")).decode("utf-8")


def b64encode_text(value: str) -> str:
    return base64.b64encode(value.encode("utf-8")).decode("ascii")


def now_plus_seconds(seconds: int) -> datetime:
    from datetime import timedelta

    return utcnow() + timedelta(seconds=seconds)
