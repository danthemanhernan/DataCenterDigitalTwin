# ADR 0001: Use Go for the telemetry collector

- **Status:** Accepted; Go is the default deployment collector, with explicit Python rollback
- **Decision date:** December 6, 2026
- **Scope:** Telemetry collection and ingestion, not the API, alarm engine or simulator migration
- **Evidence:** [Testing summary](../testing/collector-migration-2026-12-06.md), [benchmark methods and results](../../apps/telemetry/bench/RESULTS.md)
- **Roadmap:** [Product and simulator roadmap](../roadmap/PRODUCT_ROADMAP.md), introduced in PR #9

## Deployment approval update

The user explicitly approved making Go the deployment collector default after
the completed parity/recovery/rollback work. The base Compose ingest service now
uses the Go image and writes telemetry_raw; the Python API/simulator/other workers
remain unchanged. Python collector rollback is explicit. The historical steps
below describe the investigation before this default change.

This approval does not add stronger delivery guarantees or approve the proposed
v2 identity/storage contract. Legacy MQTT QoS 0 remains best-effort; M1A-17 is
still open. Verification uses the real default Compose path on fresh isolated
resources; no existing local data volume is migrated or replaced by those tests.

## Context

The product roadmap calls for preserving the working Python stack while moving
ingestion, then simulation, into a shared Go module. The collector currently
consumes MQTT device telemetry, normalizes it using shared topology and alarm
configuration, and batches sampled values into ClickHouse.

Review of the existing Python implementation identified two behaviors that
should not be carried into the migration: its time threshold is evaluated only
when another sample arrives, and it removes a batch from the buffer before the
insert succeeds. The collector also needs a structure that can accommodate
other protocols without duplicating normalization, batching and retry logic.

The roadmap was the starting proposal, not sufficient evidence that a language
rewrite would improve the whole pipeline. We compared the actual implementations
and tested the replacement's delivery behavior before accepting Go as the target.

## Investigation and steps taken

1. **Review the roadmap and existing path.** Inspect MQTT topics, Python
   normalization, shared JSON configuration, the ClickHouse row contract and
   Compose deployment. Choose ingest as the first migration slice and retain
   Python as the active/default collector.
2. **Freeze representative behavior.** Create eight fixed-timestamp fixtures
   with expected normalized rows. Run the same fixtures through Python and Go,
   covering normal/warning/critical/recovery readings, inclusive and inverse
   thresholds, unknown assets/metrics, numeric strings, quality and UTC offsets.
3. **Implement a shadow collector.** Add Go ingestion and a separate shadow
   table/profile. Add timer-driven flushing, bounded application buffering,
   retained insert retries and a bounded shutdown drain. Preserve the existing
   packet and row contract where supported; document intentional differences.
4. **Separate adapters from the core.** Introduce Source, Decoder and Sink ports
   around the common worker. Implement MQTT and finite-file replay sources and
   a ClickHouse sink. Add persistence-before-acknowledgement behavior and tests
   proving acknowledgement retries do not reinsert a committed batch.
5. **Measure normalization separately.** Use alternating fresh processes,
   identical fixture mixes, warmup and output checksums. Detect the Intel Go
   toolchain versus ARM Python mismatch and rebuild the measured Go binary for
   native ARM. Discard the initial mixed-architecture comparison.
6. **Measure the real stack.** Start isolated Docker services and compare one
   collector at a time against the same broker/database. Test paced traffic and
   bursts, synchronous versus async Go writes, and 100 versus 1,000-row batch
   limits. Rotate trial order and retain raw observations.
7. **Investigate the slower Go result.** The 100-row async configuration queues
   one write behind each persistence acknowledgement. Increase the batch limit
   and repeat the comparison rather than treating the parser result as proof
   of end-to-end superiority.
8. **Verify failure and recovery behavior.** Run Python regression tests, Go
   race tests, static checks/build, and an isolated MQTT/ClickHouse smoke test
   for parity, idle flush, duplicate preservation, broker reconnect, database
   outage/recovery and shutdown. Preserve the measurements and limitations.

## Decision

Use **Go as the target implementation for the telemetry collector**. Keep its
transport, payload decoding and storage adapters separate from the worker that
owns batching, retry and shutdown behavior. Keep Python available for explicit rollback. The deployment approval update above
makes Go the Compose default; the investigation and initial shadow stage preceded
that approved switch.

