export const reviewSignals = [
  { asset: "rack-a01", metric: "rack_temp_c", label: "Rack A01 inlet", unit: "°C" },
  { asset: "rack-b02", metric: "rack_temp_c", label: "Rack B02 inlet", unit: "°C" },
  { asset: "hvac-1", metric: "hvac_supply_temp_c", label: "HVAC 1 supply", unit: "°C" },
  { asset: "hvac-2", metric: "hvac_supply_temp_c", label: "HVAC 2 supply", unit: "°C" },
  { asset: "hvac-1", metric: "hvac_fan_speed_pct", label: "HVAC 1 fan speed", unit: "%" },
  { asset: "rack-a01", metric: "rack_kw", label: "Rack A01 electrical load", unit: "kW" },
  { asset: "chilled-water-loop", metric: "cooling_power_kw", label: "Cooling power", unit: "kW" },
  { asset: "facility", metric: "pue", label: "Facility PUE", unit: "ratio" },
] as const;

export type Signal = (typeof reviewSignals)[number];
type Marker = { tick: number; title: string; detail: string; asset?: string; signal?: number; tone: "neutral" | "fault" | "recovery" };

export interface RecordedRun {
  schema: number;
  seed: number;
  sourceStart: string;
  modelVersion: string;
  traceId: string;
  stepMs: number;
  faultTick: number | null;
  restoreTick: number | null;
  reviewTick: number | null;
  warnC: number;
  critC: number;
  supplyWarnC: number;
  frames: readonly (readonly (number | null)[])[];
  signals: readonly (readonly string[])[];
}

export function series(run: RecordedRun, signal: Signal) {
  const index = run.signals.findIndex(([asset, metric]) => asset === signal.asset && metric === signal.metric);
  const samples = run.frames.map((row) => {
    const value = row[index];
    return typeof value === "number" && Number.isFinite(value) ? value : null;
  });
  return samples;
}

export function comparisonProblem(fault: RecordedRun, baseline: RecordedRun): string | null {
  if (fault.modelVersion !== baseline.modelVersion || fault.seed !== baseline.seed) return "Seed or model version differs.";
  if (fault.schema !== baseline.schema || fault.sourceStart !== baseline.sourceStart
    || fault.stepMs !== baseline.stepMs || fault.frames.length !== baseline.frames.length) return "Capture windows do not align.";
  if (baseline.faultTick !== null || baseline.restoreTick !== null) return "The reference contains a fault schedule.";
  if (JSON.stringify(fault.signals) !== JSON.stringify(baseline.signals)) return "Signal identities, order or units differ.";
  return null;
}

export function maximum(samples: Array<number | null>) {
  return samples.reduce<number | null>((best, value) => value === null ? best : best === null ? value : Math.max(best, value), null);
}

export function confirmationTick(run: RecordedRun): number | null {
  if (run.restoreTick === null) return null;
  const rack = series(run, reviewSignals[0]);
  const hvac = series(run, reviewSignals[2]);
  let consecutive = 0;
  for (let i = run.restoreTick; i < rack.length; i++) {
    const a = rack[i], b = hvac[i];
    consecutive = a !== null && b !== null && a < run.warnC && b < run.supplyWarnC ? consecutive + 1 : 0;
    if (consecutive === 3) return i;
  }
  return null;
}

export function evidence(run: RecordedRun): Marker[] {
  const out: Marker[] = [{ tick: 0, title: "Recording starts", detail: "First Go simulation frame", tone: "neutral" }];
  if (run.faultTick !== null) out.push({ tick: run.faultTick, title: "Cooling degradation", detail: "Scheduled fault in the recorded run", tone: "fault", asset: "hvac-1", signal: 2 });
  const crossed = series(run, reviewSignals[0]).findIndex((v) => v !== null && v >= run.warnC);
  if (crossed >= 0) out.push({ tick: crossed, title: "Rack warning threshold crossed", detail: "Derived from rack inlet samples; not an alarm transition", tone: "fault", asset: "rack-a01", signal: 0 });
  if (run.restoreTick !== null) out.push({ tick: run.restoreTick, title: "Cooling restored", detail: "Scheduled restore in the recorded run", tone: "recovery", asset: "hvac-1", signal: 2 });
  const confirmed = confirmationTick(run);
  if (confirmed !== null) out.push({ tick: confirmed, title: "Recovery criterion met", detail: "Third consecutive below-limit rack and HVAC reading", tone: "recovery", asset: "rack-a01", signal: 0 });
  return out.sort((a, b) => a.tick - b.tick);
}

export function chartSegments(samples: Array<number | null>, point: (index: number, sample: number) => string) {
  const segments: string[][] = [];
  let current: string[] = [];
  for (const [index, value] of samples.entries()) {
    if (value === null) {
      if (current.length) segments.push(current);
      current = [];
    } else current.push(point(index, value));
  }
  if (current.length) segments.push(current);
  return segments.map((s) => s.join(" "));
}
