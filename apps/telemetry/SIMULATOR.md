# Deterministic Go simulator (M1B)

The base Compose `simulator` service runs the Go binary, separately from the Go
collector. FastAPI remains Python. This ports the existing synthetic model; it
is not a calibrated thermal/electrical solver. Deployment configuration changes
apply when you explicitly recreate the service; this PR does not restart an
existing local stack or migrate its volumes.

## Model and time contract

`internal/simulation` owns the model without MQTT, PostgreSQL, filesystem, HTTP,
or wall-clock calls. Each frame advances an integer tick by one fixed `SIM_STEP`
(default 100 ms). Source time is `source_start + tick * step`. SplitMix64-v1 and
rejection sampling select from the original weighted baseline lists, in the
original 26-tag order. Fault profiles use the original linear interpolation;
Python-compatible decimal rounding preserves one decimal (including PUE). There
is no numerical integration: rack/HVAC/UPS/PDU relationships remain programmed
profiles, and restoring cooling returns to normal choices immediately. All four
legacy scenarios are supported; demand-response parameters remain recorded
inputs to the legacy API, not newly calibrated model parameters.

Same seed, config snapshot, epoch, step and tick-indexed fault inputs reproduce
the same process trace. Python's PRNG sequence is intentionally not replicated.
Controlled normal/profile observations match Python across all 26 tags. Wall
pacing includes publication/fsync work; it may be slower than requested, but
cannot change the process trace. Speed changes affect pacing only. A pause does
not advance process time or PRNG state; single step emits exactly one frame and
remains paused. A fresh process always creates a new UUID run ID, even with the
same seed. Restart is a new run, not a resume. Resume of a crashed saved run is
not implemented; old recordings are retained.

Each additive v2 publication preserves legacy `metric/value/unit/quality/ts` and
topic `root/asset_type/asset_id`. It adds site, asset fields, tag path, run_id,
per-tag sequence (tick, starting zero), and deterministic UUIDv5 sample_id per
[ADR 0002](../../docs/adr/0002-best-effort-mvp-telemetry.md). Distinct runs have
distinct identities; equal-valued readings at different ticks remain distinct.
The current collector still writes the legacy 15 columns, without persisting
these identities. Stronger identity-aware storage remains deferred.

## Running and controls

From `apps/telemetry`:

```sh
go run ./cmd/simulator --broker= --ticks=20 --seed=42 --start=2026-01-01T00:00:00Z
# Live MQTT plus legacy API control file:
go run ./cmd/simulator --control=../api/runtime/simulator-control.json
# Deterministic scheduled inputs:
go run ./cmd/simulator --broker= --ticks=100 --schedule=/tmp/faults.json
```

Schedule shape (duration is nanoseconds, like HTTP commands):

```json
[{"tick":10,"command":{"action":"fault","scenario":"cooling_degradation","duration_ns":5000000000}},
 {"tick":70,"command":{"action":"restore"}}]
```

`GET /state` and `POST /commands` use port 8092, loopback by default for the CLI.
Compose binds it inside its network only, with no host port published. Commands:

```json
{"action":"pause"}
{"action":"step"}
{"action":"resume"}
{"action":"speed","speed":5}
{"action":"fault","scenario":"cooling_degradation","duration_ns":30000000000}
{"action":"restore"}
{"action":"stop"}
```

Step requires pause; speed must be >0 and <=1000; fault duration is 1 s–24 h.
The CLI supports `--paused`, `--step`, `--speed`, `--ticks`, `--start`, `--seed`,
`--runtime`, `--listen`, `--broker`, `--site` and `--topic-root`. Compose exposes
`SIM_STEP`, `SIM_SEED` and `SIM_SPEED` configuration. Other services still use
wall-clock queries: keep speed=1 for ordinary legacy UI/alarm use. Accelerated
source timestamps can run ahead of wall time; no new alarm lifecycle guarantee
is claimed until M2 adapts evaluation to process time.

