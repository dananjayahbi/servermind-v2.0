"""Ecosystem and adoption: templates, v1 import, demo fleet, docs, registry (ECO-01..ECO-10)."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import sys
import threading
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

from servermind.core.errors import NotFoundError, ValidationError
from servermind.sandbox.mock_ssh import MockSSHServer
from servermind.services.deployment import DeploymentService
from servermind.workflows.templates import build_default_templates

logger = logging.getLogger(__name__)

SLUG_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]*$")
MAX_REGISTRY_BYTES = 512 * 1024
MAX_DOC_BYTES = 4 * 1024 * 1024


@dataclass
class DemoFleet:
    servers: list[MockSSHServer] = field(default_factory=list)
    profiles: list[str] = field(default_factory=list)
    published: list[str] = field(default_factory=list)
    started_at: str = ""


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _slugify(value: str) -> str:
    slug = "".join(ch if ch.isalnum() else "-" for ch in value.lower()).strip("-")
    return slug or "entry"


def _markdown_summary(text: str) -> str:
    for block in text.split("\n\n"):
        clean = block.strip()
        if not clean or clean.startswith("#") or clean.startswith("|"):
            continue
        clean = re.sub(r"[*_`>#-]+", "", clean)
        clean = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", clean)
        if clean:
            return clean[:240]
    return ""


class EcosystemService:
    def __init__(
        self,
        *,
        paths: Any,
        settings: Any,
        audit: Any | None = None,
        broker: Any | None = None,
        profiles: Any | None = None,
        published: Any | None = None,
        workflows: Any | None = None,
        fleet: Any | None = None,
        deployments: Any | None = None,
        plugins: Any | None = None,
    ) -> None:
        self.paths = paths
        self.settings = settings
        self.audit = audit
        self.broker = broker
        self.profiles = profiles
        self.published = published
        self.workflows = workflows
        self.fleet = fleet
        self.deployments = deployments
        self.plugins = plugins
        self._lock = threading.RLock()
        self._demo = DemoFleet()
        self._registry_path = Path(paths.root) / "registry.json"
        self._demo_path = Path(paths.root) / "demo.json"
        self._plugin_dir = Path(paths.root) / "plugins"

    # ------------------------------------------------------------------
    # ECO-01: template gallery
    # ------------------------------------------------------------------
    def templates(self, *, kind: str | None = None, query: str | None = None) -> list[dict[str, Any]]:
        entries: list[dict[str, Any]] = []
        for template in build_default_templates():
            entries.append(
                {
                    "id": f"workflow:{template['id']}",
                    "kind": "workflow",
                    "title": template["name"],
                    "summary": template.get("description", ""),
                    "tags": list(template.get("tags") or []),
                    "difficulty": "intermediate",
                    "installable": True,
                    "payload": template,
                }
            )
        for preset in DeploymentService.presets():
            entries.append(
                {
                    "id": f"deploy:{preset['key']}",
                    "kind": "deploy",
                    "title": f"{preset.get('label') or preset['key']} recipe",
                    "summary": (
                        f"Build with `{preset.get('build_command') or 'your build'}`, "
                        f"ship `{preset.get('build_output_dir') or 'the artifact'}`, "
                        f"reload via {preset.get('supervisor') or 'your supervisor'}."
                    ),
                    "tags": ["deploy", str(preset.get("runtime") or "custom")],
                    "difficulty": "intermediate",
                    "installable": False,
                    "route": "/deployments",
                    "payload": preset,
                }
            )
        for runbook in self._runbook_templates():
            entries.append(
                {
                    "id": f"runbook:{runbook['id']}",
                    "kind": "runbook",
                    "title": runbook["title"],
                    "summary": runbook["summary"],
                    "tags": list(runbook["tags"]),
                    "difficulty": runbook["difficulty"],
                    "installable": True,
                    "requires": ["profile_id"],
                    "payload": runbook,
                }
            )
        for example in self._examples():
            entries.append(
                {
                    "id": f"example:{example['id']}",
                    "kind": "example",
                    "title": example["title"],
                    "summary": example["summary"],
                    "tags": list(example["tags"]),
                    "difficulty": "beginner",
                    "installable": False,
                    "payload": example,
                }
            )
        if kind:
            entries = [item for item in entries if item["kind"] == kind]
        if query:
            needle = query.strip().lower()
            entries = [
                item
                for item in entries
                if needle in item["title"].lower()
                or needle in item["summary"].lower()
                or any(needle in str(tag).lower() for tag in item["tags"])
            ]
        return entries

    def install_template(self, template_id: str, data: dict[str, Any] | None = None) -> dict[str, Any]:
        data = data or {}
        kind, _, key = str(template_id).partition(":")
        if not key:
            raise ValidationError("Template id must look like '<kind>:<key>'")
        if kind == "workflow":
            template = next(
                (item for item in build_default_templates() if item["id"] == key), None
            )
            if template is None:
                raise NotFoundError("Workflow template not found")
            if self.workflows is None:
                raise ValidationError("Workflow service is unavailable")
            payload = {
                "name": str(data.get("name") or template["name"])[:120],
                "description": template.get("description", ""),
                "tags": list(template.get("tags") or []),
                "nodes": template.get("nodes") or [],
                "edges": template.get("edges") or [],
                "variables": template.get("variables") or [],
                "inputs": template.get("inputs") or [],
                "outputs": template.get("outputs") or {},
                "limits": template.get("limits") or {},
            }
            created = self.workflows.create(payload)
            self._audit("ecosystem.template_installed", f"Installed workflow template {key}", created)
            return {"kind": "workflow", "created": created}
        if kind == "runbook":
            runbook = next((item for item in self._runbook_templates() if item["id"] == key), None)
            if runbook is None:
                raise NotFoundError("Runbook template not found")
            profile_id = str(data.get("profile_id") or "")
            if not profile_id:
                raise ValidationError("profile_id is required to install a runbook")
            if self.fleet is None:
                raise ValidationError("Fleet service is unavailable")
            created = self.fleet.create_runbook(
                profile_id,
                {
                    "title": str(data.get("title") or runbook["title"])[:120],
                    "content": runbook["content"],
                    "tags": list(runbook["tags"]),
                },
            )
            self._audit("ecosystem.template_installed", f"Installed runbook template {key}", created)
            return {"kind": "runbook", "created": created}
        raise ValidationError(f"Template kind '{kind}' cannot be installed")

    def _runbook_templates(self) -> list[dict[str, Any]]:
        return [
            {
                "id": "disk-pressure",
                "title": "Disk pressure triage",
                "summary": "Find what filled the disk, confirm it is safe to remove, and verify recovery.",
                "tags": ["disk", "triage", "linux"],
                "difficulty": "beginner",
                "content": "# Disk pressure triage\n\n1. `df -h` and `du -xh --max-depth=1 / | sort -h`\n2. Check journal size: `journalctl --disk-usage`\n3. Check container images and stopped containers.\n4. Remove only approved paths; never delete active data.\n5. Re-run `df -h` and confirm headroom is above 15%.\n",
            },
            {
                "id": "service-restart-verification",
                "title": "Service restart verification",
                "summary": "Restart one service, confirm the unit is active, and validate the health endpoint.",
                "tags": ["service", "systemd", "health"],
                "difficulty": "beginner",
                "content": "# Service restart verification\n\n1. `systemctl status {{service}} --no-pager`\n2. `systemctl restart {{service}}`\n3. `systemctl is-active {{service}}`\n4. `journalctl -u {{service}} -n 50 --no-pager`\n5. Curl the health endpoint and confirm a healthy response.\n",
            },
            {
                "id": "certificate-expiry",
                "title": "TLS certificate renewal check",
                "summary": "Inspect expiry, renew, reload, and verify the served certificate.",
                "tags": ["tls", "certificates", "renewal"],
                "difficulty": "intermediate",
                "content": "# TLS certificate renewal check\n\n1. `openssl x509 -enddate -noout -in /etc/ssl/{{domain}}.crt`\n2. Renew with your ACME client.\n3. Reload the web server.\n4. `openssl s_client -connect {{host}}:443 -servername {{domain}} </dev/null | openssl x509 -noout -dates`\n5. Confirm the new expiry is visible externally.\n",
            },
        ]

    def _examples(self) -> list[dict[str, Any]]:
        return [
            {
                "id": "reference-app",
                "title": "Reference multi-service app",
                "summary": "A realistic web + worker + database scenario with deploy recipes, workflows, and runbooks.",
                "tags": ["example", "deploy", "end-to-end"],
                "path": "examples/reference-app",
            },
            {
                "id": "workflow-starter",
                "title": "Workflow starter",
                "summary": "A small inspect-and-report workflow you can import and run against a sandbox.",
                "tags": ["example", "workflow"],
                "path": "examples/workflow-starter",
            },
            {
                "id": "webhook-consumer",
                "title": "Signed webhook consumer",
                "summary": "A minimal consumer that verifies the HMAC signature on delivered events.",
                "tags": ["example", "webhooks"],
                "path": "examples/webhook-consumer",
            },
        ]

    # ------------------------------------------------------------------
    # ECO-02: guided v1 import
    # ------------------------------------------------------------------
    def preview_v1_import(self, payload: dict[str, Any]) -> dict[str, Any]:
        data = self._validate_v1(payload)
        limit = int(self.settings.get("ecosystem_import_max_profiles", 500))
        profiles = list(data.get("server_profiles") or [])
        if len(profiles) > limit:
            raise ValidationError(f"Import exceeds the {limit} profile limit")
        seen: dict[tuple[str, int], str] = {}
        items: list[dict[str, Any]] = []
        valid = 0
        for raw in profiles:
            warnings: list[str] = []
            errors: list[str] = []
            name = str(raw.get("display_name") or "").strip()
            hostname = str(raw.get("hostname") or "").strip()
            username = str(raw.get("username") or "").strip()
            if not name:
                errors.append("display_name is required")
            if not hostname:
                errors.append("hostname is required")
            if not username:
                errors.append("username is required")
            port = raw.get("port", 22)
            try:
                port_int = int(port)
            except (TypeError, ValueError):
                errors.append("port must be a number")
                port_int = 22
            if not 1 <= port_int <= 65535:
                errors.append("port must be between 1 and 65535")
            key = (hostname.lower(), port_int)
            if key in seen:
                warnings.append(f"duplicate address of '{seen[key]}'")
            else:
                seen[key] = name or hostname
            auth = str(raw.get("auth_method") or "").strip().lower()
            password = bool(raw.get("password"))
            ppk = str(raw.get("ppk_file_path") or "").strip()
            if not auth:
                auth = "password" if password else "ppk"
                warnings.append(f"auth_method missing; inferred '{auth}'")
            if auth == "password" and not password:
                errors.append("password authentication requires a password")
            if auth in {"ppk", "certificate"} and not ppk:
                errors.append(f"{auth} authentication requires ppk_file_path")
            if ppk and not Path(ppk).expanduser().exists():
                warnings.append("ppk_file_path does not exist on this machine")
            if password:
                warnings.append("password will be encrypted at rest, not displayed")
            if raw.get("sudo_password"):
                warnings.append("sudo password will be encrypted separately")
            if raw.get("keepalive_transport_interval_sec") is not None:
                warnings.append("keepalive intervals are mapped to v2 defaults")
            if not errors:
                valid += 1
            items.append(
                {
                    "id": raw.get("id"),
                    "display_name": name,
                    "hostname": hostname,
                    "port": port_int,
                    "username": username,
                    "auth_method": auth,
                    "has_password": password,
                    "has_sudo_password": bool(raw.get("sudo_password")),
                    "ppk_file_path": ppk or None,
                    "environment": str(raw.get("environment") or "dev"),
                    "notes": str(raw.get("notes") or "")[:200],
                    "status": "ready" if not errors else "invalid",
                    "warnings": warnings,
                    "errors": errors,
                }
            )
        settings = data.get("app_settings") or {}
        mapped_settings: dict[str, Any] = {}
        if isinstance(settings.get("log_buffer_size"), int):
            mapped_settings["log_buffer_size"] = max(100, min(100000, settings["log_buffer_size"]))
        if isinstance(settings.get("log_max_file_size_mb"), int):
            mapped_settings["log_retention_note"] = (
                f"v1 rotated logs at {settings['log_max_file_size_mb']} MB"
            )
        if isinstance(settings.get("ipc_port"), int):
            mapped_settings["ignored"] = "v1 IPC port is not used in v2"
        return {
            "schema_version": data.get("schema_version"),
            "ok": valid == len(items) and bool(items),
            "counts": {"profiles": len(items), "valid": valid, "invalid": len(items) - valid},
            "profiles": items,
            "app_settings": mapped_settings,
            "warnings": [
                warning
                for item in items
                for warning in item["warnings"]
            ][:50],
            "note": "Preview only. Confirm to create profiles; publishing is optional and explicit.",
        }

    def import_v1(self, payload: dict[str, Any], *, publish: bool = False, actor: str = "operator") -> dict[str, Any]:
        preview = self.preview_v1_import(payload)
        if preview["counts"]["valid"] == 0:
            raise ValidationError(
                "No importable profiles",
                details={"errors": [item["errors"] for item in preview["profiles"] if item["errors"]]},
            )
        if self.profiles is None:
            raise ValidationError("Profile service is unavailable")
        items = {str(item["id"] or item["display_name"]): item for item in preview["profiles"]}
        created: list[dict[str, Any]] = []
        skipped: list[dict[str, Any]] = []
        for raw in payload.get("server_profiles") or []:
            entry = items.get(str(raw.get("id") or raw.get("display_name")))
            if entry is None or entry["status"] != "ready":
                skipped.append({"name": raw.get("display_name"), "reason": "invalid profile"})
                continue
            data = {
                "display_name": entry["display_name"],
                "hostname": entry["hostname"],
                "port": entry["port"],
                "username": entry["username"],
                "auth_method": entry["auth_method"],
                "ppk_file_path": entry["ppk_file_path"],
                "password": raw.get("password") or None,
                "sudo_password": raw.get("sudo_password") or None,
                "notes": entry["notes"] or None,
                "environment": "dev",
                "server_class": "imported",
                "tags": ["imported", "v1"],
            }
            try:
                profile = self.profiles.create(data)
            except Exception as exc:
                skipped.append({"name": entry["display_name"], "reason": str(exc)})
                continue
            created.append(profile)
            if publish and self.published is not None:
                try:
                    self.published.publish(
                        profile_id=profile["id"],
                        alias=_slugify(profile["display_name"]),
                        description="Imported from ServerMind v1.0",
                        auto_start=True,
                        actor_name=actor,
                    )
                except Exception as exc:
                    skipped.append(
                        {"name": entry["display_name"], "reason": f"publish failed: {exc}"}
                    )
        self._audit(
            "ecosystem.v1_import",
            f"Imported {len(created)} v1 profile(s)",
            {"created": len(created), "skipped": len(skipped), "publish": publish},
        )
        return {
            "created": len(created),
            "profiles": created,
            "skipped": skipped,
            "preview": preview["counts"],
        }

    def _validate_v1(self, payload: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(payload, dict):
            raise ValidationError("Import payload must be a JSON object")
        if "server_profiles" not in payload:
            raise ValidationError("Not a ServerMind v1.0 config: server_profiles is missing")
        if not isinstance(payload.get("server_profiles"), list):
            raise ValidationError("server_profiles must be a list")
        version = payload.get("schema_version")
        if version is not None and not isinstance(version, int):
            raise ValidationError("schema_version must be an integer")
        return payload

    # ------------------------------------------------------------------
    # ECO-03: demo mode with a fake fleet
    # ------------------------------------------------------------------
    def demo_status(self) -> dict[str, Any]:
        with self._lock:
            running = bool(self._demo.servers) and all(s.info()["running"] for s in self._demo.servers)
            return {
                "enabled": bool(self.settings.get("ecosystem_demo_enabled", True)),
                "running": running,
                "started_at": self._demo.started_at or None,
                "hosts": [server.info() for server in self._demo.servers],
                "profiles": list(self._demo.profiles),
                "published": list(self._demo.published),
                "leftover_marker": self._demo_path.exists() and not running,
                "note": "The demo fleet binds loopback only and never contacts a real host.",
            }

    def start_demo(self, *, hosts: int = 3, actor: str = "operator") -> dict[str, Any]:
        if not self.settings.get("ecosystem_demo_enabled", True):
            raise ValidationError("Demo mode is disabled by settings")
        hosts = max(1, min(5, int(hosts)))
        if self.profiles is None or self.published is None:
            raise ValidationError("Profile and published-server services are required")
        self.stop_demo(actor=actor)
        names = ["demo-web-1", "demo-web-2", "demo-worker-1", "demo-db-1", "demo-cache-1"]
        fleet = DemoFleet(started_at=_now())
        try:
            for index in range(hosts):
                alias = names[index % len(names)]
                root = Path(self.paths.root) / "demo" / alias
                server = MockSSHServer(
                    host="127.0.0.1",
                    username="demo",
                    password="demo",
                    root=root,
                )
                server.start()
                fleet.servers.append(server)
                profile = self.profiles.create(
                    {
                        "display_name": alias,
                        "hostname": "127.0.0.1",
                        "port": server.info()["port"],
                        "username": "demo",
                        "auth_method": "password",
                        "password": "demo",
                        "environment": "lab",
                        "server_class": "sandbox",
                        "tags": ["demo", "sandbox"],
                        "notes": "Demo fleet host. Loopback only.",
                    }
                )
                fleet.profiles.append(profile["id"])
                published = self.published.publish(
                    profile_id=profile["id"],
                    alias=alias,
                    description="Demo fleet host (loopback sandbox)",
                    auto_start=True,
                    actor_name=actor,
                )
                fleet.published.append(published["id"])
        except Exception:
            self._teardown_demo(fleet)
            raise
        with self._lock:
            self._demo = fleet
        self._demo_path.write_text(
            json.dumps(
                {
                    "started_at": fleet.started_at,
                    "profiles": fleet.profiles,
                    "published": fleet.published,
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        self._audit("ecosystem.demo_started", f"Started {hosts}-host demo fleet", {"hosts": hosts})
        return self.demo_status()

    def stop_demo(self, *, actor: str = "operator") -> dict[str, Any]:
        with self._lock:
            fleet = self._demo
            self._demo = DemoFleet()
        self._teardown_demo(fleet)
        self._demo_path.unlink(missing_ok=True)
        if fleet.profiles:
            self._audit(
                "ecosystem.demo_stopped",
                f"Stopped demo fleet with {len(fleet.profiles)} host(s)",
                {"profiles": len(fleet.profiles)},
            )
        return self.demo_status()

    def _teardown_demo(self, fleet: DemoFleet) -> None:
        for published_id in fleet.published:
            try:
                if self.published is not None:
                    self.published.unpublish(published_id, reason="demo-stopped")
            except Exception:
                logger.debug("Demo published server %s already gone", published_id)
        for profile_id in fleet.profiles:
            try:
                if self.profiles is not None:
                    self.profiles.delete(profile_id)
            except Exception:
                logger.debug("Demo profile %s still in use", profile_id)
        for server in fleet.servers:
            try:
                server.stop()
            except Exception:
                logger.debug("Demo mock server stop failed", exc_info=True)

    def startup_cleanup(self) -> dict[str, Any]:
        """Remove demo profiles left behind when the backend restarted."""
        if not self._demo_path.exists():
            return {"cleaned": 0}
        removed = 0
        try:
            marker = json.loads(self._demo_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            self._demo_path.unlink(missing_ok=True)
            return {"cleaned": 0}
        for published_id in marker.get("published") or []:
            try:
                if self.published is not None:
                    self.published.unpublish(published_id, reason="demo-restarted")
                    removed += 1
            except Exception:
                pass
        for profile_id in marker.get("profiles") or []:
            try:
                if self.profiles is not None:
                    self.profiles.delete(profile_id)
                    removed += 1
            except Exception:
                pass
        self._demo_path.unlink(missing_ok=True)
        if removed:
            self._audit(
                "ecosystem.demo_cleaned",
                "Removed demo fleet left over from a previous run",
                {"removed": removed},
            )
        return {"cleaned": removed}

    # ------------------------------------------------------------------
    # ECO-04: searchable docs
    # ------------------------------------------------------------------
    def doc_roots(self) -> list[Path]:
        candidates: list[Path] = []
        configured = str(self.settings.get("ecosystem_docs_dir") or "").strip()
        if configured:
            candidates.append(Path(configured))
        env_dir = str(os.environ.get("SERVERMIND_DOCS_DIR") or "").strip()
        if env_dir:
            candidates.append(Path(env_dir))
        candidates.append(Path(__file__).resolve().parents[3] / "docs")
        candidates.append(Path(sys.executable).parent / "docs")
        candidates.append(Path(sys.executable).parent.parent / "docs")
        candidates.append(Path.cwd() / "docs")
        candidates.append(Path(self.paths.root) / "docs")
        roots: list[Path] = []
        for candidate in candidates:
            try:
                if candidate.is_dir() and candidate not in roots:
                    roots.append(candidate)
            except OSError:
                continue
        return roots

    def _doc_files(self) -> dict[str, Path]:
        files: dict[str, Path] = {}
        for root in self.doc_roots():
            for path in sorted(root.glob("*.md")):
                slug = path.stem
                if slug not in files:
                    files[slug] = path
            for path in sorted(root.glob("walkthroughs/*.md")):
                slug = f"walkthroughs/{path.stem}"
                if slug not in files:
                    files[slug] = path
        return files

    def docs_index(self) -> list[dict[str, Any]]:
        entries: list[dict[str, Any]] = []
        for slug, path in self._doc_files().items():
            try:
                text = path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            title = next(
                (line.lstrip("# ").strip() for line in text.splitlines() if line.startswith("# ")),
                slug.replace("-", " ").title(),
            )
            headings = [
                line.lstrip("# ").strip()
                for line in text.splitlines()
                if line.startswith("## ")
            ]
            entries.append(
                {
                    "slug": slug,
                    "title": title,
                    "summary": _markdown_summary(text),
                    "headings": headings,
                    "words": len(text.split()),
                    "path": str(path),
                }
            )
        return sorted(entries, key=lambda item: item["title"].lower())

    def doc(self, slug: str) -> dict[str, Any]:
        if not SLUG_PATTERN.match(slug) or ".." in slug:
            raise ValidationError("Invalid documentation slug")
        files = self._doc_files()
        path = files.get(slug)
        if path is None:
            raise NotFoundError("Documentation page not found")
        if path.stat().st_size > MAX_DOC_BYTES:
            raise ValidationError("Documentation page is too large")
        text = path.read_text(encoding="utf-8", errors="replace")
        title = next(
            (line.lstrip("# ").strip() for line in text.splitlines() if line.startswith("# ")),
            slug,
        )
        return {"slug": slug, "title": title, "content": text, "path": str(path)}

    def search_docs(self, query: str, *, limit: int = 20) -> list[dict[str, Any]]:
        needle = str(query or "").strip().lower()
        if not needle:
            return []
        results: list[dict[str, Any]] = []
        for entry in self.docs_index():
            page = self.doc(entry["slug"])
            text = page["content"]
            lowered = text.lower()
            score = 0
            if needle in entry["title"].lower():
                score += 10
            score += lowered.count(needle)
            if score == 0:
                continue
            index = lowered.find(needle)
            start = max(0, index - 80)
            snippet = re.sub(r"\s+", " ", text[start : index + 160]).strip()
            results.append(
                {
                    "slug": entry["slug"],
                    "title": entry["title"],
                    "score": score,
                    "snippet": snippet,
                }
            )
        return sorted(results, key=lambda item: item["score"], reverse=True)[: max(1, min(50, limit))]

    # ------------------------------------------------------------------
    # ECO-05: walkthroughs
    # ------------------------------------------------------------------
    def walkthroughs(self) -> list[dict[str, Any]]:
        video_dir = next(
            (root / "walkthroughs" for root in self.doc_roots() if (root / "walkthroughs").is_dir()),
            None,
        )
        items = [
            {
                "id": "first-lease",
                "title": "Your first exclusive lease",
                "summary": "Publish a server, let an agent request access, approve it, and watch the lease expire.",
                "route": "/leases",
                "duration_sec": 180,
                "steps": [
                    "Open Fleet and confirm a published server exists.",
                    "Open Access and submit a request as a test agent.",
                    "Approve the request from Approvals.",
                    "Open Leases and note the TTL, capabilities, and audit trail.",
                ],
            },
            {
                "id": "first-workflow",
                "title": "Run an inspection workflow",
                "summary": "Install a workflow template, choose a sandbox target, and read its run timeline.",
                "route": "/workflows",
                "duration_sec": 240,
                "steps": [
                    "Install the workflow starter from the Ecosystem template gallery.",
                    "Pin the workflow to a sandbox or demo target.",
                    "Run it and open the execution timeline.",
                    "Inspect the checkpoint and retry controls.",
                ],
            },
            {
                "id": "first-deployment",
                "title": "Ship a zero-downtime release",
                "summary": "Create a target, build locally, transfer the artifact, switch, and verify health.",
                "route": "/deployments",
                "duration_sec": 300,
                "steps": [
                    "Create a deployment target on a sandbox host.",
                    "Pick the Next.js or custom preset.",
                    "Run the release and watch each phase complete.",
                    "Open the release registry and confirm the previous pointer.",
                ],
            },
            {
                "id": "agent-onboarding",
                "title": "Connect an AI agent",
                "summary": "Create an agent key, discover capabilities, request a lease, and run a command.",
                "route": "/connect",
                "duration_sec": 240,
                "steps": [
                    "Create an agent key with a tool profile.",
                    "Point your MCP client at the local endpoint.",
                    "Call get_capabilities, then claim_server.",
                    "Run a command and confirm the audit entry.",
                ],
            },
        ]
        for item in items:
            video = None
            if video_dir is not None:
                for suffix in (".mp4", ".webm"):
                    candidate = video_dir / f"{item['id']}{suffix}"
                    if candidate.is_file():
                        video = f"/api/v1/ecosystem/walkthroughs/{item['id']}/video"
                        break
            item["video_url"] = video
            item["has_video"] = bool(video)
        return items

    def walkthrough_video(self, walkthrough_id: str) -> tuple[Path, str]:
        if not SLUG_PATTERN.match(walkthrough_id):
            raise ValidationError("Invalid walkthrough id")
        for root in self.doc_roots():
            for suffix, media in ((".mp4", "video/mp4"), (".webm", "video/webm")):
                candidate = root / "walkthroughs" / f"{walkthrough_id}{suffix}"
                if candidate.is_file():
                    return candidate, media
        raise NotFoundError("Walkthrough video not found")

    # ------------------------------------------------------------------
    # ECO-06: community registry
    # ------------------------------------------------------------------
    def registry(self) -> list[dict[str, Any]]:
        entries = self._load_registry()
        merged = {entry["id"]: entry for entry in self._bundled_registry()}
        for entry in entries:
            merged[entry["id"]] = entry
        for entry in merged.values():
            entry.setdefault(
                "installable",
                entry["kind"] == "template"
                or bool(entry.get("source_url") and entry.get("sha256")),
            )
        return sorted(merged.values(), key=lambda item: (item["kind"], item["name"].lower()))

    def add_registry_entry(self, data: dict[str, Any], *, actor: str = "operator") -> dict[str, Any]:
        if not self.settings.get("ecosystem_registry_enabled", True):
            raise ValidationError("The community registry is disabled by settings")
        name = str(data.get("name") or "").strip()
        if not name:
            raise ValidationError("name is required")
        kind = str(data.get("kind") or "template").strip().lower()
        if kind not in {"template", "plugin"}:
            raise ValidationError("kind must be 'template' or 'plugin'")
        version = str(data.get("version") or "1.0.0").strip()
        checksum = str(data.get("sha256") or "").strip().lower()
        if kind == "plugin" and not re.fullmatch(r"[a-f0-9]{64}", checksum):
            raise ValidationError("Plugin entries require a sha256 checksum")
        entry = {
            "id": str(data.get("id") or _slugify(f"{kind}-{name}")),
            "kind": kind,
            "name": name[:120],
            "version": version[:40],
            "description": str(data.get("description") or "")[:400],
            "author": str(data.get("author") or "community")[:80],
            "source_url": str(data.get("source_url") or "")[:500],
            "sha256": checksum,
            "tags": [str(tag)[:40] for tag in (data.get("tags") or [])][:12],
            "template": data.get("template") if kind == "template" else None,
            "installed": False,
            "bundled": False,
            "added_at": _now(),
        }
        if kind == "template" and not isinstance(entry["template"], dict):
            raise ValidationError("Template entries require a workflow template object")
        entries = [item for item in self._load_registry() if item["id"] != entry["id"]]
        entries.append(entry)
        self._save_registry(entries)
        self._audit("ecosystem.registry_entry", f"Registered {kind} '{name}'", {"id": entry["id"]})
        return entry

    def remove_registry_entry(self, entry_id: str, *, actor: str = "operator") -> dict[str, Any]:
        entries = [item for item in self._load_registry() if item["id"] != entry_id]
        self._save_registry(entries)
        self._audit("ecosystem.registry_removed", f"Removed registry entry {entry_id}", {})
        return {"removed": entry_id, "entries": len(entries)}

    def install_registry_entry(self, entry_id: str, data: dict[str, Any] | None = None) -> dict[str, Any]:
        data = data or {}
        entry = next((item for item in self.registry() if item["id"] == entry_id), None)
        if entry is None:
            raise NotFoundError("Registry entry not found")
        if entry["kind"] == "template":
            template = entry.get("template") or {}
            if self.workflows is None:
                raise ValidationError("Workflow service is unavailable")
            payload = {
                "name": str(data.get("name") or template.get("name") or entry["name"])[:120],
                "description": str(template.get("description") or entry["description"])[:1000],
                "tags": list(template.get("tags") or entry.get("tags") or []),
                "nodes": template.get("nodes") or [],
                "edges": template.get("edges") or [],
                "variables": template.get("variables") or [],
                "inputs": template.get("inputs") or [],
                "outputs": template.get("outputs") or {},
                "limits": template.get("limits") or {},
            }
            created = self.workflows.create(payload)
            self._mark_installed(entry_id)
            self._audit(
                "ecosystem.registry_install",
                f"Installed registry template '{entry['name']}'",
                {"id": entry_id},
            )
            return {"kind": "template", "created": created}
        if not self.settings.get("ecosystem_plugin_install_enabled", False):
            raise ValidationError("Plugin installation is disabled by settings")
        source = str(data.get("source_path") or entry.get("source_url") or "").strip()
        if not source:
            raise ValidationError("Plugin entry has no source_url")
        raw = self._fetch_plugin_bytes(source)
        actual = _sha256_bytes(raw)
        if actual != entry.get("sha256"):
            raise ValidationError(
                "Plugin checksum mismatch",
                details={"expected": entry.get("sha256"), "actual": actual},
            )
        target_dir = self._plugin_dir
        target_dir.mkdir(parents=True, exist_ok=True)
        target = target_dir / f"{_slugify(entry['name'])}.py"
        target.write_bytes(raw)
        if self.plugins is not None:
            self.plugins.reload()
        self._mark_installed(entry_id)
        self._audit(
            "ecosystem.registry_install",
            f"Installed plugin '{entry['name']}'",
            {"id": entry_id, "sha256": actual, "path": str(target)},
        )
        return {"kind": "plugin", "path": str(target), "sha256": actual, "reload_required": False}

    def _fetch_plugin_bytes(self, source: str) -> bytes:
        if source.startswith(("http://", "https://")):
            try:
                response = httpx.get(source, timeout=15, follow_redirects=True)
                response.raise_for_status()
            except httpx.HTTPError as exc:
                raise ValidationError(f"Could not download plugin: {exc}") from exc
            if len(response.content) > MAX_REGISTRY_BYTES:
                raise ValidationError("Plugin exceeds the 512 KB limit")
            return response.content
        path = Path(source)
        if not path.is_file():
            raise ValidationError("Plugin source file not found")
        if path.stat().st_size > MAX_REGISTRY_BYTES:
            raise ValidationError("Plugin exceeds the 512 KB limit")
        return path.read_bytes()

    def _bundled_registry(self) -> list[dict[str, Any]]:
        return [
            {
                "id": "bundled-template-inspect",
                "kind": "template",
                "name": "Inspect and report",
                "version": "1.0.0",
                "description": "Collect host facts and write a short report artifact.",
                "author": "ServerMind",
                "source_url": "",
                "sha256": "",
                "tags": ["inspect", "report"],
                "template": {
                    "name": "Inspect and report",
                    "description": "Collect host facts and write a report.",
                    "tags": ["inspect"],
                    "variables": [],
                    "nodes": [
                        {
                            "id": "trigger",
                            "type": "trigger",
                            "position": {"x": 80, "y": 160},
                            "data": {"label": "Start"},
                        },
                        {
                            "id": "inspect",
                            "type": "command",
                            "position": {"x": 320, "y": 160},
                            "data": {"command": "uname -a && uptime", "label": "Inspect host"},
                        },
                    ],
                    "edges": [{"id": "e1", "source": "trigger", "target": "inspect"}],
                },
                "installed": False,
                "bundled": True,
            },
            {
                "id": "bundled-plugin-hello",
                "kind": "plugin",
                "name": "Hello plugin",
                "version": "1.0.0",
                "description": "Minimal example plugin from the examples folder.",
                "author": "ServerMind",
                "source_url": "",
                "sha256": "",
                "tags": ["example"],
                "template": None,
                "installed": False,
                "bundled": True,
            },
        ]

    def _load_registry(self) -> list[dict[str, Any]]:
        if not self._registry_path.exists():
            return []
        try:
            data = json.loads(self._registry_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            logger.warning("Registry file is unreadable; ignoring it")
            return []
        entries = data.get("entries") if isinstance(data, dict) else None
        return [entry for entry in entries or [] if isinstance(entry, dict) and entry.get("id")]

    def _save_registry(self, entries: list[dict[str, Any]]) -> None:
        self._registry_path.write_text(
            json.dumps({"entries": entries}, indent=2), encoding="utf-8"
        )

    def _mark_installed(self, entry_id: str) -> None:
        entries = self._load_registry()
        for entry in entries:
            if entry["id"] == entry_id:
                entry["installed"] = True
        self._save_registry(entries)

    # ------------------------------------------------------------------
    # ECO-08/09: benchmarks and showcase
    # ------------------------------------------------------------------
    def benchmarks(self) -> dict[str, Any]:
        candidates = [
            Path(__file__).resolve().parents[3] / "benchmarks" / "results" / "latest.json",
            Path(sys.executable).parent / "benchmarks" / "latest.json",
            Path(self.paths.root) / "benchmarks" / "latest.json",
        ]
        for path in candidates:
            if path.is_file():
                try:
                    return {"available": True, "path": str(path), **json.loads(path.read_text(encoding="utf-8"))}
                except (OSError, json.JSONDecodeError):
                    continue
        return {
            "available": False,
            "methodology": "Run `python benchmarks/run_benchmarks.py` to measure a local instance against the sandbox fleet.",
        }

    # ------------------------------------------------------------------
    # ECO-10: operator certification
    # ------------------------------------------------------------------
    def certification(self) -> dict[str, Any]:
        sections = [
            {
                "id": "security",
                "title": "Security baseline",
                "items": [
                    "Agent keys are issued per agent and scoped to a tool profile.",
                    "Operator token is stored outside source control.",
                    "Known hosts are verified; host-key changes require review.",
                    "Break-glass leases require a written justification and expire.",
                    "Approval quorum is configured for risky commands.",
                ],
            },
            {
                "id": "reliability",
                "title": "Reliability baseline",
                "items": [
                    "The backend runs under a supervisor and restarts automatically.",
                    "A restore drill has completed and its staging copy was removed.",
                    "Dependency checks are green after a restart.",
                    "Circuit breakers and degradations are monitored.",
                    "Error budgets are defined for critical SLOs.",
                ],
            },
            {
                "id": "data",
                "title": "Data baseline",
                "items": [
                    "Backups are verified and retained off the host.",
                    "Retention policies are set for logs, metrics, and audit.",
                    "The schema version matches the running build.",
                    "Key rotation has been exercised once.",
                    "An export bundle has been produced and restored in staging.",
                ],
            },
            {
                "id": "operations",
                "title": "Operations baseline",
                "items": [
                    "Every deployment target has a health check and smoke test.",
                    "Runbooks exist for the top five failure signatures.",
                    "The on-call rotation and escalation path are documented.",
                    "The demo fleet is stopped outside evaluations.",
                    "Operators can explain lease exclusivity and preemption.",
                ],
            },
        ]
        return {
            "sections": sections,
            "total": sum(len(section["items"]) for section in sections),
            "note": "Progress is stored in the console browser, not in the backend.",
        }

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    def overview(self) -> dict[str, Any]:
        return {
            "templates": len(self.templates()),
            "docs": len(self.docs_index()),
            "registry": len(self.registry()),
            "demo": self.demo_status(),
            "walkthroughs": len(self.walkthroughs()),
            "certification_items": self.certification()["total"],
            "benchmarks": self.benchmarks(),
        }

    def _audit(self, action: str, message: str, payload: dict[str, Any]) -> None:
        if self.audit is None:
            return
        self.audit.emit(
            category="ECOSYSTEM",
            level="INFO",
            action=action,
            message=message,
            actor_type="OPERATOR",
            actor_name="operator",
            payload=payload,
        )
        if self.broker is not None:
            self.broker.publish("ecosystem.event", {"action": action, "message": message})
