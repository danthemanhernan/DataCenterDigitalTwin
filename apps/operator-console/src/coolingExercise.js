export const HOT_RACK = "rack-a01";
export const PEER_RACK = "rack-b02";
export const FAULTED_HVAC = "hvac-1";
export const STANDBY_HVAC = "hvac-2";

export function recordedRows(trace, tick) {
  const end = Math.min(trace.frames.length - 1, Math.max(0, Math.trunc(tick)));
  const start = Math.max(0, end - 12);
  return trace.frames.slice(start, end + 1).flatMap((values, frame) => {
    const elapsedSeconds = ((start + frame) * trace.stepMs) / 1000;
    const ts = new Date(
      Date.parse(trace.sourceStart) + elapsedSeconds * 1000,
    ).toISOString();
    return trace.signals.map(([asset_id, metric, unit], index) => ({
      asset_id,
      metric,
      unit: unit === "C" ? "°C" : unit,
      value: values[index],
      ts,
      elapsedSeconds,
    }));
  });
}

export function reading(trace, tick, asset, metric) {
  const index = trace.signals.findIndex(
    ([id, key]) => asset === id && metric === key,
  );
  return trace.frames[tick]?.[index] ?? null;
}

export function recoveryEvidence(trace) {
  const result = Array.from({ length: 3 }, (_, i) => {
    const tick = trace.restoreTick + i;
    const rack = reading(trace, tick, HOT_RACK, "rack_temp_c");
    const supply = reading(trace, tick, FAULTED_HVAC, "hvac_supply_temp_c");
    return { tick, rack, supply };
  });
  return {
    samples: result,
    passed: result.every(
      ({ rack, supply }) =>
        Number.isFinite(rack) &&
        Number.isFinite(supply) &&
        rack < trace.warnC &&
        supply < trace.supplyWarnC,
    ),
  };
}

export function recordedTime(seconds) {
  return `T+${seconds}s`;
}

export function replayMarker(trace, tick) {
  if (tick >= trace.restoreTick) return "After recorded restore";
  if (tick >= trace.faultTick) return "Cooling degradation";
  return "Baseline";
}
