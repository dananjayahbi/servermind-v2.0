from __future__ import annotations

import asyncio
import sqlite3

from servermind.db.models import PublishedServer, WorkflowExecution
from servermind.db.session import session_scope


def _seed(services, alias: str = "wf-target"):
    profile = services["profiles"].create(
        {
            "display_name": alias,
            "hostname": "127.0.0.1",
            "port": 2222,
            "username": "tester",
            "auth_method": "password",
            "password": "secret",
        }
    )
    connection = services["runtime"].create(profile, connection_id=f"conn-{alias}")
    with session_scope() as db:
        row = PublishedServer(
            profile_id=profile["id"],
            alias=alias,
            status="AVAILABLE",
            connection_id=connection.id,
        )
        db.add(row)
        db.flush()
        published_id = row.id
    return profile, published_id


def _workflow(services, nodes, edges, *, variables=None, outputs=None, inputs=None):
    return services["workflows"].create(
        {
            "name": "test-workflow",
            "nodes": nodes,
            "edges": edges,
            "variables": variables or [],
            "outputs": outputs or {},
            "inputs": inputs or [],
        }
    )


async def _wait(services, execution_id: str, statuses=None, timeout: float = 8.0):
    statuses = statuses or {"SUCCEEDED", "FAILED", "CANCELLED", "INTERRUPTED"}
    deadline = asyncio.get_running_loop().time() + timeout
    while asyncio.get_running_loop().time() < deadline:
        with session_scope() as db:
            row = db.get(WorkflowExecution, execution_id)
            if row is not None and row.status in statuses:
                return row
        await asyncio.sleep(0.05)
    with session_scope() as db:
        raise AssertionError(f"timeout; status={db.get(WorkflowExecution, execution_id).status}")


def _trigger(label="Start"):
    return {"id": "start", "type": "trigger", "position": {"x": 0, "y": 0}, "data": {"label": label}}


def _node(node_id, node_type, data, x=200):
    return {"id": node_id, "type": node_type, "position": {"x": x, "y": 0}, "data": data}


async def test_parallel_branches_and_outputs(services):
    _profile, published_id = _seed(services)
    workflow = _workflow(
        services,
        [
            _trigger(),
            _node("a", "command", {"label": "A", "command": "echo a", "timeout": 10}),
            _node("b", "command", {"label": "B", "command": "echo b", "timeout": 10}),
            _node("join", "validation", {"label": "Join", "mode": "contains", "expect": "echo"}, x=400),
        ],
        [
            {"id": "e1", "source": "start", "target": "a"},
            {"id": "e2", "source": "start", "target": "b"},
            {"id": "e3", "source": "a", "target": "join"},
            {"id": "e4", "source": "b", "target": "join"},
        ],
        outputs={"a_output": "{{node.a.output}}"},
    )
    execution = await services["workflows"].run(
        workflow_id=workflow["id"],
        target_connection_id=None,
        target_published_server_id=published_id,
        variables={},
    )
    row = await _wait(services, execution["id"], {"SUCCEEDED", "FAILED"})
    assert row.status == "SUCCEEDED", row.error
    statuses = {log["node_id"]: log["status"] for log in row.logs}
    assert statuses["a"] == "success"
    assert statuses["b"] == "success"
    assert row.outputs["a_output"].startswith("echo:")


async def test_conditional_switch_and_skipped_branch(services):
    _profile, published_id = _seed(services, alias="cond-target")
    workflow = _workflow(
        services,
        [
            _trigger(),
            _node("switch", "switch", {"label": "Switch", "expression": "route", "cases": [{"when": "blue", "label": "blue"}], "default": "other"}),
            _node("blue", "command", {"label": "Blue", "command": "echo blue"}, x=350),
            _node("red", "command", {"label": "Red", "command": "echo red"}, x=350),
        ],
        [
            {"id": "e1", "source": "start", "target": "switch"},
            {"id": "e2", "source": "switch", "target": "blue", "label": "blue"},
            {"id": "e3", "source": "switch", "target": "red", "label": "other"},
        ],
        variables=[{"key": "route", "label": "Route", "default": "blue"}],
    )
    execution = await services["workflows"].run(
        workflow_id=workflow["id"],
        target_connection_id=None,
        target_published_server_id=published_id,
        variables={"route": "blue"},
    )
    row = await _wait(services, execution["id"], {"SUCCEEDED", "FAILED"})
    assert row.status == "SUCCEEDED", row.error
    statuses = {log["node_id"]: log["status"] for log in row.logs}
    assert statuses["blue"] == "success"
    assert statuses.get("red") == "skipped"


