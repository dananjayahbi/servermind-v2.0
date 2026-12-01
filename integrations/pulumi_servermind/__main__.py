"""Example Pulumi program that declares ServerMind resources."""

from __future__ import annotations

import pulumi
from servermind_sdk import ServerMindClient

from pulumi_servermind import create_resource

client = ServerMindClient()

profile = create_resource(
    "web-profile",
    client=client,
    kind="profile",
    payload={
        "display_name": "web-1",
        "hostname": "127.0.0.1",
        "port": 2222,
        "username": "sandbox",
        "auth_method": "password",
        "password": "sandbox",
        "environment": "lab",
    },
)

published = create_resource(
    "web-published",
    client=client,
    kind="published_server",
    payload={"profile_id": profile.id, "alias": "web-1"},
)

agent = create_resource(
    "build-agent",
    client=client,
    kind="agent",
    payload={"name": "build-agent", "profile": "operator"},
)

pulumi.export("profile_id", profile.id)
pulumi.export("published_id", published.id)
pulumi.export("agent_id", agent.id)
