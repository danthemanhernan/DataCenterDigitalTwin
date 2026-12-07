# Cooling journey acceptance script

Purpose: define the roadmap demo without claiming missing lifecycle/replay
features already work. Use synthetic local data only. Record software/build,
UTC start/end, scenario/correlation IDs, selected asset, source timestamps,
HTTP status/body and screenshots/trends as available for each run.

## Current M0 executable check

Run `python3 scripts/m0/compose_smoke.py` from the repository root. It builds the
existing shared Python image once, starts all existing services in an isolated
project, records service health, captures real MQTT/API/control examples, and
resets its own scenario. It then stops only its synthetic producer/evaluators
and publishes the fixed normal/fault/restored fixture plus duplicate/late
samples through the actual Python ingester. A delayed marker triggers its known
arrival-based final flush. Compare all normalized columns and receive-time
bounds. Clean up the isolated project on success or failure.

This proves current wire/storage reproduction. It is not the full product demo
or an Ignition lifecycle reference run.

## Product demo walkthrough and expected evidence

| Step | Action | Target acceptance | Current baseline caveat |
|---|---|---|---|
| Start | Start normal telemetry; open console; identify rack-a01 and HVAC-1 | Fresh normal tags and trend; name/seed the run | No authoritative named/seeded backend run yet |
| Fault | POST /simulator/scenarios/cooling-degradation with duration_seconds=30; save returned control/IDs | One fault start linked to affected cooling equipment | Wall-clock scenario; no process-time pause/step |
| Trend | Observe HVAC supply/return/fan followed by rack inlet temperature | HVAC-1 reaches >=28 C at profile progress 0.8; rack-a01 warns above 32 C | Cooling profile peaks below rack critical 38 C; do not wait for repeated-critical-rack detector |
| Active | Inspect abnormal points and sustained-high-HVAC detector; save polling time and source ts | One active unacknowledged occurrence after configured delay | Current thresholds are stateless; detector polls windows, no configured active delay |
| Acknowledge | POST /alerts/{actual_alert_key}/acknowledge with actor/note while condition remains abnormal | Same occurrence stays active and becomes acknowledged; one ack journal entry | Current key-based implementation may open again after ack; record failure, do not label parity |
| Restore | DELETE /simulator/scenario or let it expire; save response and observe normal samples | Recovery linked to the same run; delayed/hysteretic clear | Current generator switches back to random baseline; no explicit clear-delay evaluator |
| Clear | Inspect current status, recent alerts and events | Active and acknowledged axes remain independent; journal contains a distinct clear transition | /alarms/active includes historical abnormal rows; /alerts/recent reconstructs clear from latest telemetry |
| Replay | Open recorded run at one time cursor; inspect fault/telemetry/actions/transitions | Independent saved run identity; same seeded rerun matches process trace | Backend seed/save/replay/time cursor not implemented; fixed fixture playback is storage replay only |

For the present system, capture observed deficiencies instead of forcing the
walkthrough to pass by editing thresholds or inventing journal events. The M0
fixture freezes normal → degraded → restored samples. Later M2/M3 work implements
the lifecycle and operator experience needed for the target acceptance column.

## Ignition comparison

Use [the matrix stub](ignition-matrix.csv). Pin an exact reference build before
recording traces; 8.3 is only the roadmap's draft family. No reference Gateway
was available or exercised in M0. Every observed/reference result remains
NOT_RUN until evidence exists. Normalize generated IDs and wall timestamps only
after preserving raw inputs, tag state and journal captures.
