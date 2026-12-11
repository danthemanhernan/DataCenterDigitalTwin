import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import {
  EQUIPMENT,
  ROOMS,
  LAYOUT_RACKS,
  ALL_EQUIPMENT,
  canWalkAt,
  stepCamera,
  turnCamera,
  STOPS,
  WORLD,
} from "../src/facilityGeometry.js";

const catalogue = JSON.parse(
  readFileSync(
    new URL("../../api/app/config/point_order.json", import.meta.url),
  ),
);
const physical = new Set(
  catalogue
    .filter(([type]) => ["rack", "hvac", "power"].includes(type))
    .map(([, id]) => id),
);

test("each individual rack, HVAC, UPS and PDU maps once to an emitted ID", () => {
  const ids = EQUIPMENT.map(({ id }) => id);
  assert.equal(ids.length, new Set(ids).size);
  assert.deepEqual(new Set(ids), physical);
  assert.equal(LAYOUT_RACKS.length, 10);
  assert.equal(ALL_EQUIPMENT.length, new Set(ALL_EQUIPMENT.map(({ id }) => id)).size);
  assert.ok(LAYOUT_RACKS.every(({ id, kind }) => !physical.has(id) && kind === "spare"));
});

test("floor areas and equipment fit the authored shell", () => {
  for (const area of [...ROOMS, ...EQUIPMENT, ...LAYOUT_RACKS]) {
    assert.ok(area.x >= 0 && area.z >= 0 && area.w > 0 && area.d > 0);
    assert.ok(area.x + area.w <= WORLD[0] && area.z + area.d <= WORLD[1]);
  }
});

test("walkthrough stops start inside the shell and outside equipment", () => {
  for (const stop of STOPS) {
    assert.ok(stop.x >= 1 && stop.z >= 1);
    assert.ok(stop.x <= WORLD[0] - 1 && stop.z <= WORLD[1] - 1);
    for (const box of [...EQUIPMENT, ...LAYOUT_RACKS]) {
      assert.ok(
        stop.x < box.x ||
          stop.x > box.x + box.w ||
          stop.z < box.z ||
          stop.z > box.z + box.d,
        stop.label,
      );
    }
  }
});

test("the built-out rack banks keep all cabinet footprints distinct and the main aisle open", () => {
  const racks = ALL_EQUIPMENT.filter(({ kind }) => ["rack", "spare"].includes(kind));
  for (const x of [5, 11.2]) assert.equal(racks.filter((b) => b.x === x).length, 6);
  for (const [i, a] of racks.entries()) {
    for (const b of racks.slice(i + 1)) {
      assert.ok(a.x + a.w <= b.x || b.x + b.w <= a.x || a.z + a.d <= b.z || b.z + b.d <= a.z,
        `${a.id} vs ${b.id}`);
    }
  }
  for (let z = 2; z <= 18; z += 0.25) assert.ok(canWalkAt(8.7, z));
});

test("arrow-style strafe and forward motion are relative to the view", () => {
  const view = { x: 8.7, z: 6, yaw: 0 };
  const front = stepCamera(view, 0.7);
  assert.equal(front.x, view.x);
  assert.ok(front.z > view.z);
  const right = stepCamera(view, 0, 0.7);
  assert.ok(right.x > view.x);
  assert.equal(right.z, view.z);
  const east = turnCamera(view, Math.PI / 2);
  const eastFront = stepCamera(east, 0.7);
  assert.ok(eastFront.x > east.x);
  assert.ok(Math.abs(eastFront.z - east.z) < 1e-12);
});

test("motion cannot pass through a new cabinet or out of the hall", () => {
  const cabinet = LAYOUT_RACKS[0];
  const approach = { x: 8.7, z: cabinet.z + cabinet.d / 2, yaw: 0 };
  const blocked = stepCamera(approach, 0, -8);
  assert.ok(blocked.x >= cabinet.x + cabinet.w + 0.3);
  assert.ok(blocked.x < approach.x);
  const edge = stepCamera({ x: 17, z: 18.5, yaw: 0 }, 5);
  assert.equal(edge.z, WORLD[1] - 1);
});
