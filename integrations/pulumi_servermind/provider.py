"""Pulumi dynamic provider for ServerMind profiles, servers, and agents."""

from __future__ import annotations

from typing import Any

try:  # pragma: no cover - optional dependency
    import pulumi
    from pulumi import dynamic
except Exception:  # pragma: no cover
    pulumi = None
    dynamic = None


class ServerMindProvider:
    """Small provider core that is easy to test without Pulumi installed."""

    def __init__(self, client: Any) -> None:
        self.client = client

    def create(self, kind: str, payload: dict[str, Any]) -> dict[str, Any]:
        if kind == "profile":
            return self.client.create_profile(payload)
        if kind == "published_server":
            return self.client.publish_server(payload)
        if kind == "agent":
            return self.client.create_agent(payload)
        raise ValueError(f"Unsupported ServerMind resource kind: {kind}")

    def delete(self, kind: str, resource_id: str) -> None:
        if kind == "agent":
            self.client.revoke_agent(resource_id)
            return
        raise ValueError(f"Deleting {kind} is not supported by this provider")


if dynamic is not None:

    class ServerMindResourceProvider(dynamic.ResourceProvider):
        def __init__(self, client: Any) -> None:
            self.core = ServerMindProvider(client)

        def create(self, props: dict[str, Any]) -> Any:
            result = self.core.create(str(props["kind"]), dict(props.get("payload") or {}))
            return dynamic.CreateResult(
                id=str(result.get("id") or result.get("name")),
                outs={**props, **result},
            )

        def delete(self, resource_id: str, props: dict[str, Any]) -> None:
            self.core.delete(str(props.get("kind") or ""), resource_id)


def create_resource(
    name: str,
    *,
    client: Any,
    kind: str,
    payload: dict[str, Any],
    opts: Any = None,
) -> Any:
    """Create a Pulumi dynamic resource. Requires the ``pulumi`` package."""
    if pulumi is None or dynamic is None:
        raise RuntimeError("Install the 'pulumi' package to use the Pulumi provider")
    return dynamic.Resource(
        ServerMindResourceProvider(client),
        name,
        {"kind": kind, "payload": payload},
        opts,
    )
