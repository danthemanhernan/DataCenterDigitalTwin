# M0 contracts and cooling fixture execution report

**Date:** December 6, 2026 (America/Los_Angeles; UTC captures cross into December 7).  
**Base:** latest fetched main `de19073cb56a9aab541216adb2e5c79a2642c1a7`, PR #9.  
**Branch:** `feat/m0-contracts-cooling`.  
**Implementation PR:** [#10](https://github.com/danthemanhernan/DataCenterDigitalTwin/pull/10) (open, not merged).  
**Gate:** PASS locally — current Python wire/storage behavior is reproducible,
intentional future fixes are documented, and the existing full Compose services
pass the new bounded Python contract smoke. No runtime cutover or schema migration.

The earlier uncommitted Go migration, benchmarks and ADR remain in the original
checkout, outside this M0 branch. This PR deliberately starts from main and
contains contracts, fixtures, test tooling, evidence and CI only.

## What changed and why

- Recorded the 11-service Compose topology, health probes, dependencies and ports.
- Froze 78 samples: all 26 Python tags in normal, degraded and restored phases,
  with expected 15-column ClickHouse rows and source/config hashes.
- Added actual simulator-publish and Python-normalizer regression tests, boundary
  and missing-field tests, current batching-bug characterization and smoke
  isolation guard tests. Expected future fixes are distinguished from baseline.
- Captured 26 real MQTT samples, representative API responses, scenario control
  and operational event examples on the final isolated run. These are live
  observations; fixed fixtures are separately generated with controlled inputs.
- Documented units/quality/timestamps, topology identity differences, event IDs,
  proposed additive envelope and unresolved duplicate/late/persist-ack choices.
- Wrote the full cooling journey script with honest baseline limitations and an
  Ignition matrix stub (all NOT_RUN; exact reference build remains unpinned).
- Added a CI contract job with bounded waits and uploaded diagnostics. Normal
  deployment files, Python services and database schema are unchanged.

## Baseline and final checks

| Check | Baseline | Final / evidence |
|---|---|---|
| Locked Python environment | uv sync --locked passed | [install](evidence/python-install.txt), [lock check](evidence/lock-check.txt) |
| Full Python suite | 74 passed | **170 passed**: [baseline](evidence/python-baseline.txt), [final](evidence/python-final.txt) |
| Python lint/format | passed | [lint](evidence/python-lint-final.txt), [format](evidence/python-format-final.txt), including scripts |
| Explicit compile and package build | existing smoke includes import/compile checks | [compile](evidence/python-compile.txt), [sdist/wheel](evidence/python-build.txt) |
| Fixed fixture regeneration | new check | [78 samples match](evidence/fixture-check.txt) |
| Operator Console | npm ci and npm run build passed | [install](evidence/frontend-install.txt), [build](evidence/frontend-baseline.txt) |
| Control Lab | 9 tests passed; build passed | [tests](evidence/control-lab-test-baseline.txt), [build](evidence/control-lab-build-baseline.txt) |
| Existing dependency audit | Console has 8 findings: 1 low, 2 moderate, 5 high; audit exits 1. Control Lab install reported 0 | [audit JSON](evidence/frontend-audit.json), [Control Lab install](evidence/control-lab-install.txt); dependencies not upgraded in M0 |
| Full Compose startup | initial shared-image export collision; see below | [build](evidence/compose-build.txt), [startup](evidence/compose-startup.txt), [health](evidence/service-health.jsonl) |
| Real Python MQTT → storage | new integration check | **PASS: 80 rows**: [output](evidence/python-compose-smoke.txt) |
| API/wire capture | new observational evidence | [live capture](evidence/live-contracts.json) |

Frontend code was unchanged after its recorded baseline build; checks were not
rerun solely to duplicate output. The M0 Python additions were checked after
implementation. Local success is not a claim that remote GitHub CI has finished.

## Observed service status

All 11 services were running at the final startup observation. API, ClickHouse
and Postgres passed their configured probes; the frontend image also reported
healthy. Other services have no Compose health probe, so `running` is not claimed
to prove all of their functionality. API requests, simulator MQTT samples and
ingestion were separately exercised. The producer, alerting and maintenance
workers were then intentionally stopped only in the test project to make the
fixed storage comparison exact. [Final state](evidence/service-final.jsonl) and
[bounded log tails](evidence/compose-logs.txt) preserve that distinction.

## Smoke scope and comparison

The harness resolves the real existing Compose file, applies isolated names and
loopback ephemeral port bindings, and adds only read-only test mounts in API.
It builds API/frontend once, starts the full stack, captures wire/API/control
examples, then freezes its synthetic producers/evaluators and sends fixtures to
the unmodified Python ingester. It also sends two repeated old samples after
restoration to characterize duplicate/late append behavior.

The current Python partial-batch flush is arrival-triggered: the test waits
5.2 seconds and sends a marker. It **does not claim idle flushing works**. The
result has 80 matching rows, including duplicate multiplicity, with numeric
absolute tolerance 1e-9 and exact UTC source milliseconds. Receive time is
bounded by the test window at storage millisecond precision. Query results are
normalized from the driver's UTC-naive datetimes before comparison. No runtime
worker code was changed to make this pass.

Readiness, commands and queries have deadlines; failure records include startup,
service state, exceptions and bounded logs. Cleanup applies only to validated
unique-project resources in the corrected harness. Tests guard against inheriting
resolved default resource names and against external resources.

## Failures and corrections retained for review

1. **Initial image export collision.** API and maintenance-model share one
   image/build tag; a concurrent full build failed with `image already exists`.
   The harness now builds the shared app once, then starts with `--no-build`.
   The failed output is retained in [attempt 1](evidence/attempt-1/compose-startup.txt).
2. **Incorrect initial isolation — local data impact.** Resolving Compose
   materialized explicit default volume/network names. Although containers had
   a unique project, attempts 2 and 3 inherited `mini-dc-digital-twin_*` resources.
   They appended synthetic telemetry/operational events and used/reset the
   shared scenario control. The original ClickHouse/Postgres volume labels and
   creation dates were verified to remain present; they were not deleted.
   No attempt was made to delete appended facts or rewrite prior data. Full
   contaminated captures were kept locally at `/private/tmp/dc-m0-initial-attempts`
   and excluded from this PR because they may contain pre-existing local data.
   Those runs are not accepted as isolated provenance or passing gate evidence.
   The harness now explicitly namespaces every volume/network and refuses
   external resources before startup/cleanup, with regression tests.
3. **Harness timestamp comparisons.** An initial storage assertion mixed naive
   driver datetimes and aware timestamps; the next isolated assertion used a
   microsecond lower bound against millisecond storage. Both were test defects.
   Convert via the existing UTC timestamp parser and floor the observation
   boundary to milliseconds. [Attempt 4](evidence/attempt-4/compose-failure.txt)
   preserves the latter failure. The corrected final isolated run passed.
4. **Test expectation correction.** Python's array payload fails with
   AttributeError, not TypeError; the characterization test was corrected to
   match the inspected implementation. No parser behavior was changed.

The initial isolation mistake is material and is disclosed rather than calling
all attempts isolated. Final accepted evidence is from a newly namespaced stack,
with new volumes and no default-resource warnings in its startup log.

## Reproduction and remaining work

See [contract instructions](../../contracts/README.md) and run:

```sh
uv sync --locked
uv run --package dc-digital-twin pytest apps/api/tests
uv run --package dc-digital-twin ruff check apps/api/app apps/api/tests scripts/m0
uv run --package dc-digital-twin ruff format --check apps/api/app apps/api/tests scripts/m0
PYTHONPATH=apps/api uv run --package dc-digital-twin python scripts/m0/generate_fixtures.py --check
python3 scripts/m0/compose_smoke.py --output /tmp/m0-evidence-new
```

Docker must be running. Use a new output path to preserve prior captures. The
harness must have local Docker access; it does not need deployment credentials
beyond the checked-in synthetic example settings. The draft envelope is not
validated or persisted at runtime. Duplicate/late/ack policies remain proposals.

M0 records the target cooling demo; it does not deliver active/clear delays,
occurrence-based acknowledgement, an exact journal, seeded production runs,
pause/step or saved-run replay. Ignition matrix cells remain NOT_RUN until an
exact Gateway build is selected and real traces are captured. The Go cutover and
its runtime fixes belong to M1, with a separate review and rollback path.
