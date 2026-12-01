"""Local benchmark suite for ServerMind v2.0 (ECO-08).

Runs a *separate* backend process and drives it over HTTP, so the numbers reflect a real
client/server split rather than in-process GIL contention. The target is a loopback mock SSH
fleet; no real host is contacted.

Workloads:

- ``http_health``: unauthenticated health endpoint under concurrent clients
- ``agent_leases``: authenticated agent lease listing
- ``ssh_command``: agent command execution through a real Paramiko loopback session
- ``lease_heartbeat``: lease heartbeat writes with the audit/event path

Run from the repository root::

    python benchmarks/run_benchmarks.py
    python benchmarks/run_benchmarks.py --requests 400 --concurrency 100 --commands 50

Results are written to ``benchmarks/results/latest.json`` plus a timestamped copy. Treat these
as local reference numbers, not a hosted performance claim.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import socket
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

import httpx  # noqa: E402

from servermind.sandbox.mock_ssh import MockSSHServer  # noqa: E402


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def percentile(values: list[float], fraction: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, int(len(ordered) * fraction) - 1))
    return round(ordered[index], 2)


def summary(values: list[float], *, started: float, errors: int = 0) -> dict[str, float | int]:
    elapsed = max(0.001, time.perf_counter() - started)
    return {
        "iterations": len(values),
        "errors": errors,
        "elapsed_sec": round(elapsed, 3),
        "throughput_per_sec": round(len(values) / elapsed, 1),
        "p50_ms": round(statistics.median(values), 2) if values else 0.0,
        "p95_ms": percentile(values, 0.95),
        "max_ms": round(max(values), 2) if values else 0.0,
    }


def wait_until(predicate, timeout: float = 60.0, interval: float = 0.25):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            value = predicate()
        except Exception:
            value = None
        if value:
            return value
        time.sleep(interval)
    return None


def concurrent_workload(requests: int, concurrency: int, call) -> dict:
    latencies: list[float] = []
    errors = 0
    lock = threading.Lock()

    def run(index: int) -> None:
        nonlocal errors
        started = time.perf_counter()
        try:
            call(index)
        except Exception:
            with lock:
                errors += 1
        finally:
            with lock:
                latencies.append((time.perf_counter() - started) * 1000)

    started = time.perf_counter()
    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        list(pool.map(run, range(requests)))
    result = summary(latencies, started=started, errors=errors)
    result["concurrency"] = concurrency
    return result


def serial_workload(iterations: int, call) -> dict:
    latencies: list[float] = []
    errors = 0
    started = time.perf_counter()
    for index in range(iterations):
        item_started = time.perf_counter()
        try:
            call(index)
        except Exception:
            errors += 1
        finally:
            latencies.append((time.perf_counter() - item_started) * 1000)
    return summary(latencies, started=started, errors=errors)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--requests", type=int, default=200, help="Requests per read workload")
    parser.add_argument("--concurrency", type=int, default=50, help="Concurrent clients")
    parser.add_argument("--commands", type=int, default=30, help="SSH commands to run")
    args = parser.parse_args()

    temp = Path(tempfile.mkdtemp(prefix="servermind-bench-"))
    port = free_port()
    mock = MockSSHServer(host="127.0.0.1", username="bench", password="bench", root=temp / "ssh")
    mock.start()
    env = {
        **os.environ,
        "PYTHONPATH": str(ROOT / "backend"),
        "PYTHONUNBUFFERED": "1",
        "SERVERMIND_LOG_LEVEL": "WARNING",
    }
    process = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "servermind",
            "serve",
            "--port",
            str(port),
            "--data-dir",
            str(temp),
            "--log-level",
            "WARNING",
        ],
        cwd=str(ROOT),
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )
    base = f"http://127.0.0.1:{port}"
    client = httpx.Client(base_url=base, timeout=30, trust_env=False)
    try:
        runtime_file = temp / "runtime.json"
        runtime = wait_until(
            lambda: json.loads(runtime_file.read_text(encoding="utf-8"))
            if runtime_file.exists()
            else None,
            timeout=60,
        )
        if not runtime:
            print("backend did not write runtime.json", file=sys.stderr)
            return 1
        operator = {"Authorization": f"Bearer {runtime['operator_token']}"}
        if not wait_until(lambda: client.get("/api/v1/health").status_code == 200, timeout=60):
            print("backend did not become healthy", file=sys.stderr)
            return 1

        profile = client.post(
            "/api/v1/profiles",
            headers=operator,
            json={
                "display_name": "bench-target",
                "hostname": "127.0.0.1",
                "port": mock.info()["port"],
                "username": "bench",
                "auth_method": "password",
                "password": "bench",
                "environment": "lab",
                "server_class": "sandbox",
            },
        ).json()
        published = client.post(
            "/api/v1/servers/published",
            headers=operator,
            json={"profile_id": profile["id"], "alias": "bench-target"},
        ).json()
        connected = wait_until(
            lambda: next(
                (
                    item
                    for item in client.get("/api/v1/servers/published", headers=operator).json()
                    if item["id"] == published["id"] and item["status"] == "AVAILABLE"
                ),
                None,
            ),
            timeout=45,
        )
        if not connected:
            raise RuntimeError("published server did not connect")
        agent_data = client.post(
            "/api/v1/agents", headers=operator, json={"name": "bench-agent"}
        ).json()
        agent_headers = {"Authorization": f"Bearer {agent_data['api_key']}"}
        lease = client.post(
            "/api/v1/agent/leases",
            headers=agent_headers,
            json={"server": "bench-target", "ttl_seconds": 900},
        ).json()

        def command(index: int) -> None:
            started = time.perf_counter()
            response = client.post(
                f"/api/v1/agent/leases/{lease['id']}/exec",
                headers=agent_headers,
                json={"command": f"echo bench-{index}", "timeout_sec": 30},
            )
            response.raise_for_status()
            latencies.append((time.perf_counter() - started) * 1000)

        latencies: list[float] = []
        command_started = time.perf_counter()
        command_errors = 0
        for index in range(args.commands):
            try:
                command(index)
            except Exception:
                command_errors += 1
        command_result = summary(
            latencies, started=command_started, errors=command_errors
        )
        command_result["commands"] = args.commands

        results = {
            "generated_at": datetime.now(UTC).isoformat(),
            "environment": {
                "platform": platform.platform(),
                "python": platform.python_version(),
                "cpu_count": os.cpu_count(),
                "database": "sqlite",
                "topology": "separate backend process, loopback mock SSH, SQLite WAL",
                "db_pool_size": os.environ.get("SERVERMIND_DB_POOL_SIZE", "50 (default)"),
            },
            "workloads": {
                "http_health": concurrent_workload(
                    args.requests,
                    args.concurrency,
                    lambda _index: client.get("/api/v1/health").raise_for_status(),
                ),
                "agent_leases": concurrent_workload(
                    args.requests,
                    args.concurrency,
                    lambda _index: client.get(
                        "/api/v1/agent/leases", headers=agent_headers
                    ).raise_for_status(),
                ),
                "lease_heartbeat": concurrent_workload(
                    args.requests,
                    args.concurrency,
                    lambda _index: client.post(
                        f"/api/v1/agent/leases/{lease['id']}/heartbeat",
                        headers=agent_headers,
                        json={},
                    ).raise_for_status(),
                ),
                "ssh_command": command_result,
            },
            "serial": {
                "agent_leases": serial_workload(
                    max(10, args.requests // 4),
                    lambda _index: client.get(
                        "/api/v1/agent/leases", headers=agent_headers
                    ).raise_for_status(),
                ),
                "lease_heartbeat": serial_workload(
                    max(10, args.requests // 4),
                    lambda _index: client.post(
                        f"/api/v1/agent/leases/{lease['id']}/heartbeat",
                        headers=agent_headers,
                        json={},
                    ).raise_for_status(),
                ),
            },
        }
    finally:
        client.close()
        mock.stop()
        process.terminate()
        try:
            process.wait(timeout=20)
        except subprocess.TimeoutExpired:
            process.kill()

    output = ROOT / "benchmarks" / "results"
    output.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    (output / "latest.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    (output / f"run-{stamp}.json").write_text(json.dumps(results, indent=2), encoding="utf-8")

    print(f"ServerMind benchmark ({results['environment']['platform']})")
    print(
        f"{'workload':<18}{'iters':>8}{'p50 ms':>10}{'p95 ms':>10}{'max ms':>10}{'rate/s':>12}"
    )
    for name, item in results["workloads"].items():
        print(
            f"{name:<18}{item['iterations']:>8}{item['p50_ms']:>10}{item['p95_ms']:>10}"
            f"{item['max_ms']:>10}{item['throughput_per_sec']:>12}"
        )
    print("\nSerial single-client latency")
    for name, item in results["serial"].items():
        print(f"{name:<18}{item['iterations']:>8}{item['p50_ms']:>10}{item['p95_ms']:>10}")
    print(f"\nWrote {output / 'latest.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
