# M1B deterministic Go simulator status

Built on merged collector PR #11 (`48d7676`), branch `feat/m1b-go-simulator`.
[Simulator PR #12](https://github.com/danthemanhernan/DataCenterDigitalTwin/pull/12) is open, not merged; local acceptance passed and remote CI is tracked there.
The collector remains Go. Simulator alone changes from Python to Go, with an
explicit same-service Python rollback. Existing local containers/volumes are
not implicitly redeployed; deployment defaults are tested on fresh resources.

The gate is reproducible process traces for the same seed/snapshot/tick inputs,
distinct fresh-run identities, and no competing producers in the supported
single-host shared-runtime deployment. Delivery stays best effort under ADR 0002.

| M1B IDs | Evidence |
|---|---|
| 01 | Existing [Python inventory](../contracts/simulator-inventory.md) |
| 02–05 | Pure internal/simulation, fixed integer ticks/injected epoch+step, versioned SplitMix64; reproducibility tests |
| 06 | Fresh UUID run ID, seed/version/epoch/step and full input snapshot in metadata |
| 07–12 | All 26 baseline tags and four profile ports; 650 Python observations; fault/restore tests; no new physical fidelity claim |
| 13 | Validated tick-indexed schedule; recorded interactive command ticks |
| 14–17 | Process start/new run; HTTP stop, pause/resume/step/speed; simulated source clock distinct from human audit clock |
| 18–19 | Legacy API control adapter, same topics, additive v2 fields; real API/MQTT/storage smoke |
| 20 | Shared-runtime producer lock in Go and Python rollback wrapper; simultaneous Go/Python startup rejected in integration |
| 21–22 | Exclusive run directories, versioned snapshot, fsynced frames/commands; saved replay independent of fresh run, preserved across rollback |
| 23–25 | Same-input traces; different run IDs/same process values; pause/step/speed tests; CLI replay corruption test |
| 26 | Python reference generator + Go comparison for normal and all four profiles; intended differences in simulator guide |
| 27 | Shared Go Dockerfile with separate binary; base Go service, compatibility override and Python rollback |
| 28 | Explicit go-shadow collector profile alongside default collector and API in isolated integration |
| 29 | Cooling rise to warning-range values, restore to latest normal value, all seven topic asset classes and four operational event types |
| 30 | Actual Go → Python → Go transitions, one simulator service, concurrent starts rejected, Python expiry/removal and recording preservation |
| 31 | Separate simulator migration PR; default config switches only simulator, collector selection unchanged; review/merge tracked in report |

See [test report](../testing/m1b/REPORT.md) and [operations/model contract](../../apps/telemetry/SIMULATOR.md).

Limits: legacy profile port, not coupled physics. Replay is an offline recording
reader, not the M3 UI. No crash resume, distributed lease, MQTT durable outbox,
identity-aware ClickHouse storage, new alarm engine or retention/backup policy is
claimed. Legacy API wall-time expiration can interrupt an interactive run;
deterministic schedules/recorded command ticks are the reproduction boundary.
Accelerated traces are not ordinary wall-clock alarm evaluation.
