# M1 remaining-gap implementation report

This extends commit dafe2ab on feat/m1-go-ingest-shadow and is proposed in
[draft PR #11](https://github.com/danthemanhernan/DataCenterDigitalTwin/pull/11). Python remains the normal
default. The normal deployment and its existing data volumes were not switched.
Tests use fresh project names, no shared default volumes and bounded commands.

**Deployment update:** Go is now the base deployment collector by explicit user
approval. The observations below predate that default change. See the
[default deployment verification](default-deployment/REPORT.md) for current
base-file/rollback/monitoring checks; legacy delivery guarantees are unchanged.

## Work completed from the unchecked items

- Capped exponential retries, optional attempt budget, cancellation and explicit
  failure disposition. Retry exhaustion never acknowledges a failed batch.
- JSON operational logs plus bounded-cardinality Prometheus counters, actual
  application queue depth, pending rows, per-attempt flush duration and source
  receive-age histograms. Race tests cover concurrent metrics access.
- Numbered embedded shadow migration 001 with production-target protection;
  startup reapplication is tested against a real existing shadow table.
- Paired Python/Go consumption of the identical M0 fixture stream; full stored
  multiset comparisons, including duplicates and late historical timestamps.
- Explicit shadow acceptance thresholds and current best-effort QoS 0 policy.
- Actual same-service Go/Python override files, producer pause/drain guidance,
  and isolated replacement/rollback probes using those files.
- Python model/equation/initial-condition inventory for M1B-01, without bundling
  a new simulator into this collector change.

## Current paired result

[Raw result](paired.json) and captured metrics are versioned alongside this report.
Both collectors received the same **81 fixed rows**: 78 M0
samples plus three deliberate repeated/late arrivals. Every normalized column
matched the Python golden rows and each other except variable receive time,
which stayed inside the observation window. Numeric tolerance is absolute 1e-9;
source timestamps match at UTC milliseconds. Duplicates retain multiplicity.
Late data append to history; the collector has no live alarm projection to rewrite.

The same current-time stream then delivered **2000 rows
per collector at 1000/second**. Completion including tail marker
and polling was **2.402 seconds**. Python p95/p99 receive lag
was 1/4 ms; Go was
1/1 ms. The local review targets
(p95 <=50 ms and completion <=10 seconds) passed. These conservative targets
are based on the earlier ~1–2 ms p95 / ~2.5-second paced baseline, not production
SLAs or a new saturated throughput claim. CI enforces functional parity and
bounded waits; optional --enforce-performance applies local targets.

The Go process was restarted to reapply migration 001 successfully. A
non-retained QoS 0 packet published while it was stopped yielded **0 recovered
rows**, as expected for the selected clean-session policy. This intentional
loss probe is excluded from the parity stream. The driver validated
**19 structured log events** and read runtime metrics.

## Rollback result

[Raw result](rollback.json): PASS. The actual deploy/compose override files
were resolved and explicitly namespaced before starting only ingest dependencies.
The same ingest service was replaced Go → Python → Go. Every phase persisted
its two fresh probe packets and only one ingest container was running. The
legacy Python probe uses a post-threshold marker to flush its partial batch;
this is not a Python idle-flush fix. Normal application services were not used
for the transition. This verifies the deployment mechanism, not a normal-stack
cutover or zero-loss hot replacement under live QoS 0 load.

## Other checks and scope

Python: 171 passed. Go: 23 named tests plus M0 fixture subcases passed under the
race detector; vet and build passed. Ruff lint/format passed. The original real
broker/database recovery smoke also passed: idle flush, duplicate preservation,
reconnect, in-memory DB outage recovery and clean shutdown. The older 36-trial
benchmark remains an historical artifact predating new instrumentation.

During development, the first optional performance invocation failed because
its CLI flag had not yet been declared; the harness declaration was corrected
and the final paired run passed. No runtime behavior or test threshold was
changed to conceal that setup failure. Existing M0 baseline findings and the
previous volume-isolation incident remain in the M0 report; no new shared-volume
use occurred in these tests.

Remaining collector gates: M1A-17 (reviewed producer-stable identity and an
idempotent storage strategy) and M1A-34 (reviewed normal-stack cutover). Opening
the shadow PR is tracked separately in M1_STATUS. The current policy explicitly
allows ambiguous-commit duplicates and process-crash loss; metrics, sample
hashing or callback acknowledgement are not a durable exactly-once design.
M1B-02–31 remain a separate deterministic simulator milestone.

Reproduce from the repo root:

```sh
go -C apps/telemetry test -race ./...
go -C apps/telemetry vet ./...
python3 apps/telemetry/smoke/check.py
python3 apps/telemetry/smoke/paired.py --enforce-performance
python3 apps/telemetry/smoke/rollback.py
```

See [operations/runbook](../../../apps/telemetry/OPERATIONS.md) and
[M1 checklist audit](../../roadmap/M1_STATUS.md) for settings, assumptions and
item-level evidence. Performance and rollback runners overwrite their selected
evidence paths; preserve dated copies for later measurements.