async def test_loop_and_matrix(services):
    _profile, published_id = _seed(services, alias="loop-target")
    workflow = _workflow(
        services,
        [
            _trigger(),
            _node("loop", "loop", {"label": "Loop", "items": ["one", "two"], "item_var": "value", "steps": [{"type": "command", "data": {"label": "Echo", "command": "echo {{value}}"}}]}),
        ],
        [{"id": "e1", "source": "start", "target": "loop"}],
    )
    execution = await services["workflows"].run(
        workflow_id=workflow["id"],
        target_connection_id=None,
        target_published_server_id=published_id,
        variables={},
    )
    row = await _wait(services, execution["id"], {"SUCCEEDED", "FAILED"})
    assert row.status == "SUCCEEDED", row.error
    log = next(item for item in row.logs if item["node_id"] == "loop")
    assert "2 item(s)" in log["output"]


async def test_dry_run_mocks_side_effects(services):
    _profile, published_id = _seed(services, alias="dry-target")
    workflow = _workflow(
        services,
        [_trigger(), _node("cmd", "command", {"label": "Cmd", "command": "echo real"})],
        [{"id": "e1", "source": "start", "target": "cmd"}],
    )
    execution = await services["workflows"].run(
        workflow_id=workflow["id"],
        target_connection_id=None,
        target_published_server_id=published_id,
        dry_run=True,
    )
    row = await _wait(services, execution["id"], {"SUCCEEDED", "FAILED"})
    assert row.status == "SUCCEEDED"
    assert row.logs[0]["status"] == "mocked"
    assert "Would run" in row.logs[0]["output"]


async def test_approval_pauses_and_resumes(services):
    _profile, published_id = _seed(services, alias="approval-target")
    workflow = _workflow(
        services,
        [
            _trigger(),
            _node("approve", "approval", {"label": "Approve deploy", "message": "Ship it?", "timeout": 10}),
            _node("after", "command", {"label": "After", "command": "echo after"}, x=400),
        ],
        [
            {"id": "e1", "source": "start", "target": "approve"},
            {"id": "e2", "source": "approve", "target": "after"},
        ],
    )
    execution = await services["workflows"].run(
        workflow_id=workflow["id"],
        target_connection_id=None,
        target_published_server_id=published_id,
        variables={},
    )
    await _wait(services, execution["id"], {"WAITING_APPROVAL"})
    pending = services["workflows"].pending_approvals(execution["id"])
    assert pending
    services["workflows"].approve(execution["id"], pending[0]["node_id"], approved=True, note="ok")
    row = await _wait(services, execution["id"], {"SUCCEEDED", "FAILED"})
    assert row.status == "SUCCEEDED", row.error


async def test_versions_replay_and_diff(services):
    _profile, published_id = _seed(services, alias="version-target")
    workflow = _workflow(
        services,
        [_trigger(), _node("cmd", "command", {"label": "Cmd", "command": "echo v1"})],
        [{"id": "e1", "source": "start", "target": "cmd"}],
    )
    published = services["workflows"].publish(workflow["id"], notes="first")
    assert published["version"] == 2
    versions = services["workflows"].versions(workflow["id"])
    assert versions[0]["version"] == 2
    execution = await services["workflows"].run(
        workflow_id=workflow["id"],
        target_connection_id=None,
        target_published_server_id=published_id,
        variables={},
        version=2,
        use_draft=False,
    )
    row = await _wait(services, execution["id"], {"SUCCEEDED", "FAILED"})
    assert row.status == "SUCCEEDED"
    replay = await services["workflows"].replay(execution["id"])
    replay_row = await _wait(services, replay["id"], {"SUCCEEDED", "FAILED"})
    assert replay_row.status == "SUCCEEDED"
    diff = services["workflows"].diff_executions(execution["id"], replay["id"])
    assert diff["left"]["status"] == "SUCCEEDED"


async def test_inputs_outputs_and_typed_variables(services):
    _profile, published_id = _seed(services, alias="contract-target")
    workflow = _workflow(
        services,
        [_trigger(), _node("cmd", "command", {"label": "Cmd", "command": "echo {{count}}"})],
        [{"id": "e1", "source": "start", "target": "cmd"}],
        variables=[{"key": "count", "label": "Count", "type": "number", "default": 1}],
        inputs=[{"key": "count", "label": "Count", "required": True}],
        outputs={"message": "{{node.cmd.output}}", "count": "{{count}}"},
    )
    execution = await services["workflows"].run(
        workflow_id=workflow["id"],
        target_connection_id=None,
        target_published_server_id=published_id,
        variables={"count": "3"},
    )
    row = await _wait(services, execution["id"], {"SUCCEEDED", "FAILED"})
    assert row.status == "SUCCEEDED", row.error
    assert row.outputs["count"] == 3.0
    assert "echo 3" in row.outputs["message"]


async def test_secret_resolution_and_http_auth(services):
    services["workflows"].create_secret({"name": "API_TOKEN", "value": "s3cret"})
    assert services["workflows"].resolve_secret("API_TOKEN") == "s3cret"
    assert services["workflows"].list_secrets()[0]["name"] == "API_TOKEN"
    services["workflows"].create_http_auth(
        {"name": "ops", "kind": "bearer", "secret": "token"}
    )
    headers = services["workflows"].resolve_http_auth("ops")
    assert headers["Authorization"] == "Bearer token"


