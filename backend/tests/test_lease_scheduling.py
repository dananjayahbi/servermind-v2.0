from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta

import pytest

from servermind.core.errors import (
    LeaseBlackoutError,
    LeaseBundleError,
    LeaseCapabilityError,
    LeaseQuotaError,
    LeaseReservationError,
    ValidationError,
)
from servermind.db.models import Lease, LeaseQueue, LeaseReservation, PublishedServer
from servermind.db.session import session_scope
from servermind.mcp.operations import AgentOperations


def _seed(services, *, alias: str, tags: list[str] | None = None, server_class: str = "unclassified"):
    profile = services["profiles"].create(
        {
            "display_name": alias,
            "hostname": "127.0.0.1",
            "port": 2222,
            "username": "tester",
            "auth_method": "password",
            "password": "secret",
            "tags": tags or [],
            "server_class": server_class,
        }
    )
    connection_id = f"conn-{alias}"
    services["runtime"].create(profile, connection_id=connection_id)
    with session_scope() as db:
        row = PublishedServer(
            profile_id=profile["id"],
            alias=alias,
            status="AVAILABLE",
            connection_id=connection_id,
        )
        db.add(row)
        db.flush()
        return row.id


def _agent(services, name: str, **fields):
    data = services["agents"].create(name=name, **fields)
    return services["agents"].authenticate(data["api_key"], ip="127.0.0.1")


def _ops(services, agent) -> AgentOperations:
    return AgentOperations(
        agent=agent,
        published=services["published"],
        leases=services["leases"],
        commands=services["commands"],
        access=services["access"],
        uploads=services["uploads"],
        runtime=services["runtime"],
        audit=services["audit"],
        settings=services["settings"],
        approvals=services["approvals"],
        idempotency=services["idempotency"],
        context=services["context"],
        tunnels=services["tunnels"],
        federation=services["federation"],
    )


def test_queue_priority_fifo_fair_share_and_snapshot(services):
    server_id = _seed(services, alias="queue-server")
    holder = _agent(services, "holder")
    low = _agent(services, "low")
    high = _agent(services, "high")
    services["leases"].claim(holder, server=server_id, ttl_seconds=120)

    first = services["leases"].join_queue(low, server=server_id, priority=50)
    second = services["leases"].join_queue(high, server=server_id, priority=80)
    first = services["leases"].list_queue(agent_id=low.id)[0]
    assert first["position"] == 2
    assert second["position"] == 1
    assert second["estimated_wait_sec"] is not None

    snapshot = services["leases"].scheduling_snapshot(low.id)[server_id]
    assert snapshot["queue_length"] == 2
    assert snapshot["my_position"] == 2

    services["leases"].release(holder, services["leases"].list(status="ACTIVE", agent_id=holder.id)[0]["id"])
    active = services["leases"].list(status="ACTIVE")
    assert len(active) == 1
    assert active[0]["agent_id"] == high.id

    entry = services["leases"].list_queue(agent_id=high.id, status="GRANTED")[0]
    assert entry["granted_lease_id"] == active[0]["id"]

    services["leases"].release(high, active[0]["id"])
    active = services["leases"].list(status="ACTIVE")
    assert len(active) == 1
    assert active[0]["agent_id"] == low.id


def test_reservation_preempts_and_resume_queue(services):
    server_id = _seed(services, alias="reserved-server")
    batch_agent = _agent(services, "batch")
    urgent = _agent(services, "urgent")
    lease = services["leases"].claim(batch_agent, server=server_id, ttl_seconds=600, priority=20)

    now = datetime.now(UTC)
    reservation = services["leases"].reserve(
        urgent,
        server=server_id,
        starts_at=(now - timedelta(seconds=5)).isoformat(),
        ends_at=(now + timedelta(minutes=10)).isoformat(),
        priority=80,
    )
    summary = services["leases"].sweep_scheduling()
    assert summary["reservations_activated"] == 1
    rows = services["leases"].list_reservations(agent_id=urgent.id)
    assert rows[0]["status"] == "ACTIVE"
    active = services["leases"].list(status="ACTIVE")
    assert len(active) == 1 and active[0]["agent_id"] == urgent.id

    old = services["leases"].get(lease["id"])
    assert old["status"] == "PREEMPTED"
    assert old["checkpoint"]["lease_id"] == lease["id"]
    queued = services["leases"].list_queue(agent_id=batch_agent.id)
    assert queued and queued[0]["meta"]["resume"] is True
    assert reservation["id"] == rows[0]["id"]


