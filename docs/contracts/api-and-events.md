# API, scenario control and event contracts

Live representative responses are in
[the capture](../testing/m0/evidence/live-contracts.json). These retain actual
wall timestamps and generated identifiers; tests should compare shapes and
relationships, not reuse those IDs as fixed expectations. OpenAPI comes from
FastAPI; M0 does not rename routes or add a parallel API.

## Current endpoints

| Endpoint | Shape/behavior |
|---|---|
| GET /health | `{"status":"ok"}`; process health, not dependency health |
| GET /simulator/scenarios | `{"scenarios":{name:description,...}}` |
| GET /simulator/scenario | inactive: `{"active":false,"scenario":null}`; active: scenario/control fields plus active=true |
| POST /simulator/scenarios/cooling-degradation | `{"duration_seconds":30}`; validated range 5–600, default 30; writes shared control and emits operational events |
| POST /simulator/scenarios/power-outage or load-transfer | Same duration request shape |
| POST /simulator/scenarios/demand-response | Adds price_spike_usd_mwh, shed_target_pct, recovery_target_minutes; these are control/event parameters, not general model calibration |
| DELETE /simulator/scenario | Removes control, emits operator-reset completion when applicable, returns inactive shape |
| GET /alarms/active | `{"rows":[...]}` from v_active_alarms, historical abnormal telemetry rows, not one current occurrence per source |
| GET /alerts/rules | `{"rules":[{"name", "description", "window_minutes"},...]}` for windowed SQL detectors |
| GET /alerts/recent | Aggregated detector rows enriched with latest telemetry, action state, start/end/duration, acknowledgement |
| GET /alerts/{alert_key}/state | alert_key, acknowledged, muted, muted_until, shelved, shelved_until, last_action |
| POST /alerts/{alert_key}/acknowledge | Actor/note request; returns action and reconstructed state; keyed by rule/asset alert_key, not occurrence UUID |
| POST /alerts/{alert_key}/mute, unmute, shelve, unshelve | Timed source/key actions; do not conflate mute/shelve with disabling evaluation |
| GET /telemetry/recent | `{"rows":[...]}` latest sampled records |
| GET /events/recent | Operational EventEnvelope rows; limit bounded 1–250 |

The current acknowledgement route accepts an arbitrary alert key and can return
acknowledged=false when no detector event exists. The live capture records that
case explicitly; it does not claim a successful occurrence acknowledgement.
Ack-while-active duplication, historical abnormal rows in /alarms/active and
clear-state reconstruction remain known baseline limitations. M0 has no new
alarm delay/deadband engine or exact transition journal.

## Scenario control file and ownership

`SIMULATOR_CONTROL_PATH` defaults locally to `apps/api/runtime/simulator-control.json`.
Compose sets `/runtime/simulator-control.json` on the `simulator_runtime` volume
shared by API and simulator. API creates/replaces/deletes it; the simulator reads
it each tick and may clear expired state through shared logic. It is a single
active command, not a command queue or durable run database. Writes use direct
write_text, without atomic replace/locking or concurrent command arbitration.

Shape: scenario name; scenario_id (`<name>-<uuid>`); UUID correlation_id;
activated_at and expires_at (ISO timestamps); duration_seconds; parameters object.
The [fixed fixture](fixtures/cooling.json) contains a pinned example, and the live
capture contains the actual control created by the scenario POST. Readers parse
activated_at/expires_at as UTC-aware datetimes. Reset removes the file; expiration
uses the wall clock. Simulator's event path labels completion `natural_expiry`
even when removal was an operator reset, so current event reasons may differ.

## PostgreSQL operational events

`deploy/postgres/sql/init.sql` creates append-only `event_store.events`:

- `event_id` UUID primary key identifies one recorded event, not an alarm occurrence.
- `event_type`, positive event_version; stream_id and positive stream_version,
  unique together. Append logic serializes/version-controls a stream.
- Optional asset_id/type; occurred_at (source/audit time), recorded_at (database time).
- Required correlation_id UUID; optional causation_id UUID; optional scenario_id.
- Required source; JSONB payload and metadata; optional idempotency_key with a
  partial unique index across non-null keys.
- UPDATE and DELETE triggers reject mutations. Indexes support time, asset,
  correlation and scenario lookup. These are operational facts, not sampled values.

API emits scenario-start/control-related events; simulator emits equipment-active,
completion and recovery facts. Alert actions also emit domain events when enabled.
The HTTP capture includes representative event responses to show actual IDs and
payloads. Existing alert_events/actions remain in ClickHouse; Postgres operational
facts do not constitute the planned exact alarm occurrence/transition journal.
The later model must distinguish alarm definition, occurrence and transition IDs.
