import { describe, expect, it } from "vitest";
import { buildWaterfall, gapRuleComparison } from "@/lib/domain/derivation";
import { classifyMonths } from "@/lib/domain/monthly";
import { runDuration, runOutcome } from "@/lib/domain/runs";
import { directionLong, directionShort, ratedSpeed, sectorShares } from "@/lib/domain/wind";
import { fx } from "./fixtures";

describe("monthly mean", () => {
  const rows = classifyMonths(fx.monthly.months, fx.monthly.window_start, fx.monthly.window_end);

  it("marks the first month as cut at the window start and the last as running", () => {
    expect(rows[0]).toMatchObject({ month: "2025-12", partial: "start" });
    expect(rows.at(-1)).toMatchObject({ month: "2026-12", partial: "current" });
    expect(rows.slice(1, -1).every((r) => r.partial === null)).toBe(true);
  });

  it("carries the filled share per month and treats a missing value as zero", () => {
    const april = rows.find((r) => r.month === "2026-04")!;
    expect(april.filledHours).toBe(84);
    expect(april.filledMwh).toBeCloseTo(73.3, 1);
    const old = classifyMonths([{ month: "2026-01", valid_hours: 744, gross_measured_mwh: 1 }], "2026-01-01T00:00:00Z", "2026-02-01T00:00:00Z");
    expect(old[0]).toMatchObject({ filledHours: 0, filledMwh: 0 });
  });



  it("treats a window that starts on a month boundary as complete", () => {
    const r = classifyMonths(
      [{ month: "2026-01", valid_hours: 744, gross_measured_mwh: 1 }],
      "2026-01-01T00:00:00Z",
      "2026-02-01T00:00:00Z",
    );
    expect(r[0]!.partial).toBeNull();
  });


});

describe("derivation", () => {
  const steps = buildWaterfall(fx.yield);

  it("matches the documented P90 method: P90 = P50 · (1 − 1,2816 · U)", () => {
    const { p50_mwh, p90_mwh } = fx.yield.headline;
    // Tolerance covers the backend rounding P50/P90 to whole MWh.
    expect(Math.abs(1 - p90_mwh / p50_mwh - 1.2816 * fx.yield.uncertainty)).toBeLessThan(5e-4);
  });

  it("goes from measured gross energy to P90 with API values only", () => {
    expect(steps.map((s) => s.key)).toEqual([
      "measured",
      "gap",
      "gross",
      "availability",
      "electrical",
      "wake",
      "net",
      "uncertainty",
      "p90",
    ]);
    const byKey = Object.fromEntries(steps.map((s) => [s.key, s]));
    expect(byKey.gap!.value).toBeCloseTo(fx.yield.gross_filled_mwh! - fx.yield.gross_measured_mwh, 9);
    expect(byKey.net!.value).toBe(fx.yield.p50_mwh);
    expect(byKey.p90!.value).toBe(fx.yield.p90_mwh);
    expect(byKey.uncertainty!.value).toBeCloseTo(fx.yield.p90_mwh - fx.yield.p50_mwh, 9);
  });

  it("chains losses so that their sum closes the gap from gross to P50", () => {
    const losses = steps.filter((s) => s.kind === "loss").reduce((a, s) => a + s.value, 0);
    expect(fx.yield.headline.gross_mwh + losses).toBeCloseTo(fx.yield.p50_mwh, 6);
  });

  it("keeps the gap step for the extrapolate policy", () => {
    const y = { ...fx.yield, gap_policy: "extrapolate" as const, headline: fx.yield.extrapolated };
    const gap = buildWaterfall(y).find((s) => s.kind === "gap")!;
    expect(gap.value).toBeCloseTo(fx.yield.gross_extrapolated_mwh - fx.yield.gross_measured_mwh, 9);
  });

  it("compares the three gap rules and marks the one in use", () => {
    expect(gapRuleComparison(fx.yield)).toEqual([
      { key: "measured_only", grossMwh: fx.yield.measured_only.gross_mwh, p50Mwh: fx.yield.measured_only.p50_mwh, used: false },
      { key: "extrapolated", grossMwh: fx.yield.extrapolated.gross_mwh, p50Mwh: fx.yield.extrapolated.p50_mwh, used: false },
      { key: "filled", grossMwh: fx.yield.filled!.gross_mwh, p50Mwh: fx.yield.filled!.p50_mwh, used: true },
    ]);
    expect(gapRuleComparison({ ...fx.yield, filled: undefined })).toEqual([]);
    const used = gapRuleComparison({ ...fx.yield, gap_policy: "measured_only" }).find((r) => r.used);
    expect(used?.key).toBe("measured_only");
  });

  it("drops the gap step for the measured-only policy", () => {
    const y = { ...fx.yield, gap_policy: "measured_only" as const };
    expect(buildWaterfall(y).some((s) => s.kind === "gap")).toBe(false);
  });


});

describe("runs and status", () => {
  const base = fx.runs.items[0]!;
  it("classifies run outcomes", () => {
    expect(runOutcome({ ...base, status: "ok", calculation_status: "created", retries: 0 })).toBe("created");
    expect(runOutcome({ ...base, status: "ok", calculation_status: "unchanged", retries: 0 })).toBe("unchanged");
    expect(runOutcome({ ...base, status: "ok", calculation_status: "unchanged", retries: 2 })).toBe("retried");
    expect(runOutcome({ ...base, status: "failed" })).toBe("failed");
    expect(runOutcome({ ...base, status: "partial", calculation_status: "unchanged", retries: 0 })).toBe("unchanged");
    expect(runOutcome({ ...base, status: "running" })).toBe("running");
    expect(runOutcome({ ...base, status: "ok", calculation_status: "failed" })).toBe("calcFailed");
  });

  it("derives a duration when the field is missing", () => {
    expect(
      runDuration({ ...base, duration_s: undefined, started_at: "2026-12-04T12:00:00Z", finished_at: "2026-12-04T12:00:01.5Z" }),
    ).toBe(1.5);
    expect(runDuration({ ...base, duration_s: null, finished_at: null })).toBeNull();
  });


});

describe("wind", () => {
  it("names directions", () => {
    expect(directionShort(270)).toBe("W");
    expect(directionShort(240)).toBe("WSW");
    expect(directionLong(300)).toBe("Westnordwest");
    expect(directionShort(359)).toBe("N");
  });

  it("computes energy shares that sum to one", () => {
    const s = sectorShares(fx.windRose);
    expect(s.reduce((a, x) => a + (x.energyShare ?? 0), 0)).toBeCloseTo(1, 9);
  });

  it("finds the rated wind speed on the power curve", () => {
    expect(ratedSpeed(fx.powerCurve)).toBe(14);
  });
});