def test_upcoming_reservation_blocks_regular_claim(services):
    server_id = _seed(services, alias="future-reservation")
    now = datetime.now(UTC)
    first = _agent(services, "planner")
    second = _agent(services, "opportunist")
    services["leases"].reserve(
        first,
        server=server_id,
        starts_at=(now + timedelta(seconds=30)).isoformat(),
        ends_at=(now + timedelta(minutes=10)).isoformat(),
        priority=90,
    )
    with pytest.raises(LeaseReservationError):
        services["leases"].claim(second, server=server_id)


def test_bundle_is_atomic(services):
    one = _seed(services, alias="bundle-one")
    two = _seed(services, alias="bundle-two")
    three = _seed(services, alias="bundle-three")
    holder = _agent(services, "bundle-holder")
    claimant = _agent(services, "bundle-claimant")
    services["leases"].claim(holder, server=three, ttl_seconds=300)

    with pytest.raises(LeaseBundleError):
        services["leases"].claim_bundle(claimant, servers=[one, two, three])
    assert services["leases"].list(agent_id=claimant.id) == []

    bundle = services["leases"].claim_bundle(claimant, servers=[one, two], label="tier")
    assert bundle["server_count"] == 2
    assert len(bundle["leases"]) == 2
    released = services["leases"].release_bundle(claimant, bundle["bundle_id"])
    assert released["status"] == "RELEASED"
    assert services["leases"].list(status="ACTIVE", agent_id=claimant.id) == []


def test_shared_read_lease_and_capability_enforcement(services):
    server_id = _seed(services, alias="shared-server")
    writer = _agent(services, "writer")
    observer = _agent(services, "observer", profile="observer")
    services["leases"].claim(writer, server=server_id, ttl_seconds=300)
    shared = services["leases"].claim(
        observer,
        server=server_id,
        mode="SHARED_READ",
        capabilities=["observe", "files"],
    )
    assert shared["mode"] == "SHARED_READ"
    assert services["leases"].get(shared["id"])["status"] == "ACTIVE"
    with pytest.raises(LeaseCapabilityError):
        services["leases"].require(observer, shared["id"], capability="commands")
    services["leases"].require(observer, shared["id"], capability="observe")


def test_handoff_requires_approval_and_transfers(services):
    server_id = _seed(services, alias="handoff-server")
    source = _agent(services, "shift-a")
    target = _agent(services, "shift-b")
    lease = services["leases"].claim(source, server=server_id, ttl_seconds=300)
    ops = _ops(services, source)

    approval = asyncio.run(
        ops.request_lease_handoff(
            lease_id=lease["id"], to_agent=target.name, reason="shift change"
        )
    )
    assert approval["status"] == "PENDING"
    services["approvals"].resolve(approval["approval_id"], approved=True, actor="operator")
    result = asyncio.run(ops.complete_lease_handoff(approval_id=approval["approval_id"]))
    assert result["agent_id"] == target.id
    assert result["handoff"]["to_agent_name"] == target.name


