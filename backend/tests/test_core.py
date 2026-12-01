from __future__ import annotations

from servermind.core.security import (
    SecretBox,
    hash_agent_key,
    redact,
    verify_agent_key,
)
from servermind.workflows.engine import _safe_eval, _topological_sort, interpolate


def test_agent_key_hash_roundtrip():
    key = "smk_example_key_value"
    digest = hash_agent_key(key)
    assert verify_agent_key(key, digest)
    assert not verify_agent_key("smk_wrong", digest)


def test_redaction_removes_common_secrets():
    payload = {
        "password": "hunter2",
        "command": "curl -H 'Authorization: Bearer smk_abcdefghijklmnopqrstuvwxyz123456'",
        "nested": {"passphrase": "secret", "safe": "value"},
    }
    cleaned = redact(payload)
    assert cleaned["password"] == "[REDACTED]"
    assert cleaned["nested"]["passphrase"] == "[REDACTED]"
    assert cleaned["nested"]["safe"] == "value"
    assert "smk_abcdefghijklmnopqrstuvwxyz123456" not in cleaned["command"]


def test_secret_box_roundtrip(tmp_path):
    box = SecretBox(tmp_path / "secret.key")
    token = box.encrypt("super-secret")
    assert token and token != "super-secret"
    assert box.decrypt(token) == "super-secret"


def test_interpolation():
    assert interpolate("hello {{name}}", {"name": "world"}) == "hello world"
    assert interpolate("{{missing}}", {}) == "{{missing}}"


def test_topological_sort_and_cycle():
    nodes = [
        {"id": "a", "type": "trigger"},
        {"id": "b", "type": "command"},
        {"id": "c", "type": "note"},
    ]
    edges = [
        {"source": "a", "target": "b"},
        {"source": "b", "target": "c"},
    ]
    assert [node["id"] for node in _topological_sort(nodes, edges)] == ["a", "b", "c"]
    with pytest.raises(ValueError):
        _topological_sort(nodes, [*edges, {"source": "c", "target": "a"}])


def test_safe_condition_eval():
    assert _safe_eval("contains(last_output, 'ok')", {"last_output": "all ok"}) is True
    assert _safe_eval("last_exit_code == 0", {"last_exit_code": 0}) is True
    assert _safe_eval("not contains(last_output, 'fail')", {"last_output": "ok"}) is True
    with pytest.raises(ValueError):
        _safe_eval("__import__('os').system('echo hacked')", {})


import pytest  # noqa: E402
