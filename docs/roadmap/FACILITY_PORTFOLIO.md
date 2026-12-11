# Facility Twin: portfolio release plan

The demo should show a problem an operator can diagnose, not just a 3D room.
Target journey: **enter the data hall → identify the hot rack → inspect its
temperature and upstream cooling → recover → replay the evidence**. The
hall is an original synthetic training facility; it is not a survey,
commissioning model, or production control interface.

## What is modeled now

The [point catalogue](../../apps/api/app/config/point_order.json) has
**26 emitted tags across 12 logical IDs**. Eight have a physical placement in
the initial hall. Keep IDs and units unchanged between the plan, walkthrough,
and equipment inspector.

| Place in the hall | Emitted equipment | What the telemetry supports | What it does not prove |
|---|---|---|---|
| IT white space | `rack-a01`, `rack-b02` | Rack inlet temperature (°C), electrical power (kW) | Layer-by-layer rack temperatures, airflow or server inventory |
| Mechanical zone | `hvac-1`, `hvac-2` | Supply and return air (°C), fan speed (%) | Duct/pipe hydraulics, capacity curves, humidity or control-loop tuning |
| Electrical A/B zones | `ups-1`, `ups-2`; `pdu-1`, `pdu-2` | UPS load/battery (%) and PDU branch load (%) | Live redundancy, switching, breaker position or measured power paths |
| Facility context, not floor objects | `utility-grid`, `gpu-cluster-a`, `chilled-water-loop`, `facility` | Grid price/capacity, cluster load/power/shedding, loop supply/return/cooling power, PUE/cost | An exact build-out, discrete pumps/chillers/CDUs, or circuit-level power balance |

The data hall has two six-cabinet rows: two racks with simulated telemetry
and ten **layout-only** cabinets. The added cabinets are selectable in both
views but show no readings or alarms. They're distinct from `rack-a02` and
`rack-b01`, which appear in zone metadata but emit no tags. Building rooms,
walls, containment, and clearance are also illustrative. Real A/B routing, if visualized, must be marked schematic until
the simulator owns the one-line and its switching state.

The current operator console polls a recent, shared telemetry window;
a selected asset can temporarily have no sample in that window. Show no
data and stale data distinctly, with the sample timestamp. These data are
**not** run-scoped or evidence of a live physical site. Keep the existing
scenario and alarm screens available; the existing alarm screen is not
the new journal engine.

## Physical reference and import policy