async def test_database_query_node(services, tmp_path):
    _profile, published_id = _seed(services, alias="db-target")
    db_path = tmp_path / "query.db"
    with sqlite3.connect(db_path) as conn:
        conn.execute("create table items (id integer, name text)")
        conn.execute("insert into items values (1, 'alpha')")
    workflow = _workflow(
        services,
        [
            _trigger(),
            _node(
                "query",
                "database_query",
                {
                    "label": "Query",
                    "dsn": f"sqlite:///{db_path.as_posix()}",
                    "query": "select id, name from items",
                },
            ),
        ],
        [{"id": "e1", "source": "start", "target": "query"}],
    )
    execution = await services["workflows"].run(
        workflow_id=workflow["id"],
        target_connection_id=None,
        target_published_server_id=published_id,
        variables={},
    )
    row = await _wait(services, execution["id"], {"SUCCEEDED", "FAILED"})
    assert row.status == "SUCCEEDED", row.error
    assert "alpha" in row.logs[0]["output"]


async def test_triggers_and_webhook(services):
    _profile, published_id = _seed(services, alias="trigger-target")
    workflow = _workflow(
        services,
        [_trigger(), _node("cmd", "command", {"label": "Cmd", "command": "echo trigger"})],
        [{"id": "e1", "source": "start", "target": "cmd"}],
    )
    trigger = services["workflows"].create_trigger(
        workflow["id"],
        {
            "name": "hook",
            "kind": "webhook",
            "config": {"published_server_id": published_id, "variables": {"source": "hook"}},
        },
    )
    fired = await services["workflows"].fire_webhook(
        workflow["id"], trigger["secret"], payload={"extra": "yes"}
    )
    row = await _wait(services, fired["id"], {"SUCCEEDED", "FAILED"})
    assert row.status == "SUCCEEDED", row.error
    assert row.variables["source"] == "hook"
    cron = services["workflows"].create_trigger(
        workflow["id"], {"name": "cron", "kind": "cron", "config": {"expression": "* * * * *", "published_server_id": published_id}}
    )
    assert cron["id"]


async def test_compensation_runs_on_failure(services):
    _profile, published_id = _seed(services, alias="comp-target")
    workflow = _workflow(
        services,
        [
            _trigger(),
            _node("fail", "command", {"label": "Fail", "command": "exit 7", "rollback": "echo rollback"}),
        ],
        [{"id": "e1", "source": "start", "target": "fail"}],
    )
    execution = await services["workflows"].run(
        workflow_id=workflow["id"],
        target_connection_id=None,
        target_published_server_id=published_id,
        variables={},
    )
    row = await _wait(services, execution["id"], {"SUCCEEDED", "FAILED"})
    assert row.status == "FAILED"
    assert row.compensations
    assert "rollback" in row.compensations[0]["command"]


async def test_pool_loop_runs_per_target(services):
    _profile, published_id = _seed(services, alias="pool-a")
    workflow = _workflow(
        services,
        [
            _trigger(),
            _node(
                "pool",
                "pool_loop",
                {
                    "label": "Pool",
                    "pool": "web",
                    "item_var": "target",
                    "max_parallel": 2,
                    "steps": [{"type": "command", "data": {"label": "Ping", "command": "echo {{target}}"}}],
                },
            ),
        ],
        [{"id": "e1", "source": "start", "target": "pool"}],
    )
    services["workflow_engine"].pool_resolver = lambda name: [
        {"alias": "pool-a", "hostname": "10.0.0.1", "connection_id": "conn-pool-a", "published_server_id": published_id}
    ]
    execution = await services["workflows"].run(
        workflow_id=workflow["id"],
        target_connection_id=None,
        target_published_server_id=published_id,
        variables={},
    )
    row = await _wait(services, execution["id"], {"SUCCEEDED", "FAILED"})
    assert row.status == "SUCCEEDED", row.error
    log = next(item for item in row.logs if item["node_id"] == "pool")
    assert "1 item(s)" in log["output"]


async def test_paused_execution_can_resume(services):
    _profile, published_id = _seed(services, alias="pause-target")
    workflow = _workflow(
        services,
        [
            _trigger(),
            _node("one", "command", {"label": "One", "command": "echo one"}),
            _node("two", "command", {"label": "Two", "command": "echo two"}, x=400),
        ],
        [
            {"id": "e1", "source": "start", "target": "one"},
            {"id": "e2", "source": "one", "target": "two"},
        ],
    )
    execution = await services["workflows"].run(
        workflow_id=workflow["id"],
        target_connection_id=None,
        target_published_server_id=published_id,
        variables={},
    )
    with session_scope() as db:
        row = db.get(WorkflowExecution, execution["id"])
        if row.status == "RUNNING":
            services["workflows"].pause(execution["id"])
    row = await _wait(services, execution["id"], {"PAUSED", "SUCCEEDED", "FAILED"})
    if row.status == "PAUSED":
        services["workflows"].resume(execution["id"])
        row = await _wait(services, execution["id"], {"SUCCEEDED", "FAILED"})
    assert row.status == "SUCCEEDED"
