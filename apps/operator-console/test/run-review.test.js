import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { chartSegments, comparisonProblem, confirmationTick, evidence, maximum, reviewSignals, series } from "../src/runReview.ts";

const read = (name) => JSON.parse(readFileSync(new URL(`../src/fixtures/cooling-${name}.json`, import.meta.url)));
const fault = read("exercise");
const baseline = read("baseline");

test("same-seed no-fault and degraded runs share a timeline but diverge during the fault", () => {
  assert.equal(comparisonProblem(fault, baseline), null);
  assert.notEqual(fault.traceId, baseline.traceId);
  assert.deepEqual(fault.frames.slice(0, fault.faultTick), baseline.frames.slice(0, fault.faultTick));
  const obs = series(fault, reviewSignals[0]), ref = series(baseline, reviewSignals[0]);
  assert.ok(obs[fault.reviewTick] > ref[fault.reviewTick]);
  assert.ok(maximum(obs) > maximum(ref));
  for (const signal of reviewSignals) assert.ok(series(fault, signal).every(Number.isFinite));
});

test("comparison refuses a different clock, unit, model or faulted reference", () => {
  const altered = structuredClone(baseline);
  altered.signals[0][2] = "degF";
  for (const other of [altered, fault, {...baseline, stepMs: 500}, {...baseline, seed: -1}, {...baseline, modelVersion: "other"}]) {
    assert.notEqual(comparisonProblem(fault, other), null);
  }
});

test("the evidence timeline sorts threshold and command events without inventing alarm rows", () => {
  const rows = evidence(fault);
  assert.deepEqual(rows.map(r => r.tick), rows.map(r => r.tick).sort((a, b) => a - b));
  assert.equal(rows.filter(({title}) => title.includes("threshold")).length, 1);
  const at = confirmationTick(fault);
  assert.equal(at, fault.restoreTick + 2);
  const modified = structuredClone(fault);
  modified.frames[fault.restoreTick + 1][0] = null;
  assert.equal(confirmationTick(modified), at + 2);
  assert.equal(confirmationTick({...fault, frames: []}), null);
});

test("a gap stays a gap and missing data is not zero", () => {
  assert.deepEqual(chartSegments([null, 1, 2, null, 4, null], (i, v) => `${i},${v}`), ["1,1 2,2", "4,4"]);
  assert.equal(maximum([null, null]), null);
  assert.equal(maximum([-5, null, 0]), 0);
  assert.ok(series(fault, {...reviewSignals[0], asset: "missing"}).every((v) => v === null));
});