def test_quotas_from_agent_profile_and_team(services):
    one = _seed(services, alias="quota-one")
    two = _seed(services, alias="quota-two")
    three = _seed(services, alias="quota-three")
    four = _seed(services, alias="quota-four")
    limited = _agent(services, "limited", max_active_leases=1)
    services["leases"].claim(limited, server=one)
    with pytest.raises(LeaseQuotaError):
        services["leases"].claim(limited, server=two)
    renewed = services["leases"].claim(limited, server=one, ttl_seconds=120)
    assert renewed["status"] == "ACTIVE"

    services["settings"].update(
        {"lease_quota_profiles": {"observer": {"active": 0, "queued": 1}}}
    )
    observer = _agent(services, "single-queue", profile="observer")
    services["leases"].join_queue(observer, server=one)
    with pytest.raises(LeaseQuotaError):
        services["leases"].join_queue(observer, server=two)

    services["settings"].update(
        {"lease_quota_teams": {"ops": {"active": 1, "queued": 0}}}
    )
    team_agent = _agent(services, "team-agent", team="ops")
    services["leases"].claim(team_agent, server=two)
    with pytest.raises(LeaseQuotaError):
        services["leases"].claim(team_agent, server=three)

    unlimited = _agent(services, "unlimited")
    services["leases"].claim(unlimited, server=three)
    services["leases"].claim(unlimited, server=four)
    assert len(services["leases"].list(status="ACTIVE", agent_id=unlimited.id)) == 2


def test_per_class_ttl_grace_heartbeat_and_dead_agent(services):
    server_id = _seed(services, alias="prod-server", server_class="prod")
    agent = _agent(services, "ttl-agent")
    services["settings"].update(
        {
            "lease_ttl_classes": {
                "prod": {"min": 60, "default": 300, "max": 600}
            },
            "lease_grace_sec": 120,
            "lease_dead_agent_sec": 60,
        }
    )
    lease = services["leases"].claim(agent, server=server_id, ttl_seconds=5000)
    assert lease["ttl_seconds"] == 600
    assert lease["server_class"] == "prod"

    with session_scope() as db:
        row = db.get(Lease, lease["id"])
        row.expires_at = datetime.now(UTC) - timedelta(seconds=30)
    assert services["leases"].require(agent, lease["id"])["status"] == "ACTIVE"

    renewed = services["leases"].heartbeat(agent, lease["id"], ttl_seconds=120)
    assert renewed["heartbeat_at"] is not None

    with session_scope() as db:
        row = db.get(Lease, lease["id"])
        row.expires_at = datetime.now(UTC) - timedelta(seconds=400)
        row.heartbeat_at = datetime.now(UTC) - timedelta(seconds=400)
    assert services["leases"].sweep_expired() == 1
    assert services["leases"].get(lease["id"])["status"] == "EXPIRED"

    second = services["leases"].claim(agent, server=server_id, ttl_seconds=120)
    with session_scope() as db:
        row = db.get(Lease, second["id"])
        row.heartbeat_at = datetime.now(UTC) - timedelta(seconds=300)
    summary = services["leases"].sweep_scheduling()
    assert summary["dead_leases"] == 1
    reclaimed = services["leases"].get(second["id"])
    assert reclaimed["status"] == "EXPIRED"
    assert reclaimed["release_reason"] == "agent_dead"


def test_safe_windows_are_disabled_until_configured(services):
    server_id = _seed(services, alias="window-server")
    agent = _agent(services, "window-agent")
    services["leases"].claim(agent, server=server_id)

    services["settings"].update(
        {
            "lease_blackout_windows": [
                {
                    "name": "freeze",
                    "days": ["mon", "tue", "wed", "thu", "fri", "sat", "sun"],
                    "start": "00:00",
                    "end": "00:00",
                    "timezone": "UTC",
                    "servers": ["*"],
                }
            ]
        }
    )
    with pytest.raises(LeaseBlackoutError):
        services["leases"].claim(_agent(services, "blocked"), server=server_id)

    emergency = _agent(services, "emergency")
    lease = services["leases"].claim(
        emergency,
        server=server_id,
        break_glass=True,
        justification="SEV-1 outage: restore the primary database now",
        priority=90,
    )
    assert lease["is_break_glass"] is True
    with pytest.raises(ValidationError):
        services["leases"].claim(
            _agent(services, "no-justification"), server=server_id, break_glass=True
        )


