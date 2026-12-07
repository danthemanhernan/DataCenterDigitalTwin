# M1 collector implementation status

This branch packages the existing Go collector, protocol-adapter refactor,
benchmarks and decision record on top of merged [M0 PR #10](https://github.com/danthemanhernan/DataCenterDigitalTwin/pull/10)
(base main `2b291d8`). Python remains the default collector. This is a shadow
implementation, not a cutover or a Go simulator implementation.

Checklist reconciliation: **21/34 M1A deliverables complete; 0/31 M1B complete**.
Partial items stay unchecked. M0 has 30/30 items complete, for **51/239** completed
deliverables in the full roadmap. Completion of individual items is not acceptance
of the whole M1A gate; review, remaining parity/durability work and rollback gates
still apply. No shadow-ingest PR or cutover is claimed by this commit.

| M1A item | Status | Implementation / remaining evidence |
|---|---|---|
| 01 module/binary layout | Done | cmd/ingester exists; cmd/simulator is explicitly reserved in module docs; simulator implementation remains M1B |
| 02 domain/adapters | Done | Source, Decoder, Sink ports; broker/HTTP code in internal/adapters; ADAPTERS.md |
| 03 module/dependencies | Done | go.mod and go.sum pin the MQTT client and dependencies |
| 04 configuration loader/validation | Done | Shared JSON loader; positive integer/float settings, async bool and protocol validation in composition root |
| 05 typed parser | Done | Typed JSON payload parsing, numeric values/strings, timestamps and errors |
| 06 normalization | Done | 15 storage fields, shared topology/threshold config, documented intentional deviations |
| 07 parser tests | Done | Valid fixture table and malformed-packet cases |
| 08 M0 golden fixtures | Done | TestM0GoldenCoolingFixtures checks all 78 merged M0 rows, with UTC representation normalization |
| 09 MQTT subscriber | Done | Existing topic root and payload contract, distinct client ID |
| 10 reconnect/subscription | Done | Auto-reconnect and resubscribe; real broker restart smoke |
| 11 bounded queue/backpressure | Done | Configured bounded channel, callback backpressure and unit test; SDK buffers remain outside this bound |
| 12 batch/idle limits | Done | Configurable batch/flush limits; benchmark discusses 1,000 rows / 0.2 s; defaults remain 100 / 5 s |
| 13 independent timer | Done | Worker ticker flushes without another sample |
| 14 sink interface | Done | Sink.Insert(context, rows); ClickHouse adapter outside core |
| 15 retain failed batch | Done | Retry retains rows; no dequeue-on-failure loss; ack retries avoid reinsertion |
| 16 bounded retry/backoff | Partial | Cancellation and fixed one-second retry exist; no bounded-attempt/exponential-backoff policy |
| 17 identity/idempotent retries | Open | No stable sample identity or idempotent telemetry sink; ambiguous commits can duplicate |
| 18 duplicates/late arrivals | Partial | Duplicate preservation tested; explicit late/out-of-order live handling test still needed |
| 19 database outage/recovery | Done | Real stop/start DB test retains queued batches while process remains alive; not crash durability |
| 20 broker reconnect test | Done | Real broker restart/resubscribe smoke |
| 21 idle flush test | Done | Unit and live smoke with no subsequent sample |
| 22 shutdown/final flush | Done | Drain/timeout/ack-cancellation unit tests plus clean real process stop |
| 23 structured logs/counters | Open | Standard text logs only; no structured ingest counters |
| 24 queue/failure/duration/lag metrics | Open | Offline benchmark measurements are not runtime metrics |
| 25 shadow table/migration | Partial | Idempotent CREATE TABLE AS at startup; no versioned shadow migration |
| 26 Docker/shadow profile | Done | Separate Go image and opt-in go-shadow service; Python default preserved |
| 27 both collectors on controlled fixture stream | Partial | Each benchmark collector tested; Go live fixture smoke and shared offline rows exist; paired M0 fixture-stream storage comparison remains |
| 28 full stored parity comparison | Partial | 78-row normalizer equality, eight-packet live Go multiset parity and workload counts; paired full M0 storage parity report remains |
| 29 workload/lag/resources | Done | 36 saved stack trials / 216,000 workload samples and native normalization results in bench/RESULTS.md |
| 30 parity acceptance thresholds | Partial | M0 tolerances and exact row tests exist; accepted live lag/latency thresholds and paired parity gate not yet agreed |
| 31 selected durability policy test | Partial | QoS 0 loss limitations and in-memory recovery are explicit; durable accepted-sample policy remains unresolved |
| 32 rollback/cutover runbook | Partial | Stopping shadow leaves Python in place; no dedicated Python rollback profile or tested cutover runbook |
| 33 shadow PR/parity report | Open | This task commits a branch; does not open a PR or claim paired parity complete |
| 34 switch and verify rollback | Open | No collector switch; gated work remains |

M1B remains 0/31: no Go simulator binary/model, fixed-step clock, seeded run
lifecycle, control-file adapter, pause/step/replay or simulator cutover is delivered.
Existing Python models and M0 documentation are inputs, not completed simulator
migration tasks.

## Validation and provenance

The branch retains the original [benchmark report](../../apps/telemetry/bench/RESULTS.md),
[ADR](../adr/0001-go-telemetry-collector.md),
[testing summary](../testing/collector-migration-2026-12-06.md) and raw results.
The saved benchmarks describe the earlier measured implementation/environment;
they were not rerun merely to commit this branch.

After integration with M0: Python suite 171 passed; Go race tests (including all
78 M0 golden subcases), vet and build passed; Ruff lint/format passed. The
isolated MQTT/ClickHouse smoke verifies fixture parity, idle flushing, duplicates,
reconnect, database recovery and shutdown. Commands are in apps/telemetry/README.md.
Neither a new remote CI result nor full M1A acceptance is implied by local checks.
