"""Reference agent: claim a server, run a command, release the lease."""

from __future__ import annotations

import os

from servermind_sdk import AgentClient


def main() -> None:
    api_key = os.environ.get("SERVERMIND_AGENT_KEY")
    if not api_key:
        raise SystemExit("Set SERVERMIND_AGENT_KEY to an agent key created in ServerMind")
    server = os.environ.get("SERVERMIND_SERVER", "sandbox-1")
    with AgentClient(api_key, os.environ.get("SERVERMIND_URL")) as agent:
        capabilities = agent.capabilities()
        print(f"agent={capabilities['agent']['name']} profile={capabilities['profile']['name']}")
        lease = agent.claim_server(server, ttl_seconds=300)
        lease_id = lease["id"]
        try:
            result = agent.execute_command(lease_id, "uname -a")
            print(result.get("output") or result)
        finally:
            agent.release_lease(lease_id)
            print(f"released {lease_id}")


if __name__ == "__main__":
    main()
