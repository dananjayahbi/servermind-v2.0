"""Integration providers for notifications, repos, artifacts, and operations."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
import logging
import smtplib
import subprocess
import tempfile
import time
from collections.abc import Callable
from datetime import UTC, datetime
from email.message import EmailMessage
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlparse

import httpx

from servermind.core.errors import NotFoundError, ValidationError
from servermind.db.models import IntegrationDelivery
from servermind.db.session import session_scope

logger = logging.getLogger(__name__)

INTEGRATIONS: list[dict[str, Any]] = [
    {
        "id": "github-app",
        "name": "GitHub App",
        "domain": "Repositories",
        "kind": "repo",
        "description": "Signed push and pull-request webhooks with repository-to-workflow mapping.",
        "capabilities": ["repo.webhook", "workflow.dispatch"],
        "secret_required": False,
        "target_required": False,
        "managed_by": "github",
    },
    {
        "id": "gitlab",
        "name": "GitLab",
        "domain": "Repositories",
        "kind": "repo",
        "description": "GitLab push, merge-request, and tag webhooks.",
        "capabilities": ["repo.webhook", "workflow.dispatch"],
        "secret_required": True,
        "target_required": False,
    },
    {
        "id": "bitbucket",
        "name": "Bitbucket",
        "domain": "Repositories",
        "kind": "repo",
        "description": "Bitbucket Cloud webhooks with HMAC verification.",
        "capabilities": ["repo.webhook", "workflow.dispatch"],
        "secret_required": True,
        "target_required": False,
    },
    {
        "id": "slack",
        "name": "Slack",
        "domain": "Notifications",
        "kind": "notify",
        "description": "Channel messages and approval prompts.",
        "capabilities": ["notify", "approval"],
        "secret_required": False,
        "target_required": True,
        "target_hint": "Incoming webhook URL",
    },
    {
        "id": "teams",
        "name": "Microsoft Teams",
        "domain": "Notifications",
        "kind": "notify",
        "description": "Adaptive-card messages and approval prompts.",
        "capabilities": ["notify", "approval"],
        "secret_required": False,
        "target_required": True,
    },
    {
        "id": "discord",
        "name": "Discord",
        "domain": "Notifications",
        "kind": "notify",
        "description": "Channel messages and embeds.",
        "capabilities": ["notify"],
        "secret_required": False,
        "target_required": True,
    },
    {
        "id": "telegram",
        "name": "Telegram",
        "domain": "Notifications",
        "kind": "notify",
        "description": "Bot messages to a chat or channel.",
        "capabilities": ["notify"],
        "secret_required": True,
        "target_required": True,
        "target_hint": "Chat id",
    },
    {
        "id": "pagerduty",
        "name": "PagerDuty",
        "domain": "Incidents",
        "kind": "notify",
        "description": "Trigger and resolve incident events.",
        "capabilities": ["escalate", "resolve"],
        "secret_required": True,
        "target_required": False,
        "target_hint": "Service routing key (secret is preferred)",
    },
    {
        "id": "opsgenie",
        "name": "Opsgenie",
        "domain": "Incidents",
        "kind": "notify",
        "description": "Create and close alerts.",
        "capabilities": ["escalate", "resolve"],
        "secret_required": True,
        "target_required": False,
    },
    {
        "id": "email",
        "name": "Email",
        "domain": "Notifications",
        "kind": "notify",
        "description": "SMTP messages and digests.",
        "capabilities": ["notify", "digest"],
        "secret_required": False,
        "target_required": True,
        "target_hint": "Recipient address",
    },
    {
        "id": "ntfy",
        "name": "ntfy",
        "domain": "Notifications",
        "kind": "notify",
        "description": "Self-hosted push topics.",
        "capabilities": ["notify"],
        "secret_required": False,
        "target_required": True,
        "target_hint": "https://ntfy.sh/topic",
    },
    {
        "id": "generic-webhook",
        "name": "n8n / generic webhook",
        "domain": "Automation",
        "kind": "notify",
        "description": "Signed JSON events to n8n, Make, Zapier, or any webhook.",
        "capabilities": ["notify", "orchestrate"],
        "secret_required": False,
        "target_required": True,
    },
    {
        "id": "home-assistant",
        "name": "Home Assistant",
        "domain": "Automation",
        "kind": "action",
        "description": "Call a Home Assistant service after a deploy or alert.",
        "capabilities": ["action"],
        "secret_required": True,
        "target_required": True,
        "target_hint": "https://homeassistant.local:8123",
    },
    {
        "id": "jira",
        "name": "Jira",
        "domain": "Issues",
        "kind": "issue",
        "description": "Create and link Jira issues from deployments and incidents.",
        "capabilities": ["issue.create", "issue.link"],
        "secret_required": True,
        "target_required": True,
        "target_hint": "https://company.atlassian.net",
    },
    {
        "id": "linear",
        "name": "Linear",
        "domain": "Issues",
        "kind": "issue",
        "description": "Create Linear issues through the GraphQL API.",
        "capabilities": ["issue.create"],
        "secret_required": True,
        "target_required": False,
    },
    {
        "id": "s3",
        "name": "S3-compatible storage",
        "domain": "Artifacts",
        "kind": "artifact",
        "description": "Push release artifacts to S3, MinIO, R2, or Backblaze.",
        "capabilities": ["artifact.upload", "artifact.list"],
        "secret_required": True,
        "target_required": True,
        "target_hint": "Endpoint or region",
    },
    {
        "id": "vault",
        "name": "HashiCorp Vault",
        "domain": "Secrets",
        "kind": "secret",
        "description": "Resolve secrets from Vault KV v2.",
        "capabilities": ["secret.resolve"],
        "secret_required": True,
        "target_required": True,
    },
    {
        "id": "onepassword",
        "name": "1Password",
        "domain": "Secrets",
        "kind": "secret",
        "description": "Resolve secrets through the 1Password CLI.",
        "capabilities": ["secret.resolve"],
        "secret_required": False,
        "target_required": True,
        "target_hint": "op://vault/item/field",
    },
    {
        "id": "bitwarden",
        "name": "Bitwarden",
        "domain": "Secrets",
        "kind": "secret",
        "description": "Resolve secrets through the Bitwarden CLI.",
        "capabilities": ["secret.resolve"],
        "secret_required": False,
        "target_required": True,
        "target_hint": "Item id or name",
    },
    {
        "id": "ansible",
        "name": "Ansible",
        "domain": "Operations",
        "kind": "ops",
        "description": "Inventory export and guarded playbook runs.",
        "capabilities": ["inventory.export", "playbook.run"],
        "secret_required": False,
        "target_required": False,
    },
    {
        "id": "terraform",
        "name": "Terraform",
        "domain": "Operations",
        "kind": "ops",
        "description": "Inspect local Terraform state for inventory drift.",
        "capabilities": ["state.inspect"],
        "secret_required": False,
        "target_required": False,
    },
    {
        "id": "grafana",
        "name": "Grafana",
        "domain": "Observability",
        "kind": "ops",
        "description": "Provision a ServerMind dashboard.",
        "capabilities": ["dashboard.provision"],
        "secret_required": True,
        "target_required": True,
    },
    {
        "id": "cloudflare",
        "name": "Cloudflare",
        "domain": "Networking",
        "kind": "ops",
        "description": "Update DNS after deploy and generate tunnel configuration.",
        "capabilities": ["dns.update", "tunnel.config"],
        "secret_required": True,
        "target_required": False,
    },
    {
        "id": "kubernetes",
        "name": "Kubernetes",
        "domain": "Inventory",
        "kind": "read",
        "description": "Read-only node inventory through kubectl.",
        "capabilities": ["inventory.read"],
        "secret_required": False,
        "target_required": False,
    },
    {
        "id": "proxmox",
        "name": "Proxmox",
        "domain": "Inventory",
        "kind": "read",
        "description": "Read-only node and VM inventory through the Proxmox API.",
        "capabilities": ["inventory.read"],
        "secret_required": True,
        "target_required": True,
    },
    {
        "id": "kafka",
        "name": "Kafka",
        "domain": "Events",
        "kind": "bus",
        "description": "Publish domain events to a Kafka topic.",
        "capabilities": ["event.publish"],
        "secret_required": False,
        "target_required": True,
        "target_hint": "broker:9092",
    },
    {
        "id": "nats",
        "name": "NATS",
        "domain": "Events",
        "kind": "bus",
        "description": "Publish domain events to a NATS subject.",
        "capabilities": ["event.publish"],
        "secret_required": False,
        "target_required": True,
        "target_hint": "nats://host:4222",
    },
]

CATALOG = {item["id"]: item for item in INTEGRATIONS}


def _aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


class IntegrationService:
    def __init__(
        self,
        *,
        settings: Any,
        workflows: Any | None = None,
        profiles: Any | None = None,
        published: Any | None = None,
        audit: Any | None = None,
        broker: Any | None = None,
        http_transport: httpx.BaseTransport | None = None,
        runner: Callable[..., subprocess.CompletedProcess] | None = None,
    ) -> None:
        self.settings = settings
        self.workflows = workflows
        self.profiles = profiles
        self.published = published
        self.audit = audit
        self.broker = broker
        self.http_transport = http_transport
        self.runner = runner or subprocess.run

    # ------------------------------------------------------------------
    # Catalog and config
    # ------------------------------------------------------------------
    def list(self) -> list[dict[str, Any]]:
        configs = self.settings.get("integration_configs", {}) or {}
        with session_scope() as db:
            recent = (
                db.query(IntegrationDelivery)
                .order_by(IntegrationDelivery.created_at.desc())
                .limit(200)
                .all()
            )
        last_by_id: dict[str, dict[str, Any]] = {}
        for row in recent:
            last_by_id.setdefault(row.integration_id, self._delivery_public(row))
        results = []
        for item in INTEGRATIONS:
            config = configs.get(item["id"], {})
            results.append(
                {
                    **item,
                    "enabled": bool(config.get("enabled", False)),
                    "configured": self._configured(item["id"], config),
                    "target": config.get("target", ""),
                    "secret_name": config.get("secret_name", ""),
                    "options": config.get("options", {}),
                    "last_delivery": last_by_id.get(item["id"]),
                }
            )
        return results

    def get(self, integration_id: str) -> dict[str, Any]:
        for item in self.list():
            if item["id"] == integration_id:
                return item
        raise NotFoundError("Integration not found", details={"id": integration_id})

    def update(self, integration_id: str, data: dict[str, Any]) -> dict[str, Any]:
        if integration_id not in CATALOG:
            raise NotFoundError("Integration not found", details={"id": integration_id})
        configs = dict(self.settings.get("integration_configs", {}) or {})
        current = dict(configs.get(integration_id, {}))
        if "enabled" in data:
            current["enabled"] = bool(data["enabled"])
        if "target" in data:
            current["target"] = str(data.get("target") or "").strip()
        if "secret_name" in data:
            current["secret_name"] = str(data.get("secret_name") or "").strip()
        if "options" in data:
            if not isinstance(data["options"], dict):
                raise ValidationError("options must be an object")
            current["options"] = dict(data["options"])
        configs[integration_id] = current
        self.settings.update({"integration_configs": configs})
        if self.audit:
            self.audit.emit(
                category="CONFIG",
                level="INFO",
                action="integration.updated",
                message=f"Updated integration {integration_id}",
                actor_type="OPERATOR",
                payload={"integration_id": integration_id, "enabled": current.get("enabled")},
            )
        return self.get(integration_id)

    def _config(self, integration_id: str) -> dict[str, Any]:
        if integration_id not in CATALOG:
            raise NotFoundError("Integration not found", details={"id": integration_id})
        return dict((self.settings.get("integration_configs", {}) or {}).get(integration_id, {}))

    def _configured(self, integration_id: str, config: dict[str, Any] | None = None) -> bool:
        config = config if config is not None else self._config(integration_id)
        item = CATALOG[integration_id]
        if item.get("managed_by") == "github":
            return bool(self.settings.get("github_enabled", False))
        if not config.get("enabled", False):
            return False
        if item.get("target_required") and not config.get("target"):
            return False
        return not (item.get("secret_required") and not config.get("secret_name"))

    def _secret(self, integration_id: str) -> str | None:
        config = self._config(integration_id)
        name = str(config.get("secret_name") or "").strip()
        if not name:
            return None
        if self.workflows is not None:
            resolver = getattr(self.workflows, "resolve_local_secret", None)
            if callable(resolver):
                return resolver(name)
            return self.workflows.resolve_secret(name)
        return None

    # ------------------------------------------------------------------
    # Test / send / action
    # ------------------------------------------------------------------
    def test(self, integration_id: str) -> dict[str, Any]:
        if not self._configured(integration_id):
            raise ValidationError(
                "Integration is not enabled and configured",
                details={"id": integration_id},
            )
        return self._attempt(
            integration_id,
            action="test",
            detail={},
            callback=lambda: self._adapter(integration_id, "test", {}),
        )

    def send(
        self,
        integration_id: str,
        *,
        message: str,
        severity: str = "info",
        payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if not self._configured(integration_id):
            raise ValidationError("Integration is not enabled and configured")
        body = payload or {}
        return self._attempt(
            integration_id,
            action="send",
            detail={"severity": severity, "message": message[:500]},
            callback=lambda: self._adapter(
                integration_id, "send", {"message": message, "severity": severity, **body}
            ),
        )

    def action(
        self,
        integration_id: str,
        action: str,
        payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if not self._configured(integration_id):
            raise ValidationError("Integration is not enabled and configured")
        return self._attempt(
            integration_id,
            action=action,
            detail=payload or {},
            callback=lambda: self._adapter(integration_id, action, payload or {}),
        )

    def deliveries(self, limit: int = 100, integration_id: str | None = None) -> list[dict[str, Any]]:
        with session_scope() as db:
            query = db.query(IntegrationDelivery)
            if integration_id:
                query = query.filter(IntegrationDelivery.integration_id == integration_id)
            rows = (
                query.order_by(IntegrationDelivery.created_at.desc())
                .limit(min(500, max(1, limit)))
                .all()
            )
            return [self._delivery_public(row) for row in rows]

    def _attempt(
        self,
        integration_id: str,
        *,
        action: str,
        detail: dict[str, Any],
        callback: Callable[[], Any],
    ) -> dict[str, Any]:
        started = time.perf_counter()
        status = "SENT"
        error: str | None = None
        result: Any = None
        response_status: int | None = None
        try:
            result = callback()
            if isinstance(result, dict):
                response_status = result.pop("_status", None)
        except Exception as exc:
            status = "FAILED"
            error = str(exc)[:2000]
            logger.info("Integration %s %s failed: %s", integration_id, action, exc)
        duration = int((time.perf_counter() - started) * 1000)
        with session_scope() as db:
            row = IntegrationDelivery(
                integration_id=integration_id,
                action=action,
                status=status,
                response_status=response_status,
                duration_ms=duration,
                error=error,
                detail={**detail, "result": result if isinstance(result, (dict, list)) else None},
            )
            db.add(row)
            db.flush()
            delivery = self._delivery_public(row)
        if status == "FAILED":
            return {**delivery, "ok": False, "result": None}
        return {**delivery, "ok": True, "result": result}

    def _adapter(self, integration_id: str, action: str, payload: dict[str, Any]) -> Any:
        if integration_id == "github-app":
            if action == "test":
                return {"status": "ok", "enabled": self.settings.get("github_enabled", False)}
            raise ValidationError("GitHub App is configured on the dedicated GitHub integration page")
        if integration_id in {"gitlab", "bitbucket"}:
            return {"status": "ok", "webhook": f"/api/v1/integrations/{integration_id}/webhook"}
        if integration_id in {"slack", "teams", "discord", "telegram", "ntfy", "pagerduty", "opsgenie", "generic-webhook", "home-assistant", "email"}:
            return self._notification(integration_id, action, payload)
        if integration_id in {"jira", "linear"}:
            return self._issue(integration_id, action, payload)
        if integration_id == "s3":
            return self._s3(integration_id, action, payload)
        if integration_id in {"vault", "onepassword", "bitwarden"}:
            return self._secret_backend(integration_id, action, payload)
        if integration_id == "ansible":
            return self._ansible(action, payload)
        if integration_id == "terraform":
            return self._terraform(payload)
        if integration_id == "grafana":
            return self._grafana(action, payload)
        if integration_id == "cloudflare":
            return self._cloudflare(action, payload)
        if integration_id == "kubernetes":
            return self._kubernetes(payload)
        if integration_id == "proxmox":
            return self._proxmox(payload)
        if integration_id in {"kafka", "nats"}:
            return self._event_bus(integration_id, payload)
        raise ValidationError("Unsupported integration action")

    # ------------------------------------------------------------------
    # HTTP helpers
    # ------------------------------------------------------------------
    def _client(self) -> httpx.Client:
        return httpx.Client(
            timeout=float(self.settings.get("integration_delivery_timeout_sec", 20)),
            transport=self.http_transport,
        )

    def _post(
        self,
        url: str,
        *,
        json_body: Any = None,
        headers: dict[str, str] | None = None,
        content: bytes | None = None,
    ) -> dict[str, Any]:
        with self._client() as client:
            if content is not None:
                response = client.post(url, headers=headers, content=content)
            else:
                response = client.post(url, json=json_body, headers=headers)
        if response.status_code >= 300:
            raise RuntimeError(f"HTTP {response.status_code}: {response.text[:500]}")
        try:
            payload = response.json()
        except ValueError:
            payload = {"text": response.text[:1000]}
        if isinstance(payload, dict):
            payload["_status"] = response.status_code
        return payload if isinstance(payload, dict) else {"result": payload, "_status": response.status_code}

    def _request(self, method: str, url: str, **kwargs: Any) -> dict[str, Any]:
        with self._client() as client:
            response = client.request(method, url, **kwargs)
        if response.status_code >= 300:
            raise RuntimeError(f"HTTP {response.status_code}: {response.text[:500]}")
        try:
            payload = response.json()
        except ValueError:
            payload = {"text": response.text[:1000]}
        if isinstance(payload, dict):
            payload["_status"] = response.status_code
        return payload

    def _notification(self, integration_id: str, action: str, payload: dict[str, Any]) -> dict[str, Any]:
        config = self._config(integration_id)
        target = str(config.get("target") or "").strip()
        secret = self._secret(integration_id) or ""
        message = str(payload.get("message") or "ServerMind integration test")
        severity = str(payload.get("severity") or "info")
        if action == "test":
            message = "ServerMind integration test: connection is working."
        if integration_id == "email":
            if not target:
                raise ValueError("Recipient address is required")
            return self._email(target, "ServerMind integration test", message)
        if integration_id == "telegram":
            if not secret or not target:
                raise ValueError("Telegram bot token secret and chat id are required")
            return self._post(
                f"https://api.telegram.org/bot{secret}/sendMessage",
                json_body={"chat_id": target, "text": message},
            )
        if integration_id == "ntfy":
            if not target:
                raise ValueError("ntfy topic URL is required")
            return self._post(target, content=message.encode(), headers={"Content-Type": "text/plain"})
        if integration_id == "pagerduty":
            routing_key = secret or target
            if not routing_key:
                raise ValueError("PagerDuty routing key is required")
            event_action = "resolve" if payload.get("resolve") else "trigger"
            return self._post(
                "https://events.pagerduty.com/v2/enqueue",
                json_body={
                    "routing_key": routing_key,
                    "event_action": event_action,
                    "payload": {
                        "summary": message,
                        "source": "servermind",
                        "severity": "error" if severity in {"error", "critical"} else "warning",
                        "custom_details": payload,
                    },
                },
            )
        if integration_id == "opsgenie":
            if not secret:
                raise ValueError("Opsgenie API key secret is required")
            return self._post(
                "https://api.opsgenie.com/v2/alerts",
                json_body={
                    "message": message,
                    "description": json.dumps(payload, default=str)[:1000],
                    "priority": "P1" if severity in {"critical", "error"} else "P3",
                },
                headers={"Authorization": f"GenieKey {secret}"},
            )
        if integration_id == "home-assistant":
            if not target or not secret:
                raise ValueError("Home Assistant URL and token secret are required")
            domain = str(payload.get("domain") or "persistent_notification")
            service = str(payload.get("service") or "create")
            body = payload.get("data") or {"title": "ServerMind", "message": message}
            return self._post(
                f"{target.rstrip('/')}/api/services/{domain}/{service}",
                json_body=body,
                headers={"Authorization": f"Bearer {secret}"},
            )
        if not target:
            raise ValueError(f"{integration_id} requires a target URL")
        if integration_id == "slack":
            body = {"text": message}
        elif integration_id == "discord":
            body = {"content": message}
        elif integration_id == "teams":
            body = {
                "type": "message",
                "attachments": [
                    {
                        "contentType": "application/vnd.microsoft.card.adaptive",
                        "content": {
                            "$schema": "http://adaptivecards.io/schemas/adaptive-card.json",
                            "type": "AdaptiveCard",
                            "version": "1.4",
                            "body": [{"type": "TextBlock", "text": message, "wrap": True}],
                        },
                    }
                ],
            }
        else:
            body = {"source": "servermind", "message": message, "severity": severity, "detail": payload}
            raw = json.dumps(body, sort_keys=True, separators=(",", ":")).encode()
            headers = {"Content-Type": "application/json"}
            if secret:
                timestamp = str(int(time.time()))
                signature = hmac.new(
                    secret.encode(), f"{timestamp}.".encode() + raw, hashlib.sha256
                ).hexdigest()
                headers["X-ServerMind-Timestamp"] = timestamp
                headers["X-ServerMind-Signature"] = f"sha256={signature}"
            return self._post(target, content=raw, headers=headers)
        return self._post(target, json_body=body)

    def _email(self, recipient: str, subject: str, body: str) -> dict[str, Any]:
        host = str(self.settings.get("workflow_smtp_host", "") or "")
        if not host:
            raise ValueError("SMTP host is not configured")
        port = int(self.settings.get("workflow_smtp_port", 587))
        sender = str(self.settings.get("workflow_smtp_from", "servermind@localhost"))
        username = str(self.settings.get("workflow_smtp_user", "") or "")
        password = ""
        secret_name = str(self.settings.get("workflow_smtp_password_secret", "") or "")
        if secret_name and self.workflows is not None:
            local = getattr(self.workflows, "resolve_local_secret", None)
            password = (local(secret_name) if callable(local) else self.workflows.resolve_secret(secret_name)) or ""
        message = EmailMessage()
        message["From"] = sender
        message["To"] = recipient
        message["Subject"] = subject
        message.set_content(body)
        with smtplib.SMTP(host, port, timeout=20) as client:
            if self.settings.get("workflow_smtp_tls", True):
                client.starttls()
            if username:
                client.login(username, password)
            client.send_message(message)
        return {"status": "sent", "to": recipient, "_status": 250}

    def _issue(self, integration_id: str, action: str, payload: dict[str, Any]) -> dict[str, Any]:
        config = self._config(integration_id)
        target = str(config.get("target") or "").strip()
        secret = self._secret(integration_id) or ""
        summary = str(payload.get("summary") or payload.get("message") or "ServerMind issue")
        description = str(payload.get("description") or summary)
        if integration_id == "jira":
            if not target or not secret:
                raise ValueError("Jira URL and API token secret are required")
            options = config.get("options") or {}
            email = str(options.get("email") or "")
            project = str(options.get("project") or "")
            if not project:
                raise ValueError("Jira project key is required")
            auth = base64.b64encode(f"{email}:{secret}".encode()).decode()
            body = {
                "fields": {
                    "project": {"key": project},
                    "summary": summary,
                    "description": {
                        "type": "doc",
                        "version": 1,
                        "content": [
                            {"type": "paragraph", "content": [{"type": "text", "text": description}]}
                        ],
                    },
                    "issuetype": {"name": str(options.get("issue_type") or "Task")},
                }
            }
            return self._post(
                f"{target.rstrip('/')}/rest/api/3/issue",
                json_body=body,
                headers={"Authorization": f"Basic {auth}"},
            )
        if not secret:
            raise ValueError("Linear API key secret is required")
        mutation = """
        mutation Create($title: String!, $description: String!) {
          issueCreate(input: {title: $title, description: $description}) {
            success
            issue { id identifier url }
          }
        }
        """
        return self._post(
            "https://api.linear.app/graphql",
            json_body={"query": mutation, "variables": {"title": summary, "description": description}},
            headers={"Authorization": secret},
        )

    # ------------------------------------------------------------------
    # Artifacts and secrets
    # ------------------------------------------------------------------
    def _s3(self, integration_id: str, action: str, payload: dict[str, Any]) -> dict[str, Any]:
        config = self._config(integration_id)
        options = config.get("options") or {}
        target = str(config.get("target") or "").strip()
        secret = self._secret(integration_id) or ""
        access_key = str(options.get("access_key") or "")
        bucket = str(options.get("bucket") or "")
        region = str(options.get("region") or "us-east-1")
        if not target or not access_key or not secret or not bucket:
            raise ValueError("S3 endpoint, access key, secret, and bucket are required")
        if action not in {"test", "upload"}:
            raise ValueError("S3 supports test and upload")
        key = str(payload.get("key") or f"servermind/health-{int(time.time())}.txt")
        raw = payload.get("content_base64")
        content = base64.b64decode(raw) if raw else b"servermind"
        url = f"{target.rstrip('/')}/{bucket}/{quote(key)}"
        headers = self._sigv4_headers(
            method="PUT",
            url=url,
            region=region,
            access_key=access_key,
            secret_key=secret,
            body=content,
        )
        with self._client() as client:
            response = client.put(url, content=content, headers=headers)
        if response.status_code >= 300:
            raise RuntimeError(f"S3 returned HTTP {response.status_code}: {response.text[:300]}")
        return {"uploaded": True, "bucket": bucket, "key": key, "bytes": len(content), "_status": response.status_code}

    @staticmethod
    def _sigv4_headers(
        *,
        method: str,
        url: str,
        region: str,
        access_key: str,
        secret_key: str,
        body: bytes,
    ) -> dict[str, str]:
        parsed = urlparse(url)
        now = datetime.now(UTC)
        amz_date = now.strftime("%Y%m%dT%H%M%SZ")
        date_stamp = now.strftime("%Y%m%d")
        payload_hash = hashlib.sha256(body).hexdigest()
        canonical_uri = parsed.path or "/"
        canonical_query = parsed.query
        headers = {
            "host": parsed.netloc,
            "x-amz-content-sha256": payload_hash,
            "x-amz-date": amz_date,
        }
        signed = ";".join(sorted(headers))
        canonical_headers = "".join(f"{key}:{headers[key]}\n" for key in sorted(headers))
        canonical_request = "\n".join(
            [method, canonical_uri, canonical_query, canonical_headers, signed, payload_hash]
        )
        scope = f"{date_stamp}/{region}/s3/aws4_request"
        string_to_sign = "\n".join(
            [
                "AWS4-HMAC-SHA256",
                amz_date,
                scope,
                hashlib.sha256(canonical_request.encode()).hexdigest(),
            ]
        )
        signing_key = f"AWS4{secret_key}".encode()
        for part in (date_stamp, region, "s3", "aws4_request"):
            signing_key = hmac.new(signing_key, part.encode(), hashlib.sha256).digest()
        signature = hmac.new(signing_key, string_to_sign.encode(), hashlib.sha256).hexdigest()
        headers["Authorization"] = (
            f"AWS4-HMAC-SHA256 Credential={access_key}/{scope}, "
            f"SignedHeaders={signed}, Signature={signature}"
        )
        headers.pop("host", None)
        return headers

    def resolve_secret(self, name: str) -> str | None:
        for integration_id in ("vault", "onepassword", "bitwarden"):
            if self._configured(integration_id):
                try:
                    value = self._secret_backend(integration_id, "resolve", {"name": name})
                    if value:
                        return str(value)
                except Exception:
                    logger.debug("Secret backend %s could not resolve %s", integration_id, name)
        return None

    def _secret_backend(self, integration_id: str, action: str, payload: dict[str, Any]) -> Any:
        config = self._config(integration_id)
        target = str(config.get("target") or "").strip()
        secret = self._secret(integration_id) or ""
        name = str(payload.get("name") or target or "")
        if action == "test":
            name = str(target or payload.get("name") or "")
        if integration_id == "vault":
            if not target or not secret:
                raise ValueError("Vault URL and token secret are required")
            options = config.get("options") or {}
            mount = str(options.get("mount") or "secret")
            path = name.lstrip("/")
            result = self._request(
                "GET",
                f"{target.rstrip('/')}/v1/{mount}/data/{path}",
                headers={"X-Vault-Token": secret},
            )
            data = ((result.get("data") or {}).get("data") or {}) if isinstance(result, dict) else {}
            return data.get(str(options.get("field") or "value")) or data
        if integration_id == "onepassword":
            if not target:
                raise ValueError("1Password reference is required")
            return self._run_cli(["op", "read", target], timeout=20).strip()
        if not target:
            raise ValueError("Bitwarden item reference is required")
        return self._run_cli(["bw", "get", "password", target], timeout=20).strip()

    # ------------------------------------------------------------------
    # Operations
    # ------------------------------------------------------------------
    def _ansible(self, action: str, payload: dict[str, Any]) -> dict[str, Any]:
        if action in {"inventory", "test"}:
            return {"inventory": self.ansible_inventory()}
        if action != "playbook":
            raise ValueError("Ansible supports inventory and playbook")
        playbook = str(payload.get("playbook") or "").strip()
        if not playbook:
            raise ValueError("playbook path is required")
        limit = str(payload.get("limit") or "all")
        check = bool(payload.get("check", True))
        config = self._config("ansible")
        root = Path(str((config.get("options") or {}).get("playbook_root") or ".")).expanduser()
        path = Path(playbook)
        if not path.is_absolute():
            path = root / playbook
        if not path.is_file():
            raise ValueError(f"Playbook not found: {path}")
        inventory = self.ansible_inventory()
        with tempfile.NamedTemporaryFile("w", suffix=".ini", delete=False, encoding="utf-8") as handle:
            handle.write(inventory["ini"])
            inventory_path = handle.name
        command = ["ansible-playbook", "-i", inventory_path, str(path), "--limit", limit]
        if check:
            command.append("--check")
        try:
            result = self.runner(command, capture_output=True, text=True, timeout=int(payload.get("timeout") or 600))
        finally:
            Path(inventory_path).unlink(missing_ok=True)
        output = (getattr(result, "stdout", "") or "") + (getattr(result, "stderr", "") or "")
        code = int(getattr(result, "returncode", 0) or 0)
        if code != 0:
            raise RuntimeError(f"ansible-playbook exited {code}: {output[:1000]}")
        return {"playbook": str(path), "check": check, "limit": limit, "exit_code": code, "output": output[-4000:]}

    def ansible_inventory(self) -> dict[str, Any]:
        profiles = self.profiles.list() if self.profiles is not None else []
        published = self.published.list() if self.published is not None else []
        by_profile = {item["profile_id"]: item for item in published if item.get("profile_id")}
        groups: dict[str, list[str]] = {}
        lines = ["[servermind]", ""]
        for profile in profiles:
            host = str(profile.get("hostname") or "")
            groups.setdefault(str(profile.get("environment") or "dev"), []).append(host)
            lines.append(f"{host} ansible_user={profile.get('username')} ansible_port={profile.get('port', 22)}")
            if profile.get("id") in by_profile:
                lines.append(f"{host} published_alias={by_profile[profile['id']].get('alias')}")
        for group, hosts in groups.items():
            lines.append(f"[{group}]")
            lines.extend(hosts)
            lines.append("")
        return {
            "ini": "\n".join(lines) + "\n",
            "groups": groups,
            "hosts": len(profiles),
            "published": len(published),
        }

    def _terraform(self, payload: dict[str, Any]) -> dict[str, Any]:
        config = self._config("terraform")
        path = Path(str(payload.get("state_path") or (config.get("options") or {}).get("state_path") or "")).expanduser()
        if not path.is_file():
            raise ValueError("Terraform state file not found")
        try:
            state = json.loads(path.read_text(encoding="utf-8"))
        except ValueError as exc:
            raise ValueError("Terraform state is not valid JSON") from exc
        resources = []
        for resource in state.get("resources") or []:
            for instance in resource.get("instances") or []:
                resources.append(
                    {
                        "type": resource.get("type"),
                        "name": resource.get("name"),
                        "module": resource.get("module"),
                        "attributes": instance.get("attributes") or {},
                    }
                )
        addresses = {
            str((item.get("attributes") or {}).get("hostname") or "")
            for item in resources
            if item.get("type") in {"servermind_server_profile", "servermind_profile"}
        }
        profiles = {str(item.get("hostname") or "") for item in (self.profiles.list() if self.profiles else [])}
        return {
            "path": str(path),
            "resources": resources[:200],
            "resource_count": len(resources),
            "missing_in_state": sorted(profiles - addresses),
            "missing_in_servermind": sorted(addresses - profiles),
        }

    def grafana_dashboard(self) -> dict[str, Any]:
        return {
            "uid": "servermind-overview",
            "title": "ServerMind overview",
            "schemaVersion": 39,
            "refresh": "30s",
            "panels": [
                {
                    "type": "stat",
                    "title": "Active leases",
                    "targets": [{"expr": "servermind_active_leases"}],
                    "gridPos": {"h": 6, "w": 8, "x": 0, "y": 0},
                },
                {
                    "type": "timeseries",
                    "title": "Command latency",
                    "targets": [{"expr": "servermind_command_duration_ms"}],
                    "gridPos": {"h": 6, "w": 16, "x": 8, "y": 0},
                },
                {
                    "type": "stat",
                    "title": "Deployment success",
                    "targets": [{"expr": "servermind_deployment_success_rate"}],
                    "gridPos": {"h": 6, "w": 8, "x": 0, "y": 6},
                },
            ],
        }

    def _grafana(self, action: str, payload: dict[str, Any]) -> dict[str, Any]:
        config = self._config("grafana")
        target = str(config.get("target") or "").strip()
        secret = self._secret("grafana") or ""
        if action in {"dashboard", "test"}:
            return {"dashboard": self.grafana_dashboard()}
        if not target or not secret:
            raise ValueError("Grafana URL and API token secret are required")
        return self._post(
            f"{target.rstrip('/')}/api/dashboards/db",
            json_body={"dashboard": self.grafana_dashboard(), "overwrite": True},
            headers={"Authorization": f"Bearer {secret}"},
        )

    def _cloudflare(self, action: str, payload: dict[str, Any]) -> dict[str, Any]:
        config = self._config("cloudflare")
        secret = self._secret("cloudflare") or ""
        options = config.get("options") or {}
        account = str(options.get("account_id") or "")
        if action == "test":
            return {"status": "ok", "account_id": account}
        if action == "tunnel_config":
            return {
                "config": {
                    "tunnel": str(payload.get("tunnel") or "servermind"),
                    "credentials-file": str(payload.get("credentials_file") or ""),
                    "ingress": [
                        {"hostname": str(payload.get("hostname") or "servermind.example.com"), "service": "http://127.0.0.1:47831"},
                        {"service": "http_status:404"},
                    ],
                }
            }
        if not secret:
            raise ValueError("Cloudflare API token secret is required")
        zone = str(payload.get("zone_id") or options.get("zone_id") or "")
        record = str(payload.get("record") or options.get("record") or "")
        content = str(payload.get("content") or "")
        if not zone or not record or not content:
            raise ValueError("zone_id, record, and content are required")
        record_id = str(payload.get("record_id") or "")
        headers = {"Authorization": f"Bearer {secret}"}
        body = {"type": "A", "name": record, "content": content, "ttl": 120, "proxied": bool(payload.get("proxied", True))}
        if record_id:
            result = self._request(
                "PUT",
                f"https://api.cloudflare.com/client/v4/zones/{zone}/dns_records/{record_id}",
                json=body,
                headers=headers,
            )
        else:
            result = self._post(
                f"https://api.cloudflare.com/client/v4/zones/{zone}/dns_records",
                json_body=body,
                headers=headers,
            )
        return result

    def _kubernetes(self, payload: dict[str, Any]) -> dict[str, Any]:
        config = self._config("kubernetes")
        context = str((config.get("options") or {}).get("context") or payload.get("context") or "")
        command = ["kubectl"]
        if context:
            command += ["--context", context]
        command += ["get", "nodes", "-o", "json"]
        result = self.runner(command, capture_output=True, text=True, timeout=30)
        if int(getattr(result, "returncode", 1)) != 0:
            raise RuntimeError((getattr(result, "stderr", "") or "kubectl failed")[:1000])
        data = json.loads(getattr(result, "stdout", "{}") or "{}")
        nodes = [
            {
                "name": (item.get("metadata") or {}).get("name"),
                "ready": any(
                    condition.get("type") == "Ready" and condition.get("status") == "True"
                    for condition in ((item.get("status") or {}).get("conditions") or [])
                ),
                "version": ((item.get("status") or {}).get("nodeInfo") or {}).get("kubeletVersion"),
            }
            for item in data.get("items") or []
        ]
        return {"nodes": nodes, "count": len(nodes)}

    def _proxmox(self, payload: dict[str, Any]) -> dict[str, Any]:
        config = self._config("proxmox")
        target = str(config.get("target") or "").strip()
        secret = self._secret("proxmox") or ""
        if not target or not secret:
            raise ValueError("Proxmox URL and API token secret are required")
        result = self._request(
            "GET",
            f"{target.rstrip('/')}/api2/json/nodes",
            headers={"Authorization": f"PVEAPIToken={secret}"},
        )
        nodes = (result.get("data") or []) if isinstance(result, dict) else []
        return {"nodes": nodes, "count": len(nodes)}

    def _event_bus(self, integration_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        config = self._config(integration_id)
        target = str(config.get("target") or "").strip()
        topic = str((config.get("options") or {}).get("topic") or payload.get("topic") or "servermind.events")
        if not target:
            raise ValueError("Broker target is required")
        event = json.dumps(payload or {}, default=str, separators=(",", ":"))
        if integration_id == "kafka":
            try:
                from confluent_kafka import Producer  # type: ignore
            except Exception as exc:
                raise RuntimeError("Install confluent-kafka to publish to Kafka") from exc
            producer = Producer({"bootstrap.servers": target})
            producer.produce(topic, event.encode())
            producer.flush(10)
            return {"published": True, "topic": topic}
        try:
            import asyncio

            import nats  # type: ignore
        except Exception as exc:
            raise RuntimeError("Install nats-py to publish to NATS") from exc

        async def publish() -> None:
            connection = await nats.connect(target)
            try:
                await connection.publish(topic, event.encode())
                await connection.flush()
            finally:
                await connection.close()

        asyncio.run(publish())
        return {"published": True, "subject": topic}

    def _run_cli(self, command: list[str], *, timeout: int = 20) -> str:
        result = self.runner(command, capture_output=True, text=True, timeout=timeout)
        if int(getattr(result, "returncode", 1)) != 0:
            raise RuntimeError((getattr(result, "stderr", "") or f"{command[0]} failed")[:1000])
        return str(getattr(result, "stdout", "") or "")

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    # ------------------------------------------------------------------
    # Repository webhooks (INT-01)
    # ------------------------------------------------------------------
    def repo_webhook(
        self,
        provider: str,
        headers: dict[str, str],
        body: bytes,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        config = self._config(provider)
        if not config.get("enabled"):
            raise ValidationError(f"{provider} integration is disabled")
        secret = self._secret(provider) or ""
        if not secret:
            raise ValidationError(f"{provider} webhook secret is not configured")
        if provider == "gitlab":
            token = headers.get("x-gitlab-token") or ""
            if not hmac.compare_digest(secret, token):
                raise ValidationError("GitLab webhook token did not match")
        elif provider == "bitbucket":
            header = headers.get("x-hub-signature") or ""
            expected = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
            if not hmac.compare_digest(expected, header):
                raise ValidationError("Bitbucket webhook signature did not match")
        else:
            raise ValidationError("Unsupported repository provider")
        context = self._repo_context(provider, headers, payload)
        mapping = (config.get("options") or {}).get("workflow_map") or {}
        target = None
        for key in (
            f"{context['repository']}#{context['branch']}:{context['event']}",
            f"{context['repository']}#{context['branch']}",
            f"{context['repository']}:{context['event']}",
            context["repository"],
            "*",
        ):
            if key in mapping:
                target = mapping[key]
                break
        result: dict[str, Any] = {"accepted": True, "context": context, "matched": target is not None}

        def dispatch() -> dict[str, Any]:
            if target is None or self.workflows is None:
                return {"status": "ignored"}
            entry = {"workflow_id": target} if isinstance(target, str) else dict(target)
            workflow_id = str(entry.get("workflow_id") or "")
            if not workflow_id:
                raise ValueError("Repository workflow mapping has no workflow_id")
            run = asyncio.run(
                self.workflows.run(
                    workflow_id=workflow_id,
                    target_connection_id=entry.get("connection_id"),
                    target_published_server_id=entry.get("published_server_id"),
                    variables={
                        "repo": context,
                        "repo.name": context["repository"],
                        "repo.branch": context["branch"],
                    },
                    triggered_by=f"{provider}:{context.get('sender') or 'webhook'}",
                    dry_run=bool(entry.get("dry_run", False)),
                    trigger=provider,
                )
            )
            return {"status": "dispatched", "execution": run}

        attempt = self._attempt(provider, action="webhook", detail=context, callback=dispatch)
        result.update(attempt)
        if self.audit:
            self.audit.emit(
                category="INTEGRATION",
                level="INFO",
                action=f"{provider}.webhook",
                message=f"{provider} {context['event']} from {context['repository']}",
                actor_type="INTEGRATION",
                actor_name=str(context.get("sender") or provider),
                payload={**context, "status": result.get("status")},
            )
        return result

    @staticmethod
    def _repo_context(provider: str, headers: dict[str, str], payload: dict[str, Any]) -> dict[str, Any]:
        if provider == "gitlab":
            project = payload.get("project") or {}
            ref = str(payload.get("ref") or "")
            repository = str(project.get("path_with_namespace") or "")
            branch = ref.removeprefix("refs/heads/")
            event = str(payload.get("object_kind") or headers.get("x-gitlab-event") or "")
            commit = str(payload.get("after") or "")
            sender = payload.get("user_username")
        else:
            repository_obj = payload.get("repository") or {}
            push = (payload.get("push") or {}).get("changes") or []
            change = push[0] if push else {}
            new = (change.get("new") or {}) if isinstance(change, dict) else {}
            repository = str(repository_obj.get("full_name") or "")
            branch = str(new.get("name") or "")
            event = str(headers.get("x-event-key") or "push")
            target = new.get("target")
            commit = target.get("hash") if isinstance(target, dict) else str(target or "")
            sender = (payload.get("actor") or {}).get("display_name")
        return {
            "provider": provider,
            "repository": repository,
            "branch": branch,
            "event": event,
            "commit": commit,
            "sender": sender,
            "delivery": headers.get("x-request-uuid") or headers.get("x-gitlab-event-uuid"),
            "received_at": datetime.now(UTC).isoformat(),
        }

    def _delivery_public(self, row: IntegrationDelivery) -> dict[str, Any]:
        return {
            "id": row.id,
            "integration_id": row.integration_id,
            "action": row.action,
            "status": row.status,
            "response_status": row.response_status,
            "duration_ms": row.duration_ms,
            "error": row.error,
            "detail": row.detail or {},
            "created_at": _aware(row.created_at).isoformat() if row.created_at else None,
        }
