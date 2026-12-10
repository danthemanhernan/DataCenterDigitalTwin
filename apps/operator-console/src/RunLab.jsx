import React, { useMemo, useState } from "react";
import fault from "./fixtures/cooling-exercise.json";
import baseline from "./fixtures/cooling-baseline.json";
import { chartSegments, comparisonProblem, confirmationTick, evidence, maximum, reviewSignals, series } from "./runReview.ts";
import "./operator-workspace.css";

const reviewEvents = evidence(fault);
const compareIssue = comparisonProblem(fault, baseline);
const last = fault.frames.length - 1;
const seconds = (tick) => (tick * fault.stepMs) / 1000;
const time = (tick) => `T+${seconds(tick)}s`;
const metric = (value, unit = "") => value === null || value === undefined ? "Unavailable" : `${Number(value.toFixed(2))}${unit ? ` ${unit}` : ""}`;
const numbers = (values) => values.filter((v) => v !== null);

export function WorkspaceHeader({ view, navigate, status, recorded, onReview }) {
  const workspaceViews = [
    ["facility", "Facility Twin"],
    ["lab", "Run Lab"],
    ["console", "Live Console"],
    ["overview", "System Overview"],
    ["history", "Incident Ledger"],
    ["events", "Events"],
  ];
  return (
    <header className="m3-header">
      <div className="m3-brand">
        <div className="m3-mark" aria-hidden="true"><i /><i /><i /></div>
        <div><div className="m3-label">OPERATIONS WORKSPACE / 01</div><h1>Data Center Digital Twin</h1></div>
        <span className="m3-origin" data-state={recorded ? "recorded" : status}>
          {recorded ? "Recorded simulation" : status === "online" ? "Live simulator API" : status === "loading" ? "Connecting to API" : "API disconnected"}
        </span>
      </div>
      <nav className="m3-nav" aria-label="Console views">
        {workspaceViews.map(([id, title]) => (
          <button type="button" key={id} aria-current={view === id ? "page" : undefined} onClick={() => id === "lab" ? onReview() : navigate(id)}>{title}</button>
        ))}
      </nav>
    </header>
  );
}

function Trend({ data, reference, signal, tick }) {
  const w = 690, h = 215, l = 48, r = 16, t = 14, b = 31;
  const all = numbers(reference ? [...data, ...reference] : data);
  const threshold = signal.metric === "rack_temp_c" ? fault.warnC : null;
  if (!all.length) return <p className="m3-empty">No samples for this signal in the selected recording.</p>;
  const hi = Math.max(...all, threshold ?? -Infinity), lo = Math.min(...all, threshold ?? Infinity);
  const padding = Math.max((hi - lo) * 0.14, signal.unit === "ratio" ? 0.015 : 0.15);
  const ymax = hi + padding, ymin = lo - padding;
  const x = (i) => l + i / last * (w - l - r);
  const y = (v) => t + (ymax - v) / (ymax - ymin) * (h - t - b);
  const point = (i, v) => `${x(i)},${y(v)}`;
  return (
    <svg className="m3-chart" viewBox={`0 0 ${w} ${h}`} role="img" aria-label={`${signal.label} over ${seconds(last)} seconds. ${time(tick)}: ${metric(data[tick], signal.unit)}.`}>
      <rect x={x(fault.faultTick)} y={t} width={x(fault.restoreTick) - x(fault.faultTick)} height={h - t - b} className="m3-fault-band" />
      {[0, 1, 2, 3, 4].map(i => {
        const value = ymin + (ymax - ymin) * i / 4;
        return <g key={i}><line x1={l} x2={w-r} y1={y(value)} y2={y(value)} className="m3-gridline"/><text x={l-9} y={y(value)+4} textAnchor="end">{Number(value.toFixed(signal.unit === "ratio" ? 2 : 1))}</text></g>;
      })}
      {[0, 10, 20, 30, 40, last].map(i => <text key={i} x={x(i)} y={h-9} textAnchor="middle">{seconds(i)}s</text>)}
      {threshold !== null && <line x1={l} x2={w-r} y1={y(threshold)} y2={y(threshold)} className="m3-limit" />}
      {reference && chartSegments(reference, point).map((points, i) => <polyline key={i} className="m3-line m3-reference" points={points} />)}
      {chartSegments(data, point).map((points, i) => <polyline key={i} className="m3-line m3-observed" points={points} />)}
      <line x1={x(tick)} x2={x(tick)} y1={t} y2={h-b} className="m3-cursor" />
      {data[tick] !== null && <circle cx={x(tick)} cy={y(data[tick])} r="5" className="m3-dot" />}
    </svg>
  );
}

