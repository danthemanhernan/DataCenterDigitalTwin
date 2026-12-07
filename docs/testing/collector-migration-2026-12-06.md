# Collector migration testing summary

**Test date:** December 6, 2026 (America/Los_Angeles)
**Decision supported:** [ADR 0001: Use Go for the telemetry collector](../adr/0001-go-telemetry-collector.md)
**Outcome:** Local functional checks passed. Go is the accepted collector target;
Python remains the default runtime pending shadow/cutover gates.

This report records what was tested, what changed in the experiment, and what
the evidence does and does not support. The tests ran against the working-tree
implementation developed during the migration, based on repository HEAD
`de19073` (merge of PR #9). That HEAD is the pre-migration baseline, not a commit
containing these changes. No GitHub Actions run or deployment is asserted here.

## Scope and environment

The comparison covered the existing Python collector and the new Go collector,
shared normalization fixtures, Go adapter/worker behavior, and MQTT-to-ClickHouse
integration. It did not test the full cooling/alarm operator journey, simulator
reproducibility, Ignition parity, or every repository component.

- Host: Apple M4 Pro, macOS 15.1, native ARM Python and measured Go binary.
- Core benchmark: Python 3.11.14; Go 1.24.2 toolchain, explicitly targeting arm64.
- Integration: Docker Desktop 29.1.3, VM with 12 CPUs and about 7.65 GiB memory;
  native arm64 containers without per-container resource limits.
- Services: ClickHouse 24.8.14.39 and Mosquitto 2.1.2. Exact service digests,
  methods and later collector image IDs are linked in the [benchmark report](../../apps/telemetry/bench/RESULTS.md).
- Test stacks used unique Compose projects, no host ports and no persistent
  volumes. Cleanup removed their own test services, not the normal application
  stack or its data.

## Functional and regression verification

| Area | Coverage | Observed result |
|---|---|---|
| Python regressions | Full `apps/api/tests` suite, including the new shared contract test | 75 passed locally |
| Normalization parity | Eight fixtures read by both implementations: rack normal/warning/critical/recovery, inverse UPS thresholds, unknown asset/metric, numeric string, quality and offset timestamp | Expected normalized rows matched |
| Invalid/default inputs | Malformed JSON/topic, missing metric/value, nonfinite values, invalid timestamp, receive-time and quality defaults | Go tests passed |
| Worker operation | Batch-size flush, idle timer, retained failed inserts, bounded queue/backpressure, shutdown drain and shutdown timeout | Go tests passed |
| Adapter boundaries | Replay through the common pipeline, replay EOF/malformed input, alternative decoder | Go tests passed |
| Settlement | Ack only after successful persistence, ack retry without duplicate insert, invalid durable input remains unacked, explicit reject policy, connection closure after settlement, cancellation during ack | Go tests passed with fake delivery callbacks |
| HTTP sink | Authentication, database/query/body construction, server failure propagation and identifier rejection | Go tests passed against a local fake HTTP endpoint |
| Concurrency | `go test -race ./...`, including the new pipeline and settlement tests | Passed; no race detected in exercised paths |
| Static/build/config checks | Go vet/build/formatting, Python Ruff lint/format, Compose rendering for shadow and smoke configurations, whitespace checks | Passed locally |
| Live integration | Isolated broker, real Go process and real ClickHouse: parity, idle flush, duplicate preservation, broker restart/resubscribe, database outage/recovery, clean shutdown | Final smoke run passed |

The original measured implementation had 15 named Go tests. The M1 integration
adds a sixteenth test covering all 78 merged M0 golden samples; see the
[current M1 status](../roadmap/M1_STATUS.md). A passing race run only
covers executed paths; fake settlement tests do not establish Kafka/NATS broker
compatibility. The live smoke covers Go, not Python's outage or shutdown behavior.
Python was not given Go's failure guarantees merely because its regression suite
passed.

## Experiment sequence and corrections

1. Reviewed the existing contract and added shared fixtures before comparing
   implementations. Retained Python and a separate Go shadow sink.
2. Added explicit ports for source transport, decoding and storage. Exercised a
   second source (file replay) and a replacement decoder to test interchangeability.
3. Ran an initial normalization comparison, detected an Intel/ARM mismatch and
   replaced it with native arm64 measurements. The mixed-architecture numbers
   are excluded from the saved final result set and decision.
4. Started Docker Desktop after the initial daemon check showed it unavailable,
   then built and ran isolated broker/database stacks.
5. Corrected benchmark readiness/warmup handling and used a common tail marker
   so Python's arrival-triggered flush would not be misreported as packet loss.
   Recorded rows visible before that marker separately. Failed setup attempts
   are not included as completed trials.
6. Compared Python, async Go and synchronous Go with 100-row limits; observed a
   burst backlog in async Go. Repeated the complete matrix at 1,000-row limits.
7. Ran the recovery smoke. Its first parity assertion incorrectly distinguished
   integral Float64 values serialized as JSON integers from fixture floats.
   Normalized numeric representation in the comparison, retained all other
   column checks except variable receive time, and reran successfully. This was
   a test-comparison correction, not a collector data mismatch.
8. Rechecked functional/static gates after the adapter changes and retained raw
   benchmark observations and reproduction scripts.

## Performance results

Normalization: five alternating fresh-process trials per implementation, each
with 2,000,000 measured samples after 10,000 warmup samples. Both used the same
fixture mix and matching result checksum. Median throughput was **630,866
samples/s in Python** and **1,067,274 in Go**, a **1.69×** difference for this
stage. This excludes broker/database I/O and uses the actual implementations'
different output representations.

Full stack: three trials for each combination of collector (Python, async Go,
synchronous Go), workload (2,000 samples paced at 1,000/s, or a 10,000-sample
burst), and batch limit (100 or 1,000). That is **36 completed trials and 216,000
workload samples**, excluding warmup and control markers. Final stored counts
and distinct asset/sequence IDs equaled the sent counts in every completed trial.

| Burst configuration | Median completion | Median of per-trial p95 receive lag | Median sampled memory |
|---|---:|---:|---:|
| Python, 100 rows | 1.266 s | 2 ms | 24.70 MiB |
| Async Go, 100 rows | 6.638 s | 4,940 ms | 10.99 MiB |
| Synchronous Go, 100 rows | 1.293 s | 1 ms | 10.89 MiB |
| Python, 1,000 rows | 1.296 s | 1 ms | 25.06 MiB |
| Async Go, 1,000 rows | 1.210 s | 44 ms | 11.45 MiB |
| Synchronous Go, 1,000 rows | 1.215 s | 1 ms | 11.50 MiB |

All configurations kept up with the paced offered rate. With 1,000-row limits,
Python had 195, 10 and 194 workload rows still buffered after 0.5 seconds idle;
the marker triggered their inserts. Go had already stored every workload row.

The tested Go worker waits for each async write to persist before submitting the
next. Small batches exposed that wait as a bottleneck; larger batches removed
it for this workload. The tuned Go/Python burst difference is modest and does
not establish maximum collector capacity. Go's approximately **54% lower
sampled memory** is a clearer resource benefit. CPU savings were not shown.

## Evidence and interpretation limits

- Burst completion includes publish time, a common 0.5-second idle interval,
  marker and polling. Fast cases are publisher/delay limited, not proven
  saturation points. The benchmark's `stored_per_second` is not a capacity SLA.
- Lag measures source timestamp to normalization/receive timestamp. It excludes
  later queueing and commit latency. Percentiles summarized across trials are
  not pooled percentiles across all samples.
- Docker memory is sampled usage, not peak RSS. CPU samples include warmup and
  waits, omit database/broker cost and do not measure total CPU time or energy.
- Real implementations differ: Python uses its existing Native-format client
  and per-message logging; Go uses HTTP JSONEachRow and batch/error logging.
  The experiment supports an application decision, not language-wide claims.
- Identical counts and unique IDs in healthy trials do not prove exactly-once
  delivery. No sample-ID/idempotent-sink strategy or durable local spool exists.
  MQTT QoS 0 remains lossy during disconnects and sustained backpressure.
- No long soak, sustained overload, crash-window durability, larger-payload,
  multi-site, hosted-network or production benchmark was run. Sparse synthetic
  samples and a warm shared database limit generalization.
- The 100-row raw dataset predates image-ID recording; the 1,000-row dataset
  includes collector IDs and architecture. Recorded digests are preferable to
  moving Docker tags for reproduction.

## Reproduction and evidence index

Run functional checks from the repository root:

```sh
.venv/bin/pytest apps/api/tests -q
.venv/bin/ruff check apps/api/app apps/api/tests apps/telemetry/bench apps/telemetry/smoke
.venv/bin/ruff format --check apps/api/app apps/api/tests apps/telemetry/bench apps/telemetry/smoke
go -C apps/telemetry test -race ./...
go -C apps/telemetry vet ./...
go -C apps/telemetry build -o /tmp/dc-ingester ./cmd/ingester
python3 apps/telemetry/smoke/check.py
```

Go tests need local socket access for the fake HTTP endpoint. The live smoke
needs Docker. Benchmark reproduction commands and measurement details are in
[RESULTS.md](../../apps/telemetry/bench/RESULTS.md); runners overwrite their
selected output files, so preserve dated copies before another measurement.
Performance thresholds are not asserted in CI.

| Artifact | Purpose |
|---|---|
| [Core raw results](../../apps/telemetry/bench/core-results.json) | Final native-architecture measurements and checksums |
| [100-row raw results](../../apps/telemetry/bench/stack-results.json) | Initial complete stack comparison and resource samples |
| [1,000-row raw results](../../apps/telemetry/bench/stack-1000-results.json) | Tuned complete stack comparison, resource samples and collector image IDs |
| [Benchmark runners](../../apps/telemetry/bench/) | Core/stack drivers, isolated Compose and saved-result summarizer |
| [Shared fixtures](../../apps/telemetry/testdata/normalization.json) | Inputs and expected normalized rows |
| [Go tests](../../apps/telemetry/internal/) | Worker, decoder, pipeline and HTTP adapter assertions |
| [Python contract test](../../apps/api/tests/test_telemetry_contract.py) | Fixture compatibility with the existing normalizer |
| [Live smoke](../../apps/telemetry/smoke/check.py) | Parity, reconnect, database recovery and shutdown checks |
| [CI configuration](../../.github/workflows/ci.yml) | Added Go formatting, vet, race, build and recovery-smoke gates |
| [Adapter contract](../../apps/telemetry/ADAPTERS.md) | Protocol and acknowledgement responsibilities |

Before cutover, collect controlled shadow comparisons and a longer representative
workload, including database part creation, commit latency and total CPU under
outages/backpressure. Kafka/NATS need their own broker integration tests before
being described as supported. Cooling/API contract and Ignition reference gates
remain separate roadmap work.
