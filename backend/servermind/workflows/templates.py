"""Seed workflow templates."""

from __future__ import annotations

from typing import Any


def _node(node_id: str, node_type: str, x: int, y: int, data: dict[str, Any]) -> dict[str, Any]:
    return {"id": node_id, "type": node_type, "position": {"x": x, "y": y}, "data": data}


def _edge(edge_id: str, source: str, target: str, label: str | None = None) -> dict[str, Any]:
    return {"id": edge_id, "source": source, "target": target, "label": label}


def build_default_templates() -> list[dict[str, Any]]:
    return [
        {
            "id": "zero-downtime-deploy",
            "name": "Zero-downtime release",
            "description": (
                "Build and package locally, transfer atomically, switch the symlink, "
                "reload gracefully, verify health, and roll back on failure."
            ),
            "tags": ["deploy", "zero-downtime", "release"],
            "variables": [
                {
                    "key": "target",
                    "label": "Deployment target id or name",
                    "default": "",
                    "required": True,
                },
                {
                    "key": "source_dir",
                    "label": "Local source directory",
                    "default": "",
                    "required": True,
                },
                {
                    "key": "channel",
                    "label": "Release channel",
                    "default": "stable",
                    "required": False,
                },
            ],
            "nodes": [
                _node(
                    "trigger",
                    "trigger",
                    80,
                    200,
                    {"label": "Start", "description": "Ship a release"},
                ),
                _node(
                    "package",
                    "package_artifact",
                    340,
                    200,
                    {
                        "label": "Package artifact",
                        "target": "{{target}}",
                        "source_dir": "{{source_dir}}",
                        "channel": "{{channel}}",
                        "secret_scan": True,
                    },
                ),
                _node(
                    "verify",
                    "verify_checksum",
                    600,
                    200,
                    {"label": "Verify checksum", "release_id": "{{release_id}}"},
                ),
                _node(
                    "deploy",
                    "deploy_release",
                    860,
                    200,
                    {
                        "label": "Deploy release",
                        "target": "{{target}}",
                        "release_id": "{{release_id}}",
                        "channel": "{{channel}}",
                        "retry": {"attempts": 2, "base_delay": 3},
                    },
                ),
                _node(
                    "done",
                    "note",
                    1120,
                    200,
                    {"label": "Done", "text": "Release is live and health-verified."},
                ),
            ],
            "edges": [
                _edge("e1", "trigger", "package"),
                _edge("e2", "package", "verify"),
                _edge("e3", "verify", "deploy"),
                _edge("e4", "deploy", "done"),
            ],
        },
        {
            "id": "static-site",
            "name": "Deploy a static site",
            "description": "Upload a local archive, extract it into the web root, and reload Nginx.",
            "tags": ["deploy", "nginx", "static"],
            "variables": [
                {
                    "key": "archive_path",
                    "label": "Local archive path",
                    "default": "",
                    "required": True,
                },
                {
                    "key": "web_root",
                    "label": "Remote web root",
                    "default": "/var/www/html",
                    "required": True,
                },
            ],
            "nodes": [
                _node(
                    "trigger",
                    "trigger",
                    80,
                    200,
                    {"label": "Start", "description": "Deploy a static site"},
                ),
                _node(
                    "upload",
                    "local_path_upload",
                    340,
                    200,
                    {
                        "label": "Upload archive",
                        "local_path": "{{archive_path}}",
                        "remote_path": "/tmp/site.tar.gz",
                        "extract": True,
                        "extract_to": "{{web_root}}",
                    },
                ),
                _node(
                    "reload",
                    "command",
                    620,
                    200,
                    {
                        "label": "Reload Nginx",
                        "command": "sudo nginx -t && sudo systemctl reload nginx",
                        "timeout": 120,
                    },
                ),
                _node("done", "note", 880, 200, {"label": "Done", "text": "Site deployed."}),
            ],
            "edges": [
                _edge("e1", "trigger", "upload"),
                _edge("e2", "upload", "reload"),
                _edge("e3", "reload", "done"),
            ],
        },
        {
            "id": "docker-rollout",
            "name": "Docker Compose rollout",
            "description": "Pull latest images, recreate containers, and verify health.",
            "tags": ["docker", "deploy", "rollout"],
            "variables": [
                {
                    "key": "compose_dir",
                    "label": "Compose directory",
                    "default": "/opt/app",
                    "required": True,
                },
                {
                    "key": "health_url",
                    "label": "Health URL",
                    "default": "http://127.0.0.1:8080/health",
                    "required": True,
                },
            ],
            "nodes": [
                _node("trigger", "trigger", 80, 200, {"label": "Start", "description": "Rollout"}),
                _node(
                    "pull",
                    "command",
                    340,
                    200,
                    {
                        "label": "Pull images",
                        "command": "cd {{compose_dir}} && docker compose pull",
                        "timeout": 600,
                    },
                ),
                _node(
                    "up",
                    "command",
                    600,
                    200,
                    {
                        "label": "Recreate containers",
                        "command": "cd {{compose_dir}} && docker compose up -d --remove-orphans",
                        "timeout": 600,
                    },
                ),
                _node(
                    "health",
                    "script",
                    860,
                    200,
                    {
                        "label": "Health check",
                        "script": 'for i in $(seq 1 20); do\n  code=$(curl -s -o /dev/null -w \'%{http_code}\' {{health_url}} || true)\n  if [ "$code" = "200" ]; then echo "healthy"; exit 0; fi\n  sleep 3\ndone\necho "health check failed" >&2\nexit 1',
                        "timeout": 120,
                    },
                ),
            ],
            "edges": [
                _edge("e1", "trigger", "pull"),
                _edge("e2", "pull", "up"),
                _edge("e3", "up", "health"),
            ],
        },
        {
            "id": "server-hardening",
            "name": "Server hardening audit",
            "description": "Read-only checks for SSH configuration, firewall, updates, and disk pressure.",
            "tags": ["security", "audit", "readonly"],
            "variables": [],
            "nodes": [
                _node(
                    "trigger",
                    "trigger",
                    80,
                    200,
                    {"label": "Start", "description": "Hardening audit"},
                ),
                _node(
                    "ssh",
                    "command",
                    340,
                    120,
                    {
                        "label": "SSH config",
                        "command": "sshd -T 2>/dev/null | grep -E '^(permitrootlogin|passwordauthentication|pubkeyauthentication)' || true",
                        "timeout": 60,
                    },
                ),
                _node(
                    "firewall",
                    "command",
                    340,
                    300,
                    {
                        "label": "Firewall",
                        "command": "sudo -n ufw status 2>/dev/null || sudo -n firewall-cmd --state 2>/dev/null || echo 'no firewall tool detected'",
                        "timeout": 60,
                        "continue_on_error": True,
                    },
                ),
                _node(
                    "disk",
                    "command",
                    620,
                    300,
                    {
                        "label": "Disk pressure",
                        "command": "df -h / /var 2>/dev/null; echo; du -xh --max-depth=1 /var/log 2>/dev/null | sort -h | tail -10",
                        "timeout": 120,
                        "continue_on_error": True,
                    },
                ),
                _node(
                    "updates",
                    "script",
                    620,
                    120,
                    {
                        "label": "Pending updates",
                        "script": "if command -v apt-get >/dev/null; then apt-get -s upgrade 2>/dev/null | tail -20; elif command -v dnf >/dev/null; then dnf check-update 2>/dev/null | tail -20 || true; else echo 'unknown package manager'; fi",
                        "timeout": 180,
                        "continue_on_error": True,
                    },
                ),
            ],
            "edges": [
                _edge("e1", "trigger", "ssh"),
                _edge("e2", "trigger", "firewall"),
                _edge("e3", "firewall", "disk"),
                _edge("e4", "ssh", "updates"),
            ],
        },
        {
            "id": "backup-database",
            "name": "Backup a database",
            "description": "Dump a PostgreSQL database, compress it, and verify the archive.",
            "tags": ["backup", "postgres", "ops"],
            "variables": [
                {"key": "db_name", "label": "Database name", "default": "app", "required": True},
                {
                    "key": "backup_dir",
                    "label": "Backup directory",
                    "default": "/var/backups",
                    "required": True,
                },
            ],
            "nodes": [
                _node(
                    "trigger",
                    "trigger",
                    80,
                    200,
                    {"label": "Start", "description": "Database backup"},
                ),
                _node(
                    "dump",
                    "script",
                    340,
                    200,
                    {
                        "label": "Dump and compress",
                        "script": 'set -euo pipefail\nstamp=$(date +%Y%m%d-%H%M%S)\nfile="{{backup_dir}}/{{db_name}}-$stamp.sql.gz"\nmkdir -p "{{backup_dir}}"\nsudo -u postgres pg_dump {{db_name}} | gzip -9 > "$file"\necho "$file"',
                        "timeout": 1800,
                    },
                ),
                _node(
                    "verify",
                    "command",
                    620,
                    200,
                    {
                        "label": "Verify archive",
                        "command": 'ls -lh "{{backup_dir}}" | tail -5 && gzip -t "$(ls -t {{backup_dir}}/*.sql.gz | head -1)" && echo \'archive ok\'',
                        "timeout": 300,
                    },
                ),
            ],
            "edges": [
                _edge("e1", "trigger", "dump"),
                _edge("e2", "dump", "verify"),
            ],
        },
    ]
