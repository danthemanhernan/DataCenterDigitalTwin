# Collector operations, shadow gate and rollback

Go is the default deployment collector, per explicit user approval and ADR 0001.
The base Compose file needs no Go override. Python is available through the
explicit rollback override; ingest-go.override.yml is retained for compatibility
with older commands. Kafka/NATS are not implemented. [ADR 0002](../../docs/adr/0002-best-effort-mvp-telemetry.md)
records the approved best-effort MVP scope and M1B identity design. Implementing
identity-aware/idempotent storage is deferred and does not block M1B. The current
legacy wire/storage path does not gain stronger delivery guarantees.

## Current delivery policy: best effort, process-lifetime recovery

Compose uses Core NATS with best-effort delivery. The legacy MQTT rollback uses QoS 0 and clean sessions.
`emit` success means a valid message entered the bounded in-memory queue; it is
not an acknowledgement sent to the publisher and not a durable acceptance
promise. Once queued, rows are retained for insert retries while the process
is alive. A database acknowledgement precedes any adapter-provided Ack callback.
A failed Ack retries without reinserting a known-successful batch.

Duplicates and late arrivals append ordinary rows, preserving source timestamps.
This collector does not evaluate/rewrite live alarm state. Lost broker delivery
while disconnected is not recovered; process crashes, forced termination or
shutdown timeout lose unsettled in-memory rows. Invalid legacy packets are
explicitly rejected and counted. Configured retry exhaustion exits nonzero with
unsettled row counts; it never acknowledges a failed batch. An ambiguous timeout
after commit can duplicate rows. `persisted_total` counts acknowledged sink
writes, not globally unique stored samples.

Do not infer idempotency from the SHA of a legacy payload: equal packets may be
separate observations, and no producer-stable sequence/run identity exists.
The additive envelope's logical identity is now defined in ADR 0002. Producer
implementation belongs to M1B; persisting those fields and an idempotent sink
remain deferred to a reviewed contract/storage change. No in-memory
dedup cache or exactly-once guarantee is introduced here.

## Retry and shutdown settings

| Setting | Default | Meaning |
|---|---:|---|
| INGEST_RETRY_INITIAL_SECONDS | 1 | First retry wait |
| INGEST_RETRY_MAX_SECONDS | 30 | Exponential wait cap; must be >= initial |
| INGEST_RETRY_MAX_ATTEMPTS | 0 | 0 retries until cancellation; positive values cap total attempts per operation |
| INGEST_METRICS_ADDR | :8091 | Internal HTTP listener; /metrics |

Waits double up to the cap and reset after each successful operation. No random
jitter is currently applied. Both waits and database calls honor cancellation;
shutdown has a separate 20-second drain context, with Compose allowing 30 seconds.
An optional finite attempt budget deliberately sacrifices indefinite recovery:
use it only with an explicit operator disposition/restart policy. Default retries
retain batches until success or cancellation, using bounded memory and delay.

## Structured logs and metrics

The executable uses JSON slog output with event, operation, attempt, delay, row
counts and error fields as appropriate; it does not log every valid packet.
A final settlement summary records accepted, persisted and unpersisted counts.
Prometheus text at `/metrics` exposes process-local counters:

- dc_ingest_received_total, accepted_total, rejected_total, persisted_total
- dc_ingest_insert_failures_total, ack_failures_total, retries_total
- dc_ingest_queue_depth and pending_rows (gauges)
- dc_ingest_flush_duration_seconds and receive_lag_seconds (histograms)

All names have the `dc_ingest_` prefix, including the abbreviated names above.
Retries count scheduled waits. Pending rows include records in batching/settlement;
queue depth counts only the application channel, not broker client or kernel buffers.
Flush duration measures each sink attempt, including failed attempts. Receive lag
is source-to-normalization age, not commit lag; negative clock skew is clamped to
zero. Replaying old source timestamps increases age. Do not combine those
historical values with current-time traffic to interpret live latency.

The endpoint is internal in Compose (no host port is published). For local runs,
set `INGEST_METRICS_ADDR=127.0.0.1:8091` if only loopback access is wanted. Scrape
`ingest-go-shadow:8091` or the replacement `ingest:8091` from the Compose network.
No topic/asset/ID labels are exported, so cardinality stays bounded. These are
runtime signals; the older offline benchmark is a separate historical artifact.

## Versioned shadow migration

`internal/adapters/clickhouse/migrations/001_shadow.sql` is embedded in the Go
binary and applied idempotently to the configured shadow table at startup.
It clones the existing telemetry_raw schema without copying data or altering
production. It requires the source table to exist in the selected database.
Target identifiers are validated, and the migration refuses telemetry_raw as its
target. Future schema changes need new numbered migrations; do not edit a
released 001. This is a versioned bootstrap, not a general migration-history
ledger or automatic reconciliation of an already divergent table.

