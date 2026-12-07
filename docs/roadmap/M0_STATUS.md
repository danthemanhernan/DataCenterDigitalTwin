# M0 — contracts and cooling acceptance fixture

Local acceptance gate: **PASS**. Evidence and material caveats are in the
[execution report](../testing/m0/REPORT.md). First implementation PR; no cutover.
Latest main was fetched at de19073; earlier Go work is preserved outside this
feature branch. These checks mean the M0 artifacts/checks exist, not that later
alarm/replay features or Ignition parity have been delivered.

| Item | Status / evidence |
|---|---|
| M0-01 Latest main and feature branch | Done — feat/m0-contracts-cooling from origin/main |
| M0-02 Read product/master roadmaps | Done — scope frozen to M0 |
| M0-03 Inventory services/dependencies/probes/ports | Done — [inventory](../contracts/compose-inventory.md) |
| M0-04 Start existing stack and record health | Done — final isolated full stack; failed attempts disclosed |
| M0-05 Existing Python/frontend baseline | Done — 74 Python / 9 Control Lab tests and both builds; dependency audit findings retained |
| M0-06 Simulator MQTT topics/payload variants | Done — [wire contract](../contracts/telemetry.md) |
| M0-07 Ingest normalization and batching | Done — current behavior and known bugs characterized |
| M0-08 ClickHouse schema and normalized columns | Done — all 15 columns documented/frozen |
| M0-09 API scenario/alarm representative responses | Done — final live capture, including arbitrary-key ack limitation |
| M0-10 Control format and ownership | Done — [API/event contract](../contracts/api-and-events.md) |
| M0-11 PostgreSQL event schema/IDs | Done — same contract, no schema migration |
| M0-12 Rack/HVAC/UPS/PDU topology/tag paths | Done — all 26 published points; mapped-but-unpublished assets distinguished |
| M0-13 Representative MQTT samples per asset class | Done — 26 live samples including rack/HVAC/UPS/PDU |
| M0-14 Units/types/quality/time/missing fields | Done — contract plus Python characterization tests |
| M0-15 Fixed normal cooling samples | Done — 26 normal points |
| M0-16 Fixed degraded cooling samples | Done — 26 points at scenario progress 0.8 |
| M0-17 Fixed restored cooling samples | Done — 26 normal-generator points after reset |
| M0-18 Expected normalized rows | Done — 78 complete expected rows |
| M0-19 Numeric/time tolerances | Done — exact identities/source milliseconds; live numeric abs 1e-9; receive-time window |
| M0-20 Baseline versus intentional fixes | Done — idle flush/failed-batch loss remain unchanged in M0 |
| M0-21 Additive versioned envelope draft | Done — schema/example only; not deployed |
| M0-22 Duplicate/late policy candidates | Done — current append behavior and unresolved alternatives documented |
| M0-23 QoS 0 and persist/ack candidate | Done — no accepted-sample durability claim |
| M0-24 Cooling demo acceptance script | Done — [walkthrough](../contracts/cooling-acceptance.md); missing future behavior labeled |
| M0-25 Ignition feature matrix stub | Done — NOT_RUN / UNPINNED throughout; no reference Gateway tested |
| M0-26 Existing Python parser/normalizer regression | Done — final suite 170 passed |
| M0-27 Existing-service MQTT → storage smoke | Done — 80 verified rows on final isolated run |
| M0-28 Bounded waits/useful diagnostics | Done — command/readiness/query deadlines, logs/health evidence, isolation guards |
| M0-29 Baseline/final outputs attached | Done — versioned evidence and CI artifact upload |
| M0-30 First implementation PR | Done — [PR #10](https://github.com/danthemanhernan/DataCenterDigitalTwin/pull/10) open against main; not merged |
