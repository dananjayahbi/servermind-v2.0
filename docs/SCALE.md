# Scale and performance

## Background jobs

`/api/v1/scale/jobs` stores durable jobs in `background_jobs`. The configured worker threads claim jobs by priority and creation time, mark them `RUNNING`, execute, and record result or error. Failed jobs retry to `max_attempts`.

Kinds:
- `workflow_run` — runs a published workflow with optional target/variables.
- `deployment` — starts a deployment run.
- `backup` — creates a verified backup.
- `callback` — a harmless test / extension hook.

Queue backend values: `database` (default), `inprocess`, `redis`. The durable table is the source of truth in every mode; the abstraction is ready for a Redis/Postgres claim implementation.

## Workers and connections

`GET /api/v1/scale/overview` reports workers, job counts, queue backend, connection state, event bus, admission, cache, gateway, fairness, and partitions. SSH connections are long-lived; commands are serialized per connection and run in worker threads.

## Admission and backpressure

The budget manager bounds per-agent concurrent tool calls. `GET /api/v1/scale/admission` exposes accepted/rejected counters, queue limits, and per-agent snapshots. The worker queue itself is bounded by the job table and worker count.

## Output spill

Large command output can be stored with `ScaleService.store_output`; the body is written under `artifacts/outputs` and served from `/api/v1/scale/outputs/{id}`. Small output stays addressable in memory. The configured memory limit decides whether a caller should spill.

## Cache

`cache_ttl_sec` controls a small TTL cache used for hot reads. `POST /api/v1/scale/cache/clear` clears it; stats show hits, misses, evictions, and hit rate.

## Events and gateway

The event broker is bounded per subscriber, supports topic filters, and reports delivered/dropped counters. The WebSocket client negotiates compression; `event_batch_ms` is the intended batching window. The MCP HTTP endpoint is stateless per request, so multiple instances can run behind a loopback reverse proxy with the same agent keys; `X-ServerMind-Gateway` reports the instance.

## Fairness and partitions

Lease queues already order by priority, recent grant count, then FIFO; `/scale/fairness` exposes waiting counts per agent. `POST /scale/partitions/rollup` aggregates command metrics into monthly `metric_rollups`; hot audit tables keep indexed timestamps.

## Load harness

`POST /api/v1/scale/load-test` runs a bounded concurrency test against the loopback health endpoint and returns throughput, p50, p95, max latency, errors, and elapsed time. The service also accepts an injected task for deterministic tests.
