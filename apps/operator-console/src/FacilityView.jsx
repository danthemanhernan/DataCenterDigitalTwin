import React, { useMemo, useState } from "react";
import "./facility-view.css";
import CoolingExercise, { useCoolingExercise } from "./CoolingExercise.jsx";
import { recordedTime } from "./coolingExercise.js";

import {
  WORLD,
  ROOMS,
  EQUIPMENT,
  STOPS,
  SPARE_SLOTS,
} from "./facilityGeometry.js";

const VIEW = [840, 500];
const STALE_MS = 30000;
const COLORS = {
  rack: "#55c4d4",
  cool: "#69daa9",
  power: "#f3bc71",
  hall: "#193743",
  aisle: "#325058",
  floor: "#142b35",
  wall: "#213b47",
  spare: "#496171",
};
const FLOOR_COLORS = { ...COLORS, cool: "#173b37", power: "#473927" };
const FACES = [
  [0, 1, 2, 3],
  [4, 5, 6, 7],
  [0, 1, 5, 4],
  [1, 2, 6, 5],
  [2, 3, 7, 6],
  [3, 0, 4, 7],
];
const FLOOR = [
  { x: 0, z: 0, w: WORLD[0], d: WORLD[1], kind: "floor" },
  ...ROOMS,
];
const WALLS = [
  { x: 0, z: 19.86, w: 28, d: 0.14, h: 3.4, kind: "wall" },
  { x: 0, z: 0, w: 0.14, d: 20, h: 3.4, kind: "wall" },
  { x: 27.86, z: 0, w: 0.14, d: 20, h: 3.4, kind: "wall" },
];
const rect = (x, z, w, d, y = 0) => [
  [x, y, z],
  [x + w, y, z],
  [x + w, y, z + d],
  [x, y, z + d],
];
const center = (b) => [b.x + b.w / 2, b.z + b.d / 2];

