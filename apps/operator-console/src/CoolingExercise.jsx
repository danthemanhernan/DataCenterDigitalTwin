import React, { useEffect, useMemo, useState } from "react";
import trace from "./fixtures/cooling-exercise.json";
import {
  FAULTED_HVAC,
  HOT_RACK,
  PEER_RACK,
  STANDBY_HVAC,
  reading,
  recordedRows,
  recordedTime,
  recoveryEvidence,
  replayMarker,
} from "./coolingExercise.js";
import "./cooling-exercise.css";

const last = trace.frames.length - 1;
const recovery = recoveryEvidence(trace);
const markers = [
  ["Start", 0],
  ["Fault", trace.faultTick],
  ["Review", trace.reviewTick],
  ["Restore", trace.restoreTick],
];
const wait = trace.stepMs;

export function useCoolingExercise(selected, select, canPlay = true) {
  const [phase, setPhase] = useState("ready");
  const [tick, setTick] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState(1);
  const [feedback, setFeedback] = useState("");
  const recorded = phase !== "ready";
  const atEnd = tick === last;
  useEffect(() => {
    if (phase !== "replay" || !playing || atEnd || !canPlay) return;
    const timer = window.setInterval(
      () => setTick((t) => Math.min(last, t + 1)),
      wait / speed,
    );
    return () => window.clearInterval(timer);
  }, [phase, playing, atEnd, canPlay, speed]);
  const rows = useMemo(
    () => (recorded ? recordedRows(trace, tick) : null),
    [recorded, tick],
  );
  const start = () => {
    setPhase("locate");
    setTick(trace.reviewTick);
    setPlaying(false);
    select(PEER_RACK);
    setFeedback("");
  };
  const confirmRack = () => {
    if (selected !== HOT_RACK) {
      setFeedback(
        "That selection is not the hottest rack. Compare the two inlet readings and select again.",
      );
      return;
    }
    setFeedback("");
    setPhase("diagnose");
  };
  const confirmHvac = () => {
    if (selected !== FAULTED_HVAC) {
      setFeedback(
        "Check both HVAC units. Select the one delivering the warmer supply air.",
      );
      return;
    }
    setPhase("restore");
    setFeedback("");
  };
  const restore = () => {
    setTick(trace.restoreTick + 3);
    setPhase("verify");
    select(HOT_RACK);
  };
  const replay = () => {
    setTick(0);
    setPlaying(false);
    setPhase("replay");
  };
  const seek = (value) => {
    setPlaying(false);
    setTick(Math.min(last, Math.max(0, value)));
  };
  const toggle = () => {
    if (atEnd) {
      setTick(0);
      setPlaying(true);
    } else {
      setPlaying((p) => !p);
    }
  };
  const exit = () => {
    setPlaying(false);
    setFeedback("");
    setPhase("ready");
  };
  return {
    phase,
    recorded,
    rows,
    tick,
    playing: playing && !atEnd,
    pause: () => setPlaying(false),
    replay,
    speed,
    setSpeed,
    feedback,
    start,
    confirmRack,
    confirmHvac,
    restore,
    seek,
    toggle,
    exit,
  };
}

function Value({ asset, metric, tick, unit }) {
  return (
    <strong>
      {reading(trace, tick, asset, metric)} {unit}
    </strong>
  );
}

