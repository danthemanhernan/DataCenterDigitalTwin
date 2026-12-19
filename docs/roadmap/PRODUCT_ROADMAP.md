# DataCenterDigitalTwin: product and simulator roadmap

Draft 0.1 · December 5, 2026 · Review of GitHub `main` (static review; stack and Ignition reference tests were not run)

## Product to build

A browser-based training and commissioning sandbox for data-center controls engineers and operators. Pick a facility and a scenario, inject a fault, diagnose it through the same alarms and trends an operator would see, take an action, and replay what happened. Think *operator simulator*, not a dashboard with a random data generator. The first release is a single-site, synthetic-data product, not a facility controller or a calibrated engineering model.

**First demo:** Start the existing cooling-degradation scenario. Watch a rack temperature rise and an alarm activate after its configured delay. Acknowledge it while the condition is still active. Restore cooling, watch the alarm clear after hysteresis and clear delay, and inspect the journal beside the trend. Run the scenario again with the same seed and inputs. The trace should match in simulated time; independent runs should retain separate identities.

## What is already there

- [Compose](https://github.com/danthemanhernan/DataCenterDigitalTwin/blob/main/deploy/compose/docker-compose.yml) runs the Python simulator, ingest, alarm worker and FastAPI with Mosquitto, ClickHouse, PostgreSQL, React, Grafana, and Prometheus. Preserve the working stack while migrating.
- The [Python simulator](https://github.com/danthemanhernan/DataCenterDigitalTwin/blob/main/apps/api/app/simulator.py) publishes rack/HVAC/UPS/PDU points via MQTT on a wall-clock loop. FastAPI and the simulator share a scenario control file. The [ingester](https://github.com/danthemanhernan/DataCenterDigitalTwin/blob/main/apps/api/app/ingest.py) normalizes and batches ClickHouse rows; its time threshold is checked on new samples, and it removes a batch from the buffer before inserting. Fix idle flushing and failed batches rather than porting those behaviors.
- The [alarm worker](https://github.com/danthemanhernan/DataCenterDigitalTwin/blob/main/apps/api/app/alerting.py#L322-L453) polls ClickHouse, can treat an acknowledged but still-active alarm as eligible to open again, and skips shelved sources. [FastAPI](https://github.com/danthemanhernan/DataCenterDigitalTwin/blob/main/apps/api/app/api.py#L420-L480) reconstructs clear state from latest telemetry. This is a lifecycle problem, not just a UI problem.
- [Operator Console](https://github.com/danthemanhernan/DataCenterDigitalTwin/blob/main/apps/operator-console/src/App.jsx#L749-L805) already has a facility view, alarms, history and polling. The separate [Control Lab](https://github.com/danthemanhernan/DataCenterDigitalTwin/blob/main/apps/control-lab/README.md) already offers fault exercises, config snapshots and run history, but runs its own browser model with a separate packet contract. Reuse the best concepts from both; don't maintain two authoritative models.
- The [Phase 2 roadmap](https://github.com/danthemanhernan/DataCenterDigitalTwin/blob/main/docs/roadmap/phase-2-grid-aware-simulation.md) and [Postgres event schema](https://github.com/danthemanhernan/DataCenterDigitalTwin/blob/main/deploy/postgres/sql/init.sql) already establish the telemetry/event split. This roadmap sequences product work on top of it rather than replacing it.

## Build order and release gates

| Milestone | Build | Done when |
|---|---|---|
| 0. Freeze contracts | Record small MQTT fixtures from the Python path. Document topic, timestamps, units, quality, topology IDs, normalized columns, scenario inputs, and existing API responses. Capture the cooling scenario and alarm reference traces; add Compose smoke coverage. | Fixtures reproduce current wire and storage behavior, with differences marked as intentional. The demo has a written test script. |
| 1. Go ingest, then Go simulator | One Go module with separate `simulator` and `ingester` binaries. Port ingest against the current packet contract first. Shadow-write to a separate table; compare normalized points and lag. Then port generation with injected clock/RNG; keep the control file as an adapter during cutover. Switch one worker at a time and retain a Python rollback profile. | Old and new produce equivalent normalized output for controlled fixtures. Idle flush, bounded backpressure, graceful shutdown, broker reconnect and database outage/recovery are tested. A seeded simulator run reproduces its process trace. |
| 1C. OpenTelemetry across the stack | Implement [M1C observability](M1C_OBSERVABILITY.md): backend/infrastructure metrics, browser/API/dependency traces, appropriate application/container logs, shared resources/context, Collector pipeline, dashboards and failure/overhead tests. Start after M1B and extend with later services. | Inventory coverage is evidenced; a browser/API/dependency trace links to logs; metrics/logs cover every service/container; export failures are bounded/visible. Revalidate before hosted-demo/release. |
| 2. Alarm engine and journal | Evaluate normalized tag updates, not periodic history reconstruction. Persist explicit transitions in Postgres and expose rebuildable live and journal views behind FastAPI. Run the new engine in shadow mode before switching the console. Keep existing windowed SQL detectors as a separate class of alarm input, not a second source of truth for tag-state transitions. | Reference trace suite passes on the pinned Ignition version for the supported feature matrix; no duplicate activation on ack, retries or restarts. Legacy history is preserved separately, not retroactively presented as exact lifecycle history. |
| 3. One operator workspace | Keep React/Vite; move new modules to TypeScript. Bring the Control Lab workflow and the deployed console together around named runs, shared topology and a common time cursor. Keep Grafana for engineering diagnostics; make operator workflows usable without it. | A first-time operator can start cooling degradation, identify the affected equipment, prove the cause with a trend, acknowledge/recover, and replay the event without a tutorial or Grafana tab. Automate the walk-through in browser CI. |
| 4. Make it a product | Add reusable facility/asset templates, coupled cooling and A/B power behavior, scenario authoring, run comparison and export, demand response and guided exercises. Package versioned images and migrations; harden sign-in, role-based operator actions, audit trails, backups, and service telemetry before exposing a hosted demo. | Another engineer can install a versioned release, complete the demo, restart it without losing run/journal history, and compare two saved runs. Model assumptions and fidelity limits are visible. |

## Runtime decisions

- **Go owns simulation and ingest; keep Python where it helps.** Retain FastAPI, the maintenance baseline and API compatibility. A Go alarm engine can live in the same module without requiring a larger API rewrite. Keep transport adapters separate from pure model/evaluator logic.
- **MQTT stays at the device boundary.** Keep existing topics and shape during cutover; design a versioned additive sample contract with site, asset/tag path, value, unit, quality, source time, run ID and per-source sequence or stable sample ID. Define the persist/ack boundary and retry behavior explicitly. QoS 1 with durable sessions and idempotent consumers is an option for accepted-sample durability, not an exactly-once guarantee. Don't claim recovery for telemetry lost on the current QoS 0 path.
- **ClickHouse for sampled values; PostgreSQL for operational facts.** Link them with run/correlation IDs and telemetry windows. Use separate IDs for alarm definition, occurrence and individual transition. Serialize competing actions per source or occurrence and journal them idempotently. Define the late/duplicate sample policy; do not let late data silently rewrite live history. Use one active producer per simulated run.
- **Add JetStream only when durable fan-out or independent replay earns it.** If added, publish committed domain events through a transactional outbox and design for redelivery. Don't bundle broker migration or Kubernetes into the first demo.
- **Make simulation time explicit.** Fixed model steps; pause, step, accelerate, save and replay. Define which clocks drive delay timers versus human audit timestamps. Process-time delay timers should not drift with UI polling or continue ticking during a paused run. Use reproducible seeds and version model inputs; keep a recorded run independent of a fresh rerun.

## Observability requirement across milestones

[OpenTelemetry M1C](M1C_OBSERVABILITY.md) is an explicit cross-cutting milestone,
not just the later generic service-health task. All services/containers need
appropriate metrics and logs; owned backend workers need runtime/work signals,
and frontend/API interactions need connected traces into dependencies. Use SDKs
for owned code and native receivers/exporters for infrastructure, including the
observability stack itself. Preserve trace/log correlation, trusted-origin
propagation, redaction, bounded export failures and measured overhead. Carry this
coverage forward as M2/M3 services and flows are added; M4 revalidates it before
release. Existing Prometheus counters and structured Go logs are useful baseline
signals, not evidence that this milestone is implemented.

## Core NATS transport trial

Compare a native Core NATS simulator and collector against the existing MQTT
path. The gate is identical stored telemetry apart from transport provenance
and receive time, verified reconnect behavior with the same processes, and a
working Compose rollback. Keep JetStream and durable delivery separate.

## Ignition parity: what to implement and prove

Use **Ignition 8.3 as the draft reference**. Pin the exact reference build before recording traces; use 8.1 instead if that is the actual target. “Exact” means matching observable behavior for a documented feature matrix, not already matching the whole Ignition ecosystem. Use a local reference Gateway with synthetic tags to capture input, status and journal for each fixture; normalize generated IDs and wall timestamps before comparing.

| Behavior | MVP expectation and acceptance example |
|---|---|
| Identity and four states | A named alarm source can have multiple occurrences. Within an occurrence, active/cleared is independent of acknowledged/unacknowledged. Ack while active does not clear it. A cleared unacknowledged occurrence can be acked later. Reactivation gets a new ID even if the earlier occurrence is unacked. |
| Ack and permissions | Natural operator acknowledgement targets occurrence IDs and records identity/time/notes. Manual, Auto on clear, and Unused (always acknowledged) are separate modes. Duplicate actions must not duplicate journal rows; reject missing required notes or unauthorized actions. |
| Evaluation | Begin with high/low and discrete alarms; add configurable deadband, active and clear delays, and priority. Exercise exact threshold boundaries, chatter, delayed clear interruption and bad/stale quality. Validate startup, enable/disable and quality handling against the reference rather than guessing. |
| Shelving | Time-limited, source-scoped shelving changes visibility and notification eligibility, not evaluation. Test activation and clear while shelved, unshelve/expiry, and whether journal filters include shelved events. Do not interchange the current mute and shelve buttons. |
| History and recovery | Journal active, clear and ack separately under the occurrence ID, with source/display path, priority, timestamps and applicable snapshots/notes. Restore without duplicate transitions after process restart. Validate startup notification policy, live-event overflow/system ack and shelf behavior across a restart against the reference build before claiming parity for those cases. |

Track bindings/expressions and the rest of the alarm modes, notification pipelines and rosters, and scripting/module compatibility as explicit later coverage. Do not advertise matching these until they pass their own comparison tests. Official references: [Alarming lifecycle](https://docs.inductiveautomation.com/docs/8.3/platform/alarming), [configuration and delays](https://docs.inductiveautomation.com/docs/8.3/platform/alarming/configuring-alarms), [tag alarm properties](https://docs.inductiveautomation.com/docs/8.3/platform/tags/tag-properties/tag-alarm-properties), [source-path shelving](https://docs.inductiveautomation.com/docs/8.3/appendix/scripting-functions/system-alarm/system-alarm-shelve), [journal](https://docs.inductiveautomation.com/docs/8.3/platform/alarming/alarm-journal).

## UI layout to prototype

See the [Facility Twin portfolio plan](FACILITY_PORTFOLIO.md) for the modeled
equipment inventory, source and reuse policy, and 2D/3D release checkpoints.

- **Overview:** floor/zone navigation, live A/B electrical paths and cooling flow, equipment state, current run and data freshness. Make an active acknowledged alarm distinguishable from a healthy asset.
- **Run Lab:** pick a template, set load, seed and fault time, then run/pause/step/inject/recover. Keep the simulation control bar visible across views and distinguish simulation from live data.
- **Alarms:** separate Live Status from Journal. Show the four states consistently, expose shelves separately, support filtered acknowledge with notes, and open an occurrence detail drawer with cause, asset, timestamps and the surrounding trend.
- **Replay:** scrub a single timeline for fault, telemetry, operator actions and alarm transitions. Compare baseline and fault runs using recovery time, peak temperature, PUE/power and alarm counts, labeled with model assumptions.

## First PR and immediate backlog

1. **First PR: contracts and the cooling acceptance fixture.** Add telemetry schema examples, fixed-timestamp normal/fault/clear fixtures, expected ClickHouse rows, and a reference behavior matrix stub. Add a small end-to-end Compose check using the existing services; no runtime cutover yet.
2. **Second PR: Go ingest shadow profile.** Add parser/normalizer tests and a shadow sink. Set explicit workload and latency baselines from the fixture run; check duplicate handling and failed inserts before declaring parity.
3. **Third PR: alarm lifecycle test harness.** Add a controllable clock and traces for ack-while-active and clear/retrigger-before-ack. Build the status projection once those cases are unambiguous.
4. **First UI deliverable: clickable cooling-run journey.** Prototype Overview → asset detail → alarm occurrence → replay against a fixed trace. Use it to shape the API instead of reproducing the current dashboard navigation.

Build the full cooling journey before broadening the equipment model. Use demand response as the second scenario to prove the architecture is reusable, then expand the fidelity and deployment tracks.