function inCamera([x, y, z], camera) {
  const dx = x - camera.x,
    dz = z - camera.z;
  return [
    dx * Math.cos(camera.yaw) - dz * Math.sin(camera.yaw),
    y - 1.65,
    dx * Math.sin(camera.yaw) + dz * Math.cos(camera.yaw),
  ];
}
function clipNear(vertices) {
  const near = 0.22;
  return vertices.flatMap((b, i) => {
    const a = vertices[(i + vertices.length - 1) % vertices.length];
    const aIn = a[2] >= near,
      bIn = b[2] >= near;
    if (aIn === bIn) return bIn ? [b] : [];
    const t = (near - a[2]) / (b[2] - a[2]);
    const edge = [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, near];
    return bIn ? [edge, b] : [edge];
  });
}
function project(vertices, camera) {
  const clipped = clipNear(vertices.map((v) => inCamera(v, camera)));
  if (clipped.length < 3) return null;
  return {
    depth: clipped.reduce((sum, v) => sum + v[2], 0) / clipped.length,
    points: clipped
      .map(([x, y, z]) =>
        [VIEW[0] / 2 + (350 * x) / z, VIEW[1] * 0.46 - (350 * y) / z].join(","),
      )
      .join(" "),
  };
}
function roomName(id) {
  return id.startsWith("rack")
    ? "Data hall"
    : id.startsWith("hvac")
      ? "Cooling plant"
      : "Electrical room";
}
function readRows(rows, assetId, metric) {
  return rows
    .filter(
      (row) =>
        row.asset_id === assetId &&
        row.metric === metric &&
        row.value != null &&
        Number.isFinite(Number(row.value)) &&
        Number.isFinite(Date.parse(row.ts)),
    )
    .sort((a, b) => Date.parse(b.ts) - Date.parse(a.ts));
}
function timeLabel(row) {
  return row.elapsedSeconds == null
    ? new Date(row.ts).toLocaleTimeString()
    : recordedTime(row.elapsedSeconds);
}
function sampleState(rows, online, recorded) {
  if (recorded) return rows.length ? "Recorded sample" : "No sample";
  if (online == null) return "Connecting";
  if (!online) return "Disconnected";
  if (!rows.length) return "No sample";
  return Date.now() - Date.parse(rows[0].ts) > STALE_MS
    ? "Stale sample"
    : "Recent sample";
}
function Walkthrough({ camera, select, selected }) {
  const floor = FLOOR.map((b, i) => ({
    ...project(rect(b.x, b.z, b.w, b.d, i * 0.004), camera),
    kind: b.kind,
    key: `floor-${i}`,
  })).filter((f) => f.points);
  const solids = [...WALLS, ...SPARE_SLOTS, ...EQUIPMENT]
    .flatMap((b, i) => {
      const corners = [
        ...rect(b.x, b.z, b.w, b.d),
        ...rect(b.x, b.z, b.w, b.d, b.h),
      ];
      return FACES.map((face, j) => ({
        ...project(
          face.map((k) => corners[k]),
          camera,
        ),
        kind: b.kind,
        id: b.id,
        key: `face-${i}-${j}`,
        side: j,
      }));
    })
    .filter((f) => f.points)
    .sort((a, b) => b.depth - a.depth);
  return (
    <svg
      viewBox={`0 0 ${VIEW.join(" ")}`}
      className="facility-svg facility-perspective"
      aria-label="Eye-level 3D facility walkthrough"
    >
      <rect width={VIEW[0]} height={VIEW[1] * 0.46} fill="#0e1c29" />
      <rect
        y={VIEW[1] * 0.46}
        width={VIEW[0]}
        height={VIEW[1] * 0.54}
        fill="#101f2b"
      />
      {floor.map((f) => (
        <polygon
          key={f.key}
          points={f.points}
          fill={FLOOR_COLORS[f.kind]}
          stroke="#294752"
        />
      ))}
      {solids.map((f) => (
        <polygon
          key={f.key}
          points={f.points}
          fill={COLORS[f.kind]}
          fillOpacity={f.side === 1 ? 0.98 : 0.74}
          stroke={f.id === selected ? "#fff1b7" : "#172a35"}
          strokeWidth={f.id === selected ? 3 : 1.2}
          onClick={f.id ? () => select(f.id) : undefined}
          className={f.id ? "facility-solid" : undefined}
        >
          {f.id && <title>{f.id}</title>}
        </polygon>
      ))}
      <path
        d="M 412 230 h 16 m -8 -8 v 16"
        stroke="#d9e8ec"
        opacity=".65"
        pointerEvents="none"
      />
    </svg>
  );
}
function FloorPlan({ selected, select, camera }) {
  return (
    <svg
      viewBox="0 0 28 20"
      className="facility-svg facility-plan"
      role="group"
      aria-label="Interactive facility floor plan"
    >
      {FLOOR.map((b, i) => (
        <g key={i}>
          <rect
            x={b.x}
            y={b.z}
            width={b.w}
            height={b.d}
            fill={FLOOR_COLORS[b.kind]}
            stroke="#416171"
            strokeWidth=".045"
          />
          {b.label && (
            <text x={b.x + 0.35} y={b.z + 0.68} fill="#d4e4e9" fontSize=".48">
              {b.label}
            </text>
          )}
        </g>
      ))}
      {SPARE_SLOTS.map((b) => (
        <rect
          key={`${b.x}:${b.z}`}
          x={b.x}
          y={b.z}
          width={b.w}
          height={b.d}
          rx=".11"
          fill={COLORS.spare}
          stroke="#9ab1bd"
          strokeDasharray=".14 .11"
          strokeWidth=".035"
        >
          <title>Spare rack slot, layout only</title>
        </rect>
      ))}
      {EQUIPMENT.map((b) => {
        const [cx, cz] = center(b);
        return (
          <g
            key={b.id}
            role="button"
            tabIndex={0}
            aria-label={`Select ${b.id}`}
            aria-pressed={selected === b.id}
            className="facility-map-asset"
            onClick={() => select(b.id)}
            onKeyDown={(e) => {
              if (e.key === "Enter" || e.key === " ") {
                e.preventDefault();
                select(b.id);
              }
            }}
          >
            <rect
              x={b.x}
              y={b.z}
              width={b.w}
              height={b.d}
              rx=".11"
              fill={COLORS[b.kind]}
              stroke={selected === b.id ? "#fff1b7" : "#182c3b"}
              strokeWidth={selected === b.id ? 0.12 : 0.075}
            />
            <text
              x={cx}
              y={cz + b.d / 2 + 0.42}
              textAnchor="middle"
              fill="#f0f8fa"
              fontSize=".38"
            >
              {b.id}
            </text>
          </g>
        );
      })}
      <circle cx={camera.x} cy={camera.z} r=".18" fill="#f4f8fa" />
      <line
        x1={camera.x}
        y1={camera.z}
        x2={camera.x + Math.sin(camera.yaw) * 0.7}
        y2={camera.z + Math.cos(camera.yaw) * 0.7}
        stroke="#f4f8fa"
        strokeWidth=".07"
      />
    </svg>
  );
}

