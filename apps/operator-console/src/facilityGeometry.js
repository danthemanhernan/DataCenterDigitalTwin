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
// Equipment positions and dimensions are illustrative meters, not surveyed CAD.
export const SPARE_SLOTS = [
  ...[4.8, 11.2, 14.4].map((z) => ({ x: 5, z })),
  ...[5.6, 8.8, 15.2].map((z) => ({ x: 11.2, z })),
].map((position) => ({ ...position, kind: "spare", w: 1.3, d: 2, h: 2.3 }));
