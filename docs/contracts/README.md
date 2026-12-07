# M0: current telemetry and cooling contracts

Captured against main `de19073cb56a9aab541216adb2e5c79a2642c1a7` (PR #9).
This is a characterization of the **existing Python path**, not a runtime cutover,
new alarm engine, deterministic production simulator or Ignition parity claim.

- [Compose service inventory](compose-inventory.md)
- [Wire, storage and topology contract](telemetry.md)
- [API, scenario control and operational event contract](api-and-events.md)
- [Cooling demo acceptance script](cooling-acceptance.md)
- [Python simulator port inventory](simulator-inventory.md)
- [Ignition reference matrix stub](ignition-matrix.csv)
- [Additive envelope draft](telemetry-v2.schema.json) and [example](telemetry-v2.example.json)
- [Fixed cooling samples and normalized rows](fixtures/cooling.json)
- [M0 execution status and evidence](../testing/m0/REPORT.md)

The deployment now defaults to Go. This M0 baseline remains a Python
characterization and its smoke explicitly selects the Python rollback override.
Use `--collector default` to validate the current Go deployment path instead.

## Fixture provenance and comparison

The fixed fixture contains three phases of 26 points each (78 samples): normal
at `2026-01-01T12:00:00Z`, degraded at `12:00:24Z` (progress 0.8 in a 30-second
scenario), restored at `12:00:31Z`. The fixture generator calls the current
Python point generators and normalizer with an injected clock and seeded
baseline choice. The actual `simulator.main` publish block is separately checked
against these packets. These are generated reference fixtures, not recorded
wall-clock output or Ignition captures. The production simulator still has no
seed/clock injection API. Restored samples use normal generation after reset;
they do not imply the degradation profile itself returns to normal at expiry.

Source hashes, seed and fixed control inputs are embedded in the fixture. Keep
expected rows checked in; do not regenerate expectations just to make tests pass.
Changes to a source hash require deliberate review of contract implications.

```sh
PYTHONPATH=apps/api uv run --package dc-digital-twin python scripts/m0/generate_fixtures.py --check
# Regenerate only after reviewing the contract change:
PYTHONPATH=apps/api uv run --package dc-digital-twin python scripts/m0/generate_fixtures.py
uv run --package dc-digital-twin pytest apps/api/tests/test_m0_contracts.py
python3 scripts/m0/compose_smoke.py
```

Compare identity, units, quality, status, severity and text exactly. Unit tests
compare Python fixture values exactly. Live storage comparisons allow absolute
numeric error `1e-9` with zero relative tolerance. Source timestamps must match
exactly at UTC millisecond precision (`DateTime64(3)`); no broader time tolerance
is allowed. Higher source precision is truncated to storage precision. Receive
time is deliberately variable: unit fixtures pin it, and the Compose check
requires it to fall within the observed execution window. JSON object ordering
is irrelevant; duplicate rows must retain multiplicity. Compare rows as a
multiset, not by insertion order, because MergeTree does not promise that order.

Live MQTT/API examples, service health and command outputs are stored separately
under [evidence](../testing/m0/evidence/). Their UUIDs and wall timestamps are
observations, not golden values. Only synthetic, isolated test data is captured.
