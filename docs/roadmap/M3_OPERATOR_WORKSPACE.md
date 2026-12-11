# M3 operator workspace

## Why this slice exists

The browser is the test bench for the pipeline, not the source of truth.
The existing live console polls the deployed API and has operational controls
but no run-scoped recordings. The standalone Control Lab repopulates its
charts by recalculating a separate browser model from input snapshots, using
a different packet contract. Reuse its helpful ideas (compare runs, a single
playhead, a guided exercise) without adopting its model or deleting the
standalone learning surface prematurely.

## Review path

1. Open **Facility Twin → Start cooling exercise**. Identify the hottest rack,
   find which HVAC supplies warmer air, then show the recorded restore.
2. Verify the three consecutive passing readings, then choose **Replay this
   run**. The Run Lab opens with the same replay session. A first-time tester
   can also go directly to **Run Lab** for the reference recording.
3. Select **Rack warning threshold crossed**. The time cursor, selected signal
   and same-seed baseline align; open the captured-sample table to verify
   the values by asset and tag.
4. Choose **Inspect in Facility Twin**. The same rack, time and recorded
   source appear in the equipment inspector. The physical view never uses a
   future sample for the current reading. Return to the Lab and use Play,
   Pause, single-sample steps, speed or the keyboard-accessible seek bar.
5. Open **Live Console**; recorded data and controls do not appear there.
   Grafana is available under Engineering diagnostics, not needed for the
   exercise.

## Evidence boundaries

- Both reference captures were produced by the Go simulator, one with no
  fault and one with the scheduled cooling fault and restore. The generator
  requires exact original-to-Go-CLI replay equality and preserves the
  catalogue of 26 published signals. The UI compares captures only when
  model, seed, start, cadence, units, and catalogue match. Trace IDs identify
  capture content, not a deployed API run.
- The time cursor is shared between the recorded Run Lab and Facility Twin.
  The chart intentionally shows the entire recording; readouts, the sample
  table and spatial trends are anchored to the cursor.
- Threshold markers and recovery criteria are explicitly sampled evidence,
  not production alarm occurrences or acknowledgments. The 2 s metric is
  the confirmation window after scheduled restore, not real thermal settling.
  PUE and cooling power are model outputs, not metered facility readings.
- Uses static reference captures, no browser physics or field writeback.
  Existing live screens and isolated Control Lab remain available.
- Open M3 work: run-scoped reads from the analytics store and live scenario
  controls in the workspace, a backed lifecycle and durable journal
  (including acknowledge-while-active, shelving and unshelve), verified
  topology and fresh Compose acceptance. A first-time operator review
  has not been done.

## Verify from an isolated checkout

```sh
cd apps/operator-console
npm ci
npm run typecheck
npm test
npm run build
npx playwright install chromium
npm run test:browser
```

The Playwright scenarios use the real built app with simulated API
disconnection, assert there are no outgoing mutation requests, and test
desktop diagnosis, timeline-to-asset navigation, and phone playback. They
are not a substitute for the live Compose acceptance gate.

## Optional local saved-run archive

For an isolated local stack, append the read-only archive override to the
Compose invocation:

```sh
cd deploy/compose
docker compose --env-file .env.example -f docker-compose.yml -f run-archive.override.yml up --build
```

Open **Run Lab → Browse saved runs**. The API lists up to 20 finalized synthetic
Go recordings (newest end time first). To get a recording from a continuous
session, stop only the simulator cleanly, then refresh the list. Active and
interrupted recordings without the Go finalization marker are not listed.

The browser uses read-only GET requests for run metadata and up to 300 frames
per window; the preview stops at 3,600 frames without deleting the rest of
the archive. This is the simulator-side recorder, not data from ClickHouse.
The list, frame source time, units and quality come from the selected run.
There is no alarm journal, field-device access, deletion, launch action,
or guarantee that every recorded sample reached the analytics store.
Do not expose this unauthenticated local archive on the public internet.
