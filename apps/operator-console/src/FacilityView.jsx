import React, { Fragment, useEffect, useMemo, useRef, useState } from "react";
import "./facility-view.css";
import CoolingExercise from "./CoolingExercise.jsx";
import { recordedTime } from "./coolingExercise.js";

import {
  WORLD,
  ROOMS,
  EQUIPMENT,
  STOPS,
  ALL_EQUIPMENT,
  LAYOUT_RACKS,
  stepCamera,
  turnCamera,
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
  const solids = [...WALLS, ...ALL_EQUIPMENT]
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
        label: b.label,
        key: `face-${i}-${j}`,
        side: j,
        grilles: (b.kind === "rack" || b.kind === "spare")
          && (b.x < 8 ? j === 3 : j === 5)
          ? [0.52, 0.94, 1.36, 1.78].map((y) => {
            const faceX = b.x < 8 ? b.x + b.w : b.x;
            const a = b.z + 0.14, d = b.z + b.d - 0.14;
            return project([[faceX,y,a],[faceX,y,d],[faceX,y+0.07,d],[faceX,y+0.07,a]], camera);
          }).filter(Boolean)
          : [],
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
        <Fragment key={f.key}>
          <polygon
            points={f.points}
            fill={COLORS[f.kind]}
            fillOpacity={f.side === 1 ? 0.98 : 0.91}
            stroke={f.id === selected ? "#fff1b7" : "#172a35"}
            strokeWidth={f.id === selected ? 3 : 1.2}
            onClick={f.id ? () => select(f.id) : undefined}
            data-facility-asset={f.id}
          >
            {f.id && <title>{f.label ? `${f.label} · no telemetry` : f.id}</title>}
          </polygon>
          {f.grilles.map(({ points }, i) => <polygon key={i} points={points} fill="#132530" opacity=".65" pointerEvents="none" />)}
        </Fragment>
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
      {ALL_EQUIPMENT.map((b) => {
        const [cx, cz] = center(b);
        return (
          <g
            key={b.id}
            role="button"
            tabIndex={0}
            aria-label={`Select ${b.label ?? b.id}`}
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
              strokeDasharray={b.kind === "spare" ? ".14 .11" : undefined}
            />
            {b.kind !== "spare" && <text
              x={cx}
              y={cz + b.d / 2 + 0.42}
              textAnchor="middle"
              fill="#f0f8fa"
              fontSize=".38"
            >
              {b.id}
            </text>}
            {b.kind === "spare" && <title>{b.label} · no telemetry</title>}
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
  selected,
  select,
  exercise,
  onOpenReview,
}) {
  const [mode, setMode] = useState("plan");
  const [camera, moveCamera] = useState(STOPS[0]);
  const [dragging, setDragging] = useState(false);
  const stage = useRef(null);
  const gesture = useRef(null);
  const ignoreClick = useRef(false);
  useEffect(() => {
    if (mode === "walk") stage.current?.focus({ preventScroll: true });
    else {
      gesture.current = null;
      ignoreClick.current = false;
      setDragging(false);
    }
  }, [mode]);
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
  const selectedBox = ALL_EQUIPMENT.find((b) => b.id === selected);
  const takeStep = (forward, strafe = 0) => moveCamera((p) => stepCamera(p, forward, strafe));
  const turn = (amount) => moveCamera((p) => turnCamera(p, amount));
  const lookAtAsset = () => {
    if (!selectedBox) return;
    const [x, z] = center(selectedBox);
    const stop = STOPS[x < 18 ? 1 : z > 11 ? 2 : 3];
    // Align with the selected rack bay, keeping the camera in the open aisle.
    const position = x < 18 ? { ...stop, z } : stop;
    moveCamera({ ...position, yaw: Math.atan2(x - position.x, z - position.z) });
    setMode("walk");
    stage.current?.focus({ preventScroll: true });
  };
  const keyAction = (event) => {
    if (event.metaKey || event.ctrlKey || event.altKey ||
        !["ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight"].includes(event.key)) return;
    event.preventDefault();
    if (event.key === "ArrowUp") takeStep(0.7);
    else if (event.key === "ArrowDown") takeStep(-0.7);
    else {
      const direction = event.key === "ArrowLeft" ? -1 : 1;
      if (event.shiftKey) turn(direction * 0.27);
      else takeStep(0, direction * 0.7);
    }
  };
  const pointerDown = (event) => {
    if (!event.isPrimary || event.button !== 0) return;
    ignoreClick.current = false;
    event.currentTarget.focus({ preventScroll: true });
    gesture.current = { id: event.pointerId, x: event.clientX, moved: false };
  };
  const pointerMove = (event) => {
    const drag = gesture.current;
    if (!drag || event.pointerId !== drag.id) return;
    if (event.buttons === 0) { endDrag(event); return; }
    const dx = event.clientX - drag.x;
    if (!drag.moved) {
      if (Math.abs(dx) < 5) return;
      drag.moved = true;
      ignoreClick.current = true;
      event.currentTarget.setPointerCapture(event.pointerId);
      setDragging(true);
    }
    drag.x = event.clientX;
    turn(dx * 0.007);
  };
  const endDrag = (event) => {
    if (gesture.current?.id !== event.pointerId) return;
    gesture.current = null;
    setDragging(false);
  };
  const useWalkControl = (event, action) => {
    action();
    if (event.detail > 0) stage.current?.focus({ preventScroll: true });
  };
  const stageEvents = mode === "walk" ? {
    onKeyDown: keyAction,
    onPointerDown: pointerDown,
    onPointerMove: pointerMove,
    onPointerUp: endDrag,
    onPointerCancel: endDrag,
    onLostPointerCapture: endDrag,
    onPointerLeave: (e) => { if (!gesture.current?.moved) endDrag(e); },
    onClickCapture: (e) => {
      if (ignoreClick.current && e.detail !== 0) {
        e.stopPropagation();
        ignoreClick.current = false;
      }
    },
  } : {};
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
      <CoolingExercise exercise={exercise} onOpenReview={onOpenReview} />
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
            <span>{ALL_EQUIPMENT.filter(({ kind }) => kind === "rack" || kind === "spare").length} racks · 2 with simulated telemetry</span>
          </div>
          {mode === "walk" && (
            <p id="facility-walk-help" className="facility-walk-help">
              Drag left or right to look around. Arrow keys move; Shift + ←/→ turns. Click a cabinet to inspect it.
            </p>
          )}
          <div
            className={`facility-stage${mode === "walk" ? " facility-stage-walk" : ""}${dragging ? " is-dragging" : ""}`}
            ref={stage}
            role={mode === "walk" ? "region" : undefined}
            tabIndex={mode === "walk" ? 0 : undefined}
            aria-label={mode === "walk" ? "Walkthrough controls" : undefined}
            aria-describedby={mode === "walk" ? "facility-walk-help" : undefined}
            {...stageEvents}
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
                    onClick={(event) => useWalkControl(event, () => moveCamera(p))}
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
                <button type="button" onClick={(event) => useWalkControl(event, () => turn(-0.35))}>
                  Turn left
                </button>
                <button type="button" onClick={(event) => useWalkControl(event, () => takeStep(0.8))}>
                  Forward
                </button>
                <button type="button" onClick={(event) => useWalkControl(event, () => takeStep(-0.8))}>
                  Back
                </button>
                <button type="button" onClick={(event) => useWalkControl(event, () => turn(0.35))}>
                  Turn right
                </button>
                <button type="button" onClick={(event) => useWalkControl(event, () => takeStep(0, -0.7))}>Move left</button>
                <button type="button" onClick={(event) => useWalkControl(event, () => takeStep(0, 0.7))}>Move right</button>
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
              Layout-only cabinet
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
            <optgroup label="Simulated equipment">
              {EQUIPMENT.map((b) => (
                <option key={b.id} value={b.id}>
                  {assets.find((a) => a.id === b.id)?.label ?? b.id}
                </option>
              ))}
            </optgroup>
            <optgroup label="Layout-only cabinets">
              {LAYOUT_RACKS.map((b) => <option key={b.id} value={b.id}>{b.label}</option>)}
            </optgroup>
          </select>
          <p className="facility-muted">
            {selectedBox?.kind === "spare" ? `Data hall · ${selectedBox.label}` : `${roomName(selected)} · ${selected}`}
          </p>
          {selectedBox?.kind === "spare" && (
            <p className="facility-layout-note">Layout only. This cabinet has no simulator tags, readings, or alarms.</p>
          )}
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
