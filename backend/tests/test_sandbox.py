from __future__ import annotations

from pathlib import Path

import paramiko
from typer.testing import CliRunner

from servermind.cli import app
from servermind.sandbox import MockSSHServer


def test_mock_ssh_sandbox_exec_and_sftp(tmp_path: Path):
    with MockSSHServer(port=0, root=tmp_path / "root") as server:
        info = server.info()
        client = paramiko.SSHClient()
        client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        client.connect(
            info["host"],
            port=info["port"],
            username=info["username"],
            password=info["password"],
            timeout=10,
            allow_agent=False,
            look_for_keys=False,
        )
        try:
            _stdin, stdout, _stderr = client.exec_command("echo sandbox-ok")
            assert stdout.read().decode().strip() == "sandbox-ok"
            _stdin, stdout, _stderr = client.exec_command("whoami")
            assert stdout.read().decode().strip() == "sandbox"
            _stdin, stdout, _stderr = client.exec_command("exit 7")
            assert stdout.channel.recv_exit_status() == 7
            sftp = client.open_sftp()
            try:
                remote = "/notes.txt"
                with sftp.open(remote, "wb") as handle:
                    handle.write(b"hello sandbox")
                with sftp.open(remote, "rb") as handle:
                    assert handle.read() == b"hello sandbox"
                assert "notes.txt" in sftp.listdir("/")
            finally:
                sftp.close()
        finally:
            client.close()


def test_cli_completions_and_doctor_help():
    runner = CliRunner()
    result = runner.invoke(app, ["completions", "powershell"])
    assert result.exit_code == 0
    assert "Register-ArgumentCompleter" in result.stdout
    result = runner.invoke(app, ["completions", "bash"])
    assert result.exit_code == 0
    assert "complete -F" in result.stdout
    result = runner.invoke(app, ["completions", "zsh"])
    assert result.exit_code == 0
    assert "#compdef servermind" in result.stdout
    result = runner.invoke(app, ["completions", "fish"])
    assert result.exit_code == 2
    result = runner.invoke(app, ["headless", "--help"])
    assert result.exit_code == 0
    assert "without the desktop shell" in result.stdout.lower() or "headless" in result.stdout.lower()


def test_seed_fleet_uses_operator_api():
    class FakeClient:
        def __init__(self) -> None:
            self.calls: list[tuple[str, dict]] = []

        def create_profile(self, payload):
            self.calls.append(("profile", payload))
            return {"id": "profile-1", **payload}

        def publish_server(self, payload):
            self.calls.append(("published", payload))
            return {"id": "published-1", **payload}

    from servermind.sandbox import seed_fleet

    fake = FakeClient()
    result = seed_fleet(fake, host="127.0.0.1", port=2222)
    assert result["profile"]["id"] == "profile-1"
    assert result["published"]["id"] == "published-1"
    assert fake.calls[1][1]["profile_id"] == "profile-1"


def test_sandbox_start_reports_free_port():
    server = MockSSHServer(port=0)
    info = server.start()
    try:
        assert info["running"] is True
        assert info["port"] > 0
        assert info["username"] == "sandbox"
    finally:
        server.stop()