export default function CoolingExercise({ exercise: x, onOpenReview }) {
  return (
    <section className="cool-exercise" aria-label="Cooling fault exercise">
      <div className="cool-exercise-top">
        <div>
          <div className="facility-kicker">
            OPERATOR EXERCISE · RECORDED RUN
          </div>
          <h3>Find the hot rack</h3>
          <p>
            {x.recorded
              ? "Read-only playback of Go simulator data. Your choices do not change the running stack."
              : "Find the warmer rack, check its cooling source, verify restoration, then replay the evidence."}
          </p>
        </div>
        {x.recorded ? (
          <button type="button" onClick={x.exit}>
            Back to live view
          </button>
        ) : (
          <button type="button" className="cool-primary" onClick={x.start}>
            Start cooling exercise
          </button>
        )}
      </div>
      {x.recorded && (
        <div className="cool-exercise-position">
          <strong>
            {recordedTime(x.tick)} · {replayMarker(trace, x.tick)}
          </strong>
          <span>
            Trace {trace.traceId} · seed {trace.seed}
          </span>
        </div>
      )}
      {x.phase === "locate" && (
        <div className="cool-exercise-step">
          <h4>1 · Locate the hotter rack</h4>
          <p>
            Compare the inlet readings. Select the hotter rack on the map or in
            the equipment inspector.
          </p>
          <div className="cool-readings">
            <span>
              Rack A01{" "}
              <Value
                asset={HOT_RACK}
                metric="rack_temp_c"
                tick={x.tick}
                unit="°C"
              />
            </span>
            <span>
              Rack B02{" "}
              <Value
                asset={PEER_RACK}
                metric="rack_temp_c"
                tick={x.tick}
                unit="°C"
              />
            </span>
          </div>
          <p>
            Rack warning: {trace.warnC} °C. Rack critical: {trace.critC} °C.
            These are threshold cues, not an alarm journal.
          </p>
          <button type="button" onClick={x.confirmRack}>
            Confirm selected rack
          </button>
        </div>
      )}
      {x.phase === "diagnose" && (
        <div className="cool-exercise-step">
          <h4>2 · Diagnose the cooling side</h4>
          <p>
            Compare the supply temperatures of both HVAC units. Check the warmer
            unit’s fan and return air in the inspector. Rack power is supporting
            evidence, not the fault signal.
          </p>
          <div className="cool-readings">
            <span>
              HVAC 1 supply{" "}
              <Value
                asset={FAULTED_HVAC}
                metric="hvac_supply_temp_c"
                tick={x.tick}
                unit="°C"
              />
            </span>
            <span>
              HVAC 2 supply{" "}
              <Value
                asset={STANDBY_HVAC}
                metric="hvac_supply_temp_c"
                tick={x.tick}
                unit="°C"
              />
            </span>
          </div>
          <button type="button" onClick={x.confirmHvac}>
            Confirm selected HVAC unit
          </button>
        </div>
      )}
      {x.phase === "restore" && (
        <div className="cool-exercise-step">
          <h4>3 · Restore cooling</h4>
          <p>
            HVAC 1 supply reached{" "}
            {reading(trace, x.tick, FAULTED_HVAC, "hvac_supply_temp_c")} °C
            despite the fan reaching{" "}
            {reading(trace, x.tick, FAULTED_HVAC, "hvac_fan_speed_pct")}%.
            Advance across the scheduled restore to inspect the outcome.
          </p>
          <button type="button" onClick={x.restore}>
            Show recorded restoration
          </button>
        </div>
      )}
      {x.phase === "verify" && (
        <div className="cool-exercise-step">
          <h4>4 · Verify recovery</h4>
          <p>
            {recovery.passed
              ? "Recovery check passed."
              : "Recovery check failed."}{" "}
            For three consecutive recorded samples, the rack inlet must be below{" "}
            {trace.warnC} °C and HVAC 1 supply below {trace.supplyWarnC} °C.
          </p>
          <div className="cool-readings">
            {recovery.samples.map(({ tick, rack, supply }) => (
              <span key={tick}>
                {recordedTime(tick)}{" "}
                <strong>
                  {rack} °C rack · {supply} °C supply
                </strong>
              </span>
            ))}
          </div>
          <p>
            The current model returns to normal values immediately. This does
            not validate physical recovery time.
          </p>
          <button type="button" onClick={onOpenReview}>
            Replay this run
          </button>
        </div>
      )}
      {x.phase === "replay" && (
        <div className="cool-exercise-step">
          <h4>5 · Replay the same trace</h4>
          <label htmlFor="cool-exercise-seek">
            Replay time ({recordedTime(x.tick)})
          </label>
          <input
            id="cool-exercise-seek"
            type="range"
            min="0"
            max={last}
            step="1"
            value={x.tick}
            aria-valuetext={recordedTime(x.tick)}
            onChange={(e) => x.seek(Number(e.target.value))}
          />
          <div className="cool-exercise-actions">
            <button type="button" onClick={x.toggle}>
              {x.playing ? "Pause replay" : "Play replay"}
            </button>
            {markers.map(([label, tick]) => (
              <button key={label} type="button" onClick={() => x.seek(tick)}>
                {label}
              </button>
            ))}
          </div>
          <p>
            Scrub back to the warning, switch between the rack and HVAC, and
            compare the same process timestamps. Playback does not publish data
            or modify a live alarm.
          </p>
        </div>
      )}
      {x.feedback && (
        <p className="cool-feedback" role="status">
          {x.feedback}
        </p>
      )}
    </section>
  );
}