Per `insert-batch-size` and `insert-async-small-batches`, retain batching and
`wait_for_async_insert=1` for async writes. The tested 1,000-row/0.2-second
configuration is a short-workload baseline, not a universal production optimum.

## Shadow acceptance thresholds

The paired test uses the same controlled input for both subscribers, separate
production-shaped/shadow tables and fresh isolated resources:

1. All 78 M0 samples plus three repeated/late deliveries must yield exactly 81
   rows per table, including multiplicity. Compare all 15 normalized fields
   except variable ingested_at. Numeric absolute tolerance 1e-9, zero relative
   tolerance; source UTC milliseconds and string/identity/quality fields exact.
2. Every ingested_at must fall within the observation window at millisecond
   precision. Database completion must occur within a bounded 30-second query
   deadline. A marker after the legacy flush threshold is required for Python;
   this is not a Python idle-flush fix.
3. For a short current-time workload of 2,000 messages paced at 1,000/s, require
   exact paired rows. Local evaluation targets: p95 receive lag <=50 ms per
   collector and completion <=10 seconds including tail marker/polling. These
   conservative targets give margin above the historical ~1–2 ms p95 and ~2.5 s
   completion. They are local review targets, not production SLAs. CI enforces
   functional parity/deadlines and records performance, avoiding a noisy shared
   runner becoming the source of capacity claims.
4. Restarting the Go collector must safely reapply migration 001. Publishing a
   non-retained QoS 0 packet while Go is stopped must not be reported as recovered
   on its new clean session. Test real DB outage/recovery and bounded drain
   separately; that proves process-lifetime retention, not crash durability.

```sh
python3 apps/telemetry/smoke/paired.py --enforce-performance
python3 apps/telemetry/smoke/check.py
python3 apps/telemetry/smoke/rollback.py
```

Raw paired/rollback evidence is in `docs/testing/m1/`. Commands own unique
projects and validate namespacing before touching resources. CI uploads evidence.
The older 36-trial benchmark predates this instrumentation; do not call it a
fresh benchmark of the changed worker. The paired paced measurement is current.

## Default deployment and rollback runbook

The base file selects Go. The Python rollback override replaces the SAME ingest
service; never start another telemetry_raw writer as a rollback technique.
Do not combine Python and Go overrides. Changing collector selection does not
migrate/delete either table. The Go compatibility override is optional.

Before a normal-stack change, record images/config, current service state,
telemetry freshness and unresolved rows. Stop the simulator temporarily. For the
legacy Python worker, wait longer than its flush interval, publish a normal
marker, and confirm the marker and preceding samples reached storage before
stopping it: Python has no graceful partial-batch drain. For Go, check
queue_depth/pending_rows, then allow SIGTERM's full drain grace period and inspect
its exit/settlement summary. An unsuccessful drain needs an explicit disposition;
do not silently continue a rollout after losing accepted rows.

With the normal `.env` configured, the replacement command is:

```sh
docker compose --env-file deploy/compose/.env -f deploy/compose/docker-compose.yml up -d --build --no-deps ingest prometheus
```

Confirm only one ingest service writes telemetry_raw, the collector subscribes, metrics
advance, and a new probe reaches storage. Resume the simulator only after that
check. Check receipt lag and alarms/trends independently; historical alarm-view
limitations from M0 are not fixed by this collector.

For an MQTT or Python rollback, first switch both ends using the
[transport runbook](../../docs/telemetry-transport.md). To select the Python collector after that:

```sh
docker compose --env-file deploy/compose/.env -f deploy/compose/docker-compose.yml -f deploy/compose/mqtt.rollback.yml -f deploy/compose/ingest-python.rollback.yml up -d --build --no-deps ingest prometheus
```

Apply the same producer pause/drain/probe checks, verify the Python command and
only one ingest container, then resume. New example/Compose defaults use 1,000 rows / 0.2 seconds for Go; existing `.env`
values still override them. Python rollback tuning is separate:
PYTHON_INGEST_BATCH_SIZE (100) and PYTHON_INGEST_FLUSH_SECONDS (5.0). The rollback
override switches Prometheus to API-only scraping; recreate prometheus with the
ingest service as shown. Go deployment restores the base Prometheus config and
scrapes ingest:8091. `rollback.py` verifies the Go collector with the MQTT rollback overlay,
then Python rollback, then Go again, using fresh isolated resources and probes.
The MQTT compatibility full-stack test separately verifies Go idle flush and actual
Prometheus scrape health. No existing local data volume is altered by those tests.
