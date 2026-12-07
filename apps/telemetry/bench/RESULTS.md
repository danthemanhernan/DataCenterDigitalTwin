# Python and Go collector benchmark

Measured December 6, 2026. Recommendation: continue the Go migration for its
smaller memory footprint, reliable buffering and interchangeable adapters, but
use the tested **1,000-row / 0.2-second async configuration** for shadow evaluation.
The original Go configuration is slower on bursts. The results do not establish
a higher maximum end-to-end throughput for Go.

Decision context: [ADR 0001](../../../docs/adr/0001-go-telemetry-collector.md) and
[testing summary](../../../docs/testing/collector-migration-2026-12-06.md).

## Results

Native normalization benchmark: five alternating fresh-process trials, two
million samples per trial, after 10,000 warmup samples. Both implementations
parse and normalize the same eight fixtures and produce the same checksum.

| Production normalizer | Median samples/s | Trial range |
|---|---:|---:|
| Python | 630,866 | 612,543–636,256 |
| Go | 1,067,274 | 1,024,037–1,087,328 |

Go is **1.69× faster** in this isolated stage. This measures the implemented
normalizers, including their different representations: Python returns datetime
objects; Go formats UTC millisecond strings for its JSON sink. It excludes broker
I/O, database I/O, startup, compilation and console logging. It is not a general
language comparison. The Go compiler is an amd64 host toolchain, but the measured
binary was explicitly cross-compiled to native arm64, matching Python.

Full-stack comparison: MQTT QoS 0 → actual collector → shared ClickHouse server.
Three fresh collector trials per configuration; rotate collector order. All
collectors use the same flush threshold (0.2 seconds), topic, schema, asset/value
mix and database. Each burst publishes 10,000 samples as fast as the driver can
send them. Below are medians across three trials:

| Collector | Batch limit | Burst completion | p95 source-to-receive lag | Sampled memory |
|---|---:|---:|---:|---:|
| Python, existing synchronous sink | 100 | 1.266 s | 2 ms | 24.70 MiB |
| Go, async sink | 100 | 6.638 s | 4,940 ms | 10.99 MiB |
| Go, synchronous sink | 100 | 1.293 s | 1 ms | 10.89 MiB |
| Python, existing synchronous sink | 1,000 | 1.296 s | 1 ms | 25.06 MiB |
| Go, async sink | 1,000 | 1.210 s | 44 ms | 11.45 MiB |
| Go, synchronous sink | 1,000 | 1.215 s | 1 ms | 11.50 MiB |

The 1,000-row async Go burst trials ranged from 1.201–1.267 seconds; Python
ranged from 1.290–1.334 seconds. The difference is too small and too tied to the
publisher to establish a maximum-throughput advantage. Go's 1,000-row async p95
receive lag varied from 1–48 ms, versus 1–2 ms for Python. A median of per-trial
percentiles is reported here; it is not a pooled percentile.

At an offered **1,000 samples/second for 2 seconds**, every configuration stored
all 2,000 distinct samples. Median p95 receive lag was 1–2 ms. Completion was
approximately 2.51–2.54 seconds, including the common tail-marker delay.

Across all **36 full-stack trials (216,000 workload samples)**, final stored
counts and unique sequence IDs matched the number sent. This only establishes
no observed losses or duplicates in these healthy benchmark trials, not a
QoS 0 durability guarantee.

With 1,000-row batches, Python still held **195, 10 and 194** samples after the
publisher went idle for 0.5 seconds. A subsequent marker triggered their insert.
Go had already stored all samples in those same paced trials. This reproduces
the Python idle-flush defect rather than treating buffered rows as packet loss.

## Interpretation

The original Go async sink submits one batch and waits for persistence before
submitting another. With 100-row batches, those waits cause burst backlogs.
Increasing the batch limit removes that bottleneck for this workload while
preserving the idle timer and persistence acknowledgement. A timer can flush
before the limit, so a 1,000-row setting does not mean all inserts contain 1,000
rows, especially at a 1,000/s offered rate.

