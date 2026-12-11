import React, { useEffect, useMemo, useState } from "react";
import { chartSegments } from "./runReview.ts";

const pageSize = 300;
const showTime = (value) => new Date(value).toLocaleString(undefined, { timeZone: "UTC" }) + " UTC";
const fmt = (n) => n === null || n === undefined ? "Unavailable" : new Intl.NumberFormat(undefined, {maximumFractionDigits:3}).format(n);

function useRequest(readJson, path, attempt) {
  const key = `${path ?? ""}:${attempt}`;
  const [result, setResult] = useState({});
  useEffect(() => {
    if (!path) return;
    const ctrl = new AbortController();
    readJson(path, { signal: ctrl.signal })
      .then(data => { if (!ctrl.signal.aborted) setResult({ key, data }); })
      .catch(error => { if (!ctrl.signal.aborted) setResult({ key, error }); });
    return () => ctrl.abort();
  }, [path, attempt, readJson, key]);
  return result.key === key ? result : {};
}

function SavedTrend({ values, pointer, label }) {
  const good = values.filter(v => v !== null);
  if (!good.length) return <p className="m3-empty">No good-quality readings for this signal in the selected window.</p>;
  const high = Math.max(...good);
  const low = Math.min(...good);
  const pad = Math.max((high - low) / 10, Math.abs(high) * .01, .01);
  const x = (i) => 54 + (i / Math.max(1, values.length - 1)) * 523;
  const y = (n) => 17 + (high + pad - n) / (high - low + 2 * pad) * 124;
  return <svg className="m3-chart" viewBox="0 0 600 156" role="img" aria-label={`${label} from recorded frames. Current: ${fmt(values[pointer])}.`}>
    {[low, (high + low) / 2, high].map((value, i) => <g key={i}>
      <text x="45" y={y(value) + 4} textAnchor="end">{fmt(value)}</text>
      <line x1="54" x2="578" y1={y(value)} y2={y(value)} className="m3-gridline"/>
    </g>)}
    {chartSegments(values, (i,v) => `${x(i)},${y(v)}`).map((points,i) => <polyline key={i} className="m3-line m3-observed" points={points}/>)}
    <line x1={x(pointer)} x2={x(pointer)} y1="11" y2="145" className="m3-cursor"/>
    {values[pointer] !== null && <circle cx={x(pointer)} cy={y(values[pointer])} r="5" className="m3-dot"/>}
  </svg>;
}

function Window({ payload, next, previous }) {
  const [position, setPosition] = useState(0);
  const [signal, setSignal] = useState(0);
  const [playing, setPlaying] = useState(false);
  const size = payload.frames.length;
  const stop = size - 1;
  const atEnd = position >= stop;
  const row = payload.frames[position];
  const point = payload.signals[signal];
  const series = useMemo(() => payload.frames.map(frame => frame.quality[signal] === "good" ? frame.values[signal] : null), [payload, signal]);
  useEffect(() => {
    if (!playing || atEnd) return;
    const timer = window.setInterval(() => setPosition(i => Math.min(i + 1, stop)), Math.max(40, payload.run.step_ns / 1_000_000));
    return () => window.clearInterval(timer);
  }, [playing, atEnd, stop, payload.run.step_ns]);
  return (
    <>
      <section className="m3-card m3-transport" aria-label="Saved run controls">
        <div className="m3-position"><div><p className="m3-label">CAPTURED FRAME</p><strong>{row ? `#${row.tick}` : "No frames"}</strong></div>
          {row && <time className="m3-phase" dateTime={row.ts} title={row.ts}>{row.ts}</time>}</div>
        {row && <div className="m3-controls">
          <button className="m3-primary" disabled={stop <= 0} type="button" onClick={() => {
            if (atEnd) {setPosition(0); setPlaying(true);} else setPlaying(value => !value);
          }}>{playing && !atEnd ? "Pause" : "Play window"}</button>
          <button aria-label="Previous saved frame" type="button" disabled={!position} onClick={() => {setPlaying(false);setPosition(position - 1);}}>−1</button>
          <button aria-label="Next saved frame" type="button" disabled={atEnd} onClick={() => {setPlaying(false);setPosition(position + 1);}}>+1</button>
          <input type="range" aria-label="Saved run tick" aria-valuetext={`Frame ${row.tick}`} min={0} max={stop} disabled={stop <= 0} value={position} onChange={event => {setPlaying(false);setPosition(Number(event.target.value));}}/>
        </div>}
        <div className="m3-window-links">
          <button type="button" onClick={previous} disabled={!payload.start_tick}>Previous window</button>
          <button type="button" onClick={next} disabled={!payload.has_more}>Next window</button>
          {payload.preview_capped && <span>Preview limit reached. The original recording is unchanged.</span>}
        </div>
      </section>
      {row && point && <section className="m3-card" aria-labelledby="archive-trend-title">
        <div className="m3-section-heading">
          <div><p className="m3-label">SAMPLE EVIDENCE</p><h3 id="archive-trend-title">Recorded telemetry</h3></div>
          <label className="m3-signal-picker"><span className="m3-label">SIGNAL</span>
            <select value={signal} onChange={e => setSignal(Number(e.target.value))}>
              {payload.signals.map(([asset,metric],i) => <option key={`${asset}/${metric}`} value={i}>{asset} / {metric}</option>)}
            </select>
          </label>
        </div>
        <div className="m3-readout"><div><span>Frame #{row.tick} · quality: {row.quality[signal]}</span><strong>{fmt(series[position])} {series[position] !== null && (point[2] === "C" ? "°C" : point[2])}</strong></div></div>
        <SavedTrend values={series} pointer={position} label={`${point[0]} ${point[1]}`}/>
        <p className="m3-empty">This view reads the Go recorder, not post-ingest analytics or the alarm journal. An unavailable sample is a gap, not zero.</p>
      </section>}
    </>
  );
}

