import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import {
  FAULTED_HVAC,
  HOT_RACK,
  PEER_RACK,
  STANDBY_HVAC,
  reading,
  recordedRows,
  recoveryEvidence,
  replayMarker,
} from "../src/coolingExercise.js";

const trace = JSON.parse(
  readFileSync(
    new URL("../src/fixtures/cooling-exercise.json", import.meta.url),
  ),
);

test("fixture warning and diagnosis are supported without a rack critical", () => {
  const hot = reading(trace, trace.reviewTick, HOT_RACK, "rack_temp_c");
  const peer = reading(trace, trace.reviewTick, PEER_RACK, "rack_temp_c");
  assert.ok(hot >= trace.warnC && hot > peer);
  for (const asset of [HOT_RACK, PEER_RACK]) {
    assert.ok(
      trace.frames.every(
        (_, tick) => reading(trace, tick, asset, "rack_temp_c") < trace.critC,
      ),
    );
  }
  assert.ok(
    reading(trace, trace.reviewTick, FAULTED_HVAC, "hvac_supply_temp_c") >
      reading(trace, trace.reviewTick, STANDBY_HVAC, "hvac_supply_temp_c"),
  );
});

test("restore is verified on three consecutive recorded rack and supply samples", () => {
  assert.ok(recoveryEvidence(trace).passed);
  const altered = structuredClone(trace);
  altered.critC = 99; // Recovery is based on warning thresholds, not the critical setting.
  altered.warnC = 0;
  assert.equal(recoveryEvidence(altered).passed, false);
  assert.equal(recoveryEvidence({ ...trace, frames: [] }).passed, false);
});

test("scrubbing uses only samples up to the playhead and repeats exact values", () => {
  const one = recordedRows(trace, trace.reviewTick);
  assert.equal(
    Math.max(...one.map((row) => row.elapsedSeconds)),
    trace.reviewTick,
  );
  assert.ok(one.every((row) => row.elapsedSeconds >= trace.reviewTick - 12));
  assert.equal(
    one.filter((row) => row.elapsedSeconds === trace.reviewTick).length,
    trace.signals.length,
  );
  assert.deepEqual(one, recordedRows(trace, trace.reviewTick));
  assert.equal(recordedRows(trace, -1)[0].elapsedSeconds, 0);
  assert.equal(replayMarker(trace, trace.faultTick - 1), "Baseline");
  assert.equal(
    replayMarker(trace, trace.restoreTick),
    "After recorded restore",
  );
});
