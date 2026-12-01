"""Native zero-downtime deployment and release engineering (DEP-01..DEP-24).

The controller keeps heavy work on the operator machine and sends only a
hash-addressed artifact to the target. Every phase is recorded as a step, every
state transition is audited with the deployment correlation id, and a database
lock keeps two runs from mutating the same target at once.
"""

from __future__ import annotations

import base64
import fnmatch
import gzip
import hashlib
import hmac
import io
import json
import logging
import re
import secrets
import shlex
import subprocess
import tarfile
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path, PurePosixPath
from typing import Any, Protocol

import httpx
from sqlalchemy.exc import IntegrityError

from servermind.core.errors import (
    ConflictError,
    DeploymentApprovalNotFoundError,
    DeploymentApprovalRejectedError,
    DeploymentApprovalRequiredError,
    DeploymentCancelledError,
    DeploymentDisabledError,
    DeploymentError,
    DeploymentFrozenError,
    DeploymentHealthError,
    DeploymentLockedError,
    DeploymentNotCancellableError,
    DeploymentParityError,
    DeploymentPinnedError,
    DeploymentTargetConflictError,
    DeploymentTargetNotFoundError,
    DeploymentUnsafeMigrationError,
    DeploymentWebhookError,
    NotFoundError,
    ReleaseIntegrityError,
    ReleaseNotFoundError,
    ValidationError,
)
from servermind.core.events import EVENT, EventBroker
from servermind.db.models import (
    DeploymentApproval,
    DeploymentChannel,
    DeploymentLock,
    DeploymentRelease,
    DeploymentRollout,
    DeploymentRun,
    DeploymentSchedule,
    DeploymentStep,
    DeploymentTarget,
    DeploymentWebhook,
    ServerProfile,
)
from servermind.db.session import session_scope
from servermind.services.audit import AuditService
from servermind.services.published import PublishedService
from servermind.services.settings import SettingsService
from servermind.services.uploads import UploadService
from servermind.ssh.types import CommandRequest, CommandResult

logger = logging.getLogger(__name__)

PHASES: list[tuple[str, str]] = [
    ("PREFLIGHT", "Preflight checks"),
    ("QUALITY_GATE", "Quality gate"),
    ("BUILD", "Production build"),
    ("PACKAGE", "Package and record"),
    ("TRANSFER", "Transfer artifact"),
    ("VERIFY", "Verify checksum"),
    ("STAGE", "Stage release"),
    ("DEPENDENCIES", "Dependencies"),
    ("MIGRATE", "Migrations"),
    ("SWITCH", "Atomic switch"),
    ("RELOAD", "Graceful reload"),
    ("HEALTH", "Health gate"),
    ("PROMOTE", "Promote release"),
    ("PRUNE", "Prune releases"),
    ("NOTIFY", "Notify"),
]

RELEASE_ID_RE = re.compile(r"^[0-9]{8}_[0-9]{6}_[a-zA-Z0-9]{4,16}$")
SAFE_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,119}$")

DEFAULT_SECRET_PATTERNS = [
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----",
    r"AKIA[0-9A-Z]{16}",
    r"smk_[A-Za-z0-9_\-]{20,}",
    r"(?i)(api[_-]?key|secret|token|password)\s*[:=]\s*['\"][^'\"]{16,}['\"]",
]

STACK_PRESETS: dict[str, dict[str, Any]] = {
    "nextjs": {
        "label": "Next.js standalone",
        "runtime": "node",
        "build_command": "npm ci && npm run build",
        "build_output_dir": ".next/standalone",
        "dependency_files": ["package-lock.json", "pnpm-lock.yaml", "yarn.lock", "package.json"],
        "include_patterns": [".next/standalone/**", ".next/static/**", "public/**"],
        "exclude_patterns": [".git/**", "node_modules/**", ".env", ".env.*", "tests/**"],
        "supervisor": "systemd",
        "reload_command": "systemctl reload-or-restart {{service}}",
        "health_url": "http://127.0.0.1:3000/api/health",
        "smoke_checks": [{"name": "home", "url": "http://127.0.0.1:3000/", "expect": "<html"}],
        "shared_paths": [
            {"source": "shared/.env", "target": ".env"},
            {"source": "shared/public", "target": "public"},
        ],
    },
    "fastapi": {
        "label": "FastAPI / Gunicorn",
        "runtime": "python",
        "build_command": "python -m pip install -r requirements.txt",
        "build_output_dir": ".",
        "dependency_files": ["requirements.txt", "poetry.lock", "uv.lock", "pyproject.toml"],
        "exclude_patterns": [".git/**", "__pycache__/**", ".venv/**", ".env", ".env.*", "tests/**"],
        "supervisor": "gunicorn",
        "reload_command": "kill -HUP $(cat /run/{{service}}.pid)",
        "health_url": "http://127.0.0.1:8000/health",
        "smoke_checks": [
            {"name": "health", "url": "http://127.0.0.1:8000/health", "expect": "ok"}
        ],
        "shared_paths": [
            {"source": "shared/.env", "target": ".env"},
            {"source": "shared/media", "target": "media"},
            {"source": "shared/storage", "target": "storage"},
        ],
    },
    "django": {
        "label": "Django / Gunicorn",
        "runtime": "python",
        "build_command": "python -m pip install -r requirements.txt",
        "build_output_dir": ".",
        "dependency_files": ["requirements.txt", "poetry.lock", "uv.lock", "pyproject.toml"],
        "exclude_patterns": [".git/**", "__pycache__/**", ".venv/**", ".env", ".env.*", "tests/**"],
        "supervisor": "gunicorn",
        "migration_command": "python manage.py migrate --noinput",
        "reload_command": "kill -HUP $(cat /run/{{service}}.pid)",
        "health_url": "http://127.0.0.1:8000/health",
        "smoke_checks": [
            {"name": "health", "url": "http://127.0.0.1:8000/health", "expect": "ok"}
        ],
        "shared_paths": [
            {"source": "shared/.env", "target": ".env"},
            {"source": "shared/media", "target": "media"},
            {"source": "shared/storage", "target": "storage"},
        ],
    },
    "laravel": {
        "label": "Laravel / PHP-FPM",
        "runtime": "php",
        "build_command": "composer install --no-dev --optimize-autoloader",
        "build_output_dir": ".",
        "dependency_files": ["composer.lock", "composer.json"],
        "exclude_patterns": [".git/**", "vendor/**", "node_modules/**", ".env", "tests/**"],
        "supervisor": "php-fpm",
        "migration_command": "php artisan migrate --force",
        "reload_command": "systemctl reload php8.2-fpm",
        "health_url": "http://127.0.0.1/health",
        "smoke_checks": [{"name": "home", "url": "http://127.0.0.1/", "expect": "<html"}],
        "shared_paths": [
            {"source": "shared/.env", "target": ".env"},
            {"source": "shared/storage", "target": "storage"},
        ],
    },
    "node": {
        "label": "Node.js / PM2",
        "runtime": "node",
        "build_command": "npm ci && npm run build --if-present",
        "build_output_dir": ".",
        "dependency_files": ["package-lock.json", "pnpm-lock.yaml", "yarn.lock", "package.json"],
        "exclude_patterns": [".git/**", "node_modules/**", ".env", ".env.*", "tests/**"],
        "supervisor": "pm2",
        "reload_command": "pm2 reload {{service}}",
        "health_url": "http://127.0.0.1:3000/health",
        "smoke_checks": [{"name": "health", "url": "http://127.0.0.1:3000/health", "expect": "ok"}],
        "shared_paths": [{"source": "shared/.env", "target": ".env"}],
    },
    "static": {
        "label": "Static site / Nginx",
        "runtime": "static",
        "build_command": "",
        "build_output_dir": ".",
        "dependency_files": [],
        "exclude_patterns": [".git/**", ".env", ".env.*"],
        "supervisor": "nginx",
        "reload_command": "nginx -t && nginx -s reload",
        "health_url": "",
        "smoke_checks": [{"name": "home", "url": "http://127.0.0.1/", "expect": "<html"}],
        "shared_paths": [],
    },
    "custom": {
        "label": "Custom",
        "runtime": "custom",
        "build_command": "",
        "build_output_dir": ".",
        "dependency_files": [],
        "exclude_patterns": [".git/**", ".env", ".env.*"],
        "supervisor": "systemd",
        "reload_command": "",
        "health_url": "",
        "shared_paths": [],
    },
}


def utcnow() -> datetime:
    return datetime.now(UTC)


def _iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.isoformat()


def _aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def _safe_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _json_default(value: Any) -> Any:
    if isinstance(value, datetime):
        return _iso(value)
    if isinstance(value, Path):
        return str(value)
    return str(value)


def _line_set(text: str | None) -> set[str]:
    return {line.strip() for line in (text or "").splitlines() if line.strip()}


def _env_keys(text: str | None) -> list[str]:
    keys: list[str] = []
    for line in (text or "").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key = line.split("=", 1)[0].strip()
        if re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", key):
            keys.append(key)
    return sorted(set(keys))


def _parse_env(text: str | None) -> dict[str, str]:
    values: dict[str, str] = {}
    for line in (text or "").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        if re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", key):
            values[key] = value.strip().strip('"').strip("'")
    return values


def _dump_env(values: dict[str, str], previous: str | None = None) -> str:
    comments = [
        line
        for line in (previous or "").splitlines()
        if line.strip().startswith("#") and line.strip()
    ]
    body = [f"{key}={values[key]}" for key in sorted(values)]
    return "\n".join([*comments, *body]).strip() + "\n"


def _dot_get(payload: Any, dotted: str) -> Any:
    current = payload
    for part in (dotted or "").split("."):
        if not part:
            continue
        if isinstance(current, dict):
            current = current.get(part)
        else:
            return None
    return current


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _matches(relative: str, patterns: list[str]) -> bool:
    return any(
        fnmatch.fnmatch(relative, pattern) or fnmatch.fnmatch(f"./{relative}", pattern)
        for pattern in patterns
    )


def _validate_app_root(value: str) -> str:
    raw = str(value or "").strip().replace("\\", "/")
    if not raw or not raw.startswith("/"):
        raise ValidationError("app_root must be an absolute POSIX path")
    parts = PurePosixPath(raw).parts
    if ".." in parts:
        raise ValidationError("app_root may not contain '..'")
    return raw.rstrip("/") or "/"


def _validate_release_id(value: str) -> str:
    if not RELEASE_ID_RE.match(value or ""):
        raise ValidationError("release_id has an invalid format")
    return value


@dataclass(slots=True)
class CommandOutcome:
    exit_code: int
    stdout: str = ""
    stderr: str = ""

    @property
    def ok(self) -> bool:
        return self.exit_code == 0

    @property
    def output(self) -> str:
        return "\n".join(part for part in (self.stdout.strip(), self.stderr.strip()) if part)


class DeploymentAgent(Protocol):
    """Target-side operations used by the controller (SSH in production)."""

    def preflight(self, target: dict[str, Any]) -> dict[str, Any]: ...

    def ensure_layout(self, target: dict[str, Any]) -> None: ...

    def upload(self, local_path: Path, remote_path: str) -> dict[str, Any]: ...

    def sha256(self, remote_path: str) -> str: ...

    def stage(
        self,
        target: dict[str, Any],
        release_id: str,
        archive_path: str,
        manifest: dict[str, Any],
    ) -> None: ...

    def read_manifest(self, target: dict[str, Any], release_id: str) -> dict[str, Any]: ...

    def run_hook(
        self,
        target: dict[str, Any],
        command: str,
        *,
        cwd: str | None = None,
        timeout: int = 600,
    ) -> CommandOutcome: ...

    def switch(self, target: dict[str, Any], release_id: str) -> None: ...

    def reload(self, target: dict[str, Any]) -> CommandOutcome: ...

    def health(self, target: dict[str, Any], expected_release: str) -> dict[str, Any]: ...

    def prune(self, target: dict[str, Any], keep: list[str]) -> list[str]: ...

    def observe(self, target: dict[str, Any]) -> dict[str, Any]: ...

    def rotate_env(
        self, target: dict[str, Any], updates: dict[str, str]
    ) -> dict[str, Any]: ...


class SSHDeploymentAgent:
    """Run deployment primitives over an existing SSH connection."""

    def __init__(self, *, connection: Any) -> None:
        self.connection = connection

    def _exec(self, target: dict[str, Any], command: str, timeout: int = 300) -> CommandOutcome:
        request = CommandRequest(
            command_text=f"set -euo pipefail\n{command}",
            actor_type="OPERATOR",
            actor_name=f"deploy:{target.get('name', 'target')}",
            timeout_sec=timeout,
        )
        result: CommandResult = self.connection.execute(request)
        return CommandOutcome(
            exit_code=result.exit_code if result.exit_code is not None else 0,
            stdout=result.stdout,
            stderr=result.stderr,
        )

    def _require(self, target: dict[str, Any], command: str, timeout: int = 300) -> CommandOutcome:
        outcome = self._exec(target, command, timeout)
        if not outcome.ok:
            raise DeploymentError(
                f"Target command failed in phase for '{target['name']}': {outcome.output[:800]}"
            )
        return outcome

    @staticmethod
    def _root(target: dict[str, Any]) -> str:
        return shlex.quote(str(target["app_root"]))

    def preflight(self, target: dict[str, Any]) -> dict[str, Any]:
        root = self._root(target)
        checks: list[dict[str, Any]] = []
        checks.append(self._check_command(target, "tar", "command -v tar >/dev/null"))
        checks.append(self._check_command(target, "sha256", "command -v sha256sum >/dev/null || command -v shasum >/dev/null"))
        checks.append(self._check_command(target, "base64", "command -v base64 >/dev/null"))
        checks.append(self._check_command(target, "app_root", f"mkdir -p {root} && test -w {root}"))
        disk = self._exec(target, f"df -Pk {root} | awk 'NR==2 {{print $4}}'")
        free_kb = _safe_int(disk.stdout.strip(), 0)
        checks.append(
            {
                "name": "disk_headroom",
                "ok": free_kb <= 0 or free_kb >= 10240,
                "detail": f"{free_kb} KB free",
            }
        )
        supervisor = str(target.get("supervisor") or "systemd")
        service = str(target.get("service_name") or "")
        if service and supervisor == "systemd":
            active = self._exec(target, f"systemctl is-active {shlex.quote(service)} || true")
            checks.append(
                {
                    "name": "supervisor",
                    "ok": active.stdout.strip() in {"active", "reloading", "activating"},
                    "detail": active.stdout.strip() or active.stderr.strip(),
                }
            )
        if target.get("health_url"):
            checks.append({"name": "health_config", "ok": True, "detail": target["health_url"]})
        return {
            "ok": all(check.get("ok") for check in checks),
            "checks": checks,
            "disk_free_kb": free_kb,
            "supervisor": supervisor,
        }

    def _check_command(
        self, target: dict[str, Any], name: str, command: str
    ) -> dict[str, Any]:
        outcome = self._exec(target, command, timeout=60)
        return {"name": name, "ok": outcome.ok, "detail": outcome.output[:300]}

    def ensure_layout(self, target: dict[str, Any]) -> None:
        root = self._root(target)
        releases = shlex.quote(str(target["releases_dir"]))
        shared = shlex.quote(str(target["shared_dir"]))
        self._require(
            target,
            f"mkdir -p {root}/{releases} {root}/{shared}; "
            f"test -d {root}/{releases} && test -d {root}/{shared}",
        )

    def upload(self, local_path: Path, remote_path: str) -> dict[str, Any]:
        result = self.connection.upload(str(local_path), remote_path)
        if not result.success:
            raise DeploymentError(result.error or "Artifact upload failed")
        return result.to_dict()

    def sha256(self, remote_path: str) -> str:
        outcome = self._exec(
            {},
            f"sha256sum {shlex.quote(remote_path)} 2>/dev/null || shasum -a 256 {shlex.quote(remote_path)}",
            timeout=120,
        )
        if not outcome.ok:
            raise DeploymentError(f"Could not checksum remote artifact: {outcome.output[:400]}")
        token = outcome.stdout.strip().split()[0] if outcome.stdout.strip() else ""
        if not re.match(r"^[0-9a-f]{64}$", token):
            raise DeploymentError("The target returned an invalid checksum")
        return token

    def stage(
        self,
        target: dict[str, Any],
        release_id: str,
        archive_path: str,
        manifest: dict[str, Any],
    ) -> None:
        root = self._root(target)
        releases = str(target["releases_dir"]).strip("/")
        release_dir = f"{root}/{shlex.quote(releases)}/{shlex.quote(release_id)}"
        commands = [
            f"mkdir -p {release_dir}",
            f"tar -xzf {shlex.quote(archive_path)} -C {release_dir} --no-same-owner",
        ]
        for link in target.get("shared_paths") or []:
            if not isinstance(link, dict):
                continue
            source = str(link.get("source") or "").strip()
            relative = str(link.get("target") or "").strip()
            if not source or not relative or ".." in PurePosixPath(relative).parts:
                continue
            destination = f"{release_dir}/{shlex.quote(relative)}"
            parent = str(PurePosixPath(relative).parent)
            if parent and parent != ".":
                commands.append(f"mkdir -p {release_dir}/{shlex.quote(parent)}")
            commands.append(f"ln -sfn {root}/{shlex.quote(source)} {destination}")
        commands.append(
            f"test -z \"$(find {release_dir} -type l -exec readlink -f {{}} \\; "
            f"| grep -v '^{target['app_root']}' || true)\""
        )
        self._require(target, "\n".join(commands), timeout=900)
        self._write_file(
            target,
            f"{target['app_root']}/{releases}/{release_id}/RELEASE.json",
            json.dumps(manifest, indent=2, sort_keys=True, default=_json_default),
            mode=0o644,
        )

    def _write_file(
        self,
        target: dict[str, Any],
        remote_path: str,
        content: str,
        *,
        mode: int = 0o600,
    ) -> None:
        encoded = base64.b64encode(content.encode("utf-8")).decode("ascii")
        command = (
            f"mkdir -p {shlex.quote(str(PurePosixPath(remote_path).parent))}; "
            f"printf %s {shlex.quote(encoded)} | base64 -d > {shlex.quote(remote_path)}.tmp.$$; "
            f"chmod {mode:o} {shlex.quote(remote_path)}.tmp.$$; "
            f"mv -f {shlex.quote(remote_path)}.tmp.$$ {shlex.quote(remote_path)}"
        )
        self._require(target, command, timeout=120)

    def read_manifest(self, target: dict[str, Any], release_id: str) -> dict[str, Any]:
        path = f"{target['app_root']}/{target['releases_dir']}/{release_id}/RELEASE.json"
        outcome = self._exec(target, f"cat {shlex.quote(path)}", timeout=60)
        if not outcome.ok:
            raise DeploymentError(f"Could not read RELEASE.json: {outcome.output[:400]}")
        try:
            return json.loads(outcome.stdout)
        except json.JSONDecodeError as exc:
            raise DeploymentError("RELEASE.json on the target is not valid JSON") from exc

    def run_hook(
        self,
        target: dict[str, Any],
        command: str,
        *,
        cwd: str | None = None,
        timeout: int = 600,
    ) -> CommandOutcome:
        prefix = f"cd {shlex.quote(str(cwd))} && " if cwd else ""
        return self._exec(target, f"{prefix}{command}", timeout=timeout)

    def switch(self, target: dict[str, Any], release_id: str) -> None:
        root = self._root(target)
        current = shlex.quote(str(target["current_symlink"]))
        previous = shlex.quote(str(target["previous_symlink"]))
        releases = str(target["releases_dir"]).strip("/")
        target_link = f"{shlex.quote(releases)}/{shlex.quote(release_id)}"
        command = (
            f"mkdir -p {root}; "
            f"if [ -L {root}/{current} ]; then "
            f"ln -sfn \"$(readlink {root}/{current})\" {root}/{previous}; fi; "
            f"ln -sfn {target_link} {root}/{current}.tmp.$$; "
            f"mv -Tf {root}/{current}.tmp.$$ {root}/{current}; "
            f"test \"$(basename \"$(readlink {root}/{current})\")\" = {shlex.quote(release_id)}"
        )
        self._require(target, command, timeout=60)

    def reload(self, target: dict[str, Any]) -> CommandOutcome:
        command = self._reload_command(target)
        if not command:
            return CommandOutcome(0, "No reload command declared")
        return self._exec(target, command, timeout=300)

    @staticmethod
    def _reload_command(target: dict[str, Any]) -> str:
        command = str(target.get("reload_command") or "").strip()
        preset = STACK_PRESETS.get(str(target.get("stack") or "custom"), {})
        if not command:
            command = str(preset.get("reload_command") or "").strip()
        service = shlex.quote(str(target.get("service_name") or target.get("app_name") or "app"))
        command = (
            command.replace("{{service}}", service)
            .replace("{{app_root}}", shlex.quote(str(target.get("app_root") or "")))
            .replace("{{release_id}}", str(target.get("current_release_id") or ""))
        )
        if command and target.get("reload_use_sudo") and not command.lstrip().startswith("sudo "):
            command = f"sudo -n {command}"
        return command

    def health(self, target: dict[str, Any], expected_release: str) -> dict[str, Any]:
        checks: list[dict[str, Any]] = []
        payload: Any = None
        if target.get("health_command"):
            outcome = self._exec(target, str(target["health_command"]), timeout=120)
            checks.append(
                {
                    "name": "health_command",
                    "ok": outcome.ok,
                    "detail": outcome.output[:500],
                }
            )
            with suppress(json.JSONDecodeError):
                payload = json.loads(outcome.stdout)
        url = str(target.get("health_url") or "").strip()
        if not url:
            return {
                "ok": all(check["ok"] for check in checks) if checks else False,
                "checks": checks or [{"name": "health_config", "ok": False, "detail": "No health URL or command configured"}],
                "release_id": None,
                "latency_ms": 0,
            }
        timeout = float(target.get("health_timeout_sec") or 15)
        started = time.perf_counter()
        latency = 0.0
        try:
            response = httpx.get(url, timeout=timeout, follow_redirects=True)
            latency = (time.perf_counter() - started) * 1000
            ok = response.status_code < 400
            try:
                payload = response.json()
            except ValueError:
                payload = None
            checks.append(
                {
                    "name": "http",
                    "ok": ok,
                    "detail": f"{response.status_code} in {latency:.0f} ms",
                }
            )
            max_latency = _safe_int(target.get("health_max_latency_ms"), 3000)
            if ok and max_latency and latency > max_latency:
                checks.append(
                    {
                        "name": "latency",
                        "ok": False,
                        "detail": f"{latency:.0f} ms exceeds {max_latency} ms",
                    }
                )
            for route in target.get("critical_routes") or []:
                try:
                    route_response = httpx.get(
                        str(route) if str(route).startswith("http") else url.rstrip("/") + "/" + str(route).lstrip("/"),
                        timeout=timeout,
                        follow_redirects=True,
                    )
                    checks.append(
                        {
                            "name": f"route:{route}",
                            "ok": route_response.status_code < 400,
                            "detail": str(route_response.status_code),
                        }
                    )
                except Exception as exc:  # pragma: no cover - network dependent
                    checks.append({"name": f"route:{route}", "ok": False, "detail": str(exc)[:300]})
        except Exception as exc:
            latency = (time.perf_counter() - started) * 1000
            checks.append({"name": "http", "ok": False, "detail": str(exc)[:500]})
        reported = _dot_get(payload, str(target.get("health_release_field") or "release_id"))
        if reported is not None:
            checks.append(
                {
                    "name": "release_identity",
                    "ok": str(reported) == str(expected_release),
                    "detail": f"reported {reported}, expected {expected_release}",
                }
            )
        return {
            "ok": bool(checks) and all(check["ok"] for check in checks),
            "checks": checks,
            "release_id": reported,
            "latency_ms": round(latency, 2),
        }

    def prune(self, target: dict[str, Any], keep: list[str]) -> list[str]:
        root = self._root(target)
        releases = str(target["releases_dir"]).strip("/")
        outcome = self._exec(
            target,
            f"find {root}/{shlex.quote(releases)} -mindepth 1 -maxdepth 1 -type d -printf '%f\\n'",
            timeout=120,
        )
        if not outcome.ok:
            return []
        keep_set = set(keep)
        removed: list[str] = []
        for name in outcome.stdout.splitlines():
            name = name.strip()
            if not name or name in keep_set or not RELEASE_ID_RE.match(name):
                continue
            result = self._exec(
                target,
                f"rm -rf {root}/{shlex.quote(releases)}/{shlex.quote(name)}",
                timeout=120,
            )
            if result.ok:
                removed.append(name)
        return removed

    def observe(self, target: dict[str, Any]) -> dict[str, Any]:
        root = self._root(target)
        releases = str(target["releases_dir"]).strip("/")
        current = shlex.quote(str(target["current_symlink"]))
        shared = shlex.quote(str(target["shared_dir"]))
        command = (
            f"echo CURRENT=$(readlink {root}/{current} 2>/dev/null || true); "
            f"echo RELEASES_BEGIN; "
            f"ls -1 {root}/{shlex.quote(releases)} 2>/dev/null || true; "
            f"echo RELEASES_END; "
            f"echo SERVICE=$(systemctl is-active {shlex.quote(str(target.get('service_name') or 'unknown'))} 2>/dev/null || true); "
            f"echo ENVMODE=$(stat -c %a {root}/{shared}/.env 2>/dev/null || echo missing); "
            f"echo DISK=$(df -Pk {root} 2>/dev/null | awk 'NR==2 {{print $4}}')"
        )
        outcome = self._exec(target, command, timeout=120)
        parsed: dict[str, Any] = {
            "current": None,
            "releases": [],
            "service": None,
            "env_mode": None,
            "disk_free_kb": 0,
            "ok": outcome.ok,
        }
        section = None
        for line in outcome.stdout.splitlines():
            line = line.strip()
            if line == "RELEASES_BEGIN":
                section = "releases"
                continue
            if line == "RELEASES_END":
                section = None
                continue
            if section == "releases":
                if line:
                    parsed["releases"].append(line)
                continue
            if "=" in line:
                key, value = line.split("=", 1)
                if key == "CURRENT":
                    parsed["current"] = value
                elif key == "SERVICE":
                    parsed["service"] = value
                elif key == "ENVMODE":
                    parsed["env_mode"] = value
                elif key == "DISK":
                    parsed["disk_free_kb"] = _safe_int(value, 0)
        return parsed

    def rotate_env(
        self, target: dict[str, Any], updates: dict[str, str]
    ) -> dict[str, Any]:
        env_path = f"{target['app_root']}/{target['env_file']}"
        current = self._exec(target, f"cat {shlex.quote(env_path)} 2>/dev/null || true", timeout=60)
        previous = _parse_env(current.stdout)
        merged = {**previous, **{str(key): str(value) for key, value in updates.items()}}
        content = _dump_env(merged, current.stdout)
        self._write_file(target, env_path, content, mode=0o600)
        return {
            "path": env_path,
            "rotated_keys": sorted(updates),
            "keys": sorted(merged),
            "mode": "600",
        }


