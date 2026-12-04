import type { YieldData } from "@/lib/api/schemas";

/**
 * P50 → P90 discount as a share of P50, taken from the API values (not recomputed from U), so the
 * page always shows what the backend calculated. The backend method is P90 = P50 · (1 − 1.282 · U);
 * a unit test checks the fixtures against it.
 */
export function p90Discount(y: YieldData): number {
  const { p50_mwh: p50, p90_mwh: p90 } = y.headline;
  return p50 > 0 ? 1 - p90 / p50 : 0;
}

export type StepKind = "measured" | "gap" | "total" | "loss" | "net" | "uncertainty" | "p90";

export interface Step {
  key: string;
  kind: StepKind;
  /** Signed change in MWh for delta steps; the level for totals. */
  value: number;
  /** Bar from `low` to `high` on the energy axis (zero baseline). */
  low: number;
  high: number;
  fraction?: number; // loss fraction, e.g. 0.03
}

/**
 * Waterfall from measured gross energy to P90, built only from API values:
 * gross_measured → (+ gap filling or extrapolation) → gross → losses (loss_chain) → P50 →
 * (− uncertainty) → P90.
 */
export function buildWaterfall(y: YieldData): Step[] {
  const h = y.headline;
  const measured = y.gross_measured_mwh;
  const steps: Step[] = [{ key: "measured", kind: "measured", value: measured, low: 0, high: measured }];
  const gap = h.gross_mwh - measured;
  if (y.gap_policy !== "measured_only") {
    steps.push({ key: "gap", kind: "gap", value: gap, low: Math.min(measured, h.gross_mwh), high: Math.max(measured, h.gross_mwh) });
  }
  steps.push({ key: "gross", kind: "total", value: h.gross_mwh, low: 0, high: h.gross_mwh });
  let level = h.gross_mwh;
  for (const loss of h.loss_chain) {
    const after = loss.energy_after_mwh;
    steps.push({ key: loss.name, kind: "loss", value: after - level, low: after, high: level, fraction: loss.fraction });
    level = after;
  }
  steps.push({ key: "net", kind: "net", value: h.p50_mwh, low: 0, high: h.p50_mwh });
  steps.push({ key: "uncertainty", kind: "uncertainty", value: h.p90_mwh - h.p50_mwh, low: h.p90_mwh, high: h.p50_mwh });
  steps.push({ key: "p90", kind: "p90", value: h.p90_mwh, low: 0, high: h.p90_mwh });
  return steps;
}

/** Combined share of the multiplied loss factors: 1 − Π(1 − f). */
export function totalLossFraction(y: YieldData): number {
  return 1 - y.headline.loss_chain.reduce((p, l) => p * (1 - l.fraction), 1);
}

/**
 * Linear axis from zero: ticks at a "nice" step (1, 2, 4 or 5 × 10^n, at most `target` steps
 * below the maximum) and a plot top with headroom for the value labels above the tallest bar.
 */
export function axisScale(max: number, target = 4): { ticks: number[]; top: number } {
  if (!(max > 0)) return { ticks: [0], top: 1 };
  const raw = max / target;
  const mag = 10 ** Math.floor(Math.log10(raw));
  const step = [5, 4, 2, 1].map((m) => m * mag).find((s) => s <= raw) ?? mag;
  const ticks: number[] = [];
  for (let v = 0; v <= max + 1e-9; v += step) ticks.push(Math.round(v * 1e6) / 1e6);
  return { ticks, top: Math.max(max * 1.08, ticks[ticks.length - 1]!) };
}

export interface GapRuleRow {
  key: "measured_only" | "extrapolated" | "filled";
  grossMwh: number;
  p50Mwh: number;
  used: boolean;
}

/**
 * The three gap rules side by side (raw sum, annual mean, month mean with interpolation).
 * Empty for calculations before method v2, which carry no `filled` figures.
 */
export function gapRuleComparison(y: YieldData): GapRuleRow[] {
  if (!y.filled) return [];
  const used = { measured_only: "measured_only", extrapolate: "extrapolated", fill: "filled" }[y.gap_policy];
  return (
    [
      ["measured_only", y.measured_only],
      ["extrapolated", y.extrapolated],
      ["filled", y.filled],
    ] as const
  ).map(([key, f]) => ({ key, grossMwh: f.gross_mwh, p50Mwh: f.p50_mwh, used: key === used }));
}