## Control file and operational event compatibility

The existing API file is a transitional input adapter. A new scenario_id maps to
a recorded fault command at the observed tick, with the requested duration in
process time. Removal maps to recorded restore, including while paused. A
command already expired at startup is ignored; a still-active command starts at
profile progress zero when first observed (intentional difference from Python's
wall-progress catch-up). API GET/reset can expire/remove the file by wall time,
so interactive wall-time input timing is not deterministic across fresh runs.
Use the recorded tick-indexed commands or a schedule for reproducibility. The
Go reader never deletes the API-owned file. Malformed control is an explicit
failure, not a silently accepted command.

API still emits start/operator-reset facts. The Go PostgreSQL adapter preserves
equipment-active/recovered and completion facts and existing idempotency keys.
It uses a bounded transaction, brief table serialization and bounded unique-key
conflict retry against the transitional Python writer. Human audit/recorded event
timestamps are wall time; telemetry timestamps are process time. This is not the
future alarm journal, nor a transactional telemetry/event outbox. HTTP/scheduled
model commands are recorded in the run, but do not fabricate API scenario events.

## Recording, replay and producer ownership

`SIMULATOR_RUNTIME_DIR` (CLI default `./runtime`, Compose `/recordings`) contains:

- `producer.lock`: process-lifetime advisory lock, never unlinked.
- `runs/<run_id>/metadata.json`: model version, full config snapshot, seed,
  source epoch/step, site/topic root and human creation timestamp.
- `commands.ndjson`: accepted command, effective tick, origin and wall audit time.
- `frames.ndjson`: original samples including identity and source time, flushed
  and fsynced before attempting MQTT publication.
- `end.json`: normal-stop/failure marker. Disk errors fail visibly.

Run directories are exclusive; restarting cannot overwrite a prior run. A saved
recording is independent of a new seeded execution. After stopping a run:

```sh
go run ./cmd/simulator --replay runtime/runs/<run_id> > /tmp/recorded-frames.ndjson
```

Replay validates finalized metadata, tick order, frame size, identities and source
times and emits the original frames offline. It never republishes into the live
telemetry table. Corrupt/truncated frames fail explicitly; an unfinalized/crashed
recording is not advertised as complete replay. There is no UI replay yet (M3),
crash-safe producer outbox, retention policy or crash-resume facility. Host/disk
loss remains possible; retention/backup work remains M4.

Go and the Python rollback wrapper both acquire the same shared-volume lock
before producing. The single Compose service is replaced during cutover; the
smoke also proves concurrent Go/Python startup is rejected. This is a single-host,
shared-runtime deployment guarantee. Separate runtime volumes bypass this lock;
distributed leases/multi-host producers are outside this milestone. Old Python
entrypoints outside the wrapper do not participate in locking.

## Cutover and rollback

Use the usual project/env arguments and keep the same named volumes. Build shared
Python once, build Go images, stop the old producer, then recreate just simulator:

```sh
docker compose --env-file deploy/compose/.env -f deploy/compose/docker-compose.yml build api ingest simulator
docker compose --env-file deploy/compose/.env -f deploy/compose/docker-compose.yml stop simulator
docker compose --env-file deploy/compose/.env -f deploy/compose/docker-compose.yml up -d --no-deps simulator
# Python rollback (collector stays Go):
docker compose --env-file deploy/compose/.env -f deploy/compose/docker-compose.yml -f deploy/compose/simulator-python.rollback.yml up -d --no-deps simulator
# Return to Go, using the base config again:
docker compose --env-file deploy/compose/.env -f deploy/compose/docker-compose.yml up -d --no-deps simulator
```

Python retains `SIM_INTERVAL_SECONDS` wall pacing and lacks Go run recording and
controls; this is an explicit compatibility rollback. Do not run both workers or
remove data volumes. A returned Go process starts a fresh run; saved runs remain.
See [M1B test report](../../docs/testing/m1b/REPORT.md) for isolated evidence.