- [OCP Colocation Facility Guidelines v4.1](https://www.opencompute.org/wp-content/uploads/2026/07/ffbe8e29d12e72084d963989ffec54f11152746d.pdf),
  IT space, power and cooling sections: use the organization of white space,
  aisle containment, equipment access and segregated service zones as
  reference. Draw original geometry; do not copy diagrams from the CC BY-SA
  document into the repo under a different license.
- [K&K data-center concept model](https://www.kkdatasvc.com/lab/data-center-3d-model/):
  actual 3ds Max concept modeling and renders for a proposed facility;
  suitable as a visual reference with their attribution terms, not a record
  of a built data center. Do not vendor or redistribute the source.
- [Synthetic OpenUSD sample](https://github.com/lai3d/datahall/blob/main/samples/datahall.usda):
  useful as a future coordinate/asset-import fixture because it carries
  geometry and relationships. It is not this simulator's topology. If
  importing its own geometry, preserve the [MIT notice](https://github.com/lai3d/datahall/blob/main/LICENSE)
  and exclude separately licensed assets. The overview requires no third-party models.

Use one authored, versionable geometry model for 2D and 3D. Treat layout
coordinates and scale as a schema, not inferred physical measurements.
Select by equipment ID rather than mesh name. A later glTF/OpenUSD/IFC
pipeline should validate units, orientation and ID mappings, reject
duplicate IDs, and retain an explicit list of unbound geometry. Only
show building geometry whose reuse/redistribution rights are established.

## Try the spatial slice

Open **Facility Twin** in the Operator Console. Select a unit on the floor plan
or in the equipment dropdown. The inspector shows available readings and a
short trend for simulated assets. Switch to **3D walkthrough**: drag left or
right with the mouse (or swipe on touch) to turn, and use the arrow keys to
move forward, back, or sideways. Shift + Left/Right turns without a mouse.
The on-screen controls and location buttons remain available. A click selects
a cabinet without moving the view, and **Find in walkthrough** faces it from
the open aisle or service area. The 2D plan and 3D walkthrough share one geometry
model, without a WebGL dependency, external 3D assets, or a backend change.

For local development with the existing API on port 8000: run `npm ci` and
`npm run dev` in `apps/operator-console`. Run `npm run build` and
`node --test test/facility-geometry.test.js` there to validate the bundle and
geometry-to-emitted-ID contract.

## Guided cooling exercise

**Facility Twin → Start cooling exercise** uses a 51-frame reference run
recorded by the deterministic Go simulator. Locate the hotter rack in the
floor plan or walkthrough, compare HVAC supply readings, advance across
the recorded restore, verify three consecutive below-warning samples, and
scrub or play the same run. The shared inspector shows only samples at
or before the selected time. The button **Back to live view** restores the
existing recent API window. The exercise never sends fault, alarm, or live
restore requests. The supplied trace shows rack warnings, not a critical
rack alarm. HVAC-1 can itself cross its configured thresholds. The scripted
process returns to normal immediately after restore; no physical recovery
time is modeled.

To regenerate or verify the trace, build the Go simulator then run
`python scripts/m3/build_cooling_exercise.py --binary /path/to/simulator --check`.
Omit `--check` to regenerate. The script compares the original recorded
frames to the validated Go CLI replay and projects all 26 signals into compact
fault and no-fault browser fixtures. It removes per-execution IDs from the
display data; the same trace content has a stable fingerprint.
The [M3 operator workspace](M3_OPERATOR_WORKSPACE.md) adds aligned run
comparison and a shared playhead. It does not provide run-aware live storage.

### First operator validation

1. Give someone the exercise with no coaching. Start a 30-second timer
   when they see the warming-readings screen. Can they find the hotter rack
   in either view? Ask them to report its ID, temperature, and timestamp.
2. Ask which unit they would check first and what evidence persuaded them.
   They should be able to find warm HVAC-1 supply with high fan speed,
   compare HVAC-2, and see rack power isn't spiking. Note any screen
   or label that causes them to guess.
3. Ask them to verify cooling after restore: three samples below the
   displayed demo thresholds. Replay back to the fault and compare the
   same recorded readings/timestamps. Exit to live during a disconnected
   state and confirm that recorded data never masquerades as live.
4. For a separate end-to-end operator test on an isolated local stack,
   start the normal 60-second cooling scenario at 1×, use the live
   dashboard, restore/reset, and compare telemetry and domain events.
   Check fast polling, stale/disconnected behavior and separate CLI replay.
   Do not treat the exercise as durable alarm or production parity evidence.

Highest-value inputs from the owner: intended audience (controls engineers
or a mixed hiring panel), the first two signals a real operator would check
and the recovery criterion they would trust, and the target Ignition
version plus a permitted isolated Gateway for reference captures. A
sanitized, shareable sequence or equipment naming convention can improve
realism; no employer drawings, live tags or private facility data are needed.

## What remains after the first spatial slice

| Priority | Work left | Exit test |
|---|---|---|
| 1. M3 spatial interaction | Iterate the floor plan and 3D walkthrough with the same selected asset, readings and accessible fallback. Add explicit trend range selection backed by a history query, beyond the current recent samples. | An operator can find a named rack in either view, verify the source and timestamp of its reading, and switch views without losing the selection. |
| 2. M2 trustworthy alarms | Capture actual Ignition 8.3.11 behavior; persist occurrence transitions and true live status/journal; add durable deduplication and restart parity. | Acknowledge an active occurrence without clearing it; retrigger after clear picks a new ID; database restart retains the journal without duplicate events. |
| 3. M3 scenario and replay | Preserve run IDs and ordering through storage and queries. Add saved runs, shared time cursor, fault control, trend and journal correlation. | Start cooling degradation, inspect history, recover, then replay that exact run without mixing previous runs. Keep the legacy cooling baseline; use a separate threshold-crossing scenario for critical-alarm acceptance. |
| 4. M1C observability | Build on opt-in metrics and API traces. Add proxy/browser and DB spans, trace-safe logs, selected storage, retention, outage and overhead checks. | A single operator action links browser, API and DB spans, with bounded behavior if collection stops. |
| 5. M4 higher fidelity | Couple rack thermal inertia and cooling response first; then model physical A/B transfer, switchgear, generators, and later pumps, valves, chillers/CDUs or alternate cooling designs. Add commissioning and hosted-demo boundaries. | Energy and state balance tests pass for the documented topology; demo clearly labels calibration and unmodeled systems. |

Independent 3D enhancements, in order: bookmarked locations and mobile
controls, predictable room/aisle navigation, building shell and cable tray
detail, selectable airflow/power overlays backed by modeled state, then
an optional lightweight 3D asset importer. Ship the operator workflow
before investing in photorealism.

Implementation checkpoint: PRs [#12](https://github.com/danthemanhernan/DataCenterDigitalTwin/pull/12),
[#13](https://github.com/danthemanhernan/DataCenterDigitalTwin/pull/13),
[#14](https://github.com/danthemanhernan/DataCenterDigitalTwin/pull/14),
[#15](https://github.com/danthemanhernan/DataCenterDigitalTwin/pull/15), and
[#16](https://github.com/danthemanhernan/DataCenterDigitalTwin/pull/16) are
merged into `main`. That includes the Go simulator, offline alarm harness,
standalone alarm-state projection and opt-in Collector/API tracing. It
does not establish Ignition parity, durable alarm integration, a retained
browser-to-database trace, or a deployment.