function Summary({ recovered }) {
  const faultRack = maximum(series(fault, reviewSignals[0]));
  const baseRack = compareIssue ? null : maximum(series(baseline, reviewSignals[0]));
  const delta = baseRack === null || faultRack === null ? null : faultRack - baseRack;
  return (
    <dl className="m3-summary" aria-label="Run summary">
      <div><dt>Rack A01 peak inlet</dt><dd>{metric(faultRack, "°C")}</dd><small>{delta === null ? "Baseline unavailable" : `${delta >= 0 ? "+" : ""}${metric(delta, "°C")} vs baseline peak`}</small></div>
      <div><dt>Recovery confirmed</dt><dd>{recovered === null ? "Not observed" : metric(seconds(recovered - fault.restoreTick), "s")}</dd><small>After restore · three passing samples</small></div>
      <div><dt>Peak facility PUE</dt><dd>{metric(maximum(series(fault, reviewSignals[7])))}</dd><small>Model estimate · not a metered value</small></div>
      <div><dt>Alarm occurrences</dt><dd>Not recorded</dd><small>Threshold cues are not journal entries</small></div>
    </dl>
  );
}

export default function RunLab({ x, selected, select, index, setIndex, onOpenAsset, onGuide, onSaved }) {
  const [overlay, setOverlay] = useState(true);
  const tick = x.phase === "replay" ? x.tick : 0;
  const assetSignal = reviewSignals.findIndex(({asset}) => selected === asset);
  const signalIndex = index !== null && reviewSignals[index].asset === selected ? index : (assetSignal < 0 ? 0 : assetSignal);
  const signal = reviewSignals[signalIndex];
  const data = useMemo(() => series(fault, signal), [signal]);
  const ref = useMemo(() => series(baseline, signal), [signal]);
  const recovered = confirmationTick(fault);
  const activeEvent = reviewEvents.findLast((e) => e.tick <= tick);
  const reference = !compareIssue && overlay ? ref : null;
  function jump(event) {
    x.seek(event.tick);
    if (event.asset) select(event.asset);
    if (event.signal !== undefined) setIndex(event.signal);
  }
  return (
    <main className="m3-lab" aria-labelledby="m3-title">
      <section className="m3-intro">
        <div><p className="m3-label">RUN LAB / REFERENCE RECORDING</p>
          <h2 id="m3-title">Cooling degradation</h2>
          <p>Follow the fault from rising rack inlet temperature to warmer supply air, then verify recovery against the same-seed baseline.</p>
        </div>
        <div className="m3-intro-actions">
          <button className="m3-primary" type="button" onClick={onGuide}>Start guided exercise</button>
          <button type="button" onClick={onSaved}>Browse saved runs</button>
          <span>Read-only · Go simulator · Seed {fault.seed}</span>
        </div>
      </section>

      <Summary recovered={recovered} />
      <section className="m3-card m3-transport" aria-label="Recorded replay controls">
        <div className="m3-position">
          <div><p className="m3-label">PLAYHEAD</p><strong>{time(tick)}</strong> <span>/ {seconds(last)}s</span></div>
          <span className="m3-phase">{activeEvent?.title}</span>
        </div>
        <div className="m3-controls">
          <button type="button" className="m3-primary" onClick={x.toggle}>{x.playing ? "Pause" : tick === last ? "Replay from start" : "Play"}</button>
          <button type="button" disabled={!tick} aria-label="Previous sample" onClick={() => x.seek(tick - 1)}>−1</button>
          <button type="button" disabled={tick === last} aria-label="Next sample" onClick={() => x.seek(tick + 1)}>+1</button>
          <input type="range" min="0" max={last} value={tick} aria-label="Recorded time" aria-valuetext={time(tick)} onChange={(e) => x.seek(Number(e.target.value))}/>
          <label className="m3-speed">Speed <select value={x.speed} onChange={(e) => x.setSpeed(Number(e.target.value))}><option value="1">1×</option><option value="2">2×</option><option value="4">4×</option></select></label>
        </div>
      </section>

      <div className="m3-evidence-grid">
        <section className="m3-card m3-trends" aria-labelledby="m3-trend-title">
          <div className="m3-section-heading"><div><p className="m3-label">SIGNAL EVIDENCE</p><h3 id="m3-trend-title">Telemetry trend</h3></div>
            <label className="m3-signal-picker"><span className="m3-label">SIGNAL</span>
              <select value={signalIndex} onChange={(e) => {
                const next = Number(e.target.value);
                setIndex(next);
                select(reviewSignals[next].asset);
              }}>
                {reviewSignals.map((s, i) => <option key={s.label} value={i}>{s.label}</option>)}
              </select>
            </label>
          </div>
          <div className="m3-readout">
            <div><span>At {time(tick)}</span><strong>{metric(data[tick], signal.unit)}</strong></div>
            {reference && <div><span>Baseline at same tick</span><strong>{metric(ref[tick], signal.unit)}</strong></div>}
            <label className="m3-overlay"><input type="checkbox" checked={overlay && !compareIssue} disabled={!!compareIssue} onChange={(e) => setOverlay(e.target.checked)}/> Compare baseline</label>
          </div>
          {compareIssue && <p className="m3-empty">{compareIssue}</p>}
          <Trend data={data} reference={reference} signal={signal} tick={tick} />
          <div className="m3-legend"><span><i />Fault run</span>{reference && <span><i className="baseline" />No-fault baseline</span>}<span><i className="interval" />Cooling degraded</span>{signal.metric === "rack_temp_c" && <span><i className="limit" />{fault.warnC} °C warning</span>}</div>
          <div className="m3-chart-footer">
            <span>{signal.asset} / {signal.metric}</span>
            {!["facility", "chilled-water-loop"].includes(signal.asset) && <button type="button" onClick={() => onOpenAsset(signal.asset)}>Inspect in Facility Twin ↗</button>}
          </div>
        </section>
        <section className="m3-card m3-timeline" aria-labelledby="m3-timeline-title">
          <div className="m3-section-heading"><div><p className="m3-label">RUN TIMELINE</p><h3 id="m3-timeline-title">What happened</h3></div></div>
          <ol>
            {reviewEvents.map(event => <li key={event.title}>
              <button type="button" data-tone={event.tone} aria-current={event.title === activeEvent?.title ? "step" : undefined} onClick={() => jump(event)}>
                <time>{time(event.tick)}</time><span><strong>{event.title}</strong><small>{event.detail}</small></span>
              </button></li>)}
          </ol>
          <p>These are simulator markers and computed evidence. Live alarms and acknowledgment history are separate.</p>
        </section>
      </div>

      <details className="m3-card m3-provenance">
        <summary>Inspect captured samples at {time(tick)}</summary>
        <div className="m3-sample-scroll" tabIndex={0} role="region" aria-label="Captured samples">
          <table>
            <thead><tr><th scope="col">Signal</th><th scope="col">Fault run</th><th scope="col">Same-seed baseline</th></tr></thead>
            <tbody>{fault.signals.map(([asset, tag, unit], i) => (
              <tr key={`${asset}/${tag}`}><th scope="row">{asset}<small>{tag}</small></th>
                <td>{metric(fault.frames[tick]?.[i], unit === "C" ? "°C" : unit)}</td>
                <td>{compareIssue ? "Unavailable" : metric(baseline.frames[tick]?.[i], unit === "C" ? "°C" : unit)}</td>
              </tr>
            ))}</tbody>
          </table>
        </div>
      </details>
      <details className="m3-card m3-provenance">
        <summary>Capture provenance and limits</summary>
        <dl>
          <div><dt>Source</dt><dd>Checked-in Go CLI replay; no API or field device required.</dd></div>
          <div><dt>Trace IDs</dt><dd>{fault.traceId} (fault) / {baseline.traceId} (baseline)</dd></div>
          <div><dt>Model and cadence</dt><dd>{fault.modelVersion} · {fault.frames.length} frames · {fault.signals.length} signals · {fault.stepMs} ms</dd></div>
          <div><dt>Recovery criterion</dt><dd>Rack A01 inlet below {fault.warnC} °C and HVAC 1 supply below {fault.supplyWarnC} °C for three consecutive samples, beginning no earlier than restore. This is not a physical recovery-time estimate.</dd></div>
          <div><dt>Time alignment</dt><dd>Seed, model, start, cadence, and signal catalogue must match. Recorded origin: {fault.sourceStart}.</dd></div>
        </dl>
      </details>
    </main>
  );
}
