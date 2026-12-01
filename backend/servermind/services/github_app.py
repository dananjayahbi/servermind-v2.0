"""GitHub App webhook and repository context integration (DEV-11)."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import time
from datetime import UTC, datetime
from typing import Any

import httpx
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding

from servermind.core.errors import ForbiddenError, ValidationError

logger = logging.getLogger(__name__)


def _b64url(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def generate_app_jwt(app_id: str, private_key_pem: str, *, ttl_seconds: int = 540) -> str:
    """Create a GitHub App JWT (RS256) without an extra JWT dependency."""
    now = int(time.time())
    header = _b64url(json.dumps({"alg": "RS256", "typ": "JWT"}).encode())
    payload = _b64url(
        json.dumps({"iat": now - 60, "exp": now + ttl_seconds, "iss": str(app_id)}).encode()
    )
    key = serialization.load_pem_private_key(private_key_pem.encode(), password=None)
    signature = key.sign(f"{header}.{payload}".encode("ascii"), padding.PKCS1v15(), hashes.SHA256())
    return f"{header}.{payload}.{_b64url(signature)}"


def verify_github_signature(body: bytes, header: str | None, secret: str) -> bool:
    if not header:
        return False
    expected = "sha256=" + hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, header.strip())


def parse_github_event(headers: dict[str, str], payload: dict[str, Any]) -> dict[str, Any]:
    event = headers.get("x-github-event") or headers.get("X-GitHub-Event") or ""
    delivery = headers.get("x-github-delivery") or headers.get("X-GitHub-Delivery")
    repository = payload.get("repository") or {}
    full_name = str(repository.get("full_name") or "")
    ref = str(payload.get("ref") or "")
    branch = ref.removeprefix("refs/heads/") if ref else ""
    pull_request = payload.get("pull_request") or {}
    if not branch and pull_request:
        branch = str((pull_request.get("head") or {}).get("ref") or "")
    sender = (payload.get("sender") or {}).get("login")
    commit = str(payload.get("after") or "")
    action = str(payload.get("action") or "")
    return {
        "event": event,
        "delivery": delivery,
        "repository": full_name,
        "branch": branch,
        "ref": ref,
        "action": action,
        "commit": commit,
        "sender": sender,
        "pull_request": pull_request.get("number") if pull_request else None,
        "received_at": datetime.now(UTC).isoformat(),
    }


class GitHubAppService:
    def __init__(
        self,
        *,
        settings: Any,
        workflows: Any | None = None,
        events: Any | None = None,
        audit: Any | None = None,
        broker: Any | None = None,
    ) -> None:
        self.settings = settings
        self.workflows = workflows
        self.events = events
        self.audit = audit
        self.broker = broker

    def status(self) -> dict[str, Any]:
        return {
            "enabled": bool(self.settings.get("github_enabled", False)),
            "app_id": self.settings.get("github_app_id", ""),
            "webhook_secret_secret": self.settings.get("github_webhook_secret_secret", ""),
            "private_key_secret": self.settings.get("github_private_key_secret", ""),
            "workflow_map": self.settings.get("github_workflow_map", {}),
            "signature_header": "X-Hub-Signature-256",
            "events": ["push", "pull_request", "release"],
            "configured": bool(
                self.settings.get("github_enabled", False)
                and self.settings.get("github_webhook_secret_secret")
            ),
        }

    def _secret(self, setting_key: str) -> str | None:
        name = str(self.settings.get(setting_key, "") or "").strip()
        if not name:
            return None
        if self.workflows is None:
            return None
        return self.workflows.resolve_secret(name)

    def verify(self, body: bytes, header: str | None) -> bool:
        secret = self._secret("github_webhook_secret_secret")
        if not secret:
            return False
        return verify_github_signature(body, header, secret)

    def app_jwt(self) -> str:
        app_id = str(self.settings.get("github_app_id", "") or "").strip()
        private_key = self._secret("github_private_key_secret")
        if not app_id or not private_key:
            raise ValidationError(
                "GitHub App ID and private key secret are required",
                details={"remediation": "Store the App private key as a workflow secret."},
            )
        return generate_app_jwt(app_id, private_key)

    def installation_token(self, installation_id: str) -> dict[str, Any]:
        token = self.app_jwt()
        response = httpx.post(
            f"https://api.github.com/app/installations/{installation_id}/access_tokens",
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
            },
            timeout=20,
        )
        if response.status_code >= 400:
            raise ValidationError(
                "GitHub rejected the installation token request",
                details={"status": response.status_code, "body": response.text[:500]},
            )
        return response.json()

    def resolve_workflow(self, context: dict[str, Any]) -> dict[str, Any] | None:
        mapping = self.settings.get("github_workflow_map", {}) or {}
        repo = context.get("repository") or ""
        branch = context.get("branch") or ""
        event = context.get("event") or ""
        candidates = [
            f"{repo}#{branch}:{event}",
            f"{repo}#{branch}",
            f"{repo}:{event}",
            repo,
            "*",
        ]
        for key in candidates:
            if key in mapping:
                entry = mapping[key]
                if isinstance(entry, str):
                    return {"workflow_id": entry}
                if isinstance(entry, dict):
                    return dict(entry)
        return None

    async def handle(
        self,
        headers: dict[str, str],
        body: bytes,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        if not self.settings.get("github_enabled", False):
            raise ForbiddenError("The GitHub integration is disabled")
        header = headers.get("x-hub-signature-256") or headers.get("X-Hub-Signature-256")
        if not self.verify(body, header):
            raise ForbiddenError("GitHub webhook signature did not match")
        context = parse_github_event(headers, payload)
        target = self.resolve_workflow(context)
        result: dict[str, Any] = {"accepted": True, "context": context, "matched": bool(target)}
        if self.events is not None:
            self.events.append(
                "integration.github",
                {**context, "workflow": target},
                aggregate_type="repository",
                aggregate_id=context.get("repository"),
                idempotency_key=context.get("delivery"),
            )
        if target is None:
            result["status"] = "ignored"
        else:
            result["workflow"] = target
            workflow_id = str(target.get("workflow_id") or target.get("id") or "")
            if not workflow_id:
                raise ValidationError("GitHub workflow mapping has no workflow_id")
            if self.workflows is None:
                result["status"] = "mapped"
            else:
                run = await self.workflows.run(
                    workflow_id=workflow_id,
                    target_connection_id=target.get("connection_id"),
                    target_published_server_id=target.get("published_server_id"),
                    variables={
                        "github": context,
                        "github.repository": context.get("repository"),
                        "github.branch": context.get("branch"),
                        "github.commit": context.get("commit"),
                        "github.event": context.get("event"),
                        "github.actor": context.get("sender"),
                    },
                    triggered_by=f"github:{context.get('sender') or 'webhook'}",
                    dry_run=bool(target.get("dry_run", False)),
                    trigger="github",
                )
                result["status"] = "dispatched"
                result["execution"] = run
        if self.audit:
            self.audit.emit(
                category="INTEGRATION",
                level="INFO",
                action="github.webhook",
                message=f"GitHub {context['event']} from {context['repository']}",
                actor_type="GITHUB",
                actor_name=str(context.get("sender") or "github"),
                payload={
                    "delivery": context.get("delivery"),
                    "repository": context.get("repository"),
                    "branch": context.get("branch"),
                    "status": result.get("status"),
                },
            )
        if self.broker:
            self.broker.publish("integration.github", result)
        return result
