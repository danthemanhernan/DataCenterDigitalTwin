# M1 collector implementation status

This branch packages the existing Go collector, protocol-adapter refactor,
benchmarks and decision record on top of merged [M0 PR #10](https://github.com/danthemanhernan/DataCenterDigitalTwin/pull/10)
(base main `2b291d8`). The user explicitly approved Go as the default deployment
collector after the completed validation/ADR. The base Compose file now selects
Go; Python is an explicit rollback. The optional Go shadow remains available.
The separate [M1B implementation](M1B_STATUS.md) now adds the deterministic Go simulator on top of merged PR #11.

Checklist reconciliation: **33/34 M1A deliverables complete; M1B evidence tracked separately**.
Unfinished items stay unchecked. M0 has 30/30 items complete, with the latest full-roadmap count in the Notion checklist and [M1C plan](M1C_OBSERVABILITY.md). Completion of individual items is not acceptance
of every original gate. [ADR 0002](../adr/0002-best-effort-mvp-telemetry.md) records
accepted best-effort scope and the M1B identity design. Stronger idempotent storage
is an approved deferral, not a blocker for starting M1B.
[PR #11](https://github.com/danthemanhernan/DataCenterDigitalTwin/pull/11) includes
the user-approved deployment default change and regression evidence. Existing
running local containers are not implicitly restarted by a source-config change.

| M1A item | Status | Implementation / remaining evidence |
|---|---|---|
| 01 module/binary layout | Done | cmd/ingester and cmd/simulator are separate binaries; simulator evidence is tracked in M1B_STATUS.md |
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
| 12 batch/idle limits | Done | Configurable batch/flush limits; benchmark discusses 1,000 rows / 0.2 s; deployment defaults are 1,000 / 0.2 s |
| 13 independent timer | Done | Worker ticker flushes without another sample |
| 14 sink interface | Done | Sink.Insert(context, rows); ClickHouse adapter outside core |
| 15 retain failed batch | Done | Retry retains rows; no dequeue-on-failure loss; ack retries avoid reinsertion |
| 16 bounded retry/backoff | Done | Capped exponential backoff, cancellation and optional total-attempt limit; exhaustion is explicit/nonzero and does not ack |
| 17 identity/idempotent retries | Approved deferral | ADR 0002 defines producer identity; legacy/idempotent-storage implementation remains deferred under accepted best-effort MVP scope, not a completion claim |
| 18 duplicates/late arrivals | Done | Same-stream paired storage check preserves duplicates and older source timestamps after restored samples |
| 19 database outage/recovery | Done | Real stop/start DB test retains queued batches while process remains alive; not crash durability |
| 20 broker reconnect test | Done | Real broker restart/resubscribe smoke |
| 21 idle flush test | Done | Unit and live smoke with no subsequent sample |
| 22 shutdown/final flush | Done | Drain/timeout/ack-cancellation unit tests plus clean real process stop |
| 23 structured logs/counters | Done | JSON slog runtime events and process-local ingest/reject/persist/retry counters; structured logs checked live |
| 24 queue/failure/duration/lag metrics | Done | Internal Prometheus endpoint: actual queue depth, pending rows, failures, flush duration and receive lag; race-tested |
| 25 shadow table/migration | Done | Embedded versioned migration 001_shadow.sql; repeated startup tested, production target rejected; no general history ledger |
| 26 Docker/shadow profile | Done | Go image is the base deployment collector; opt-in shadow and explicit Python rollback remain |
| 27 both collectors on controlled fixture stream | Done | Both real subscribers consume identical 78 M0 samples plus 3 duplicate/late deliveries and the same paced stream |
| 28 full stored parity comparison | Done | 81-row M0 multisets and 2,000 current-time rows match all normalized columns except bounded receive time |
| 29 workload/lag/resources | Done | 36 saved stack trials / 216,000 workload samples and native normalization results in bench/RESULTS.md |
| 30 parity acceptance thresholds | Done | OPERATIONS.md defines M0 exact/numeric tolerances, bounded query deadline and baseline-derived local lag/completion review targets |
| 31 selected durability policy test | Done | Selected M1 policy remains best-effort QoS 0, in-memory retention; real disconnected-packet gap test and database recovery distinguish limits |
| 32 rollback/cutover runbook | Done | Explicit Go replacement/Python rollback override files, producer pause/drain runbook; actual isolated Go → Python → Go probe test |
| 33 shadow PR/parity report | Done | PR #11 includes paired parity, telemetry, failure/recovery and rollback evidence; review/gate acceptance remain pending |
| 34 switch and verify rollback | Done | User-approved Go base default; full-stack 80-row/idle/Prometheus check and base Go → Python → Go tests pass on isolated deployment resources |

M1B is 1/31: the [Python simulator port inventory](../contracts/simulator-inventory.md)
records actual equations/profile interpolation, candidate initial values, equipment
relationships and gaps. No Go simulator model/clock/run lifecycle is implemented.
The rest of M1B should be developed as a separate simulator PR after the collector
contract decisions; do not mix a physical model rewrite into the shadow-ingest PR.

## Remaining-item evaluation

- **M1A-17 is an approved scope deferral:** ADR 0002 defines run/tag/sequence
  identity and retry semantics for M1B, while explicitly deferring identity-aware
  storage/durable delivery. Legacy packets have no stable sample ID. Keep the
  original item unchecked until implementation exists; it no longer blocks M1B.
- **M1A-33 is complete:** PR #11 is open with the paired report. Review
  and passing CI are distinct from cutover approval.
- **M1A-34 is complete for the deployment default:** the user explicitly
  approved using Go for the existing legacy contract. The real base file,
  full-stack parity/idle/monitoring and rollback are tested on isolated resources.
  No existing deployment/data volume is silently restarted or migrated. This
  authorization is separate from the approved delivery/storage deferral in ADR 0002.
- **M1B-02–31:** sequencing/port design is in the inventory. Implementation is a
  separate milestone (fixed model clock/RNG, runs, adapters, replay and one producer),
  not evidence already supplied by collector adapters or file replay.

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

## Remaining-gap implementation evidence

[Paired parity and telemetry report](../testing/m1/REPORT.md) links current raw
paired/rollback evidence and explains the selected QoS 0 limitations. The original
36-trial benchmark remains historical; the new worker includes instrumentation
and capped backoff. CI runs race tests, recovery, paired parity and the actual
rollback override test. Go is now the deployment default; the legacy wire/schema contract is preserved.

M1B implementation and acceptance evidence are now in [M1B_STATUS.md](M1B_STATUS.md); this file retains the original collector test history.