function Sparkline({ rows, label }) {
  if (rows.length < 2)
    return <p className="facility-muted">Two samples needed for a trend.</p>;
  const recent = [...rows].reverse();
  const values = recent.map((r) => Number(r.value));
  const times = recent.map((r) => Date.parse(r.ts));
  const low = Math.min(...values),
    high = Math.max(...values);
  const duration = times.at(-1) - times[0];
  const points = values
    .map(
      (v, i) =>
        `${5 + 230 * (duration ? (times[i] - times[0]) / duration : i / (values.length - 1))},${high === low ? 22 : 39 - (34 * (v - low)) / (high - low)}`,
    )
    .join(" ");
  return (
    <figure className="facility-trend-figure">
      <svg
        viewBox="0 0 240 44"
        className="facility-trend"
        role="img"
        aria-label={`${label} trend, ${rows.length} samples`}
      >
        <polyline
          points={points}
          stroke="#72dfcf"
          strokeWidth="2"
          fill="none"
        />
      </svg>
      <figcaption>
        <time>{timeLabel(recent[0])}</time>
        <time>{timeLabel(recent.at(-1))}</time>
      </figcaption>
    </figure>
  );
}

export default function FacilityView({
  assets = [],
  telemetryRows = [],
  scenarioState,
  apiOnline = null,
}) {
  const [mode, setMode] = useState("plan");
  const [selected, select] = useState(EQUIPMENT[0].id);
  const [camera, moveCamera] = useState(STOPS[0]);
  const exercise = useCoolingExercise(selected, select);
  const visibleTelemetry = exercise.rows ?? telemetryRows;
  const asset = assets.find((a) => a.id === selected);
  const metrics = useMemo(
    () =>
      (asset?.metrics ?? []).map(([key, label]) => ({
        key,
        label,
        rows: readRows(visibleTelemetry, selected, key),
      })),
    [asset, visibleTelemetry, selected],
  );
  const selectedBox = EQUIPMENT.find((b) => b.id === selected);
  const takeStep = (amount) =>
    moveCamera((p) => {
      const x = Math.min(27, Math.max(1, p.x + Math.sin(p.yaw) * amount));
      const z = Math.min(19, Math.max(1, p.z + Math.cos(p.yaw) * amount));
      return [...SPARE_SLOTS, ...EQUIPMENT].some(
        (b) =>
          x > b.x - 0.3 &&
          x < b.x + b.w + 0.3 &&
          z > b.z - 0.3 &&
          z < b.z + b.d + 0.3,
      )
        ? p
        : { ...p, x, z };
    });
  const turn = (amount) => moveCamera((p) => ({ ...p, yaw: p.yaw + amount }));
  const lookAtAsset = () => {
    const [x, z] = center(selectedBox);
    const stop = STOPS[x < 18 ? 1 : z > 11 ? 2 : 3];
    moveCamera({ ...stop, yaw: Math.atan2(x - stop.x, z - stop.z) });
    setMode("walk");
  };
  const keyAction = (event) => {
    const actions = {
      ArrowUp: () => takeStep(0.8),
      ArrowDown: () => takeStep(-0.8),
      ArrowLeft: () => turn(-0.27),
      ArrowRight: () => turn(0.27),
    };
    if (actions[event.key]) {
      event.preventDefault();
      actions[event.key]();
    }
  };
  return (
    <section className="facility-view" aria-labelledby="facility-title">
      <header className="facility-hero">
        <div>
          <div className="facility-kicker">FACILITY EXPLORER</div>
          <h2 id="facility-title">Data hall walkthrough</h2>
          <p>
            Explore the simulated equipment in a conceptual single-hall
            footprint.
          </p>
        </div>
        <div className="facility-flags">
          <span>SYNTHETIC GEOMETRY</span>
          <strong>
            {exercise.recorded
              ? "Recorded exercise · not live"
              : apiOnline == null
                ? "Connecting to API"
                : !apiOnline
                  ? "API disconnected"
                  : scenarioState?.active
                    ? scenarioState.scenario
                    : "No active scenario reported"}
          </strong>
        </div>
      </header>
      <CoolingExercise exercise={exercise} />
      <div className="facility-content">
        <div className="facility-panel">
          <div className="facility-bar">
            <div
              className="facility-toggle"
              role="group"
              aria-label="Facility layout mode"
            >
              <button
                type="button"
                aria-pressed={mode === "plan"}
                onClick={() => setMode("plan")}
              >
                Floor plan
              </button>
              <button
                type="button"
                aria-pressed={mode === "walk"}
                onClick={() => setMode("walk")}
              >
                3D walkthrough
              </button>
            </div>
            <span>8 placed assets</span>
          </div>
          <div
            className="facility-stage"
            onKeyDown={mode === "walk" ? keyAction : undefined}
            tabIndex={mode === "walk" ? 0 : undefined}
            aria-label={
              mode === "walk" ? "Use arrow keys to walk and turn" : undefined
            }
          >
            {mode === "walk" ? (
              <Walkthrough
                camera={camera}
                select={select}
                selected={selected}
              />
            ) : (
              <FloorPlan selected={selected} select={select} camera={camera} />
            )}
          </div>
          {mode === "walk" && (
            <div className="facility-nav">
              <div
                className="facility-stops"
                role="group"
                aria-label="Jump to a walkthrough location"
              >
                {STOPS.map((p) => (
                  <button
                    key={p.label}
                    type="button"
                    onClick={() => moveCamera(p)}
                  >
                    {p.label}
                  </button>
                ))}
              </div>
              <div
                className="facility-stops"
                role="group"
                aria-label="Walkthrough movement"
              >
                <button type="button" onClick={() => turn(-0.35)}>
                  Turn left
                </button>
                <button type="button" onClick={() => takeStep(0.8)}>
                  Forward
                </button>
                <button type="button" onClick={() => takeStep(-0.8)}>
                  Back
                </button>
                <button type="button" onClick={() => turn(0.35)}>
                  Turn right
                </button>
              </div>
            </div>
          )}
          <div className="facility-legend">
            <span>
              <i className="facility-dot facility-rack" />
              IT rack
            </span>
            <span>
              <i className="facility-dot facility-cool" />
              Cooling
            </span>
            <span>
              <i className="facility-dot facility-power" />
              Power
            </span>
            <span>
              <i className="facility-dot facility-spare" />
              Layout only
            </span>
          </div>
        </div>
        <aside
          className="facility-panel facility-inspector"
          aria-label="Equipment inspector"
        >
          <div className="facility-kicker">EQUIPMENT INSPECTOR</div>
          <label htmlFor="facility-asset">Select equipment</label>
          <select
            id="facility-asset"
            value={selected}
            onChange={(e) => select(e.target.value)}
          >
            {EQUIPMENT.map((b) => (
              <option key={b.id} value={b.id}>
                {assets.find((a) => a.id === b.id)?.label ?? b.id}
              </option>
            ))}
          </select>
          <p className="facility-muted">
            {roomName(selected)} · {selected}
          </p>
          {metrics.map(({ key, label, rows }) => {
            const current = rows[0],
              state = sampleState(rows, apiOnline, exercise.recorded);
            return (
              <article className="facility-signal" key={key}>
                <div>
                  <strong>{label}</strong>
                  <span
                    className={
                      state === "Recent sample"
                        ? "facility-recent"
                        : "facility-muted"
                    }
                  >
                    {state}
                  </span>
                </div>
                <p>
                  {current
                    ? Number(current.value).toLocaleString(undefined, {
                        maximumFractionDigits: 2,
                      })
                    : "—"}{" "}
                  {current?.unit ?? ""}
                </p>
                {current && (
                  <small title={current.ts}>{timeLabel(current)}</small>
                )}
                <Sparkline rows={rows} label={label} />
              </article>
            );
          })}
          <button
            type="button"
            className="facility-focus"
            onClick={lookAtAsset}
          >
            Find in walkthrough
          </button>
        </aside>
      </div>
      <p className="facility-limits">
        Concept layout only; geometry is not surveyed.{" "}
        {exercise.recorded
          ? "Readings come only from the selected recording. They are not live equipment readings."
          : "Telemetry is the API’s recent sample window, not a run replay. A sample more than 30 seconds old is marked stale."}
      </p>
    </section>
  );
}