export default function SavedRuns({ readJson, onReference }) {
  const [attempt, retry] = useState(0);
  const [selection, select] = useState("");
  const [first, setFirst] = useState(0);
  const listing = useRequest(readJson, "/simulator/runs", attempt);
  const run = listing.data?.runs?.find(row => row.run_id === selection);
  const windowResult = useRequest(readJson, run ? `/simulator/runs/${encodeURIComponent(selection)}?start_tick=${first}&limit=${pageSize}` : null, attempt);
  return (
    <main className="m3-lab" aria-labelledby="saved-run-title">
      <section className="m3-intro">
        <div><p className="m3-label">RUN LAB / SAVED RUNS</p><h2 id="saved-run-title">Saved simulator runs</h2><p>Reopen finalized Go recordings from this stack. Inspect their actual source timestamps, units and sample quality.</p></div>
        <div className="m3-intro-actions"><button type="button" onClick={onReference}>Back to reference exercise</button></div>
      </section>
      <section className="m3-card m3-archive-source" aria-label="Run selection">
        {listing.error ? <p role="alert">Saved runs unavailable. Check the local API and archive settings.</p>
          : !listing.data ? <p role="status">Loading finalized runs…</p>
          : !listing.data.enabled ? <p>The archive is off. Start the local Compose stack with the run archive override to enable read-only access.</p>
          : listing.data.runs.length === 0 ? <p>No finalized runs yet. An active Go run appears after the simulator stops cleanly or completes its configured ticks.</p> :
            <label className="m3-signal-picker"><span className="m3-label">FINALIZED GO RUN</span>
              <select value={selection} onChange={(e) => {select(e.target.value);setFirst(0);}}>
                <option value="">Choose a run…</option>
                {listing.data.runs.map(r => <option key={r.run_id} value={r.run_id}>{showTime(r.ended_at)} · seed {r.seed} · {r.run_id.slice(0,8)}</option>)}
              </select>
            </label>}
        <button type="button" onClick={() => retry(n => n + 1)}>Refresh saved runs</button>
      </section>
      {run && <section className="m3-card m3-archive-meta" aria-label="Run provenance"><div><b>Run ID</b><span>{run.run_id}</span></div><div><b>Model / seed</b><span>{run.model_version} / {run.seed}</span></div><div><b>Source start</b><span>{run.source_start}</span></div><div><b>Ended</b><span>{run.reason} · {showTime(run.ended_at)}</span></div></section>}
      {run && (windowResult.error ? <p role="alert">This recording window could not be loaded.</p> :
        !windowResult.data ? <p role="status">Loading run samples…</p> :
        <Window key={`${selection}:${first}:${attempt}`} payload={windowResult.data} next={() => setFirst(first + pageSize)} previous={() => setFirst(Math.max(0, first - pageSize))}/>)}
    </main>
  );
}