@dataclass(slots=True)
class PackageResult:
    release_id: str
    artifact_id: str
    artifact_path: Path
    sha256: str
    size_bytes: int
    manifest: dict[str, Any]
    files: dict[str, dict[str, Any]]
    migrations: list[dict[str, Any]]
    env_keys: list[str]
    dependencies: list[str]
    dependency_fingerprint: str | None
    cache_hit: bool


class DeploymentService:
    def __init__(
        self,
        *,
        profiles: Any,
        published: PublishedService,
        runtime: Any,
        uploads: UploadService,
        broker: EventBroker,
        audit: AuditService,
        settings: SettingsService,
        data_root: Path,
        box: Any | None = None,
        observability: Any | None = None,
        agent_factory: Callable[[dict[str, Any], Any], DeploymentAgent] | None = None,
    ) -> None:
        self.profiles = profiles
        self.published = published
        self.runtime = runtime
        self.uploads = uploads
        self.broker = broker
        self.audit = audit
        self.settings = settings
        self.data_root = data_root
        self.box = box
        self.observability = observability
        configured_build_root = str(settings.get("deployment_build_root", "") or "").strip()
        self.build_root = (
            Path(configured_build_root).expanduser().resolve()
            if configured_build_root
            else data_root / "builds"
        )
        self.build_root.mkdir(parents=True, exist_ok=True)
        self._agent_factory = agent_factory or (
            lambda _target, connection: SSHDeploymentAgent(connection=connection)
        )
        self.connection_factory = self._open_connection
        self._threads: set[threading.Thread] = set()
        self._thread_lock = threading.Lock()
        self._run_locks: dict[str, str] = {}
        self._run_locks_lock = threading.Lock()
        self.signing_key = self._load_signing_key(data_root)

    @staticmethod
    def _load_signing_key(data_root: Path) -> bytes:
        path = data_root / "secret.key"
        try:
            raw = path.read_bytes().strip()
        except OSError:
            raw = b""
        if not raw:
            raw = secrets.token_bytes(32)
            with suppress(OSError):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(raw)
        return hashlib.sha256(b"servermind-deployment:" + raw).digest()

    # ------------------------------------------------------------------
    # Serialization helpers
    # ------------------------------------------------------------------
    def _sign(self, digest_hex: str) -> str:
        return hmac.new(self.signing_key, digest_hex.encode("ascii"), hashlib.sha256).hexdigest()

    def _target_public(self, row: DeploymentTarget) -> dict[str, Any]:
        return {
            "id": row.id,
            "name": row.name,
            "app_name": row.app_name,
            "description": row.description,
            "profile_id": row.profile_id,
            "published_server_id": row.published_server_id,
            "environment": row.environment,
            "stack": row.stack,
            "app_root": row.app_root,
            "releases_dir": row.releases_dir,
            "shared_dir": row.shared_dir,
            "current_symlink": row.current_symlink,
            "previous_symlink": row.previous_symlink,
            "shared_paths": row.shared_paths or [],
            "supervisor": row.supervisor,
            "service_name": row.service_name,
            "reload_command": row.reload_command,
            "reload_use_sudo": row.reload_use_sudo,
            "health_url": row.health_url,
            "health_command": row.health_command,
            "health_release_field": row.health_release_field,
            "health_timeout_sec": row.health_timeout_sec,
            "health_retries": row.health_retries,
            "health_interval_sec": row.health_interval_sec,
            "health_max_latency_ms": row.health_max_latency_ms,
            "critical_routes": row.critical_routes or [],
            "smoke_checks": row.smoke_checks or [],
            "retention_count": row.retention_count,
            "retention_days": row.retention_days,
            "strategy": row.strategy,
            "default_channel": row.default_channel,
            "requires_approval": row.requires_approval,
            "two_person": row.two_person,
            "allow_agent_deploy": row.allow_agent_deploy,
            "agent_grants": row.agent_grants or [],
            "frozen": row.frozen,
            "freeze_until": _iso(row.freeze_until),
            "freeze_reason": row.freeze_reason,
            "pinned_release_id": row.pinned_release_id,
            "build_command": row.build_command,
            "build_output_dir": row.build_output_dir,
            "dependency_command": row.dependency_command,
            "migration_command": row.migration_command,
            "backup_command": row.backup_command,
            "quality_gate_command": row.quality_gate_command,
            "env_file": row.env_file,
            "env_keys": row.env_keys or [],
            "dependency_files": row.dependency_files or [],
            "include_patterns": row.include_patterns or [],
            "exclude_patterns": row.exclude_patterns or [],
            "secret_patterns": row.secret_patterns or [],
            "notify_channels": row.notify_channels or [],
            "current_release_id": row.current_release_id,
            "previous_release_id": row.previous_release_id,
            "last_deployed_at": _iso(row.last_deployed_at),
            "drift_status": row.drift_status,
            "drift_details": row.drift_details or {},
            "last_drift_check_at": _iso(row.last_drift_check_at),
            "archived": row.archived,
            "meta": row.meta or {},
            "created_at": _iso(row.created_at),
            "updated_at": _iso(row.updated_at),
        }

    def _channel_public(self, row: DeploymentChannel) -> dict[str, Any]:
        return {
            "id": row.id,
            "target_id": row.target_id,
            "name": row.name,
            "tenant": row.tenant,
            "description": row.description,
            "release_id": row.release_id,
            "pinned_release_id": row.pinned_release_id,
            "app_root": row.app_root,
            "frozen": row.frozen,
            "freeze_until": _iso(row.freeze_until),
            "freeze_reason": row.freeze_reason,
            "enabled": row.enabled,
            "created_at": _iso(row.created_at),
            "updated_at": _iso(row.updated_at),
        }

    def _release_public(self, row: DeploymentRelease, *, detail: bool = False) -> dict[str, Any]:
        data = {
            "id": row.id,
            "release_id": row.release_id,
            "target_id": row.target_id,
            "app_name": row.app_name,
            "channel": row.channel,
            "artifact_id": row.artifact_id,
            "artifact_sha256": row.artifact_sha256,
            "artifact_bytes": row.artifact_bytes,
            "artifact_signature": row.artifact_signature,
            "signature_algorithm": row.signature_algorithm,
            "commit_sha": row.commit_sha,
            "branch": row.branch,
            "built_at": _iso(row.built_at),
            "built_by": row.built_by,
            "runtime": row.runtime,
            "dependency_fingerprint": row.dependency_fingerprint,
            "file_count": row.file_count,
            "migrations": row.migrations or [],
            "env_keys": row.env_keys or [],
            "dependencies": row.dependencies or [],
            "status": row.status,
            "workflow_execution_id": row.workflow_execution_id,
            "notes": row.notes,
            "release_notes": row.release_notes,
            "previous_release_id": row.previous_release_id,
            "cache_hit": row.cache_hit,
            "source_dir": row.source_dir,
            "meta": row.meta or {},
            "created_at": _iso(row.created_at),
        }
        if detail:
            data["manifest"] = row.manifest or {}
        return data

    def _step_public(self, row: DeploymentStep) -> dict[str, Any]:
        return {
            "id": row.id,
            "run_id": row.run_id,
            "phase": row.phase,
            "label": row.label,
            "status": row.status,
            "order_index": row.order_index,
            "started_at": _iso(row.started_at),
            "completed_at": _iso(row.completed_at),
            "duration_ms": row.duration_ms,
            "output": row.output,
            "error": row.error,
            "detail": row.detail or {},
        }

    def _run_public(self, row: DeploymentRun, steps: list[DeploymentStep] | None = None) -> dict[str, Any]:
        data = {
            "id": row.id,
            "target_id": row.target_id,
            "release_id": row.release_id,
            "channel_id": row.channel_id,
            "channel": row.channel,
            "phase": row.phase,
            "status": row.status,
            "outcome": row.outcome,
            "trigger": row.trigger,
            "actor_type": row.actor_type,
            "actor_name": row.actor_name,
            "agent_id": row.agent_id,
            "correlation_id": row.correlation_id,
            "strategy": row.strategy,
            "canary": row.canary,
            "dry_run": row.dry_run,
            "approval_id": row.approval_id,
            "rollout_id": row.rollout_id,
            "parent_run_id": row.parent_run_id,
            "rollback_of": row.rollback_of,
            "rollback_release_id": row.rollback_release_id,
            "started_at": _iso(row.started_at),
            "completed_at": _iso(row.completed_at),
            "duration_ms": row.duration_ms,
            "health": row.health or {},
            "diff": row.diff or {},
            "migration_plan": row.migration_plan or {},
            "preflight": row.preflight or {},
            "parity": row.parity or {},
            "cache_hit": row.cache_hit,
            "cancel_requested": row.cancel_requested,
            "cancellable": row.cancellable,
            "error": row.error,
            "notes": row.notes,
            "meta": row.meta or {},
            "created_at": _iso(row.created_at),
        }
        if steps is not None:
            data["steps"] = [self._step_public(step) for step in steps]
        return data

    def _approval_public(self, row: DeploymentApproval, target_name: str | None = None) -> dict[str, Any]:
        return {
            "id": row.id,
            "target_id": row.target_id,
            "target_name": target_name,
            "release_id": row.release_id,
            "run_id": row.run_id,
            "channel": row.channel,
            "status": row.status,
            "requested_by": row.requested_by,
            "actor_type": row.actor_type,
            "reason": row.reason,
            "required_approvals": row.required_approvals,
            "approvals": row.approvals or [],
            "diff": row.diff or {},
            "health_plan": row.health_plan or {},
            "expires_at": _iso(row.expires_at),
            "decided_at": _iso(row.decided_at),
            "decision_note": row.decision_note,
            "created_at": _iso(row.created_at),
        }

    def _lock_public(self, row: DeploymentLock) -> dict[str, Any]:
        return {
            "id": row.id,
            "target_id": row.target_id,
            "run_id": row.run_id,
            "owner": row.owner,
            "reason": row.reason,
            "status": row.status,
            "acquired_at": _iso(row.acquired_at),
            "heartbeat_at": _iso(row.heartbeat_at),
            "expires_at": _iso(row.expires_at),
            "released_at": _iso(row.released_at),
            "released_by": row.released_by,
            "note": row.note,
        }

    def _schedule_public(self, row: DeploymentSchedule) -> dict[str, Any]:
        return {
            "id": row.id,
            "name": row.name,
            "target_id": row.target_id,
            "channel": row.channel,
            "kind": row.kind,
            "cron": row.cron,
            "timezone": row.timezone,
            "days": row.days or [],
            "window_start": row.window_start,
            "window_end": row.window_end,
            "at": _iso(row.at),
            "release_mode": row.release_mode,
            "release_id": row.release_id,
            "enabled": row.enabled,
            "next_run_at": _iso(row.next_run_at),
            "last_run_at": _iso(row.last_run_at),
            "last_run_id": row.last_run_id,
            "created_by": row.created_by,
            "meta": row.meta or {},
            "created_at": _iso(row.created_at),
        }

    def _rollout_public(self, row: DeploymentRollout) -> dict[str, Any]:
        return {
            "id": row.id,
            "name": row.name,
            "release_id": row.release_id,
            "target_ids": row.target_ids or [],
            "strategy": row.strategy,
            "max_parallel": row.max_parallel,
            "halt_on_failure": row.halt_on_failure,
            "canary_target_id": row.canary_target_id,
            "channel": row.channel,
            "status": row.status,
            "started_at": _iso(row.started_at),
            "completed_at": _iso(row.completed_at),
            "summary": row.summary or {},
            "child_run_ids": row.child_run_ids or [],
            "created_by": row.created_by,
            "meta": row.meta or {},
            "created_at": _iso(row.created_at),
        }

    def _webhook_public(self, row: DeploymentWebhook) -> dict[str, Any]:
        return {
            "id": row.id,
            "name": row.name,
            "target_id": row.target_id,
            "channel": row.channel,
            "enabled": row.enabled,
            "last_received_at": _iso(row.last_received_at),
            "last_run_id": row.last_run_id,
            "created_by": row.created_by,
            "created_at": _iso(row.created_at),
        }

    # ------------------------------------------------------------------
    # Events and audit
    # ------------------------------------------------------------------
    def _publish(self, action: str, **extra: Any) -> None:
        self.broker.publish(EVENT["DEPLOYMENT"], {"action": action, **extra})

    def _emit(
        self,
        *,
        action: str,
        message: str,
        run: dict[str, Any] | None = None,
        actor_type: str = "OPERATOR",
        actor_name: str | None = "operator",
        level: str = "INFO",
        target_id: str | None = None,
        release_id: str | None = None,
        payload: dict[str, Any] | None = None,
    ) -> None:
        self.audit.emit(
            category="DEPLOYMENT",
            level=level,
            action=action,
            message=message,
            actor_type=actor_type,
            actor_name=actor_name or "operator",
            correlation_id=(run or {}).get("correlation_id"),
            payload={
                "target_id": target_id or (run or {}).get("target_id"),
                "deployment_run_id": (run or {}).get("id"),
                "release_id": release_id or (run or {}).get("release_id"),
                **(payload or {}),
            },
        )

    # ------------------------------------------------------------------
    # Targets
    # ------------------------------------------------------------------
    @staticmethod
    def presets() -> list[dict[str, Any]]:
        return [
            {"key": key, **value, "name": value.get("label", key)}
            for key, value in STACK_PRESETS.items()
        ]

    def list_targets(
        self, *, include_archived: bool = False, environment: str | None = None
    ) -> list[dict[str, Any]]:
        with session_scope() as db:
            query = db.query(DeploymentTarget)
            if not include_archived:
                query = query.filter(DeploymentTarget.archived.is_(False))
            if environment:
                query = query.filter(DeploymentTarget.environment == environment)
            return [
                self._target_public(row)
                for row in query.order_by(DeploymentTarget.name.asc()).all()
            ]

    def get_target(self, target_id: str) -> dict[str, Any]:
        with session_scope() as db:
            row = self._target_row(db, target_id)
            return self._target_public(row)

    def _target_row(self, db: Any, target_id: str) -> DeploymentTarget:
        row = db.get(DeploymentTarget, target_id)
        if row is None:
            row = (
                db.query(DeploymentTarget)
                .filter(DeploymentTarget.name == target_id)
                .first()
            )
        if row is None:
            raise DeploymentTargetNotFoundError(
                f"Deployment target not found: {target_id}",
                details={"target": target_id},
            )
        return row

    def create_target(self, data: dict[str, Any], *, actor: str = "operator") -> dict[str, Any]:
        name = str(data.get("name") or "").strip()
        app_name = str(data.get("app_name") or name).strip()
        if not SAFE_NAME_RE.match(name):
            raise ValidationError("name must be 1-120 safe characters")
        if not app_name:
            raise ValidationError("app_name is required")
        profile_id = str(data.get("profile_id") or "").strip()
        stack = str(data.get("stack") or "custom").strip().lower()
        preset = STACK_PRESETS.get(stack, STACK_PRESETS["custom"])
        merged = {**{key: value for key, value in preset.items() if key != "label"}, **data}
        with session_scope() as db:
            if db.query(DeploymentTarget).filter(DeploymentTarget.name == name).count():
                raise DeploymentTargetConflictError(f"A deployment target named '{name}' already exists")
            profile = db.get(ServerProfile, profile_id)
            if profile is None:
                raise NotFoundError("Server profile not found", details={"profile_id": profile_id})
            row = DeploymentTarget(
                name=name,
                app_name=app_name,
                description=data.get("description"),
                profile_id=profile_id,
                published_server_id=data.get("published_server_id"),
                environment=str(data.get("environment") or profile.environment or "staging"),
                stack=stack,
                app_root=_validate_app_root(str(merged.get("app_root") or "/var/www/app")),
                releases_dir=str(data.get("releases_dir") or "releases").strip("/"),
                shared_dir=str(data.get("shared_dir") or "shared").strip("/"),
                current_symlink=str(data.get("current_symlink") or "current"),
                previous_symlink=str(data.get("previous_symlink") or "previous"),
                shared_paths=list(data.get("shared_paths") or merged.get("shared_paths") or []),
                supervisor=str(data.get("supervisor") or merged.get("supervisor") or "systemd"),
                service_name=data.get("service_name") or app_name,
                reload_command=data.get("reload_command") or merged.get("reload_command"),
                reload_use_sudo=bool(data.get("reload_use_sudo", False)),
                health_url=data.get("health_url") or merged.get("health_url"),
                health_command=data.get("health_command"),
                health_release_field=str(data.get("health_release_field") or "release_id"),
                health_timeout_sec=_safe_int(data.get("health_timeout_sec"), 15),
                health_retries=_safe_int(data.get("health_retries"), 6),
                health_interval_sec=_safe_int(data.get("health_interval_sec"), 5),
                health_max_latency_ms=_safe_int(data.get("health_max_latency_ms"), 3000),
                critical_routes=list(
                    data["critical_routes"]
                    if "critical_routes" in data
                    else merged.get("critical_routes") or []
                ),
                smoke_checks=list(
                    data["smoke_checks"]
                    if "smoke_checks" in data
                    else merged.get("smoke_checks") or []
                ),
                retention_count=max(1, _safe_int(data.get("retention_count"), int(self.settings.get("deployment_default_retention", 5)))),
                retention_days=max(0, _safe_int(data.get("retention_days"), 0)),
                strategy=str(data.get("strategy") or "symlink"),
                default_channel=str(data.get("default_channel") or "stable"),
                requires_approval=bool(data.get("requires_approval", False)),
                two_person=bool(data.get("two_person", False)),
                allow_agent_deploy=bool(
                    data.get(
                        "allow_agent_deploy",
                        self.settings.get("deployment_agent_execute_default", False),
                    )
                ),
                agent_grants=list(data.get("agent_grants") or []),
                build_command=data.get("build_command") or merged.get("build_command"),
                build_output_dir=data.get("build_output_dir") or merged.get("build_output_dir"),
                dependency_command=data.get("dependency_command"),
                migration_command=data.get("migration_command") or merged.get("migration_command"),
                backup_command=data.get("backup_command"),
                quality_gate_command=data.get("quality_gate_command"),
                env_file=str(data.get("env_file") or "shared/.env"),
                env_keys=list(data.get("env_keys") or []),
                dependency_files=list(data.get("dependency_files") or merged.get("dependency_files") or []),
                include_patterns=list(data.get("include_patterns") or merged.get("include_patterns") or []),
                exclude_patterns=list(data.get("exclude_patterns") or merged.get("exclude_patterns") or []),
                secret_patterns=list(data.get("secret_patterns") or []),
                notify_channels=list(data.get("notify_channels") or []),
                meta=dict(data.get("meta") or {}),
            )
            db.add(row)
            db.flush()
            channel = DeploymentChannel(
                target_id=row.id,
                name=row.default_channel,
                description="Default release channel",
            )
            db.add(channel)
            db.flush()
            public = self._target_public(row)
        self._emit(
            action="deployment.target.created",
            message=f"Created deployment target '{name}'",
            target_id=public["id"],
            actor_name=actor,
            payload={"stack": stack, "environment": public["environment"]},
        )
        self._publish("target.created", target=public)
        return public

    def update_target(
        self, target_id: str, data: dict[str, Any], *, actor: str = "operator"
    ) -> dict[str, Any]:
        immutable = {
            "id",
            "current_release_id",
            "previous_release_id",
            "last_deployed_at",
            "drift_status",
            "drift_details",
            "created_at",
            "updated_at",
        }
        with session_scope() as db:
            row = self._target_row(db, target_id)
            for key, value in data.items():
                if key in immutable or not hasattr(row, key):
                    continue
                if key == "app_root":
                    value = _validate_app_root(str(value))
                if key in {"releases_dir", "shared_dir"}:
                    value = str(value or "").strip("/")
                if key == "name":
                    name = str(value or "").strip()
                    if not SAFE_NAME_RE.match(name):
                        raise ValidationError("name must be 1-120 safe characters")
                    conflict = (
                        db.query(DeploymentTarget)
                        .filter(DeploymentTarget.name == name, DeploymentTarget.id != row.id)
                        .count()
                    )
                    if conflict:
                        raise DeploymentTargetConflictError(f"A deployment target named '{name}' already exists")
                    value = name
                if key in {
                    "shared_paths",
                    "critical_routes",
                    "smoke_checks",
                    "agent_grants",
                    "env_keys",
                    "dependency_files",
                    "include_patterns",
                    "exclude_patterns",
                    "secret_patterns",
                    "notify_channels",
                } and not isinstance(value, list):
                    raise ValidationError(f"{key} must be a list")
                if key in {"requires_approval", "two_person", "allow_agent_deploy", "reload_use_sudo"}:
                    value = bool(value)
                if key in {"health_timeout_sec", "health_retries", "health_interval_sec", "health_max_latency_ms", "retention_count", "retention_days"}:
                    value = _safe_int(value, getattr(row, key))
                setattr(row, key, value)
            db.flush()
            public = self._target_public(row)
        self._emit(
            action="deployment.target.updated",
            message=f"Updated deployment target '{public['name']}'",
            target_id=public["id"],
            actor_name=actor,
            payload={"fields": sorted(data)},
        )
        self._publish("target.updated", target=public)
        return public

    def archive_target(
        self, target_id: str, *, actor: str = "operator", confirm: bool = False
    ) -> dict[str, Any]:
        if not confirm:
            raise ValidationError("Archive requires explicit confirmation")
        with session_scope() as db:
            row = self._target_row(db, target_id)
            active = (
                db.query(DeploymentRun)
                .filter(
                    DeploymentRun.target_id == row.id,
                    DeploymentRun.status.in_(["RUNNING", "ROLLING_BACK", "PENDING"]),
                )
                .count()
            )
            if active:
                raise ConflictError("Cannot archive a target with an active deployment")
            row.archived = True
            db.flush()
            public = self._target_public(row)
        self._emit(
            action="deployment.target.archived",
            message=f"Archived deployment target '{public['name']}'",
            target_id=public["id"],
            actor_name=actor,
            payload={"release_history_retained": True},
        )
        self._publish("target.archived", target=public)
        return public

    @contextmanager
    def _transport(self, target: dict[str, Any]) -> Iterator[DeploymentAgent]:
        connection, ephemeral = self.connection_factory(target)
        try:
            yield self._agent_factory(target, connection)
        finally:
            if ephemeral and connection is not None:
                with suppress(Exception):
                    self.runtime.disconnect(connection.id, remove=True)

    def _open_connection(self, target: dict[str, Any]) -> tuple[Any, bool]:
        published_id = target.get("published_server_id")
        if published_id:
            server = self.published.get(str(published_id))
            connection = self.runtime.require(server["connection_id"])
            self._wait_connected(connection)
            return connection, False
        profile = self.profiles.resolve_connection_profile(str(target["profile_id"]))
        connection = self.runtime.create(profile, kind="deployment", auto_start=True)
        self._wait_connected(connection)
        return connection, True

    @staticmethod
    def _wait_connected(connection: Any, timeout: float = 30.0) -> None:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            state = getattr(connection, "state", "CONNECTED")
            if state == "CONNECTED":
                return
            if state == "FAULT":
                raise DeploymentError(
                    f"Target connection failed: {getattr(connection, 'error', 'unknown error')}"
                )
            time.sleep(0.1)
        raise DeploymentError("Timed out waiting for the target SSH connection")

    def test_target(self, target_id: str) -> dict[str, Any]:
        target = self.get_target(target_id)
        with self._transport(target) as agent:
            agent.ensure_layout(target)
            result = agent.preflight(target)
        passed = bool(result.get("ok"))
        with session_scope() as db:
            row = self._target_row(db, target_id)
            row.drift_status = "in_sync" if passed else "unreachable"
            row.drift_details = {"preflight": result}
            row.last_drift_check_at = utcnow()
        self._emit(
            action="deployment.target.tested",
            message=f"Tested deployment target '{target['name']}': {'ok' if passed else 'failed'}",
            target_id=target["id"],
            level="INFO" if passed else "ERROR",
            payload={"checks": result.get("checks")},
        )
        return result

    def set_freeze(
        self,
        target_id: str,
        *,
        frozen: bool,
        until: datetime | None = None,
        reason: str | None = None,
        channel: str | None = None,
        actor: str = "operator",
    ) -> dict[str, Any]:
        with session_scope() as db:
            target = self._target_row(db, target_id)
            if channel:
                row = (
                    db.query(DeploymentChannel)
                    .filter(
                        DeploymentChannel.target_id == target.id,
                        DeploymentChannel.name == channel,
                    )
                    .first()
                )
                if row is None:
                    raise NotFoundError(f"Channel not found: {channel}")
                row.frozen = frozen
                row.freeze_until = until
                row.freeze_reason = reason
                public = self._channel_public(row)
                label = f"{target.name}/{channel}"
            else:
                target.frozen = frozen
                target.freeze_until = until
                target.freeze_reason = reason
                public = self._target_public(target)
                label = target.name
        self._emit(
            action="deployment.freeze.updated",
            message=f"{'Froze' if frozen else 'Unfroze'} {label}",
            target_id=target_id,
            actor_name=actor,
            payload={"frozen": frozen, "until": _iso(until), "reason": reason, "channel": channel},
        )
        self._publish("freeze.updated", target_id=target_id, channel=channel, frozen=frozen)
        return public

    def pin_release(
        self,
        target_id: str,
        *,
        release_id: str | None,
        channel: str | None = None,
        actor: str = "operator",
    ) -> dict[str, Any]:
        with session_scope() as db:
            target = self._target_row(db, target_id)
            if release_id:
                self._release_row(db, release_id)
            if channel:
                row = (
                    db.query(DeploymentChannel)
                    .filter(
                        DeploymentChannel.target_id == target.id,
                        DeploymentChannel.name == channel,
                    )
                    .first()
                )
                if row is None:
                    raise NotFoundError(f"Channel not found: {channel}")
                row.pinned_release_id = release_id
                public = self._channel_public(row)
            else:
                target.pinned_release_id = release_id
                public = self._target_public(target)
        self._emit(
            action="deployment.pin.updated",
            message=f"{'Pinned' if release_id else 'Unpinned'} {target_id} to {release_id or 'latest'}",
            target_id=target_id,
            release_id=release_id,
            actor_name=actor,
            payload={"channel": channel},
        )
        self._publish("pin.updated", target_id=target_id, release_id=release_id, channel=channel)
        return public

    def reload_target(self, target_id: str) -> dict[str, Any]:
        target = self.get_target(target_id)
        with self._transport(target) as agent:
            outcome = agent.reload(target)
        return {
            "target_id": target["id"],
            "ok": outcome.ok,
            "output": outcome.output[:20_000],
            "exit_code": outcome.exit_code,
        }

    def health_target(
        self, target_id: str, *, release_id: str | None = None
    ) -> dict[str, Any]:
        target = self.get_target(target_id)
        expected = release_id or target.get("current_release_id") or ""
        with self._transport(target) as agent:
            health = agent.health(target, str(expected))
        return {"target_id": target["id"], "release_id": expected, **health}

    def stage_release_only(
        self, target_id: str, release_id: str, *, actor: str = "operator"
    ) -> dict[str, Any]:
        target = self.get_target(target_id)
        release = self.get_release(release_id)
        lock_id = self._acquire_lock(target["id"], owner=actor, reason="stage only")
        try:
            if not release.get("artifact_id"):
                raise DeploymentError("Release has no stored artifact")
            _row, artifact_path = self.uploads.get_artifact(str(release["artifact_id"]))
            staging_path = f"/tmp/{release['release_id']}.tar.gz"
            with self._transport(target) as agent:
                agent.ensure_layout(target)
                preflight = agent.preflight(target)
                if not preflight.get("ok"):
                    raise DeploymentError(
                        "Preflight failed", details={"checks": preflight.get("checks")}
                    )
                uploaded = agent.upload(artifact_path, staging_path)
                remote_sha = agent.sha256(staging_path)
                if remote_sha != release["artifact_sha256"]:
                    raise ReleaseIntegrityError("Staged artifact checksum mismatch")
                agent.stage(
                    target,
                    release["release_id"],
                    staging_path,
                    release.get("manifest") or {},
                )
            return {
                "target_id": target["id"],
                "release_id": release["release_id"],
                "staging_path": staging_path,
                "bytes": uploaded.get("bytes_transferred", 0),
                "sha256": remote_sha,
                "preflight": preflight,
            }
        finally:
            self._release_lock(lock_id)

    def switch_only(
        self, target_id: str, release_id: str, *, actor: str = "operator"
    ) -> dict[str, Any]:
        target = self.get_target(target_id)
        release = self.get_release(release_id)
        lock_id = self._acquire_lock(target["id"], owner=actor, reason="switch only")
        try:
            with self._transport(target) as agent:
                agent.switch(target, release["release_id"])
            with session_scope() as db:
                row = self._target_row(db, target["id"])
                row.previous_release_id = row.current_release_id
                row.current_release_id = release["release_id"]
                db.flush()
            return {
                "target_id": target["id"],
                "release_id": release["release_id"],
                "current": release["release_id"],
            }
        finally:
            self._release_lock(lock_id)

    def check_drift(self, target_id: str) -> dict[str, Any]:
        target = self.get_target(target_id)
        try:
            with self._transport(target) as agent:
                observed = agent.observe(target)
        except Exception as exc:
            with session_scope() as db:
                row = self._target_row(db, target_id)
                row.drift_status = "unreachable"
                row.drift_details = {"error": str(exc)[:1000]}
                row.last_drift_check_at = utcnow()
            return {
                "target_id": target_id,
                "status": "unreachable",
                "drift": True,
                "details": {"error": str(exc)[:1000]},
            }
        current_path = str(observed.get("current") or "")
        observed_release = PurePosixPath(current_path).name if current_path else None
        details: dict[str, Any] = {
            "observed_release": observed_release,
            "declared_release": target.get("current_release_id"),
            "releases": observed.get("releases", []),
            "service": observed.get("service"),
            "env_mode": observed.get("env_mode"),
            "disk_free_kb": observed.get("disk_free_kb"),
        }
        drift = False
        if target.get("current_release_id") and observed_release != target["current_release_id"]:
            drift = True
        if str(observed.get("env_mode") or "") not in {"600", "missing"}:
            details["env_mode_warning"] = "shared env file is not mode 600"
        if not observed.get("releases"):
            details["releases_warning"] = "no releases found on the target"
        status = "drift" if drift else "in_sync"
        with session_scope() as db:
            row = self._target_row(db, target_id)
            row.drift_status = status
            row.drift_details = details
            row.last_drift_check_at = utcnow()
        self._emit(
            action="deployment.drift.checked",
            message=f"Drift check for '{target['name']}': {status}",
            target_id=target_id,
            level="WARNING" if drift else "INFO",
            payload=details,
        )
        return {"target_id": target_id, "status": status, "drift": drift, "details": details}

    # ------------------------------------------------------------------
    # Channels
    # ------------------------------------------------------------------
    def list_channels(self, target_id: str) -> list[dict[str, Any]]:
        with session_scope() as db:
            target = self._target_row(db, target_id)
            rows = (
                db.query(DeploymentChannel)
                .filter(DeploymentChannel.target_id == target.id)
                .order_by(DeploymentChannel.name.asc())
                .all()
            )
            return [self._channel_public(row) for row in rows]

    def create_channel(
        self, target_id: str, data: dict[str, Any], *, actor: str = "operator"
    ) -> dict[str, Any]:
        name = str(data.get("name") or "").strip().lower()
        if not SAFE_NAME_RE.match(name):
            raise ValidationError("channel name must be 1-120 safe characters")
        with session_scope() as db:
            target = self._target_row(db, target_id)
            if (
                db.query(DeploymentChannel)
                .filter(
                    DeploymentChannel.target_id == target.id,
                    DeploymentChannel.name == name,
                )
                .count()
            ):
                raise DeploymentTargetConflictError(f"Channel '{name}' already exists")
            row = DeploymentChannel(
                target_id=target.id,
                name=name,
                tenant=str(data.get("tenant") or "") or None,
                description=data.get("description"),
                app_root=_validate_app_root(data["app_root"]) if data.get("app_root") else None,
                release_id=data.get("release_id"),
                pinned_release_id=data.get("pinned_release_id"),
                enabled=bool(data.get("enabled", True)),
            )
            db.add(row)
            db.flush()
            public = self._channel_public(row)
        self._emit(
            action="deployment.channel.created",
            message=f"Created channel '{name}' on '{target.name}'",
            target_id=target_id,
            actor_name=actor,
            payload={"tenant": public["tenant"]},
        )
        self._publish("channel.created", target_id=target_id, channel=public)
        return public

    def update_channel(
        self, target_id: str, channel_id: str, data: dict[str, Any], *, actor: str = "operator"
    ) -> dict[str, Any]:
        with session_scope() as db:
            target = self._target_row(db, target_id)
            row = (
                db.query(DeploymentChannel)
                .filter(
                    DeploymentChannel.id == channel_id,
                    DeploymentChannel.target_id == target.id,
                )
                .first()
            )
            if row is None:
                raise NotFoundError(f"Channel not found: {channel_id}")
            for key in ("description", "tenant", "release_id", "pinned_release_id", "enabled"):
                if key in data:
                    setattr(row, key, data[key])
            if data.get("app_root"):
                row.app_root = _validate_app_root(str(data["app_root"]))
            db.flush()
            public = self._channel_public(row)
        self._emit(
            action="deployment.channel.updated",
            message=f"Updated channel '{public['name']}'",
            target_id=target_id,
            actor_name=actor,
        )
        self._publish("channel.updated", target_id=target_id, channel=public)
        return public

    def delete_channel(self, target_id: str, channel_id: str, *, actor: str = "operator") -> None:
        with session_scope() as db:
            target = self._target_row(db, target_id)
            row = (
                db.query(DeploymentChannel)
                .filter(
                    DeploymentChannel.id == channel_id,
                    DeploymentChannel.target_id == target.id,
                )
                .first()
            )
            if row is None:
                raise NotFoundError(f"Channel not found: {channel_id}")
            if row.name == target.default_channel:
                raise ConflictError("The default channel cannot be deleted")
            db.delete(row)
        self._emit(
            action="deployment.channel.deleted",
            message=f"Deleted channel '{channel_id}'",
            target_id=target_id,
            actor_name=actor,
        )
        self._publish("channel.deleted", target_id=target_id, channel_id=channel_id)

    # ------------------------------------------------------------------
    # Release registry
    # ------------------------------------------------------------------
    def list_releases(
        self,
        *,
        target_id: str | None = None,
        app_name: str | None = None,
        status: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        with session_scope() as db:
            query = db.query(DeploymentRelease)
            if target_id:
                target = self._target_row(db, target_id)
                query = query.filter(DeploymentRelease.target_id == target.id)
            if app_name:
                query = query.filter(DeploymentRelease.app_name == app_name)
            if status:
                query = query.filter(DeploymentRelease.status == status)
            rows = (
                query.order_by(DeploymentRelease.built_at.desc())
                .limit(max(1, min(500, limit)))
                .all()
            )
            return [self._release_public(row) for row in rows]

    def _release_row(self, db: Any, release_id: str) -> DeploymentRelease:
        row = db.get(DeploymentRelease, release_id)
        if row is None:
            row = (
                db.query(DeploymentRelease)
                .filter(DeploymentRelease.release_id == release_id)
                .first()
            )
        if row is None:
            raise ReleaseNotFoundError(
                f"Release not found: {release_id}", details={"release": release_id}
            )
        return row

    def get_release(self, release_id: str) -> dict[str, Any]:
        with session_scope() as db:
            return self._release_public(self._release_row(db, release_id), detail=True)

    def verify_release(self, release_id: str) -> dict[str, Any]:
        with session_scope() as db:
            row = self._release_row(db, release_id)
            artifact_id = row.artifact_id
            expected = row.artifact_sha256
            signature = row.artifact_signature
        if not artifact_id:
            raise ReleaseIntegrityError("Release has no artifact to verify")
        _artifact, path = self.uploads.get_artifact(artifact_id)
        actual = _sha256_file(path)
        signature_ok = bool(signature) and hmac.compare_digest(signature, self._sign(actual))
        ok = hmac.compare_digest(actual, expected) and signature_ok
        if not ok:
            raise ReleaseIntegrityError(
                "Release artifact failed integrity verification",
                details={"expected": expected, "actual": actual, "signature_ok": signature_ok},
            )
        return {"release_id": release_id, "sha256": actual, "signature_ok": signature_ok, "ok": True}

    def build_release(self, data: dict[str, Any], *, actor: str = "operator") -> dict[str, Any]:
        source_raw = str(data.get("source_dir") or "").strip()
        if not source_raw:
            raise ValidationError("source_dir is required")
        source = Path(source_raw).expanduser().resolve()
        if not source.is_dir():
            raise ValidationError(f"source_dir is not a directory: {source}")
        target: dict[str, Any] | None = None
        if data.get("target_id"):
            target = self.get_target(str(data["target_id"]))
        app_name = str(data.get("app_name") or (target or {}).get("app_name") or source.name)
        stack = str(data.get("stack") or (target or {}).get("stack") or "custom")
        build_command = str(data.get("build_command") or (target or {}).get("build_command") or "").strip()
        output_dir = str(data.get("build_output_dir") or (target or {}).get("build_output_dir") or "").strip()
        if build_command:
            result = self._run_local(build_command, source, timeout=_safe_int(data.get("build_timeout"), 1800))
            if result["exit_code"] != 0:
                raise DeploymentError(
                    f"Build command failed with exit code {result['exit_code']}: "
                    f"{result['stderr'][-1500:]}"
                )
        package_source = source
        if output_dir:
            candidate = (source / output_dir).resolve()
            if candidate.is_dir():
                package_source = candidate
        commit = str(data.get("commit_sha") or "").strip() or self._git_value(source, "rev-parse", "HEAD")
        branch = str(data.get("branch") or "").strip() or self._git_value(source, "rev-parse", "--abbrev-ref", "HEAD")
        previous = self._latest_release(app_name=app_name, target_id=(target or {}).get("id"))
        result = self._package(
            source=package_source,
            app_name=app_name,
            target=target,
            stack=stack,
            commit=commit,
            branch=branch,
            built_by=actor,
            notes=data.get("notes"),
            workflow_execution_id=data.get("workflow_execution_id"),
            previous=previous,
            channel=str(data.get("channel") or (target or {}).get("default_channel") or "stable"),
            force_secret_scan=bool(data.get("secret_scan", True)),
        )
        notes = data.get("release_notes") or self._generate_release_notes(
            release_id=result.release_id,
            source=source,
            previous=previous,
            extra=data.get("notes"),
        )
        with session_scope() as db:
            row = DeploymentRelease(
                release_id=result.release_id,
                target_id=(target or {}).get("id"),
                app_name=app_name,
                channel=str(data.get("channel") or (target or {}).get("default_channel") or "stable"),
                artifact_id=result.artifact_id,
                artifact_sha256=result.sha256,
                artifact_bytes=result.size_bytes,
                artifact_signature=self._sign(result.sha256),
                signature_algorithm=str(self.settings.get("deployment_signature_algorithm", "hmac-sha256")),
                commit_sha=commit,
                branch=branch,
                built_by=actor,
                runtime=str(STACK_PRESETS.get(stack, {}).get("runtime") or stack),
                dependency_fingerprint=result.dependency_fingerprint,
                manifest=result.manifest,
                file_count=result.manifest.get("file_count", 0),
                migrations=result.migrations,
                env_keys=result.env_keys,
                dependencies=result.dependencies,
                status="BUILT",
                workflow_execution_id=data.get("workflow_execution_id"),
                notes=data.get("notes"),
                release_notes=notes,
                previous_release_id=(previous or {}).get("release_id"),
                cache_hit=result.cache_hit,
                source_dir=str(source),
                meta={"files": result.files},
            )
            db.add(row)
            db.flush()
            public = self._release_public(row)
        self._emit(
            action="deployment.release.built",
            message=f"Built release {result.release_id} for '{app_name}' ({result.size_bytes} bytes)",
            release_id=result.release_id,
            actor_name=actor,
            payload={
                "sha256": result.sha256,
                "files": result.manifest.get("file_count", 0),
                "migrations": len(result.migrations),
                "cache_hit": result.cache_hit,
            },
        )
        self._publish("release.built", release=public)
        return public

    def _latest_release(
        self, *, app_name: str, target_id: str | None = None
    ) -> dict[str, Any] | None:
        with session_scope() as db:
            query = db.query(DeploymentRelease).filter(DeploymentRelease.app_name == app_name)
            if target_id:
                query = query.filter(DeploymentRelease.target_id == target_id)
            row = query.order_by(DeploymentRelease.built_at.desc()).first()
            return self._release_public(row, detail=True) if row else None

    @staticmethod
    def _run_local(command: str, cwd: Path, *, timeout: int) -> dict[str, Any]:
        try:
            completed = subprocess.run(
                command,
                cwd=str(cwd),
                shell=True,
                capture_output=True,
                text=True,
                timeout=max(1, timeout),
            )
            return {
                "exit_code": completed.returncode,
                "stdout": completed.stdout[-200_000:],
                "stderr": completed.stderr[-200_000:],
            }
        except subprocess.TimeoutExpired as exc:
            return {"exit_code": 124, "stdout": "", "stderr": f"Timed out: {exc}"}
        except OSError as exc:
            return {"exit_code": 127, "stdout": "", "stderr": str(exc)}

    @staticmethod
    def _git_value(source: Path, *args: str) -> str | None:
        try:
            completed = subprocess.run(
                ["git", "-C", str(source), *args],
                capture_output=True,
                text=True,
                timeout=10,
            )
        except (OSError, subprocess.TimeoutExpired):
            return None
        if completed.returncode != 0:
            return None
        value = completed.stdout.strip()
        return value or None

    def _package(
        self,
        *,
        source: Path,
        app_name: str,
        target: dict[str, Any] | None,
        stack: str,
        commit: str | None,
        branch: str | None,
        built_by: str,
        notes: str | None,
        workflow_execution_id: str | None,
        previous: dict[str, Any] | None,
        channel: str,
        force_secret_scan: bool,
    ) -> PackageResult:
        stamp = utcnow().strftime("%Y%m%d_%H%M%S")
        short = re.sub(r"[^a-zA-Z0-9]", "", (commit or secrets.token_hex(4)))[:8] or secrets.token_hex(4)
        release_id = f"{stamp}_{short}{secrets.token_hex(2)}"
        if not RELEASE_ID_RE.match(release_id):
            release_id = f"{stamp}_{secrets.token_hex(4)}"
        includes = list((target or {}).get("include_patterns") or [])
        excludes = list((target or {}).get("exclude_patterns") or [])
        if not excludes:
            excludes = list(STACK_PRESETS.get(stack, {}).get("exclude_patterns") or [])
        patterns = list((target or {}).get("secret_patterns") or [])
        if force_secret_scan and bool(self.settings.get("deployment_secret_scan_enabled", True)):
            patterns = patterns or DEFAULT_SECRET_PATTERNS
        files: dict[str, dict[str, Any]] = {}
        secret_hits: list[dict[str, str]] = []
        compiled = [re.compile(pattern) for pattern in patterns if pattern]
        total_files = 0
        for path in sorted(source.rglob("*"), key=lambda item: item.as_posix()):
            if path.is_symlink() or not path.is_file():
                continue
            relative = path.relative_to(source).as_posix()
            if relative == "RELEASE.json" or relative.startswith(".git/"):
                continue
            if includes and not _matches(relative, includes):
                continue
            if excludes and _matches(relative, excludes):
                continue
            size = path.stat().st_size
            digest = _sha256_file(path)
            files[relative] = {"sha256": digest, "bytes": size}
            total_files += 1
            if compiled and size <= 2 * 1024 * 1024:
                try:
                    text = path.read_text(encoding="utf-8", errors="ignore")
                except OSError:
                    text = ""
                for pattern in compiled:
                    if pattern.search(text):
                        secret_hits.append({"path": relative, "pattern": pattern.pattern[:120]})
                        break
        if secret_hits:
            raise DeploymentError(
                "Artifact policy blocked the release: possible secrets detected",
                details={"findings": secret_hits[:20]},
            )
        if total_files == 0:
            raise DeploymentError("The artifact would be empty; check include and exclude patterns")
        migrations = self._collect_migrations(source, files)
        env_keys = self._collect_env_keys(source, target)
        dependencies = self._collect_dependencies(source, target)
        fingerprint = self._dependency_fingerprint(source, dependencies)
        cache_hit = bool(
            self.settings.get("deployment_build_cache_enabled", True)
            and previous
            and fingerprint
            and previous.get("dependency_fingerprint") == fingerprint
        )
        manifest = {
            "release_id": release_id,
            "app": app_name,
            "commit": commit,
            "branch": branch,
            "built_at": _iso(utcnow()),
            "built_by": built_by,
            "artifact_sha256": None,
            "artifact_bytes": 0,
            "runtime": str(STACK_PRESETS.get(stack, {}).get("runtime") or stack),
            "dependency_fingerprint": fingerprint,
            "migration_ids": [entry["id"] for entry in migrations],
            "workflow_execution_id": workflow_execution_id,
            "notes": notes,
            "file_count": total_files,
            "channel": channel,
        }
        archive_path, sha256, size = self._write_archive(source, release_id, manifest, files)
        manifest["artifact_sha256"] = sha256
        manifest["artifact_bytes"] = size
        artifact = self.uploads.store_artifact_file(
            filename=f"{release_id}.tar.gz", path=archive_path
        )
        return PackageResult(
            release_id=release_id,
            artifact_id=str(artifact["id"]),
            artifact_path=archive_path,
            sha256=sha256,
            size_bytes=size,
            manifest=manifest,
            files=files,
            migrations=migrations,
            env_keys=env_keys,
            dependencies=dependencies,
            dependency_fingerprint=fingerprint,
            cache_hit=cache_hit,
        )

    def _write_archive(
        self,
        source: Path,
        release_id: str,
        manifest: dict[str, Any],
        files: dict[str, dict[str, Any]],
    ) -> tuple[Path, str, int]:
        work = self.build_root / release_id
        work.mkdir(parents=True, exist_ok=True)
        tar_path = work / f"{release_id}.tar"
        gz_path = work / f"{release_id}.tar.gz"
        with tarfile.open(tar_path, "w") as archive:
            for relative in sorted(files):
                path = source / relative
                info = archive.gettarinfo(str(path), arcname=relative)
                info.uid = 0
                info.gid = 0
                info.uname = ""
                info.gname = ""
                info.mtime = 0
                info.mode = 0o755 if info.isdir() else 0o644
                with path.open("rb") as handle:
                    archive.addfile(info, handle)
            manifest_bytes = json.dumps(
                manifest, indent=2, sort_keys=True, default=_json_default
            ).encode("utf-8")
            info = tarfile.TarInfo("RELEASE.json")
            info.size = len(manifest_bytes)
            info.mtime = 0
            info.mode = 0o644
            archive.addfile(info, io.BytesIO(manifest_bytes))
        with tar_path.open("rb") as raw, gz_path.open("wb") as compressed, gzip.GzipFile(
            fileobj=compressed, mode="wb", mtime=0
        ) as gz:
            for chunk in iter(lambda: raw.read(1024 * 1024), b""):
                gz.write(chunk)
        sha256 = _sha256_file(gz_path)
        size = gz_path.stat().st_size
        max_bytes = _safe_int(
            self.settings.get("deployment_artifact_max_bytes", 0), 0
        )
        if max_bytes and size > max_bytes:
            raise DeploymentError(
                f"Artifact exceeds the configured limit of {max_bytes} bytes",
                details={"bytes": size, "limit": max_bytes},
            )
        with suppress(OSError):
            tar_path.unlink()
        return gz_path, sha256, size

    def _collect_migrations(
        self, source: Path, files: dict[str, dict[str, Any]]
    ) -> list[dict[str, Any]]:
        entries: list[dict[str, Any]] = []
        prefixes = ("migrations/", "alembic/versions/", "db/migrate/", "database/migrations/")
        for relative in sorted(files):
            if not relative.startswith(prefixes):
                continue
            if not relative.endswith((".sql", ".py")):
                continue
            content = ""
            try:
                content = (source / relative).read_text(encoding="utf-8", errors="ignore")[:200_000]
            except OSError:
                continue
            analysis = self._analyze_migration(relative, content)
            entries.append(analysis)
        return entries

    @staticmethod
    def _analyze_migration(name: str, content: str) -> dict[str, Any]:
        lowered = content.lower()
        reasons: list[str] = []
        checks = {
            "drop table": r"\bdrop\s+table\b",
            "drop column": r"\bdrop\s+column\b",
            "rename column": r"\brename\s+column\b",
            "rename table": r"\brename\s+to\b",
            "truncate": r"\btruncate\s+table\b",
        }
        for label, pattern in checks.items():
            if re.search(pattern, lowered):
                reasons.append(label)
        if re.search(r"alter\s+column[^;]*set\s+not\s+null", lowered):
            reasons.append("alter column set not null")
        if re.search(r"alter\s+column[^;]*type\b", lowered):
            reasons.append("alter column type")
        if re.search(r"delete\s+from\b", lowered) and "where" not in lowered:
            reasons.append("unbounded delete")
        return {
            "id": PurePosixPath(name).stem,
            "path": name,
            "sha256": _sha256_bytes(content.encode("utf-8")),
            "unsafe": bool(reasons),
            "reasons": reasons,
        }

    @staticmethod
    def _collect_env_keys(source: Path, target: dict[str, Any] | None) -> list[str]:
        for candidate in (".env.example", ".env.sample", ".env.template"):
            path = source / candidate
            if path.is_file():
                try:
                    return _env_keys(path.read_text(encoding="utf-8", errors="ignore"))
                except OSError:
                    continue
        return list((target or {}).get("env_keys") or [])

    @staticmethod
    def _collect_dependencies(source: Path, target: dict[str, Any] | None) -> list[str]:
        preferred = list((target or {}).get("dependency_files") or [])
        candidates = preferred or [
            "package-lock.json",
            "pnpm-lock.yaml",
            "yarn.lock",
            "package.json",
            "requirements.txt",
            "poetry.lock",
            "uv.lock",
            "pyproject.toml",
            "composer.lock",
            "composer.json",
            "Gemfile.lock",
            "go.sum",
            "Cargo.lock",
        ]
        return [name for name in candidates if (source / name).is_file()]

    @staticmethod
    def _dependency_fingerprint(source: Path, dependencies: list[str]) -> str | None:
        if not dependencies:
            return None
        digest = hashlib.sha256()
        for name in sorted(dependencies):
            path = source / name
            if not path.is_file():
                continue
            digest.update(name.encode("utf-8"))
            digest.update(b"\0")
            digest.update(_sha256_file(path).encode("ascii"))
            digest.update(b"\0")
        return digest.hexdigest()

    def _generate_release_notes(
        self,
        *,
        release_id: str,
        source: Path,
        previous: dict[str, Any] | None,
        extra: str | None,
    ) -> str:
        lines: list[str] = [f"Release {release_id}"]
        previous_commit = (previous or {}).get("commit_sha")
        commit = self._git_value(source, "rev-parse", "HEAD")
        if commit:
            lines.append(f"Commit: {commit[:12]}")
        args = ["log", "--pretty=format:%h %s"]
        if previous_commit:
            args.append(f"{previous_commit}..HEAD")
        else:
            args.extend(["-8"])
        try:
            completed = subprocess.run(
                ["git", "-C", str(source), *args],
                capture_output=True,
                text=True,
                timeout=15,
            )
            if completed.returncode == 0 and completed.stdout.strip():
                lines.append("Changes:")
                lines.extend(f"- {line}" for line in completed.stdout.strip().splitlines()[:40])
        except (OSError, subprocess.TimeoutExpired):
            pass
        if extra:
            lines.append("")
            lines.append(extra.strip())
        return "\n".join(lines).strip()

    def diff_releases(self, left_id: str, right_id: str) -> dict[str, Any]:
        with session_scope() as db:
            left = self._release_row(db, left_id)
            right = self._release_row(db, right_id)
            left_files = (left.manifest or {}).get("files") or left.meta.get("files") or {}
            right_files = (right.manifest or {}).get("files") or right.meta.get("files") or {}
            left_migrations = {entry["id"]: entry for entry in left.migrations or []}
            right_migrations = {entry["id"]: entry for entry in right.migrations or []}
            left_deps = set(left.dependencies or [])
            right_deps = set(right.dependencies or [])
            left_env = set(left.env_keys or [])
            right_env = set(right.env_keys or [])
            added = sorted(set(right_files) - set(left_files))
            removed = sorted(set(left_files) - set(right_files))
            changed = sorted(
                path
                for path in set(left_files) & set(right_files)
                if left_files[path].get("sha256") != right_files[path].get("sha256")
            )
            new_migrations = sorted(set(right_migrations) - set(left_migrations))
            unsafe = [
                right_migrations[item]["id"]
                for item in new_migrations
                if right_migrations[item].get("unsafe")
            ]
            return {
                "left": left.release_id,
                "right": right.release_id,
                "files": {
                    "added": added[:2000],
                    "removed": removed[:2000],
                    "changed": changed[:2000],
                    "added_count": len(added),
                    "removed_count": len(removed),
                    "changed_count": len(changed),
                },
                "migrations": {
                    "added": new_migrations,
                    "removed": sorted(set(left_migrations) - set(right_migrations)),
                    "unsafe": unsafe,
                },
                "dependencies": {
                    "added": sorted(right_deps - left_deps),
                    "removed": sorted(left_deps - right_deps),
                },
                "env_keys": {
                    "added": sorted(right_env - left_env),
                    "removed": sorted(left_env - right_env),
                },
                "runtime": {"left": left.runtime, "right": right.runtime},
                "commit": {"left": left.commit_sha, "right": right.commit_sha},
            }

    def migration_plan(
        self, release_id: str, *, base_release_id: str | None = None
    ) -> dict[str, Any]:
        with session_scope() as db:
            release = self._release_row(db, release_id)
            base = self._release_row(db, base_release_id) if base_release_id else None
            base_ids = {entry["id"] for entry in (base.migrations if base else []) or []}
            new_migrations = [
                entry for entry in release.migrations or [] if entry["id"] not in base_ids
            ]
        unsafe = [entry for entry in new_migrations if entry.get("unsafe")]
        return {
            "release_id": release.release_id,
            "base_release_id": base.release_id if base else None,
            "migrations": new_migrations,
            "count": len(new_migrations),
            "unsafe": unsafe,
            "safe": not unsafe,
            "action": "stop" if unsafe else "proceed",
            "requires_backup": bool(new_migrations),
            "guidance": (
                "Split destructive changes into an expand release and a later contract release."
                if unsafe
                else "Additive migrations are safe to run before the switch."
            ),
        }

    def promote_release(
        self,
        release_id: str,
        *,
        target_id: str,
        channel: str | None = None,
        source_target_id: str | None = None,
        actor: str = "operator",
        wait: bool = False,
    ) -> dict[str, Any]:
        release = self.get_release(release_id)
        if source_target_id:
            parity = self.parity_check(
                source_target_id=source_target_id, target_id=target_id
            )
            if not parity.get("ok"):
                raise DeploymentParityError(
                    "Environment parity check failed before promotion",
                    details=parity,
                )
        return self.start_deployment(
            target_id=target_id,
            release_id=release["release_id"],
            channel=channel,
            trigger="promotion",
            actor_type="OPERATOR",
            actor_name=actor,
            wait=wait,
        )

    # ------------------------------------------------------------------
    # Preview
    # ------------------------------------------------------------------
    def preview_deployment(
        self,
        *,
        target_id: str,
        release_id: str,
        channel: str | None = None,
    ) -> dict[str, Any]:
        target = self.get_target(target_id)
        release = self.get_release(release_id)
        channel_name = channel or target["default_channel"]
        channel_row = self._channel(target["id"], channel_name)
        base_release = (
            (channel_row or {}).get("release_id") or target.get("current_release_id")
        )
        if (channel_row or {}).get("app_root"):
            target = {**target, "app_root": channel_row["app_root"]}
        target = {**target, "current_release_id": base_release}
        diff: dict[str, Any] = {}
        if base_release:
            with suppress(Exception):
                diff = self._safe_diff(base_release, release["release_id"])
        plan = self._safe_migration_plan(release["release_id"], base_release)
        pinned = (
            (channel_row or {}).get("pinned_release_id")
            or target.get("pinned_release_id")
        )
        frozen = self._is_frozen(target, channel_row)
        approval_required = bool(target.get("requires_approval"))
        blockers: list[str] = []
        if frozen:
            blockers.append("target or channel is frozen")
        if pinned and pinned != release["release_id"]:
            blockers.append(f"release is pinned to {pinned}")
        if target.get("archived"):
            blockers.append("target is archived")
        return {
            "target": target,
            "release": release,
            "channel": channel_name,
            "phases": [{"phase": phase, "label": label} for phase, label in PHASES],
            "diff": diff,
            "migration_plan": plan,
            "frozen": frozen,
            "pinned_release_id": pinned,
            "approval_required": approval_required,
            "two_person": bool(target.get("two_person")),
            "blockers": blockers,
            "ready": not blockers,
            "estimated_downtime_ms": 0 if target.get("strategy") == "symlink" else None,
        }

    def _channel(self, target_id: str, name: str) -> dict[str, Any] | None:
        with session_scope() as db:
            row = (
                db.query(DeploymentChannel)
                .filter(
                    DeploymentChannel.target_id == target_id,
                    DeploymentChannel.name == name,
                )
                .first()
            )
            return self._channel_public(row) if row else None

    @staticmethod
    def _is_frozen(target: dict[str, Any], channel: dict[str, Any] | None) -> bool:
        now = utcnow()
        for entry in (target, channel or {}):
            if entry.get("frozen"):
                until = entry.get("freeze_until")
                if not until or (_aware(datetime.fromisoformat(str(until))) or now) > now:
                    return True
        return False

    # ------------------------------------------------------------------
    # Deployment runs
    # ------------------------------------------------------------------
    def list_runs(
        self,
        *,
        target_id: str | None = None,
        status: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        with session_scope() as db:
            query = db.query(DeploymentRun)
            if target_id:
                target = self._target_row(db, target_id)
                query = query.filter(DeploymentRun.target_id == target.id)
            if status:
                query = query.filter(DeploymentRun.status == status)
            rows = (
                query.order_by(DeploymentRun.created_at.desc())
                .limit(max(1, min(500, limit)))
                .all()
            )
            return [self._run_public(row) for row in rows]

    def get_run(self, run_id: str) -> dict[str, Any]:
        with session_scope() as db:
            row = db.get(DeploymentRun, run_id)
            if row is None:
                raise NotFoundError("Deployment run not found", details={"run_id": run_id})
            steps = (
                db.query(DeploymentStep)
                .filter(DeploymentStep.run_id == row.id)
                .order_by(DeploymentStep.order_index.asc())
                .all()
            )
            data = self._run_public(row, steps)
            target = db.get(DeploymentTarget, row.target_id)
            release = (
                db.query(DeploymentRelease)
                .filter(DeploymentRelease.release_id == row.release_id)
                .first()
            )
            data["target"] = self._target_public(target) if target else None
            data["release"] = self._release_public(release) if release else None
            return data

    def start_deployment(
        self,
        *,
        target_id: str,
        release_id: str,
        channel: str | None = None,
        trigger: str = "console",
        actor_type: str = "OPERATOR",
        actor_name: str = "operator",
        agent_id: str | None = None,
        approval_id: str | None = None,
        dry_run: bool = False,
        canary: bool = False,
        strategy: str | None = None,
        wait: bool = False,
        rollout_id: str | None = None,
        notes: str | None = None,
    ) -> dict[str, Any]:
        if not bool(self.settings.get("deployment_enabled", True)):
            raise DeploymentDisabledError("Deployment is disabled in settings")
        target = self.get_target(target_id)
        release = self.get_release(release_id)
        channel_name = channel or target["default_channel"]
        channel_row = self._channel(target["id"], channel_name)
        if target.get("archived"):
            raise ConflictError("Target is archived")
        if self._is_frozen(target, channel_row):
            raise DeploymentFrozenError(
                f"Deployment target '{target['name']}' is frozen",
                details={"reason": target.get("freeze_reason")},
            )
        pinned = (channel_row or {}).get("pinned_release_id") or target.get("pinned_release_id")
        if pinned and pinned != release["release_id"]:
            raise DeploymentPinnedError(
                f"Target is pinned to release {pinned}",
                details={"pinned_release_id": pinned},
            )
        approval = None
        if target.get("requires_approval"):
            if approval_id:
                approval = self._approval_row(approval_id)
                if approval.status == "REJECTED":
                    raise DeploymentApprovalRejectedError("Deployment approval was rejected")
                if approval.status not in {"APPROVED"}:
                    raise DeploymentApprovalRequiredError(
                        "Deployment approval is not complete",
                        details={"approval_id": approval_id, "status": approval.status},
                    )
                if approval.target_id != target["id"] or approval.release_id != release["release_id"]:
                    raise ConflictError("Approval does not match this target and release")
            else:
                return self._request_approval(
                    target=target,
                    release=release,
                    channel=channel_name,
                    trigger=trigger,
                    actor_type=actor_type,
                    actor_name=actor_name,
                    agent_id=agent_id,
                    notes=notes,
                )
        run = self._create_run(
            target=target,
            release=release,
            channel=channel_name,
            channel_id=(channel_row or {}).get("id"),
            trigger=trigger,
            actor_type=actor_type,
            actor_name=actor_name,
            agent_id=agent_id,
            approval_id=approval.id if approval else None,
            dry_run=dry_run,
            canary=canary,
            strategy=strategy or target["strategy"],
            rollout_id=rollout_id,
            notes=notes,
            app_root_override=(channel_row or {}).get("app_root") if channel_row else None,
            base_release_id=(channel_row or {}).get("release_id") if channel_row else None,
        )
        if wait:
            return self._execute_run(run["id"])
        thread = threading.Thread(
            target=self._safe_execute,
            args=(run["id"],),
            name=f"sm-deploy-{run['id'][:8]}",
            daemon=True,
        )
        with self._thread_lock:
            self._threads.add(thread)
        thread.start()
        return run

    def _safe_execute(self, run_id: str) -> None:
        try:
            self._execute_run(run_id)
        except Exception as exc:
            logger.exception("Deployment run %s failed outside a phase", run_id)
            with session_scope() as db:
                row = db.get(DeploymentRun, run_id)
                if row is not None and row.status in {"PENDING", "BLOCKED", "RUNNING"}:
                    row.status = "FAILED"
                    row.outcome = "FAILED"
                    row.phase = "FAILED"
                    row.completed_at = utcnow()
                    row.error = str(exc)[:4000]
                    db.flush()
        finally:
            with self._thread_lock:
                self._threads = {thread for thread in self._threads if thread.is_alive()}

    def _request_approval(
        self,
        *,
        target: dict[str, Any],
        release: dict[str, Any],
        channel: str,
        trigger: str,
        actor_type: str,
        actor_name: str,
        agent_id: str | None,
        notes: str | None,
    ) -> dict[str, Any]:
        channel_row = self._channel(target["id"], channel)
        base_release = (channel_row or {}).get("release_id") or target.get("current_release_id")
        plan = self._safe_migration_plan(release["release_id"], base_release)
        diff: dict[str, Any] = {}
        if base_release:
            with suppress(Exception):
                diff = self._safe_diff(base_release, release["release_id"])
        with session_scope() as db:
            row = DeploymentApproval(
                target_id=target["id"],
                release_id=release["release_id"],
                channel=channel,
                status="PENDING",
                requested_by=actor_name,
                actor_type=actor_type,
                reason=notes,
                required_approvals=2 if target.get("two_person") else 1,
                approvals=[],
                diff=diff,
                health_plan={
                    "health_url": target.get("health_url"),
                    "release_field": target.get("health_release_field"),
                    "critical_routes": target.get("critical_routes") or [],
                    "migration_plan": plan,
                },
                expires_at=utcnow() + timedelta(hours=24),
            )
            db.add(row)
            db.flush()
            approval = self._approval_public(row, target["name"])
        run = self._create_run(
            target=target,
            release=release,
            channel=channel,
            channel_id=None,
            trigger=trigger,
            actor_type=actor_type,
            actor_name=actor_name,
            agent_id=agent_id,
            approval_id=approval["id"],
            dry_run=False,
            canary=False,
            strategy=target["strategy"],
            rollout_id=None,
            notes=notes,
            status="BLOCKED",
            app_root_override=(channel_row or {}).get("app_root"),
            base_release_id=(channel_row or {}).get("release_id"),
        )
        with session_scope() as db:
            approval_row = db.get(DeploymentApproval, approval["id"])
            if approval_row is not None:
                approval_row.run_id = run["id"]
        self._emit(
            action="deployment.approval.requested",
            message=f"Deployment approval requested for '{target['name']}'",
            run=run,
            level="WARNING",
            payload={"approval_id": approval["id"], "two_person": bool(target.get("two_person"))},
        )
        self._publish("approval.requested", approval=approval, run=run)
        run["approval"] = approval
        return run

    def _safe_migration_plan(
        self, release_id: str, base_release_id: str | None
    ) -> dict[str, Any]:
        try:
            return self.migration_plan(release_id, base_release_id=base_release_id)
        except ReleaseNotFoundError:
            return {
                "release_id": release_id,
                "base_release_id": base_release_id,
                "migrations": [],
                "count": 0,
                "unsafe": [],
                "safe": True,
                "action": "proceed",
                "requires_backup": False,
                "guidance": "The previous release is no longer in the registry.",
            }

    def _safe_diff(self, left_id: str | None, right_id: str) -> dict[str, Any]:
        if not left_id:
            return {}
        try:
            return self.diff_releases(left_id, right_id)
        except ReleaseNotFoundError:
            return {}

    def _create_run(
        self,
        *,
        target: dict[str, Any],
        release: dict[str, Any],
        channel: str,
        channel_id: str | None,
        trigger: str,
        actor_type: str,
        actor_name: str,
        agent_id: str | None,
        approval_id: str | None,
        dry_run: bool,
        canary: bool,
        strategy: str,
        rollout_id: str | None,
        notes: str | None,
        status: str = "PENDING",
        app_root_override: str | None = None,
        base_release_id: str | None = None,
    ) -> dict[str, Any]:
        correlation_id = f"dep-{utcnow().strftime('%Y%m%d%H%M%S')}-{secrets.token_hex(4)}"
        base_release = base_release_id or target.get("current_release_id")
        with session_scope() as db:
            row = DeploymentRun(
                target_id=target["id"],
                release_id=release["release_id"],
                channel_id=channel_id,
                channel=channel,
                phase="QUEUED" if status == "PENDING" else "APPROVAL",
                status=status,
                trigger=trigger,
                actor_type=actor_type,
                actor_name=actor_name,
                agent_id=agent_id,
                correlation_id=correlation_id,
                strategy=strategy,
                canary=canary,
                dry_run=dry_run,
                approval_id=approval_id,
                rollout_id=rollout_id,
                cancellable=not canary or True,
                notes=notes,
                migration_plan=self._safe_migration_plan(
                    release["release_id"], base_release
                ),
                diff=self._safe_diff(base_release, release["release_id"]),
                cache_hit=bool(release.get("cache_hit")),
                meta={
                    "channel_app_root": app_root_override,
                    "base_release_id": base_release,
                },
            )
            db.add(row)
            db.flush()
            for index, (phase, label) in enumerate(PHASES):
                db.add(
                    DeploymentStep(
                        run_id=row.id,
                        phase=phase,
                        label=label,
                        status="PENDING",
                        order_index=index,
                    )
                )
            data = self._run_public(row)
        self._emit(
            action="deployment.run.created",
            message=f"Deployment run {data['id']} created for '{target['name']}'",
            run=data,
            payload={"trigger": trigger, "dry_run": dry_run},
        )
        self._publish("run.created", run=data)
        return data

    def cancel_run(self, run_id: str, *, actor: str = "operator") -> dict[str, Any]:
        with session_scope() as db:
            row = db.get(DeploymentRun, run_id)
            if row is None:
                raise NotFoundError("Deployment run not found", details={"run_id": run_id})
            if not row.cancellable or row.phase in {"SWITCH", "RELOAD", "HEALTH", "PROMOTE", "PRUNE", "NOTIFY"}:
                raise DeploymentNotCancellableError(
                    "A deployment cannot be cancelled after the switch; wait for health to resolve"
                )
            row.cancel_requested = True
            if row.status in {"PENDING", "BLOCKED"}:
                row.status = "CANCELLED"
                row.phase = "CANCELLED"
                row.completed_at = utcnow()
            db.flush()
            data = self._run_public(row)
        self._emit(
            action="deployment.run.cancelled",
            message=f"Deployment run {run_id} cancelled before the switch",
            run=data,
            actor_name=actor,
            level="WARNING",
        )
        self._publish("run.cancelled", run=data)
        return data

    def _set_phase(
        self,
        run_id: str,
        phase: str,
        *,
        status: str | None = None,
        error: str | None = None,
        cancellable: bool | None = None,
    ) -> None:
        with session_scope() as db:
            row = db.get(DeploymentRun, run_id)
            if row is None:
                return
            row.phase = phase
            if status:
                row.status = status
            if error is not None:
                row.error = error
            if cancellable is not None:
                row.cancellable = cancellable
            db.flush()
        with self._run_locks_lock:
            lock_id = self._run_locks.get(run_id)
        if lock_id:
            ttl = max(60, _safe_int(self.settings.get("deployment_lock_ttl_sec"), 1800))
            with session_scope() as db:
                lock = db.get(DeploymentLock, lock_id)
                if lock is not None and lock.status == "ACTIVE":
                    lock.heartbeat_at = utcnow()
                    lock.expires_at = utcnow() + timedelta(seconds=ttl)
                    db.flush()

    def _set_step(
        self,
        run_id: str,
        phase: str,
        *,
        status: str,
        output: str | None = None,
        error: str | None = None,
        detail: dict[str, Any] | None = None,
        started: bool = False,
        completed: bool = False,
    ) -> None:
        with session_scope() as db:
            row = (
                db.query(DeploymentStep)
                .filter(
                    DeploymentStep.run_id == run_id,
                    DeploymentStep.phase == phase,
                )
                .first()
            )
            if row is None:
                row = DeploymentStep(
                    run_id=run_id,
                    phase=phase,
                    label=phase.replace("_", " ").title(),
                    status=status,
                    order_index=len(PHASES),
                )
                db.add(row)
            row.status = status
            now = utcnow()
            if started and row.started_at is None:
                row.started_at = now
            if completed:
                row.completed_at = now
                if row.started_at:
                    row.duration_ms = max(
                        0, int((now - _aware(row.started_at)).total_seconds() * 1000)
                    )
            if output is not None:
                row.output = output[:200_000]
            if error is not None:
                row.error = error[:20_000]
            if detail is not None:
                row.detail = detail
            db.flush()
        self._publish(
            "step.updated",
            run_id=run_id,
            phase=phase,
            status=status,
            output=output,
        )

    def _check_cancel(self, run_id: str) -> None:
        with session_scope() as db:
            row = db.get(DeploymentRun, run_id)
            if row is not None and row.cancel_requested:
                raise DeploymentCancelledError("Deployment cancelled before the switch")

    def _execute_run(self, run_id: str) -> dict[str, Any]:
        with session_scope() as db:
            run = db.get(DeploymentRun, run_id)
            if run is None:
                raise NotFoundError("Deployment run not found")
            if run.status not in {"PENDING", "BLOCKED"}:
                return self._run_public(run)
            target = self._target_row(db, run.target_id)
            release_row = self._release_row(db, run.release_id)
            target_data = self._target_public(target)
            release_data = self._release_public(release_row, detail=True)
        lock_id = self._acquire_lock(
            target_data["id"], run_id=run_id, owner=str(run.actor_name or "operator")
        )
        with self._run_locks_lock:
            self._run_locks[run_id] = lock_id
        started = utcnow()
        with session_scope() as db:
            row = db.get(DeploymentRun, run_id)
            if row is None:
                self._release_lock(lock_id)
                raise NotFoundError("Deployment run not found")
            row.status = "RUNNING"
            row.phase = "PREFLIGHT"
            row.started_at = started
            db.flush()
        self._publish("run.started", run=self.get_run(run_id))
        switched = False
        run_meta = run.meta or {}
        if run_meta.get("channel_app_root"):
            target_data = {
                **target_data,
                "app_root": str(run_meta["channel_app_root"]),
                "_channel_app_root": str(run_meta["channel_app_root"]),
            }
        previous_release = (
            run_meta.get("base_release_id") or target_data.get("current_release_id")
        )
        migration_plan = self._safe_migration_plan(
            release_data["release_id"], previous_release
        )
        agent: DeploymentAgent | None = None
        try:
            with self._transport(target_data) as transport:
                agent = transport
                # 0. Preflight
                self._set_phase(run_id, "PREFLIGHT")
                self._set_step(run_id, "PREFLIGHT", status="RUNNING", started=True)
                self._check_cancel(run_id)
                if run.dry_run:
                    preflight = {"ok": True, "checks": [{"name": "dry_run", "ok": True}]}
                else:
                    agent.ensure_layout(target_data)
                    preflight = agent.preflight(target_data)
                self._set_step(
                    run_id,
                    "PREFLIGHT",
                    status="SUCCESS" if preflight.get("ok") else "FAILED",
                    output=json.dumps(preflight, default=_json_default)[:20_000],
                    detail=preflight,
                    completed=True,
                )
                with session_scope() as db:
                    row = db.get(DeploymentRun, run_id)
                    if row:
                        row.preflight = preflight
                if not preflight.get("ok") and not run.dry_run:
                    raise DeploymentError(
                        "Preflight failed",
                        details={"checks": preflight.get("checks")},
                    )

                # 1. Quality gate
                self._set_phase(run_id, "QUALITY_GATE")
                self._set_step(run_id, "QUALITY_GATE", status="RUNNING", started=True)
                quality_command = str(target_data.get("quality_gate_command") or "").strip()
                if quality_command and not run.dry_run:
                    result = self._run_local(
                        quality_command,
                        Path(release_data.get("source_dir") or self.data_root),
                        timeout=1800,
                    )
                    ok = result["exit_code"] == 0
                    self._set_step(
                        run_id,
                        "QUALITY_GATE",
                        status="SUCCESS" if ok else "FAILED",
                        output=(result["stdout"] + result["stderr"])[-50_000:],
                        error=None if ok else f"Quality gate exited with {result['exit_code']}",
                        completed=True,
                    )
                    if not ok:
                        raise DeploymentError("Quality gate failed")
                else:
                    self._set_step(
                        run_id,
                        "QUALITY_GATE",
                        status="SKIPPED",
                        output="No quality gate command configured"
                        if not run.dry_run
                        else "Skipped in dry run",
                        completed=True,
                    )

                # 2. Build (the artifact is already built for a release deploy)
                self._set_step(
                    run_id,
                    "BUILD",
                    status="SKIPPED",
                    output="Release artifact was built before the run",
                    completed=True,
                )
                # 3. Package
                self._set_step(
                    run_id,
                    "PACKAGE",
                    status="SUCCESS",
                    output=(
                        f"Artifact {release_data['artifact_sha256'][:16]}… "
                        f"({release_data['artifact_bytes']} bytes, {release_data['file_count']} files)"
                    ),
                    detail={"sha256": release_data["artifact_sha256"], "bytes": release_data["artifact_bytes"]},
                    completed=True,
                )

                artifact_id = release_data.get("artifact_id")
                if not artifact_id:
                    raise DeploymentError("Release has no stored artifact")
                _artifact_row, artifact_path = self.uploads.get_artifact(str(artifact_id))
                staging_path = f"/tmp/{release_data['release_id']}.tar.gz"

                # 4. Transfer
                self._set_phase(run_id, "TRANSFER")
                self._set_step(run_id, "TRANSFER", status="RUNNING", started=True)
                self._check_cancel(run_id)
                if run.dry_run:
                    uploaded = {"bytes_transferred": artifact_path.stat().st_size}
                else:
                    uploaded = agent.upload(artifact_path, staging_path)
                self._set_step(
                    run_id,
                    "TRANSFER",
                    status="SUCCESS",
                    output=f"Uploaded {uploaded.get('bytes_transferred', 0)} bytes to {staging_path}",
                    detail=uploaded,
                    completed=True,
                )

                # 5. Verify
                self._set_phase(run_id, "VERIFY")
                self._set_step(run_id, "VERIFY", status="RUNNING", started=True)
                if run.dry_run:
                    remote_sha = release_data["artifact_sha256"]
                else:
                    remote_sha = agent.sha256(staging_path)
                if remote_sha != release_data["artifact_sha256"]:
                    raise DeploymentError(
                        "Transferred artifact checksum does not match the registry",
                        details={"expected": release_data["artifact_sha256"], "actual": remote_sha},
                    )
                self._set_step(
                    run_id,
                    "VERIFY",
                    status="SUCCESS",
                    output=f"Checksum verified: {remote_sha}",
                    completed=True,
                )

                # 6. Stage
                self._set_phase(run_id, "STAGE")
                self._set_step(run_id, "STAGE", status="RUNNING", started=True)
                if not run.dry_run:
                    agent.stage(
                        target_data,
                        release_data["release_id"],
                        staging_path,
                        release_data.get("manifest") or {},
                    )
                    remote_manifest = agent.read_manifest(target_data, release_data["release_id"])
                    if remote_manifest.get("artifact_sha256") not in {
                        None,
                        "",
                        release_data["artifact_sha256"],
                    }:
                        raise ReleaseIntegrityError(
                            "The staged manifest does not match the release artifact"
                        )
                self._set_step(
                    run_id,
                    "STAGE",
                    status="SUCCESS",
                    output=f"Staged releases/{release_data['release_id']} with shared state linked",
                    completed=True,
                )

                # 7. Dependencies
                self._set_phase(run_id, "DEPENDENCIES")
                self._set_step(run_id, "DEPENDENCIES", status="RUNNING", started=True)
                dependency_command = str(target_data.get("dependency_command") or "").strip()
                if not dependency_command:
                    self._set_step(
                        run_id,
                        "DEPENDENCIES",
                        status="SKIPPED",
                        output="No dependency command configured",
                        completed=True,
                    )
                elif release_data.get("cache_hit") and not run.dry_run:
                    self._set_step(
                        run_id,
                        "DEPENDENCIES",
                        status="SKIPPED",
                        output="Dependency fingerprint unchanged; using the build cache",
                        completed=True,
                    )
                else:
                    if not run.dry_run:
                        release_cwd = (
                            f"{target_data['app_root']}/{target_data['releases_dir']}/"
                            f"{release_data['release_id']}"
                        )
                        outcome = agent.run_hook(
                            target_data, dependency_command, cwd=release_cwd, timeout=1800
                        )
                        if not outcome.ok:
                            raise DeploymentError(
                                f"Dependency installation failed: {outcome.output[:1000]}"
                            )
                    self._set_step(
                        run_id,
                        "DEPENDENCIES",
                        status="SUCCESS",
                        output="Dependencies installed",
                        completed=True,
                    )

                # 8. Migrations
                self._set_phase(run_id, "MIGRATE")
                self._set_step(run_id, "MIGRATE", status="RUNNING", started=True)
                with session_scope() as db:
                    row = db.get(DeploymentRun, run_id)
                    if row:
                        row.migration_plan = migration_plan
                if migration_plan.get("count"):
                    if not migration_plan.get("safe"):
                        self._set_step(
                            run_id,
                            "MIGRATE",
                            status="BLOCKED",
                            error="Unsafe destructive migration detected",
                            detail=migration_plan,
                            completed=True,
                        )
                        raise DeploymentUnsafeMigrationError(
                            "Destructive migrations cannot be deployed without a maintenance window",
                            details=migration_plan,
                        )
                    backup_command = str(target_data.get("backup_command") or "").strip()
                    if backup_command and not run.dry_run:
                        backup = agent.run_hook(target_data, backup_command, timeout=3600)
                        if not backup.ok:
                            raise DeploymentError(
                                f"Pre-migration backup failed: {backup.output[:1000]}"
                            )
                    migration_command = str(target_data.get("migration_command") or "").strip()
                    if migration_command and not run.dry_run:
                        release_cwd = (
                            f"{target_data['app_root']}/{target_data['releases_dir']}/"
                            f"{release_data['release_id']}"
                        )
                        outcome = agent.run_hook(
                            target_data, migration_command, cwd=release_cwd, timeout=3600
                        )
                        if not outcome.ok:
                            raise DeploymentError(
                                f"Migration failed: {outcome.output[:1000]}"
                            )
                    self._set_step(
                        run_id,
                        "MIGRATE",
                        status="SUCCESS",
                        output=f"Applied {migration_plan['count']} safe migration(s)",
                        detail=migration_plan,
                        completed=True,
                    )
                else:
                    self._set_step(
                        run_id,
                        "MIGRATE",
                        status="SKIPPED",
                        output="No migrations in this release",
                        completed=True,
                    )

                # 9. Switch
                self._check_cancel(run_id)
                self._set_phase(run_id, "SWITCH")
                self._set_step(run_id, "SWITCH", status="RUNNING", started=True)
                if not run.dry_run:
                    agent.switch(target_data, release_data["release_id"])
                switched = True
                self._set_phase(run_id, "SWITCH", cancellable=False)
                self._set_step(
                    run_id,
                    "SWITCH",
                    status="SUCCESS",
                    output=f"current -> releases/{release_data['release_id']}",
                    completed=True,
                )

                # 10. Reload
                self._set_phase(run_id, "RELOAD")
                self._set_step(run_id, "RELOAD", status="RUNNING", started=True)
                if not run.dry_run:
                    reload_outcome = agent.reload(target_data)
                    if not reload_outcome.ok:
                        raise DeploymentError(
                            f"Graceful reload failed: {reload_outcome.output[:1000]}"
                        )
                self._set_step(
                    run_id,
                    "RELOAD",
                    status="SUCCESS",
                    output=f"Reloaded {target_data.get('supervisor')} {target_data.get('service_name') or ''}".strip(),
                    completed=True,
                )

                # 11. Health gate with backoff
                self._set_phase(run_id, "HEALTH")
                self._set_step(run_id, "HEALTH", status="RUNNING", started=True)
                health: dict[str, Any] = {"ok": True, "checks": []}
                retries = max(0, _safe_int(target_data.get("health_retries"), 6))
                interval = max(1, _safe_int(target_data.get("health_interval_sec"), 5))
                for attempt in range(retries + 1):
                    health = (
                        {"ok": True, "checks": [{"name": "dry_run", "ok": True}], "release_id": release_data["release_id"]}
                        if run.dry_run
                        else agent.health(target_data, release_data["release_id"])
                    )
                    if health.get("ok"):
                        break
                    if attempt < retries:
                        time.sleep(interval)
                with session_scope() as db:
                    row = db.get(DeploymentRun, run_id)
                    if row:
                        row.health = health
                if not health.get("ok"):
                    self._set_step(
                        run_id,
                        "HEALTH",
                        status="FAILED",
                        output=json.dumps(health, default=_json_default)[:20_000],
                        error="Deep health gate failed",
                        detail=health,
                        completed=True,
                    )
                    raise DeploymentHealthError(
                        "Deep health gate failed after the switch",
                        details={"health": health},
                    )
                self._set_step(
                    run_id,
                    "HEALTH",
                    status="SUCCESS",
                    output=f"Health verified release {release_data['release_id']}",
                    detail=health,
                    completed=True,
                )

                # 11b. Smoke suite
                smoke = self._run_smoke(target_data, agent, run.dry_run)
                if smoke:
                    self._set_step(
                        run_id,
                        "HEALTH",
                        status="SUCCESS" if smoke.get("ok") else "FAILED",
                        output=json.dumps(smoke, default=_json_default)[:20_000],
                        detail=smoke,
                        completed=True,
                    )
                    if not smoke.get("ok"):
                        raise DeploymentHealthError(
                            "Post-deploy smoke suite failed", details={"smoke": smoke}
                        )

                # 12. Promote
                self._set_phase(run_id, "PROMOTE")
                self._set_step(run_id, "PROMOTE", status="RUNNING", started=True)
                self._promote(
                    target_data=target_data,
                    release_data=release_data,
                    channel_name=run.channel,
                    previous_release=previous_release,
                )
                self._set_step(
                    run_id,
                    "PROMOTE",
                    status="SUCCESS",
                    output=f"Promoted {release_data['release_id']} to {run.channel}",
                    completed=True,
                )

                # 13. Prune
                self._set_phase(run_id, "PRUNE")
                self._set_step(run_id, "PRUNE", status="RUNNING", started=True)
                keep = self._retention_keep(target_data, release_data["release_id"], previous_release)
                removed: list[str] = []
                if not run.dry_run:
                    removed = agent.prune(target_data, keep)
                self._set_step(
                    run_id,
                    "PRUNE",
                    status="SUCCESS",
                    output=f"Kept {len(keep)} release(s); removed {len(removed)}",
                    detail={"keep": keep, "removed": removed},
                    completed=True,
                )

                # 14. Notify
                self._set_phase(run_id, "NOTIFY")
                self._notify(
                    target_data,
                    event="succeeded",
                    run_id=run_id,
                    message=f"Deployment {release_data['release_id']} to {target_data['name']} succeeded",
                )
                self._set_step(
                    run_id,
                    "NOTIFY",
                    status="SUCCESS",
                    output="Deployment notifications dispatched",
                    completed=True,
                )

            completed_at = utcnow()
            with session_scope() as db:
                row = db.get(DeploymentRun, run_id)
                if row:
                    row.status = "SUCCEEDED"
                    row.outcome = "SUCCESS"
                    row.phase = "COMPLETE"
                    row.completed_at = completed_at
                    row.duration_ms = int((completed_at - started).total_seconds() * 1000)
                    row.cancellable = False
                db.flush()
            self._emit(
                action="deployment.run.succeeded",
                message=f"Deployment {release_data['release_id']} to '{target_data['name']}' succeeded",
                run=self.get_run(run_id),
                payload={"duration_ms": int((completed_at - started).total_seconds() * 1000)},
            )
            self._publish("run.succeeded", run_id=run_id)
            return self.get_run(run_id)
        except DeploymentCancelledError as exc:
            self._finish_run(run_id, started, status="CANCELLED", outcome="CANCELLED", error=str(exc))
            self._emit(
                action="deployment.run.cancelled",
                message=f"Deployment run {run_id} cancelled",
                run=self.get_run(run_id),
                level="WARNING",
            )
            raise
        except Exception as exc:
            rolled_back = False
            after_switch = switched
            if after_switch and previous_release and migration_plan.get("safe", True):
                rolled_back = self._rollback_in_place(
                    run_id=run_id,
                    target_data=target_data,
                    release_data=release_data,
                    previous_release=previous_release,
                    agent=agent,
                    dry_run=run.dry_run,
                    channel_name=run.channel,
                )
            status = "ROLLED_BACK" if rolled_back else "FAILED"
            outcome = "ROLLED_BACK" if rolled_back else ("NEEDS_ATTENTION" if after_switch else "FAILED")
            self._finish_run(run_id, started, status=status, outcome=outcome, error=str(exc)[:4000])
            self._notify(
                target_data,
                event="rolled_back" if rolled_back else "failed",
                run_id=run_id,
                message=(
                    f"Deployment {release_data['release_id']} to {target_data['name']} "
                    f"{'rolled back' if rolled_back else 'failed'}: {str(exc)[:500]}"
                ),
                severity="critical" if not rolled_back else "warning",
            )
            self._emit(
                action="deployment.run.failed",
                message=f"Deployment {release_data['release_id']} to '{target_data['name']}' failed: {str(exc)[:500]}",
                run=self.get_run(run_id),
                level="ERROR",
                payload={
                    "rolled_back": rolled_back,
                    "needs_attention": after_switch and not rolled_back,
                    "phase": self._current_phase(run_id),
                },
            )
            self._publish(
                "run.failed",
                run_id=run_id,
                rolled_back=rolled_back,
                needs_attention=after_switch and not rolled_back,
            )
            return self.get_run(run_id)
        finally:
            with self._run_locks_lock:
                self._run_locks.pop(run_id, None)
            self._release_lock(lock_id)

    def _current_phase(self, run_id: str) -> str | None:
        with session_scope() as db:
            row = db.get(DeploymentRun, run_id)
            return row.phase if row else None

    def _finish_run(
        self,
        run_id: str,
        started: datetime,
        *,
        status: str,
        outcome: str,
        error: str | None = None,
    ) -> None:
        completed = utcnow()
        with session_scope() as db:
            row = db.get(DeploymentRun, run_id)
            if not row:
                return
            row.status = status
            row.outcome = outcome
            row.completed_at = completed
            row.duration_ms = int((completed - started).total_seconds() * 1000)
            row.error = (error or "")[:20_000] or None
            row.cancellable = False
            db.flush()

    def _run_smoke(
        self, target: dict[str, Any], agent: DeploymentAgent, dry_run: bool
    ) -> dict[str, Any]:
        checks = list(target.get("smoke_checks") or [])
        if not checks:
            return {}
        results: list[dict[str, Any]] = []
        for check in checks:
            if not isinstance(check, dict):
                continue
            name = str(check.get("name") or "smoke")
            command = str(check.get("command") or "").strip()
            expect = str(check.get("expect") or "").strip()
            if dry_run:
                results.append({"name": name, "ok": True, "detail": "dry run"})
                continue
            if command:
                outcome = agent.run_hook(
                    target,
                    command,
                    timeout=_safe_int(check.get("timeout"), int(self.settings.get("deployment_smoke_timeout_sec", 60))),
                )
                ok = outcome.ok and (not expect or expect in outcome.output)
                results.append({"name": name, "ok": ok, "detail": outcome.output[:1000]})
                continue
            url = str(check.get("url") or "").strip()
            if url:
                try:
                    response = httpx.get(url, timeout=float(check.get("timeout") or 30))
                    ok = response.status_code < 400 and (not expect or expect in response.text)
                    results.append({"name": name, "ok": ok, "detail": str(response.status_code)})
                except Exception as exc:
                    results.append({"name": name, "ok": False, "detail": str(exc)[:500]})
        return {"ok": all(item["ok"] for item in results), "checks": results}

    def _retention_keep(
        self, target: dict[str, Any], current: str, previous: str | None
    ) -> list[str]:
        keep = {current}
        if previous:
            keep.add(previous)
        if target.get("pinned_release_id"):
            keep.add(target["pinned_release_id"])
        with session_scope() as db:
            channels = (
                db.query(DeploymentChannel)
                .filter(DeploymentChannel.target_id == target["id"])
                .all()
            )
            for channel in channels:
                if channel.release_id:
                    keep.add(channel.release_id)
                if channel.pinned_release_id:
                    keep.add(channel.pinned_release_id)
            releases = (
                db.query(DeploymentRelease)
                .filter(DeploymentRelease.target_id == target["id"])
                .order_by(DeploymentRelease.built_at.desc())
                .limit(max(1, _safe_int(target.get("retention_count"), 5)))
                .all()
            )
            keep.update(row.release_id for row in releases)
        return sorted(keep)

    def _promote(
        self,
        *,
        target_data: dict[str, Any],
        release_data: dict[str, Any],
        channel_name: str,
        previous_release: str | None,
    ) -> None:
        with session_scope() as db:
            target = db.get(DeploymentTarget, target_data["id"])
            if target is None:
                return
            channel = (
                db.query(DeploymentChannel)
                .filter(
                    DeploymentChannel.target_id == target.id,
                    DeploymentChannel.name == channel_name,
                )
                .first()
            )
            if channel is None:
                channel = DeploymentChannel(
                    target_id=target.id,
                    name=channel_name,
                    release_id=release_data["release_id"],
                )
                db.add(channel)
            else:
                channel.release_id = release_data["release_id"]
            if not channel.app_root:
                target.previous_release_id = previous_release
                target.current_release_id = release_data["release_id"]
                target.last_deployed_at = utcnow()
            release = (
                db.query(DeploymentRelease)
                .filter(DeploymentRelease.release_id == release_data["release_id"])
                .first()
            )
            if release is not None:
                release.status = "PROMOTED"
            db.flush()

    def _rollback_in_place(
        self,
        *,
        run_id: str,
        target_data: dict[str, Any],
        release_data: dict[str, Any],
        previous_release: str,
        agent: DeploymentAgent | None,
        dry_run: bool,
        channel_name: str | None = None,
    ) -> bool:
        try:
            self._set_step(run_id, "ROLLBACK", status="RUNNING", started=True)
            if agent is not None and not dry_run:
                agent.switch(target_data, previous_release)
                agent.reload(target_data)
                health = agent.health(target_data, previous_release)
            else:
                health = {"ok": True, "checks": [{"name": "dry_run", "ok": True}]}
            with session_scope() as db:
                target = db.get(DeploymentTarget, target_data["id"])
                channel = (
                    db.query(DeploymentChannel)
                    .filter(
                        DeploymentChannel.target_id == target_data["id"],
                        DeploymentChannel.name == channel_name,
                    )
                    .first()
                    if channel_name
                    else None
                )
                if channel is not None and channel.app_root:
                    channel.release_id = previous_release
                elif target is not None:
                    target.current_release_id = previous_release
                    target.previous_release_id = release_data["release_id"]
                    target.last_deployed_at = utcnow()
                db.flush()
            ok = bool(health.get("ok"))
            self._set_step(
                run_id,
                "ROLLBACK",
                status="SUCCESS" if ok else "FAILED",
                output=f"Restored {previous_release}",
                detail=health,
                completed=True,
            )
            self._emit(
                action="deployment.rollback.automatic",
                message=f"Automatically rolled back '{target_data['name']}' to {previous_release}",
                run=self.get_run(run_id),
                level="WARNING",
                payload={"health": health},
            )
            return ok
        except Exception as exc:
            self._set_step(
                run_id,
                "ROLLBACK",
                status="FAILED",
                error=str(exc)[:2000],
                completed=True,
            )
            self._emit(
                action="deployment.rollback.failed",
                message=f"Automatic rollback failed for '{target_data['name']}': {str(exc)[:500]}",
                run=self.get_run(run_id),
                level="ERROR",
            )
            return False

    def rollback(
        self,
        target_id: str,
        *,
        release_id: str | None = None,
        actor: str = "operator",
        force: bool = False,
        wait: bool = False,
        channel: str | None = None,
    ) -> dict[str, Any]:
        target = self.get_target(target_id)
        if target.get("archived"):
            raise ConflictError("Target is archived")
        channel_row = self._channel(target["id"], channel) if channel else None
        if channel_row and channel_row.get("app_root"):
            target = {**target, "app_root": channel_row["app_root"]}
        target_release = release_id or target.get("previous_release_id")
        if not target_release:
            raise ValidationError("There is no previous release to roll back to")
        release = self.get_release(target_release)
        plan = self.migration_plan(release["release_id"])
        if not plan.get("safe") and not force:
            raise DeploymentUnsafeMigrationError(
                "Rollback crosses an unsafe migration; operator force is required",
                details=plan,
            )
        if not plan.get("safe") and force and not bool(
            self.settings.get("deployment_allow_force_rollback", False)
        ):
            raise DeploymentUnsafeMigrationError(
                "Forced rollback is disabled in settings", details=plan
            )
        lock_id = self._acquire_lock(target["id"], owner=actor, reason="rollback")
        run: dict[str, Any] | None = None
        try:
            with session_scope() as db:
                row = DeploymentRun(
                    target_id=target["id"],
                    release_id=release["release_id"],
                    channel=channel or target["default_channel"],
                    phase="ROLLBACK",
                    status="ROLLING_BACK",
                    trigger="rollback",
                    actor_type="OPERATOR",
                    actor_name=actor,
                    correlation_id=f"dep-{utcnow().strftime('%Y%m%d%H%M%S')}-{secrets.token_hex(4)}",
                    strategy=target["strategy"],
                    cancellable=False,
                    started_at=utcnow(),
                    rollback_release_id=release["release_id"],
                    rollback_of=target.get("current_release_id"),
                    migration_plan=plan,
                    meta={"forced": force},
                )
                db.add(row)
                db.flush()
                for index, (phase, label) in enumerate(PHASES):
                    db.add(
                        DeploymentStep(
                            run_id=row.id,
                            phase=phase,
                            label=label,
                            status="PENDING",
                            order_index=index,
                        )
                    )
                run = self._run_public(row)
            self._rollback_steps(run["id"], target, release, actor, channel)
            if wait:
                return self.get_run(run["id"])
            return self.get_run(run["id"])
        finally:
            self._release_lock(lock_id)

    def _rollback_steps(
        self,
        run_id: str,
        target: dict[str, Any],
        release: dict[str, Any],
        actor: str,
        channel: str | None,
    ) -> None:
        started = utcnow()
        try:
            with self._transport(target) as agent:
                self._set_step(run_id, "PREFLIGHT", status="RUNNING", started=True)
                agent.ensure_layout(target)
                preflight = agent.preflight(target)
                self._set_step(
                    run_id,
                    "PREFLIGHT",
                    status="SUCCESS" if preflight.get("ok") else "FAILED",
                    detail=preflight,
                    completed=True,
                )
                if not preflight.get("ok"):
                    raise DeploymentError("Rollback preflight failed")
                self._set_step(run_id, "SWITCH", status="RUNNING", started=True)
                agent.switch(target, release["release_id"])
                self._set_step(
                    run_id,
                    "SWITCH",
                    status="SUCCESS",
                    output=f"current -> releases/{release['release_id']}",
                    completed=True,
                )
                self._set_step(run_id, "RELOAD", status="RUNNING", started=True)
                reload_outcome = agent.reload(target)
                if not reload_outcome.ok:
                    raise DeploymentError(f"Reload failed: {reload_outcome.output[:1000]}")
                self._set_step(run_id, "RELOAD", status="SUCCESS", completed=True)
                self._set_step(run_id, "HEALTH", status="RUNNING", started=True)
                health = agent.health(target, release["release_id"])
                self._set_step(
                    run_id,
                    "HEALTH",
                    status="SUCCESS" if health.get("ok") else "FAILED",
                    detail=health,
                    completed=True,
                )
                if not health.get("ok"):
                    raise DeploymentHealthError("Rolled-back release failed health verification")
            with session_scope() as db:
                row = db.get(DeploymentTarget, target["id"])
                if row is not None:
                    channel_db = (
                        db.query(DeploymentChannel)
                        .filter(
                            DeploymentChannel.target_id == row.id,
                            DeploymentChannel.name == channel,
                        )
                        .first()
                        if channel
                        else None
                    )
                    if channel_db is not None and channel_db.app_root:
                        channel_db.release_id = release["release_id"]
                    else:
                        row.previous_release_id = row.current_release_id
                        row.current_release_id = release["release_id"]
                        row.last_deployed_at = utcnow()
                if channel:
                    channel_row = (
                        db.query(DeploymentChannel)
                        .filter(
                            DeploymentChannel.target_id == target["id"],
                            DeploymentChannel.name == channel,
                        )
                        .first()
                    )
                    if channel_row is not None:
                        channel_row.release_id = release["release_id"]
                db.flush()
            completed = utcnow()
            with session_scope() as db:
                row = db.get(DeploymentRun, run_id)
                if row:
                    row.status = "SUCCEEDED"
                    row.outcome = "ROLLED_BACK"
                    row.phase = "COMPLETE"
                    row.completed_at = completed
                    row.duration_ms = int((completed - started).total_seconds() * 1000)
                db.flush()
            self._emit(
                action="deployment.rollback.succeeded",
                message=f"Rolled back '{target['name']}' to {release['release_id']}",
                run=self.get_run(run_id),
                actor_name=actor,
            )
        except Exception as exc:
            self._finish_run(
                run_id, started, status="FAILED", outcome="ROLLBACK_FAILED", error=str(exc)[:4000]
            )
            self._emit(
                action="deployment.rollback.failed",
                message=f"Rollback of '{target['name']}' failed: {str(exc)[:500]}",
                run=self.get_run(run_id),
                actor_name=actor,
                level="ERROR",
            )

    # ------------------------------------------------------------------
    # Locks
    # ------------------------------------------------------------------
    def _acquire_lock(
        self,
        target_id: str,
        *,
        run_id: str | None = None,
        owner: str = "operator",
        reason: str | None = None,
    ) -> str:
        now = utcnow()
        ttl = max(60, _safe_int(self.settings.get("deployment_lock_ttl_sec"), 1800))
        with session_scope() as db:
            stale = (
                db.query(DeploymentLock)
                .filter(
                    DeploymentLock.target_id == target_id,
                    DeploymentLock.status == "ACTIVE",
                    DeploymentLock.expires_at < now,
                )
                .all()
            )
            for row in stale:
                row.status = "EXPIRED"
                row.released_at = now
                row.released_by = "system"
            db.flush()
            row = DeploymentLock(
                target_id=target_id,
                run_id=run_id,
                owner=owner,
                reason=reason,
                status="ACTIVE",
                acquired_at=now,
                heartbeat_at=now,
                expires_at=now + timedelta(seconds=ttl),
            )
            db.add(row)
            try:
                db.flush()
            except IntegrityError as exc:
                raise DeploymentLockedError(
                    "Another deployment currently holds the target lock"
                ) from exc
            lock_id = row.id
        self._publish("lock.acquired", target_id=target_id, lock_id=lock_id, run_id=run_id)
        return lock_id

    def _release_lock(self, lock_id: str | None, *, status: str = "RELEASED") -> None:
        if not lock_id:
            return
        with session_scope() as db:
            row = db.get(DeploymentLock, lock_id)
            if row is None or row.status != "ACTIVE":
                return
            row.status = status
            row.released_at = utcnow()
            row.released_by = "deployment"
            db.flush()
        self._publish("lock.released", lock_id=lock_id)

    def list_locks(self) -> list[dict[str, Any]]:
        with session_scope() as db:
            rows = (
                db.query(DeploymentLock)
                .order_by(DeploymentLock.acquired_at.desc())
                .limit(200)
                .all()
            )
            return [self._lock_public(row) for row in rows]

    def break_lock(self, lock_id: str, *, actor: str = "operator", note: str | None = None) -> dict[str, Any]:
        with session_scope() as db:
            row = db.get(DeploymentLock, lock_id)
            if row is None:
                raise NotFoundError("Deployment lock not found")
            row.status = "BROKEN"
            row.released_at = utcnow()
            row.released_by = actor
            row.note = note
            db.flush()
            data = self._lock_public(row)
        self._emit(
            action="deployment.lock.broken",
            message=f"Broke deployment lock {lock_id}",
            actor_name=actor,
            level="WARNING",
            payload={"note": note},
        )
        self._publish("lock.broken", lock=data)
        return data

    # ------------------------------------------------------------------
    # Approvals
    # ------------------------------------------------------------------
    def list_approvals(self, *, status: str | None = None) -> list[dict[str, Any]]:
        with session_scope() as db:
            query = db.query(DeploymentApproval)
            if status:
                query = query.filter(DeploymentApproval.status == status)
            rows = query.order_by(DeploymentApproval.created_at.desc()).limit(200).all()
            names = {
                row.id: row.name
                for row in db.query(DeploymentTarget)
                .filter(DeploymentTarget.id.in_([row.target_id for row in rows]))
                .all()
            } if rows else {}
            return [
                self._approval_public(row, names.get(row.target_id)) for row in rows
            ]

    def _approval_row(self, approval_id: str) -> DeploymentApproval:
        with session_scope() as db:
            row = db.get(DeploymentApproval, approval_id)
            if row is None:
                raise DeploymentApprovalNotFoundError("Deployment approval not found")
            db.expunge(row)
            return row

    def decide_approval(
        self,
        approval_id: str,
        *,
        approved: bool,
        actor: str = "operator",
        note: str | None = None,
        wait: bool = False,
    ) -> dict[str, Any]:
        with session_scope() as db:
            row = db.get(DeploymentApproval, approval_id)
            if row is None:
                raise DeploymentApprovalNotFoundError("Deployment approval not found")
            if row.status in {"REJECTED", "EXPIRED"}:
                raise ConflictError(f"Approval is already {row.status.lower()}")
            if row.status == "APPROVED":
                return self._approval_public(row)
            approvals = list(row.approvals or [])
            if not approved:
                row.status = "REJECTED"
                row.decided_at = utcnow()
                row.decision_note = note
                if row.run_id:
                    run_row = db.get(DeploymentRun, row.run_id)
                    if run_row is not None and run_row.status in {"BLOCKED", "PENDING"}:
                        run_row.status = "REJECTED"
                        run_row.outcome = "REJECTED"
                        run_row.phase = "REJECTED"
                        run_row.completed_at = utcnow()
                        run_row.error = note or "Deployment approval was rejected"
                db.flush()
                public = self._approval_public(row)
                run_id = row.run_id
            else:
                if any(item.get("by") == actor for item in approvals):
                    raise ConflictError("The same operator cannot approve twice")
                approvals.append({"by": actor, "at": _iso(utcnow()), "note": note})
                row.approvals = approvals
                if len(approvals) >= max(1, row.required_approvals):
                    row.status = "APPROVED"
                    row.decided_at = utcnow()
                    row.decision_note = note
                else:
                    row.status = "PENDING_APPROVAL"
                db.flush()
                public = self._approval_public(row)
                run_id = row.run_id if row.status == "APPROVED" else None
        self._emit(
            action="deployment.approval.decided",
            message=f"Deployment approval {approval_id} {'approved' if approved else 'rejected'}",
            actor_name=actor,
            level="INFO" if approved else "WARNING",
            payload={"approval_id": approval_id, "note": note, "status": public["status"]},
        )
        self._publish("approval.decided", approval=public)
        if run_id and approved:
            if wait:
                self._execute_run(run_id)
            else:
                thread = threading.Thread(
                    target=self._safe_execute, args=(run_id,), daemon=True
                )
                thread.start()
        return public

    # ------------------------------------------------------------------
    # Schedules
    # ------------------------------------------------------------------
    def list_schedules(self) -> list[dict[str, Any]]:
        with session_scope() as db:
            rows = db.query(DeploymentSchedule).order_by(DeploymentSchedule.created_at.desc()).all()
            return [self._schedule_public(row) for row in rows]

    def create_schedule(self, data: dict[str, Any], *, actor: str = "operator") -> dict[str, Any]:
        target = self.get_target(str(data.get("target_id") or ""))
        row = DeploymentSchedule(
            name=str(data.get("name") or "Deployment window")[:120],
            target_id=target["id"],
            channel=str(data.get("channel") or target["default_channel"]),
            kind=str(data.get("kind") or "daily"),
            cron=data.get("cron"),
            timezone=str(data.get("timezone") or self.settings.get("deployment_schedule_timezone", "local")),
            days=list(data.get("days") or []),
            window_start=data.get("window_start"),
            window_end=data.get("window_end"),
            at=datetime.fromisoformat(str(data["at"])) if data.get("at") else None,
            release_mode=str(data.get("release_mode") or "latest"),
            release_id=data.get("release_id"),
            enabled=bool(data.get("enabled", True)),
            created_by=actor,
        )
        row.next_run_at = self._next_occurrence(self._schedule_public(row), utcnow())
        with session_scope() as db:
            db.add(row)
            db.flush()
            public = self._schedule_public(row)
        self._emit(
            action="deployment.schedule.created",
            message=f"Created deployment schedule '{public['name']}'",
            target_id=target["id"],
            actor_name=actor,
        )
        self._publish("schedule.created", schedule=public)
        return public

    def update_schedule(
        self, schedule_id: str, data: dict[str, Any], *, actor: str = "operator"
    ) -> dict[str, Any]:
        with session_scope() as db:
            row = db.get(DeploymentSchedule, schedule_id)
            if row is None:
                raise NotFoundError("Deployment schedule not found")
            for key in ("name", "channel", "kind", "cron", "timezone", "days", "window_start", "window_end", "release_mode", "release_id", "enabled"):
                if key in data:
                    setattr(row, key, data[key])
            if data.get("at"):
                row.at = datetime.fromisoformat(str(data["at"]))
            public = self._schedule_public(row)
            row.next_run_at = self._next_occurrence(public, utcnow())
            db.flush()
            public = self._schedule_public(row)
        self._publish("schedule.updated", schedule=public)
        return public

    def delete_schedule(self, schedule_id: str) -> None:
        with session_scope() as db:
            row = db.get(DeploymentSchedule, schedule_id)
            if row is None:
                raise NotFoundError("Deployment schedule not found")
            db.delete(row)
        self._publish("schedule.deleted", schedule_id=schedule_id)

    def sweep_schedules(self) -> dict[str, int]:
        now = utcnow()
        fired = 0
        with session_scope() as db:
            rows = (
                db.query(DeploymentSchedule)
                .filter(
                    DeploymentSchedule.enabled.is_(True),
                    DeploymentSchedule.next_run_at.isnot(None),
                    DeploymentSchedule.next_run_at <= now,
                )
                .all()
            )
            due = [self._schedule_public(row) for row in rows]
        for schedule in due:
            try:
                release_id = self._schedule_release(schedule)
                if not release_id:
                    self._advance_schedule(schedule["id"], now)
                    continue
                run = self.start_deployment(
                    target_id=schedule["target_id"],
                    release_id=release_id,
                    channel=schedule["channel"],
                    trigger="schedule",
                    actor_name=f"schedule:{schedule['name']}",
                    wait=False,
                )
                self._advance_schedule(schedule["id"], now, run_id=run["id"])
                fired += 1
            except Exception:
                logger.exception("Scheduled deployment %s failed to start", schedule["id"])
                self._advance_schedule(schedule["id"], now)
        return {"fired": fired}

    def _schedule_release(self, schedule: dict[str, Any]) -> str | None:
        if schedule.get("release_mode") == "pinned" and schedule.get("release_id"):
            return schedule["release_id"]
        if schedule.get("release_mode") == "channel":
            channel = self._channel(schedule["target_id"], schedule["channel"])
            if channel and channel.get("release_id"):
                return channel["release_id"]
        target = self.get_target(schedule["target_id"])
        releases = self.list_releases(target_id=target["id"], limit=1)
        return releases[0]["release_id"] if releases else None

    def _advance_schedule(
        self, schedule_id: str, after: datetime, *, run_id: str | None = None
    ) -> None:
        with session_scope() as db:
            row = db.get(DeploymentSchedule, schedule_id)
            if row is None:
                return
            public = self._schedule_public(row)
            row.next_run_at = self._next_occurrence(public, after + timedelta(seconds=1))
            row.last_run_at = after
            if run_id:
                row.last_run_id = run_id
            if public.get("kind") == "once":
                row.enabled = False
            db.flush()

    def _next_occurrence(
        self, schedule: dict[str, Any], after: datetime
    ) -> datetime | None:
        kind = schedule.get("kind") or "daily"
        if kind == "once":
            at = schedule.get("at")
            if not at:
                return None
            value = datetime.fromisoformat(str(at))
            return value if _aware(value) > after else None
        if kind == "cron" and schedule.get("cron"):
            return self._next_cron(str(schedule["cron"]), after)
        days = schedule.get("days") or []
        allowed = {day.lower()[:3] for day in days} or set()
        start = str(schedule.get("window_start") or "02:00")
        try:
            hour, minute = [int(part) for part in start.split(":", 1)]
        except (TypeError, ValueError):
            hour, minute = 2, 0
        cursor = (after + timedelta(minutes=1)).replace(second=0, microsecond=0)
        for _ in range(60 * 24 * 370):
            weekday = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"][cursor.weekday()]
            if (not allowed or weekday in allowed) and (
                cursor.hour > hour or (cursor.hour == hour and cursor.minute >= minute)
            ):
                return cursor
            cursor += timedelta(minutes=1)
        return None

    @staticmethod
    def _next_cron(expression: str, after: datetime) -> datetime | None:
        fields = expression.split()
        if len(fields) != 5:
            return None

        def match(value: int, field: str, minimum: int, maximum: int) -> bool:
            if field == "*":
                return True
            for part in field.split(","):
                step = 1
                if "/" in part:
                    part, step_raw = part.split("/", 1)
                    step = max(1, _safe_int(step_raw, 1))
                if part in {"*", ""}:
                    start, end = minimum, maximum
                elif "-" in part:
                    start_raw, end_raw = part.split("-", 1)
                    start, end = _safe_int(start_raw, minimum), _safe_int(end_raw, maximum)
                else:
                    start = end = _safe_int(part, minimum)
                if start <= value <= end and (value - start) % step == 0:
                    return True
            return False

        cursor = (after + timedelta(minutes=1)).replace(second=0, microsecond=0)
        for _ in range(60 * 24 * 370):
            weekday = (cursor.weekday() + 1) % 7  # cron Sunday = 0
            if (
                match(cursor.minute, fields[0], 0, 59)
                and match(cursor.hour, fields[1], 0, 23)
                and match(cursor.day, fields[2], 1, 31)
                and match(cursor.month, fields[3], 1, 12)
                and match(weekday, fields[4], 0, 6)
            ):
                return cursor
            cursor += timedelta(minutes=1)
        return None

    # ------------------------------------------------------------------
    # Rollouts
    # ------------------------------------------------------------------
    def list_rollouts(self) -> list[dict[str, Any]]:
        with session_scope() as db:
            rows = db.query(DeploymentRollout).order_by(DeploymentRollout.created_at.desc()).all()
            return [self._rollout_public(row) for row in rows]

    def get_rollout(self, rollout_id: str) -> dict[str, Any]:
        with session_scope() as db:
            row = db.get(DeploymentRollout, rollout_id)
            if row is None:
                raise NotFoundError("Deployment rollout not found")
            data = self._rollout_public(row)
            runs = (
                db.query(DeploymentRun)
                .filter(DeploymentRun.rollout_id == row.id)
                .order_by(DeploymentRun.created_at.asc())
                .all()
            )
            data["runs"] = [self._run_public(item) for item in runs]
            return data

    def create_rollout(
        self, data: dict[str, Any], *, actor: str = "operator", wait: bool = False
    ) -> dict[str, Any]:
        release_id = str(data.get("release_id") or "").strip()
        if not release_id:
            raise ValidationError("release_id is required")
        target_ids = [str(item) for item in (data.get("target_ids") or []) if str(item)]
        if not target_ids:
            raise ValidationError("At least one target is required")
        for target_id in target_ids:
            self.get_target(target_id)
        strategy = str(data.get("strategy") or "canary")
        if strategy not in {"canary", "parallel"}:
            raise ValidationError("strategy must be canary or parallel")
        canary_target = str(data.get("canary_target_id") or target_ids[0])
        if strategy == "canary":
            target_ids = [canary_target] + [item for item in target_ids if item != canary_target]
        row = DeploymentRollout(
            name=str(data.get("name") or "Fleet rollout")[:120],
            release_id=release_id,
            target_ids=target_ids,
            strategy=strategy,
            max_parallel=max(1, _safe_int(data.get("max_parallel"), 1)),
            halt_on_failure=bool(data.get("halt_on_failure", True)),
            canary_target_id=canary_target if strategy == "canary" else None,
            channel=str(data.get("channel") or "stable"),
            created_by=actor,
        )
        with session_scope() as db:
            db.add(row)
            db.flush()
            public = self._rollout_public(row)
        self._emit(
            action="deployment.rollout.created",
            message=f"Created rollout '{public['name']}' for {len(target_ids)} target(s)",
            release_id=release_id,
            actor_name=actor,
        )
        self._publish("rollout.created", rollout=public)
        if wait:
            return self.execute_rollout(public["id"])
        thread = threading.Thread(
            target=self._safe_rollout, args=(public["id"],), daemon=True
        )
        thread.start()
        return public

    def _safe_rollout(self, rollout_id: str) -> None:
        try:
            self.execute_rollout(rollout_id)
        except Exception:
            logger.exception("Rollout %s failed", rollout_id)

    def execute_rollout(self, rollout_id: str) -> dict[str, Any]:
        with session_scope() as db:
            row = db.get(DeploymentRollout, rollout_id)
            if row is None:
                raise NotFoundError("Deployment rollout not found")
            if row.status not in {"PENDING", "RUNNING"}:
                return self._rollout_public(row)
            row.status = "RUNNING"
            row.started_at = utcnow()
            db.flush()
            public = self._rollout_public(row)
        results: list[dict[str, Any]] = []
        halted = False
        try:
            if public["strategy"] == "canary" and public.get("canary_target_id"):
                canary_run = self.start_deployment(
                    target_id=public["canary_target_id"],
                    release_id=public["release_id"],
                    channel=public["channel"],
                    trigger="rollout",
                    actor_name=f"rollout:{public['name']}",
                    canary=True,
                    wait=True,
                    rollout_id=public["id"],
                )
                results.append(canary_run)
                if canary_run.get("status") not in {"SUCCEEDED", "ROLLED_BACK"} and public["halt_on_failure"]:
                    halted = True
            remaining = [item for item in public["target_ids"] if item != public.get("canary_target_id")]
            if not halted and remaining:
                if public["max_parallel"] <= 1 or public["strategy"] == "canary":
                    for target_id in remaining:
                        run = self.start_deployment(
                            target_id=target_id,
                            release_id=public["release_id"],
                            channel=public["channel"],
                            trigger="rollout",
                            actor_name=f"rollout:{public['name']}",
                            wait=True,
                            rollout_id=public["id"],
                        )
                        results.append(run)
                        if run.get("status") not in {"SUCCEEDED", "ROLLED_BACK"} and public["halt_on_failure"]:
                            halted = True
                            break
                else:
                    from concurrent.futures import ThreadPoolExecutor

                    def _one(target_id: str) -> dict[str, Any]:
                        return self.start_deployment(
                            target_id=target_id,
                            release_id=public["release_id"],
                            channel=public["channel"],
                            trigger="rollout",
                            actor_name=f"rollout:{public['name']}",
                            wait=True,
                            rollout_id=public["id"],
                        )

                    with ThreadPoolExecutor(max_workers=min(public["max_parallel"], len(remaining))) as pool:
                        for run in pool.map(_one, remaining):
                            results.append(run)
            failed = [
                item for item in results if item.get("status") not in {"SUCCEEDED", "ROLLED_BACK"}
            ]
            status = "PARTIAL" if failed and not halted else ("FAILED" if failed else "SUCCEEDED")
            summary = {
                "targets": len(public["target_ids"]),
                "succeeded": len([item for item in results if item.get("status") == "SUCCEEDED"]),
                "failed": len(failed),
                "halted": halted,
                "results": [
                    {
                        "run_id": item.get("id"),
                        "target_id": item.get("target_id"),
                        "status": item.get("status"),
                    }
                    for item in results
                ],
            }
            with session_scope() as db:
                row = db.get(DeploymentRollout, rollout_id)
                if row:
                    row.status = status
                    row.summary = summary
                    row.child_run_ids = [item.get("id") for item in results if item.get("id")]
                    row.completed_at = utcnow()
                db.flush()
            self._emit(
                action=f"deployment.rollout.{status.lower()}",
                message=f"Rollout '{public['name']}' finished with status {status}",
                release_id=public["release_id"],
                payload=summary,
            )
            self._publish("rollout.finished", rollout_id=rollout_id, status=status, summary=summary)
        except Exception as exc:
            with session_scope() as db:
                row = db.get(DeploymentRollout, rollout_id)
                if row:
                    row.status = "FAILED"
                    row.summary = {"error": str(exc)[:2000]}
                    row.completed_at = utcnow()
                db.flush()
            raise
        return self.get_rollout(rollout_id)

    # ------------------------------------------------------------------
    # Parity, secrets, drift
    # ------------------------------------------------------------------
    def parity_check(self, *, source_target_id: str, target_id: str) -> dict[str, Any]:
        source = self.get_target(source_target_id)
        target = self.get_target(target_id)
        source_keys = set(source.get("env_keys") or [])
        target_keys = set(target.get("env_keys") or [])
        missing = sorted(source_keys - target_keys)
        extra = sorted(target_keys - source_keys)
        warnings: list[str] = []
        blockers: list[str] = []
        if source.get("stack") != target.get("stack"):
            warnings.append(
                f"stack differs: {source.get('stack')} -> {target.get('stack')}"
            )
        if source.get("supervisor") != target.get("supervisor"):
            warnings.append(
                f"supervisor differs: {source.get('supervisor')} -> {target.get('supervisor')}"
            )
        if missing:
            blockers.append(f"missing env keys: {', '.join(missing[:10])}")
        if not target.get("health_url"):
            blockers.append("target has no health URL")
        result = {
            "source_target_id": source["id"],
            "target_id": target["id"],
            "ok": not blockers,
            "missing_env_keys": missing,
            "extra_env_keys": extra,
            "warnings": warnings,
            "blockers": blockers,
        }
        self._emit(
            action="deployment.parity.checked",
            message=f"Parity check {source['name']} -> {target['name']}: "
            f"{'ok' if result['ok'] else 'blocked'}",
            target_id=target["id"],
            level="INFO" if result["ok"] else "WARNING",
            payload=result,
        )
        return result

    def rotate_secrets(
        self,
        target_id: str,
        *,
        keys: dict[str, str],
        actor: str = "operator",
        reload: bool = True,
    ) -> dict[str, Any]:
        if not keys:
            raise ValidationError("At least one secret key is required")
        target = self.get_target(target_id)
        result: dict[str, Any]
        with self._transport(target) as agent:
            result = agent.rotate_env(target, keys)
            reload_ok = None
            health = None
            if reload:
                outcome = agent.reload(target)
                reload_ok = outcome.ok
                if outcome.ok:
                    health = agent.health(
                        target, str(target.get("current_release_id") or "")
                    )
        with session_scope() as db:
            row = self._target_row(db, target_id)
            row.env_keys = sorted(set(list(row.env_keys or []) + list(keys)))
            db.flush()
        self._emit(
            action="deployment.secrets.rotated",
            message=f"Rotated {len(keys)} secret key(s) on '{target['name']}'",
            target_id=target_id,
            actor_name=actor,
            payload={
                "keys": sorted(keys),
                "reload_ok": reload_ok,
                "health_ok": (health or {}).get("ok"),
            },
        )
        return {
            **result,
            "reload_ok": reload_ok,
            "health": health,
        }

    # ------------------------------------------------------------------
    # Webhooks and notifications
    # ------------------------------------------------------------------
    def list_webhooks(self) -> list[dict[str, Any]]:
        with session_scope() as db:
            rows = db.query(DeploymentWebhook).order_by(DeploymentWebhook.name.asc()).all()
            return [self._webhook_public(row) for row in rows]

    def create_webhook(self, data: dict[str, Any], *, actor: str = "operator") -> dict[str, Any]:
        target = self.get_target(str(data.get("target_id") or ""))
        name = str(data.get("name") or "").strip()
        if not SAFE_NAME_RE.match(name):
            raise ValidationError("name must be 1-120 safe characters")
        secret = str(data.get("secret") or "").strip()
        if self.box is None:
            raise ValidationError("Secret storage is not configured")
        with session_scope() as db:
            if db.query(DeploymentWebhook).filter(DeploymentWebhook.name == name).count():
                raise ConflictError(f"A deployment webhook named '{name}' already exists")
            row = DeploymentWebhook(
                name=name,
                target_id=target["id"],
                channel=str(data.get("channel") or target["default_channel"]),
                secret_enc=self.box.encrypt(secret),  # type: ignore[arg-type]
                enabled=bool(data.get("enabled", True)),
                created_by=actor,
            )
            db.add(row)
            db.flush()
            public = self._webhook_public(row)
        self._emit(
            action="deployment.webhook.created",
            message=f"Created deployment webhook '{name}'",
            target_id=target["id"],
            actor_name=actor,
        )
        return public

    def delete_webhook(self, webhook_id: str, *, actor: str = "operator") -> None:
        with session_scope() as db:
            row = db.get(DeploymentWebhook, webhook_id)
            if row is None:
                raise NotFoundError("Deployment webhook not found")
            db.delete(row)
        self._emit(
            action="deployment.webhook.deleted",
            message=f"Deleted deployment webhook {webhook_id}",
            actor_name=actor,
        )

    def receive_webhook(
        self, name: str, *, body: bytes, signature: str | None
    ) -> dict[str, Any]:
        with session_scope() as db:
            row = (
                db.query(DeploymentWebhook)
                .filter(DeploymentWebhook.name == name)
                .first()
            )
            if row is None or not row.enabled:
                raise DeploymentWebhookError("Deployment webhook not found or disabled")
            secret = self.box.decrypt(row.secret_enc) if self.box else None
            target_id = row.target_id
            channel = row.channel
            webhook_id = row.id
        if not secret:
            raise DeploymentWebhookError("Deployment webhook secret is unavailable")
        expected = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
        supplied = (signature or "").strip()
        if supplied.startswith("sha256="):
            supplied = supplied[7:]
        if not supplied or not hmac.compare_digest(expected, supplied):
            raise DeploymentWebhookError("Deployment webhook signature is invalid")
        payload: dict[str, Any] = {}
        if body:
            with suppress(json.JSONDecodeError):
                payload = json.loads(body.decode("utf-8"))
        release_id = str(payload.get("release_id") or "").strip()
        if not release_id:
            channel_row = self._channel(target_id, channel)
            release_id = (channel_row or {}).get("release_id") or ""
        if not release_id:
            releases = self.list_releases(target_id=target_id, limit=1)
            release_id = releases[0]["release_id"] if releases else ""
        if not release_id:
            raise DeploymentWebhookError("No release is available for this webhook")
        run = self.start_deployment(
            target_id=target_id,
            release_id=release_id,
            channel=channel,
            trigger="webhook",
            actor_name=f"webhook:{name}",
        )
        with session_scope() as db:
            row = db.get(DeploymentWebhook, webhook_id)
            if row:
                row.last_received_at = utcnow()
                row.last_run_id = run["id"]
        return {"received": True, "run_id": run["id"], "release_id": release_id}

    def _notify(
        self,
        target: dict[str, Any],
        *,
        event: str,
        run_id: str,
        message: str,
        severity: str = "info",
    ) -> None:
        channels = target.get("notify_channels") or []
        if not channels or self.observability is None:
            return
        if event in {"started"} and not self.settings.get("deployment_notify_on_start", True):
            return
        if event in {"failed", "rolled_back"} and not self.settings.get(
            "deployment_notify_on_failure", True
        ):
            return
        try:
            self.observability.dispatch_alert(
                message=message,
                channels=channels,
                severity=severity,
                detail={"event": event, "run_id": run_id, "target": target.get("name")},
            )
        except Exception:
            logger.exception("Deployment notification failed")

    # ------------------------------------------------------------------
    # Overview
    # ------------------------------------------------------------------
    def overview(self) -> dict[str, Any]:
        since = utcnow() - timedelta(hours=24)
        with session_scope() as db:
            targets = db.query(DeploymentTarget).filter(DeploymentTarget.archived.is_(False)).count()
            releases = db.query(DeploymentRelease).count()
            runs_24h = db.query(DeploymentRun).filter(DeploymentRun.created_at >= since).count()
            succeeded = (
                db.query(DeploymentRun)
                .filter(DeploymentRun.created_at >= since, DeploymentRun.status == "SUCCEEDED")
                .count()
            )
            rolled_back = (
                db.query(DeploymentRun)
                .filter(DeploymentRun.created_at >= since, DeploymentRun.status == "ROLLED_BACK")
                .count()
            )
            failed = (
                db.query(DeploymentRun)
                .filter(
                    DeploymentRun.created_at >= since,
                    DeploymentRun.status.in_(["FAILED", "ROLLED_BACK"]),
                )
                .count()
            )
            pending = (
                db.query(DeploymentApproval)
                .filter(DeploymentApproval.status.in_(["PENDING", "PENDING_APPROVAL"]))
                .count()
            )
            locks = (
                db.query(DeploymentLock)
                .filter(DeploymentLock.status == "ACTIVE")
                .count()
            )
            drift = (
                db.query(DeploymentTarget)
                .filter(
                    DeploymentTarget.archived.is_(False),
                    DeploymentTarget.drift_status == "drift",
                )
                .count()
            )
            frozen = (
                db.query(DeploymentTarget)
                .filter(
                    DeploymentTarget.archived.is_(False),
                    DeploymentTarget.frozen.is_(True),
                )
                .count()
            )
            recent = (
                db.query(DeploymentRun)
                .order_by(DeploymentRun.created_at.desc())
                .limit(8)
                .all()
            )
            return {
                "targets": targets,
                "releases": releases,
                "deployments_24h": runs_24h,
                "success_rate": round((succeeded / runs_24h) * 100, 1) if runs_24h else 0.0,
                "rollbacks_24h": rolled_back,
                "failures_24h": failed,
                "pending_approvals": pending,
                "active_locks": locks,
                "drifting_targets": drift,
                "frozen_targets": frozen,
                "recent_runs": [self._run_public(row) for row in recent],
                "generated_at": _iso(utcnow()),
            }

    # ------------------------------------------------------------------
    # Retention and housekeeping
    # ------------------------------------------------------------------
    def prune_target(self, target_id: str, *, actor: str = "operator") -> dict[str, Any]:
        target = self.get_target(target_id)
        keep = self._retention_keep(
            target,
            str(target.get("current_release_id") or ""),
            target.get("previous_release_id"),
        )
        with self._transport(target) as agent:
            removed = agent.prune(target, keep)
        with session_scope() as db:
            old = (
                db.query(DeploymentRelease)
                .filter(
                    DeploymentRelease.target_id == target["id"],
                    DeploymentRelease.release_id.notin_(keep),
                )
                .all()
            )
            retained_ids = [row.release_id for row in old]
            for row in old:
                row.status = "ARCHIVED"
            db.flush()
        self._emit(
            action="deployment.retention.pruned",
            message=f"Pruned {len(removed)} release(s) from '{target['name']}'",
            target_id=target["id"],
            actor_name=actor,
            payload={"removed": removed, "archived_records": retained_ids},
        )
        return {"target_id": target["id"], "removed": removed, "keep": keep, "archived": retained_ids}

    def sweep(self) -> dict[str, int]:
        """Expire stale locks and fire due schedules."""
        now = utcnow()
        expired = 0
        with session_scope() as db:
            rows = (
                db.query(DeploymentLock)
                .filter(
                    DeploymentLock.status == "ACTIVE",
                    DeploymentLock.expires_at < now,
                )
                .all()
            )
            for row in rows:
                row.status = "EXPIRED"
                row.released_at = now
                row.released_by = "system"
                expired += 1
            db.flush()
        scheduled = self.sweep_schedules()
        return {"expired_locks": expired, "scheduled": scheduled.get("fired", 0)}

    def ensure_defaults(self) -> None:
        """Make sure every target has its declared default channel."""
        with session_scope() as db:
            targets = db.query(DeploymentTarget).all()
            for target in targets:
                exists = (
                    db.query(DeploymentChannel)
                    .filter(
                        DeploymentChannel.target_id == target.id,
                        DeploymentChannel.name == target.default_channel,
                    )
                    .count()
                )
                if not exists:
                    db.add(
                        DeploymentChannel(
                            target_id=target.id,
                            name=target.default_channel,
                            description="Default release channel",
                        )
                    )
            db.flush()

    def counts(self) -> dict[str, int]:
        with session_scope() as db:
            return {
                "deployment_targets": db.query(DeploymentTarget).count(),
                "deployment_releases": db.query(DeploymentRelease).count(),
                "deployment_runs": db.query(DeploymentRun).count(),
            }