Use the measured **1,000-row batch limit, 0.2-second flush interval and async
writes with persistence acknowledgement** as the next shadow-evaluation
configuration. This is a tested starting point for this workload, not a general
production optimum or a change to all runtime defaults.

The reasons are cumulative:

| Reason | Evidence and qualification |
|---|---|
| Lower collector memory usage | At 1,000-row burst settings, sampled Go async memory was 11.45 MiB versus Python's 25.06 MiB, about 54% lower. These are Docker samples, not peak RSS or whole-stack memory. |
| More normalization headroom | Native Go normalized a median 1,067,274 samples/s versus Python's 630,866, about 1.69× faster. This isolates one stage and is not a maximum ingestion-capacity result. |
| Comparable tested full-stack performance after tuning | Median 10,000-sample burst completion was 1.210 s for Go async and 1.296 s for Python at 1,000-row limits. The small, publisher-limited difference does not establish a clear throughput win. |
| Better behavior in the implemented worker | Timer-driven idle flush, retained failed batches, bounded application backpressure and shutdown drain were tested. Python left 10–195 samples buffered in paced 1,000-row trials until another message arrived. |
| A common structure for more protocols | MQTT and replay use the same Source → Decoder → Worker → Sink pipeline. Durable acknowledgement/rejection hooks are tested; Kafka and NATS clients remain future adapters. |
| Alignment with the incremental roadmap | A single Go telemetry module supports the planned worker direction while keeping FastAPI and useful Python services in place. |

Reliability fixes and adapter boundaries are implementation improvements, not
capabilities unique to Go. They could also be built in Python. We choose Go
because the measured resource profile and normalization headroom, combined with
these implemented behaviors and the roadmap direction, justify the migration.

## Alternatives considered

- **Keep and harden Python.** It handles the tested 1,000 samples/s and matches
  tuned Go closely on these bursts. Fixing its idle flush and retry behavior is
  feasible and would avoid a second language. It remains the rollback option,
  but does not provide the measured Go memory/headroom benefits without further
  work. The benchmark does not establish a Python throughput ceiling.
- **Adopt Go with the initial 100-row async settings.** Rejected as the tuning
  choice: burst completion was 6.638 s versus Python's 1.266 s, with several
  seconds of receive lag. A parser microbenchmark would have missed this.
- **Use synchronous Go writes as the default tuning answer.** Synchronous Go
  matched Python's short burst performance, but small synchronous writes can
  create excessive ClickHouse parts under sustained load. Retain async writes
  and evaluate larger batches, following `insert-batch-size` and
  `insert-async-small-batches` guidance. Sustained server cost is still unmeasured.
- **Rewrite the API or change brokers during this migration.** Out of scope.
  Neither is necessary to replace the collector or establish protocol boundaries.

## Consequences and limitations

The repository gains a Go toolchain, module, image and CI checks alongside Python.
Adapter implementations own protocol-specific delivery ordering, offset/ack
semantics, reconnect and rejection policy; the core must not pretend these are
identical across MQTT, Kafka and NATS. See the [adapter contract](../../apps/telemetry/ADAPTERS.md).

No Kafka or NATS consumer is implemented or integration-tested. MQTT remains
QoS 0 and lossy. The queue and retry batch are in memory. Ambiguous insert
outcomes, crashes between insert and acknowledgement, and broker redelivery can
produce duplicates. There is no durable spool, stable sample-ID scheme or
exactly-once guarantee. Invalid-packet and timestamp-parser differences are
listed in the [collector documentation](../../apps/telemetry/README.md).

CPU savings were not demonstrated. Reported lag is source-to-normalization,
not commit latency. Benchmarks are short, local and synthetic; their completion
times include publishing, a common 0.5-second tail delay and polling. Results
must not be presented as production capacity, a general language benchmark or
a guarantee that Go is always faster.

## Rollout and review

Before cutover, compare controlled fixture output and live lag in the shadow
profile, then run longer representative workloads with realistic topology,
payload sizes and outages. Measure database part creation, total CPU, commit
latency and memory under sustained backpressure. Switch one worker at a time
and retain the Python rollback path, as the roadmap requires.

Revisit this decision if Go fails those gates, if its measured resource advantage
disappears under representative traffic, or if maintaining the adapters and
second toolchain costs more than the demonstrated benefits. Changes to durable
delivery guarantees or the wire contract require their own explicit design and
validation; accepting Go does not settle those questions.
