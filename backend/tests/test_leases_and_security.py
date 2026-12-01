from __future__ import annotations

import concurrent.futures
import threading

import pytest

from servermind.core.errors import AgentRevokedError, LeaseNotOwnedError, ValidationError
from servermind.db.models import PublishedServer, ServerProfile
from servermind.db.session import session_scope


def _seed_server(services) -> tuple[str, str]:
    profiles = services["profiles"]
    profile = profiles.create(
        {
            "display_name": "Test server",
            "hostname": "127.0.0.1",
            "port": 2222,
            "username": "tester",
            "auth_method": "password",
            "password": "secret",
        }
    )
    connection_id = "conn-1"
    services["runtime"].create(profile, connection_id=connection_id)
    with session_scope() as db:
        row = PublishedServer(
            profile_id=profile["id"],
            alias="test-server",
            status="AVAILABLE",
            connection_id=connection_id,
        )
        db.add(row)
        db.flush()
        published_id = row.id
    return profile["id"], published_id


def _agent(services, name: str):
    data = services["agents"].create(name=name)
    return services["agents"].authenticate(data["api_key"], ip="127.0.0.1")


def test_agent_key_is_hashed_and_revocable(services):
    data = services["agents"].create(name="opencode")
    assert data["api_key"].startswith("smk_")
    assert data["api_key"] not in str(services["agents"].list())
    agent = services["agents"].authenticate(data["api_key"])
    assert agent.name == "opencode"
    services["agents"].revoke(agent.id)
    with pytest.raises(AgentRevokedError):
        services["agents"].authenticate(data["api_key"])


def test_lease_is_exclusive_and_renewable(services):
    _profile_id, published_id = _seed_server(services)
    agent_a = _agent(services, "agent-a")
    agent_b = _agent(services, "agent-b")
    lease = services["leases"].claim(agent_a, server=published_id, ttl_seconds=120)
    assert lease["status"] == "ACTIVE"
    with pytest.raises(Exception) as exc:
        services["leases"].claim(agent_b, server=published_id)
    assert "busy" in str(exc.value).lower() or "leased" in str(exc.value).lower()
    renewed = services["leases"].renew(agent_a, lease["id"], ttl_seconds=300)
    assert renewed["ttl_seconds"] == 300
    released = services["leases"].release(agent_a, lease["id"])
    assert released["status"] == "RELEASED"
    claim_b = services["leases"].claim(agent_b, server=published_id)
    assert claim_b["agent_id"] == agent_b.id


def test_concurrent_claims_allow_exactly_one_winner(services):
    _profile_id, published_id = _seed_server(services)
    agents = [_agent(services, f"agent-{index}") for index in range(8)]
    barrier = threading.Barrier(8)

    def claim(agent):
        barrier.wait()
        try:
            return services["leases"].claim(agent, server=published_id, ttl_seconds=120)
        except Exception as exc:
            return exc

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(claim, agents))
    winners = [result for result in results if isinstance(result, dict)]
    losers = [result for result in results if isinstance(result, Exception)]
    assert len(winners) == 1
    assert len(losers) == 7


def test_lease_ownership_blocks_other_agent(services):
    _profile_id, published_id = _seed_server(services)
    agent_a = _agent(services, "owner")
    agent_b = _agent(services, "intruder")
    lease = services["leases"].claim(agent_a, server=published_id)
    with pytest.raises(LeaseNotOwnedError):
        services["leases"].require(agent_b, lease["id"])


def test_access_request_approval_publishes(services):
    profile_id, _published_id = _seed_server(services)
    agent = _agent(services, "requester")
    request = services["access"].request(
        agent, profile_id=profile_id, reason="Need to deploy", requested_ttl=300
    )
    approved = services["access"].approve(request["id"])
    assert approved["status"] == "APPROVED"
    assert approved["published_server_id"]
    available = services["published"].list()
    assert any(server["profile_id"] == profile_id for server in available)


def test_settings_validation(services):
    with pytest.raises(ValidationError):
        services["settings"].update({"lease_min_ttl_sec": 99999})
    updated = services["settings"].update({"lease_default_ttl_sec": 1800})
    assert updated["lease_default_ttl_sec"] == 1800


def test_profile_secrets_are_encrypted_at_rest(services):
    profile_id, _published_id = _seed_server(services)
    with session_scope() as db:
        row = db.get(ServerProfile, profile_id)
        assert row.password_enc
        assert row.password_enc != "secret"
    public = services["profiles"].list()[0]
    assert "password" not in public
    assert public["has_password"] is True
