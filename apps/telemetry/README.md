See [deterministic Go simulator and run controls](SIMULATOR.md) for M1B.

# Go telemetry workers

The first implementation is `cmd/ingester`: source adapter → decoder → batching → sink adapter.
See [best-effort scope and M1B identity decision](../../docs/adr/0002-best-effort-mvp-telemetry.md),
[adapter contracts](ADAPTERS.md), [benchmark results](bench/RESULTS.md), and
[the M1 checklist audit](../../docs/roadmap/M1_STATUS.md).
See [operations, delivery policy, metrics and rollback](OPERATIONS.md) for the
remaining-gate implementation and its supported guarantees.
Go is the default deployment ingester and simulator. API, alarm worker and
maintenance model remain Python. Both Go workers have explicit Python rollback
overrides; `cmd/simulator` shares this module.

From this directory:

```sh
go test -race ./...
go vet ./...
go run ./cmd/ingester
```

Local execution reads process environment variables (it does not load `.env`).
It reuses `../api/app/config/{alarm_rules,zone_by_asset}.json`; set
`TELEMETRY_CONFIG_DIR` for another location. The Docker image includes these files.
NATS_URL (Core NATS), MQTT_HOST/PORT/TOPIC_ROOT (legacy route and rollback), CLICKHOUSE_HOST/PORT/USER/PASSWORD/DATABASE,
SITE_NAME, INGEST_BATCH_SIZE and INGEST_FLUSH_SECONDS match the Python settings.
Defaults: localhost:1883, dc/telemetry, localhost:8123, default user, empty password,
dc_twin, DC-SJC-LAB, 1,000 rows, 0.2 seconds.
Direct CLI runs still default to telemetry_go_shadow to avoid accidental duplicate
production writers; Compose explicitly selects telemetry_raw.

## Shadow comparison

From the repository root, with the existing stack configured:

```sh
docker compose --env-file deploy/compose/.env -f deploy/compose/docker-compose.yml --profile go-shadow up -d --build ingest-go-shadow
```

The profile consumes the same NATS messages through its own subscription and writes
`telemetry_go_shadow`. It creates this table from the existing `telemetry_raw`
schema, without copying data or attaching production materialized views. The
base table and database must already exist. Override `CLICKHOUSE_TABLE` only
when deliberately testing another sink. `MQTT_CLIENT_ID` must be unique per
collector; default `dc-ingest-go-shadow`. The normal Go service writes telemetry_raw. Stop the optional shadow service
when finished; switch the production-shaped collector using the Python rollback
override described in OPERATIONS.md.

## Contract and intentional changes

`testdata/normalization.json` freezes normal/warning/critical/recovery rack
samples, inverse UPS thresholds, unknown assets/metrics, numeric strings,
quality and offset timestamps. Both Python and Go tests read it. These are
normalization fixtures, not recorded Ignition lifecycle reference traces.

- Topics end in `<asset_type>/<asset_id>` under `dc/telemetry/#`. Topic identity
  wins over any asset fields in the JSON body. Site comes from SITE_NAME; zones
  and alarm thresholds come from the shared Python config files.
- JSON carries metric, numeric value, optional unit, quality (default good), and
  ISO source timestamp. Missing/null/empty timestamp uses receive time; naive
  timestamps mean UTC. Stored timestamps are UTC milliseconds. Ingested time is
  receive time. All 15 columns match `deploy/clickhouse/sql/init.sql`.
- Alarm boundaries are inclusive. This preserves stateless packet classification;
  it does not implement alarm delays, acknowledgement or lifecycle behavior.
- Invalid packets, nonfinite values and missing metrics are rejected and logged
  instead of crashing the consumer. Explicit null unit/quality use defaults in Go;
  producers should send strings. Python's broader ISO parsing is not fully ported.
- Duplicates are preserved, as in Python. There is no sample ID in this contract.

## Delivery and batching

The timer flushes even when no more samples arrive. Failed batches remain in
memory and retry with capped exponential backoff; later rows cannot overtake them. The input queue
is bounded by INGEST_QUEUE_SIZE (default 1000), plus in-flight batch/acknowledgement state and transport client
buffers. A full queue blocks the callback. A database outage does not grow the
application queue indefinitely, but QoS 0 publishers may lose packets under
backpressure or disconnect. Broker reconnect re-subscribes with a clean session.
There is no durable spool or recovery of packets published while disconnected.

SIGTERM stops accepting callbacks and gives queued rows up to 20 seconds to
flush. Failure exits nonzero; process termination loses remaining in-memory
rows. A callback blocked at shutdown may be abandoned before enqueueing.
The HTTP request timeout is 15 seconds. A timeout after server commit can cause
retry duplicates; this worker makes no exactly-once guarantee.

Per `insert-batch-size` and `insert-async-small-batches` from the ClickHouse
best-practices skill, writes are batched and use `async_insert=1` with
`wait_for_async_insert=1`. Server-side batching still waits for persistence acknowledgement; 100-row
async batches can backlog bursts. The benchmark and operations guide explain
the tested 1,000-row/0.2-second alternative.
`CLICKHOUSE_ASYNC_INSERT=false` selects synchronous writes for controlled
comparison; the default remains true. Read the benchmark tradeoffs before tuning.

## Verification and remaining gates

```sh
python3 smoke/check.py
```

The isolated Compose smoke stack uses a unique project, no host ports, and no
persistent volumes. It compares all normalized fixture columns except receive
time, preserves duplicate packets, restarts the broker, stops/starts ClickHouse
to exercise retained retries, and checks clean shutdown. CI runs it as well as
race tests, vet and build. It cleans up only its own test project.

The paired M0 fixture-stream comparison and current-time lag baseline now run
in `smoke/paired.py`; explicit Go/Python replacement and rollback run in
`smoke/rollback.py`. Stable identity/idempotent storage remains open; Go is now the base deployment
default and its default path is integration-tested; see OPERATIONS.md for exact thresholds and limitations. QoS 0 shadow subscribers can miss different
packets; compare controlled fixture publishes before interpreting live counts.
The M0 cooling/API contract freeze is merged in PR #10. Go regression tests
also compare all 78 M0 golden cooling samples. The Ignition reference matrix
remains a stub; actual reference traces are still open. Collector and simulator
migration gates have separate evidence in the M1/M1B reports; this does not
claim the later Ignition alarm-lifecycle gate is complete.
