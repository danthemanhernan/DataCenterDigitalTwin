# ADR 0002: Best-effort telemetry for the training MVP

- **Status:** Accepted scope decision; durable delivery/idempotent storage deferred
- **Decision date:** December 6, 2026
- **Scope:** Single-site synthetic training product, M1 collector and M1B simulator
- **Related:** [Go collector decision](0001-go-telemetry-collector.md),
  [operations](../../apps/telemetry/OPERATIONS.md), [M1 status](../roadmap/M1_STATUS.md)

## Decision and approval

The user explicitly chose to keep best-effort delivery for simplicity and defer
stronger disconnect/crash-loss handling until the product works. The user also
confirmed Go as the deployment collector default. That default is already in
the base Compose file; Python is an explicit rollback, not the default.

Keep MQTT QoS 0 and the current in-memory collector policy. Retain queued batches
for database retries while the process remains alive, honor cancellation, and
attempt the bounded shutdown drain. A lost publication, process crash, forced
termination or expired drain can lose telemetry. Ambiguous insert outcomes can
produce duplicate raw rows. Do not advertise durable acceptance, lossless replay,
physical exactly-once insertion or idempotent legacy storage.

This accepts the limitation; it does not establish that loss is rare. Frequency
has not been measured. The consequences can include incomplete trends/replays
and biased derived metrics or alarm evaluation. They are accepted for the
current synthetic MVP, not assumed insignificant for every future deployment.
No new loss-detection or durable-recovery implementation is promised by this ADR.
Existing counters/logs remain useful process signals, not a crash-safe loss ledger.

## Producer identity contract for M1B

Define identity independently of delivery so the simulator does not need a new
identity model when recovery is added:

1. A fresh execution gets a new UUID run_id, even when seed/inputs match another
   execution. An actual resumed saved run keeps its run_id and saved sequence/RNG
   state; a fresh rerun is not a resume.
2. The logical sample key is `(site, run_id, tag_path, sequence)`. Sequence starts
   at zero and increases per tag within a run. Multiple equal readings at equal
   values are still distinct observations when their sequences differ.
3. A retried publication reuses the identical logical key/sample_id, source
   timestamp, value, unit and quality. Never construct identity from payload
   hashes, receive time or a collector restart counter.
4. sample_id is a deterministic UUIDv5 using run_id as namespace and the compact
   UTF-8 JSON array `[site, tag_path, sequence]` as name. Preserve exact string
   case/content; use JSON integer sequence and no whitespace. The logical tuple
   remains authoritative and must travel with the sample for validation.
5. Source time is simulation time; ingested_at remains the collector's wall-clock
   observation. Neither timestamp defines identity. Only one producer owns a run.

The v2 envelope schema/example describes this planned additive shape. The current
Python producer and 15-column ingest path do not implement or persist those
identity fields. M1B must implement producer identity as part of run/sequence
work. Storage propagation and idempotent read/write behavior require their own
versioned migration and tests; an accepted design is not deployed functionality.
Legacy packets remain valid under their documented best-effort behavior, and
old rows do not receive fabricated producer-stable identities.

## Duplicate, conflict and late-data semantics

Current raw storage appends duplicate and late arrivals with their source time
unchanged. No live alarm projection is evaluated by the collector.

For future identity-aware projections, identical copies of one logical key must
represent one logical sample. Conflicting content under the same key must be
reported/quarantined rather than silently choosing a new value. Late samples
may contribute to history but must not silently rewind live alarm state. These
are design requirements, not implemented deduplication/conflict detection claims.
Replay/late-data handling will need explicit tests alongside the alarm engine.

## Why this scope

The product is currently synthetic training, and the tested collector already
provides parity, process-lifetime retry, backpressure, observability and rollback.
Durable delivery is not required to begin the deterministic simulator work.
Adding a stronger guarantee now would expand the producer/broker/storage contract
before the core training journey is usable.

Transport/decoder/sink boundaries reduce coupling and preserve extension points.
They do not make a later durability refactor automatically quick or easy. That
work may require broker/session persistence, a durable producer/collector spool,
identity-aware storage/projections, poison-message handling and crash-window tests.
Its cost must be estimated against the actual guarantee and workload later.

## Revisit triggers and milestone treatment

Revisit before relying on recordings or scores for consequential decisions,
claiming complete replay/history, using the product with real facility data,
or when observed gaps/duplicates affect the training experience. Measure gaps
and recovery behavior rather than relying on an assumed low failure frequency.

M1A-17's stronger identity/idempotent-storage implementation remains explicitly
**deferred by approved MVP scope**, not falsely completed. The identity design
is now recorded, and the deferral does not block M1B. M1A-34's Go deployment
default is already implemented/tested. M1B can proceed without another collector
language or delivery-guarantee decision. PR review/merge remains its own workflow;
no existing local data volume or running container is changed by this ADR.

## Implementation follow-up

[M1B](../roadmap/M1B_STATUS.md) implements producer identity and persisted run recordings in the Go simulator. The legacy collector still does not persist v2 identity columns or promise durable/idempotent telemetry delivery. The earlier “planned” descriptions above record the decision-time baseline.
