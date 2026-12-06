import type { YieldData } from "@/lib/api/schemas";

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
