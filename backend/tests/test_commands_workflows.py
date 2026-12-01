from __future__ import annotations

import asyncio

import pytest

from servermind.db.models import PublishedServer, WorkflowExecution
from servermind.db.session import session_scope
from servermind.services.workflows import WorkflowService
from servermind.workflows.engine import WorkflowEngine


def _seed(services):
    profile = services["profiles"].create(
        {
            "display_name": "Fake target",
            "hostname": "127.0.0.1",
            "port": 2222,
            "username": "tester",
            "auth_method": "password",
            "password": "secret",
        }
    )
    connection = services["runtime"].create(profile, connection_id="conn-command")
    with session_scope() as db:
        row = PublishedServer(
            profile_id=profile["id"],
            alias="fake-target",
            status="AVAILABLE",
            connection_id=connection.id,
        )
        db.add(row)
        db.flush()
        published_id = row.id
    agent_data = services["agents"].create(name="command-agent")
    agent = services["agents"].authenticate(agent_data["api_key"])
    return profile, published_id, agent


def test_agent_command_requires_ownership_and_returns_output(services):
    _profile, published_id, agent = _seed(services)
    lease = services["leases"].claim(agent, server=published_id, ttl_seconds=300)
    result = services["commands"].execute_agent(
        agent=agent, lease_id=lease["id"], command="echo hello", timeout_sec=30
    )
    assert result["status"] == "COMPLETED"
    assert result["exit_code"] == 0
    assert "echo hello" in result["stdout"]
    assert result["lease"]["ttl_seconds"] == 300

    intruder_data = services["agents"].create(name="intruder")
    intruder = services["agents"].authenticate(intruder_data["api_key"])
    with pytest.raises(Exception) as exc:
        services["commands"].execute_agent(
            agent=intruder, lease_id=lease["id"], command="id", timeout_sec=30
        )
    assert "another agent" in str(exc.value).lower()


def test_script_and_stats_paths(services):
    _profile, published_id, agent = _seed(services)
    lease = services["leases"].claim(agent, server=published_id, ttl_seconds=300)
    script = services["commands"].execute_agent(
        agent=agent,
        lease_id=lease["id"],
        command="echo one\necho two",
        timeout_sec=30,
        script=True,
    )
    assert script["status"] == "COMPLETED"
    assert "script:" in script["stdout"]


def test_workflow_engine_executes_and_persists(services):
    _profile, published_id, _agent = _seed(services)
    engine = WorkflowEngine(
        runtime=services["runtime"],
        uploads=services["uploads"],
        published=services["published"],
        broker=services["audit"].broker,
        audit=services["audit"],
        settings=services["settings"],
    )
    workflows = WorkflowService(
        runtime=services["runtime"],
        engine=engine,
        published=services["published"],
        uploads=services["uploads"],
        broker=services["audit"].broker,
        audit=services["audit"],
        settings=services["settings"],
    )
    workflow = workflows.create(
        {
            "name": "Engine smoke",
            "nodes": [
                {
                    "id": "start",
                    "type": "trigger",
                    "position": {"x": 0, "y": 0},
                    "data": {"label": "Start"},
                },
                {
                    "id": "write",
                    "type": "command",
                    "position": {"x": 250, "y": 0},
                    "data": {"label": "Run", "command": "echo workflow", "timeout": 30},
                },
            ],
            "edges": [{"id": "e1", "source": "start", "target": "write"}],
            "variables": [],
        }
    )

    async def run_and_wait():
        execution = await workflows.run(
            workflow_id=workflow["id"],
            target_connection_id=None,
            target_published_server_id=published_id,
            variables={},
        )
        for _ in range(40):
            await asyncio.sleep(0.05)
            with session_scope() as db:
                row = db.get(WorkflowExecution, execution["id"])
                if row and row.status in {"SUCCEEDED", "FAILED", "CANCELLED"}:
                    return row.status, row.logs, row.error
        return "TIMEOUT", [], "workflow did not finish"

    status, logs, error = asyncio.run(run_and_wait())
    assert status == "SUCCEEDED", error
    assert logs
    assert logs[0]["status"] == "success"
    assert "workflow" in logs[0]["output"]