Per ClickHouse rules `insert-batch-size` and `insert-async-small-batches`, do not
choose synchronous tiny batches solely from this short test: they create more
parts under sustained load. The async test always uses `wait_for_async_insert=1`.
The default remains async, and Python remains the default runtime. No cutover
or global batch-setting change was made.

Go uses about **54% less sampled memory** in the 1,000-row burst comparison.
CPU is not a demonstrated win: Docker's median sampled CPU was about 12% for
Python, 16% for async Go and 38% for synchronous Go in those burst trials.
These are sparse instantaneous container samples, include warmup and waiting,
and do not measure total CPU time or energy. Do not interpret the low CPU of
backlogged 100-row async Go as better efficiency. Samples omit database/broker
costs; future sustained tests should measure server part creation, total CPU,
commit latency and larger payloads before setting production limits.

## Method and limitations

- Apple M4 Pro, macOS 15.1. Docker Desktop 29.1.3; VM has 12 CPUs and about
  7.65 GiB memory. No per-container CPU/memory limits. Native arm64 containers.
- ClickHouse 24.8.14.39, Mosquitto 2.1.2. Images used:
  `clickhouse/clickhouse-server@sha256:1ffa82edee000a42c09313bd9f1293d94c570aee74babc1b3ca9983a35fa597b`
  and `eclipse-mosquitto@sha256:6f8d8a947c506f8a2290ec65cd4bd2bc7cb4d43fb5f6271f861cb013e2ef9797`.
- The core benchmark uses Python 3.11.14 and Go 1.24.2. Stack images are built
  from the repository's Python Dockerfile and Go 1.24 Dockerfile. Image IDs and
  architecture are recorded in `stack-1000-results.json`.
- Python uses its existing ClickHouse Native-format client and per-message
  logging; Go uses HTTP JSONEachRow and batch/error logging. These are real
  application implementations, not equalized synthetic transports.
- Workload samples have fixed-size JSON fields, unique asset IDs for counting,
  rack temperature values 24–43 C and current source timestamps. This is a
  synthetic transport workload, not a full facility simulation. The parser-only
  test instead uses the shared contract fixtures.
- One collector runs at a time. Each trial waits for subscription, warms up,
  truncates only the isolated benchmark table and starts measuring. The
  ClickHouse process stays warm between trials. No production data is touched.
- Completion time starts at the first publish and ends when a polling query
  sees all workload rows. It includes publishing, a **0.5-second idle interval**,
  a common drain marker and polling. Fast trials are publisher/delay limited;
  `stored_per_second` is not a saturated collector capacity measurement.
- Lag uses `ts → ingested_at`, i.e. source-to-normalization time, **not commit
  latency**. Go stamps before its bounded application queue; database queue
  latency can be larger. Both schema timestamps have millisecond precision.
- Memory is Docker-reported usage, not peak RSS: take each trial's median sample,
  then the median across trials. CPU sampling uses the same scheme. Trials are
  short; resource figures are approximate.
- The initial default-batch dataset predates image-metadata recording in the
  harness. The later 1,000-row dataset includes image IDs. Both used this same
  host, broker/database versions and the same collector pipeline behavior.

## Reproduce

From the repository root, with the Go toolchain, Python development environment
and Docker running:

```sh
.venv/bin/python apps/telemetry/bench/run_core.py --count 2000000 --trials 5
python3 apps/telemetry/bench/run_stack.py --batch-size 100 --trials 3
python3 apps/telemetry/bench/run_stack.py --batch-size 1000 --trials 3 --output apps/telemetry/bench/stack-1000-results.json
python3 apps/telemetry/bench/summarize.py apps/telemetry/bench/stack-results.json apps/telemetry/bench/stack-1000-results.json
```

Each full-stack run owns a unique Compose project with no host ports or
persistent volumes, cleans up its containers, and leaves the raw JSON results
and sampled resource observations. Startup/build/warmup are excluded from the
recorded workload time. Image tags can move; use the recorded digests/image IDs
for exact runtime comparisons. Run on a quiet host; these are local measurements.

Raw data: [core](core-results.json), [100-row stack](stack-results.json),
[1,000-row stack](stack-1000-results.json). The generic benchmark runners are
manual tools; performance thresholds are deliberately not asserted in CI.
Functional parity and recovery tests remain CI gates.
