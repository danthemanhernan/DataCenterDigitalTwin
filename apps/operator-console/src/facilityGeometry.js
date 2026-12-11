export const WORLD = [28, 20];
export const ROOMS = [
  { label: "Data hall", x: 1, z: 1, w: 17, d: 18, kind: "hall" },
  { label: "Cooling plant", x: 18.5, z: 11, w: 8.5, d: 8, kind: "cool" },
  { label: "Electrical A", x: 18.5, z: 1, w: 4.15, d: 9.5, kind: "power" },
  { label: "Electrical B", x: 22.75, z: 1, w: 4.25, d: 9.5, kind: "power" },
  { label: "Contained aisle", x: 6.5, z: 4, w: 4.5, d: 12, kind: "aisle" },
];
export const EQUIPMENT = [
  { id: "rack-a01", kind: "rack", x: 5, z: 8, w: 1.3, d: 2, h: 2.3 },
  { id: "rack-b02", kind: "rack", x: 11.2, z: 12, w: 1.3, d: 2, h: 2.3 },
  { id: "hvac-1", kind: "cool", x: 20, z: 15, w: 2, d: 2, h: 2 },
  { id: "hvac-2", kind: "cool", x: 24, z: 15, w: 2, d: 2, h: 2 },
  { id: "ups-1", kind: "power", x: 20.2, z: 3, w: 1.7, d: 1.7, h: 1.9 },
  { id: "ups-2", kind: "power", x: 24.2, z: 3, w: 1.7, d: 1.7, h: 1.9 },
  { id: "pdu-1", kind: "power", x: 20.6, z: 7, w: 1.1, d: 1.4, h: 2.1 },
  { id: "pdu-2", kind: "power", x: 24.6, z: 7, w: 1.1, d: 1.4, h: 2.1 },
];
export const STOPS = [
  { label: "Hall entry", x: 8.7, z: 2.2, yaw: 0 },
  { label: "Cold aisle", x: 8.7, z: 9, yaw: 0 },
  { label: "Cooling", x: 22.9, z: 11.8, yaw: 0 },
  { label: "Power A/B", x: 22.9, z: 1.7, yaw: 0 },
];
// Complete illustrative cabinet rows without inventing additional sensor points.
export const LAYOUT_RACKS = [
  { row: "A", x: 5, places: [2.5, 5.2, 10.7, 13.4, 16.1] },
  { row: "B", x: 11.2, places: [2.5, 4.9, 7.3, 9.6, 15.2] },
].flatMap(({ row, x, places }) =>
  places.map((z, i) => ({
    id: `layout-rack-${row.toLowerCase()}-${i + 1}`,
    label: `Layout cabinet ${row}-${i + 1}`,
    x, z, kind: "spare", w: 1.3, d: 2, h: 2.3,
  })),
);
export const ALL_EQUIPMENT = [...EQUIPMENT, ...LAYOUT_RACKS];

const clearance = 0.3;
const bounded = (value, extent) => Math.max(1, Math.min(extent - 1, value));
export function canWalkAt(x, z) {
  return x === bounded(x, WORLD[0]) && z === bounded(z, WORLD[1])
    && !ALL_EQUIPMENT.some((box) =>
      x > box.x - clearance && x < box.x + box.w + clearance
      && z > box.z - clearance && z < box.z + box.d + clearance);
}

export function stepCamera(camera, forward, strafe = 0) {
  const sin = Math.sin(camera.yaw), cos = Math.cos(camera.yaw);
  const dx = forward * sin + strafe * cos;
  const dz = forward * cos - strafe * sin;
  // Small axis-wise steps let the camera slide along cabinets rather than
  // snag on a diagonal or tunnel through one on a longer motion.
  const count = Math.max(1, Math.ceil(Math.hypot(dx, dz) / 0.15));
  let { x, z } = camera;
  for (let i = 0; i < count; i++) {
    const targetX = bounded(x + dx / count, WORLD[0]);
    if (canWalkAt(targetX, z)) x = targetX;
    const targetZ = bounded(z + dz / count, WORLD[1]);
    if (canWalkAt(x, targetZ)) z = targetZ;
  }
  return { ...camera, x, z };
}

export function turnCamera(camera, amount) {
  const yaw = camera.yaw + amount;
  return { ...camera, yaw: Math.atan2(Math.sin(yaw), Math.cos(yaw)) };
}