def test_pool_affinity_and_capacity(services):
    warm = _seed(services, alias="pool-warm", tags=["warm"])
    cold = _seed(services, alias="pool-cold", tags=["cold"])
    services["leases"].create_pool(
        name="web", member_ids=[warm, cold], max_slots=2
    )
    agent = _agent(services, "pool-agent")
    lease = services["leases"].claim(
        agent, server="pool:web", affinity_tags=["warm"]
    )
    assert lease["published_server_id"] == warm
    second = services["leases"].claim(
        agent, server="pool:web", anti_affinity_tags=["warm"]
    )
    assert second["published_server_id"] == cold
    pools = services["leases"].list_pools()
    assert pools[0]["active_slots"] == 2
    assert len(pools[0]["members"]) == 2


def test_intent_and_lease_analytics(services):
    server_id = _seed(services, alias="analytics-server")
    agent = _agent(services, "analytics-agent")
    lease = services["leases"].claim(
        agent,
        server=server_id,
        intent={
            "task": "rollout",
            "ticket": "OPS-42",
            "expected_duration_sec": 120,
        },
    )
    assert lease["intent"]["ticket"] == "OPS-42"
    services["leases"].release(agent, lease["id"])
    analytics = services["leases"].analytics(days=7)
    assert analytics["summary"]["leases"] >= 1
    assert "heatmap" in analytics
    assert "utilization" in analytics
    assert "contention" in analytics


def test_queue_entries_expire_and_sweep(services):
    server_id = _seed(services, alias="expiring-queue")
    holder = _agent(services, "queue-holder")
    waiter = _agent(services, "queue-waiter")
    services["leases"].claim(holder, server=server_id)
    entry = services["leases"].join_queue(waiter, server=server_id)
    with session_scope() as db:
        row = db.get(LeaseQueue, entry["id"])
        row.expires_at = datetime.now(UTC) - timedelta(seconds=1)
    summary = services["leases"].sweep_scheduling()
    assert summary["queue_expired"] == 1
    assert services["leases"].list_queue(agent_id=waiter.id, status="EXPIRED")


def test_reservation_end_releases_lease(services):
    server_id = _seed(services, alias="ending-reservation")
    agent = _agent(services, "reserved-agent")
    now = datetime.now(UTC)
    reservation = services["leases"].reserve(
        agent,
        server=server_id,
        starts_at=(now - timedelta(seconds=5)).isoformat(),
        ends_at=(now + timedelta(seconds=30)).isoformat(),
    )
    services["leases"].sweep_scheduling()
    active = services["leases"].list(status="ACTIVE", agent_id=agent.id)
    assert len(active) == 1
    with session_scope() as db:
        row = db.get(LeaseReservation, reservation["id"])
        row.ends_at = datetime.now(UTC) - timedelta(seconds=1)
    services["leases"].sweep_scheduling()
    assert services["leases"].get(active[0]["id"])["status"] == "RELEASED"
    assert services["leases"].list_reservations(agent_id=agent.id)[0]["status"] == "COMPLETED"

def test_scheduling_settings_validation_and_defaults(services):
    with pytest.raises(ValidationError):
        services["settings"].update(
            {
                "lease_safe_windows": [
                    {"name": "bad", "days": ["noday"], "start": "09:00", "end": "17:00"}
                ]
            }
        )
    with pytest.raises(ValidationError):
        services["settings"].update(
            {"lease_ttl_classes": {"prod": {"min": 600, "default": 300, "max": 900}}}
        )
    updated = services["settings"].update(
        {
            "lease_safe_windows": [
                {
                    "name": "business",
                    "days": ["mon", "tue"],
                    "start": "09:00",
                    "end": "17:00",
                    "timezone": "+02:00",
                    "servers": ["prod-*"],
                    "classes": ["prod"],
                }
            ],
            "lease_ttl_classes": {
                "prod": {"min": 60, "default": 300, "max": 900}
            },
            "lease_quota_teams": {"ops": {"active": 2, "queued": 1}},
        }
    )
    assert updated["lease_safe_windows"][0]["name"] == "business"
    assert updated["lease_ttl_classes"]["prod"]["max"] == 900
    assert updated["lease_quota_teams"]["ops"]["active"] == 2
    assert updated["lease_quota_default_active"] == 0
    assert updated["lease_quota_default_queued"] == 0
