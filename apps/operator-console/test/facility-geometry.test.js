import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import {
  EQUIPMENT,
  ROOMS,
  SPARE_SLOTS,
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
  assert.ok(SPARE_SLOTS.every((slot) => slot.id === undefined));
});

test("floor areas and equipment fit the authored shell", () => {
  for (const area of [...ROOMS, ...EQUIPMENT, ...SPARE_SLOTS]) {
    assert.ok(area.x >= 0 && area.z >= 0 && area.w > 0 && area.d > 0);
    assert.ok(area.x + area.w <= WORLD[0] && area.z + area.d <= WORLD[1]);
  }
});

test("walkthrough stops start inside the shell and outside equipment", () => {
  for (const stop of STOPS) {
    assert.ok(stop.x >= 1 && stop.z >= 1);
    assert.ok(stop.x <= WORLD[0] - 1 && stop.z <= WORLD[1] - 1);
    for (const box of [...EQUIPMENT, ...SPARE_SLOTS]) {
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
