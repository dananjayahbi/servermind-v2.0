# Benchmarks

`benchmarks/run_benchmarks.py` is a reproducible local benchmark suite. It starts a **separate
backend process**, drives it over HTTP, and executes real Paramiko commands against a loopback mock
SSH host. No production or remote server is contacted.

## Run it

```powershell
.\.venv\Scripts\python.exe benchmarks\run_benchmarks.py
.\.venv\Scripts\python.exe benchmarks\run_benchmarks.py --requests 400 --concurrency 100 --commands 50
```

The script writes `benchmarks/results/latest.json` plus a timestamped copy and prints a table.
`GET /api/v1/ecosystem/benchmarks` returns `latest.json` so the console can show the last run.

## Workloads

| Workload | What it measures |
|---|---|
| `http_health` | Concurrent `GET /api/v1/health`, including the cached database probe |
| `agent_leases` | Concurrent authenticated `GET /api/v1/agent/leases` |
| `lease_heartbeat` | Concurrent heartbeat writes (lease update + audit/event path) |
| `ssh_command` | Sequential `POST /api/v1/agent/leases/{id}/exec` through a loopback SSH session |
| `serial.*` | The same read paths with a single client, showing per-operation latency |

## Reference result

Measured on 2026-12-01 on a Windows 11 workstation, 16 logical CPUs, 16 GB RAM, Python 3.14,
SQLite (WAL, 50-connection pool), 200 requests at concurrency 50, 30 commands:

| Workload | p50 | p95 | Throughput |
|---|---|---|---|
| `http_health` | 201.8 ms | 221.2 ms | 248.6 req/s |
| `agent_leases` | 889.1 ms | 1063.1 ms | 54.2 req/s |
| `lease_heartbeat` | 1952.0 ms | 1990.4 ms | 25.6 req/s |
| `ssh_command` | 48.4 ms | 82.7 ms | 17.6 cmd/s |

Single-client latency for the same read paths:

| Workload | p50 | p95 |
|---|---|---|
| `agent_leases` | 17.6 ms | 23.1 ms |
| `lease_heartbeat` | 32.7 ms | 44.2 ms |

## Reading the numbers

- **Health** is deliberately cheap: the database probe is cached for one second and the handler runs
  off the event loop. `GET /api/v1/health?deep=1` forces a fresh probe.
- **Read paths** are fast for one client (≈18 ms). Under 50 simultaneous clients on one process the
  p50 rises because the benchmark client, the SQLite writer, and 50 Python threads share the same
  machine; the throughput column, not the tail, is the meaningful figure at that concurrency.
- **Writes** (`lease_heartbeat`) are bound by SQLite's single-writer model. Each heartbeat commits a
  lease update plus its audit path, so throughput stays around 25/s on this disk. This is the
  expected trade-off for a local-first, zero-config database.
- **Commands** include real SSH framing against the mock host; 48 ms p50 is dominated by Paramiko
  channel setup, not by ServerMind scheduling.

For fleets that are write-heavy or need multi-instance gateways, point `SERVERMIND_DATABASE_URL` at
PostgreSQL. The connection pool is configurable with `SERVERMIND_DB_POOL_SIZE` (default 50, capped
at 200).

## Honesty notes

- These are local reference numbers on one workstation, not a hosted performance claim.
- The mock SSH host runs in the benchmark process; it does not emulate network distance or slow disks.
- Results vary with antivirus, disk, CPU governor, and background load. Re-run before quoting numbers.
- The suite never stores credentials for a real host and never contacts one.
