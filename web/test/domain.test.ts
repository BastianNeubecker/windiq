import { describe, expect, it } from "vitest";
import type { QualityDay } from "@/lib/api/schemas";
import { findGaps, gradeDay, levelFor, monthRows, toneCounts, weekColumns } from "@/lib/domain/calendar";
import { changelogView, describeChange, p50Deltas } from "@/lib/domain/changelog";
import { axisScale, buildWaterfall, gapRuleComparison, p90Discount, totalLossFraction } from "@/lib/domain/derivation";
import { classifyMonths, meanOfFullMonths } from "@/lib/domain/monthly";
import { layoutFor, parseRole, sectionOrder, ROLES } from "@/lib/domain/roles";
import { runDuration, runOutcome } from "@/lib/domain/runs";
import { statusReasons } from "@/lib/domain/status";
import { directionLong, directionShort, mostEnergeticSector, ratedSpeed, sectorShares } from "@/lib/domain/wind";
import { fx } from "./fixtures";

const day = (p: Partial<QualityDay>): QualityDay => ({
  date: "2026-01-01",
  expected_hours: 24,
  valid: 24,
  invalid: 0,
  missing: 0,
  corrected: 0,
  ...p,
});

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

  it("averages only fully contained months", () => {
    const m = meanOfFullMonths(rows)!;
    const full = fx.monthly.months.slice(1, -1);
    const expected = full.reduce((s, x) => s + x.gross_measured_mwh, 0) / full.length;
    expect(m.count).toBe(11);
    expect(m.mean).toBeCloseTo(expected, 9);
    expect(Math.round(m.mean)).toBe(675);
    expect(m.from).toBe("2026-01");
    expect(m.to).toBe("2026-11");
  });

  it("treats a window that starts on a month boundary as complete", () => {
    const r = classifyMonths(
      [{ month: "2026-01", valid_hours: 744, gross_measured_mwh: 1 }],
      "2026-01-01T00:00:00Z",
      "2026-02-01T00:00:00Z",
    );
    expect(r[0]!.partial).toBeNull();
  });

  it("returns null without full months", () => {
    expect(meanOfFullMonths([])).toBeNull();
  });
});

describe("calendar grading", () => {
  it("grades by number of affected hours", () => {
    expect([0, 1, 2, 3, 4, 20].map(levelFor)).toEqual([0, 1, 2, 2, 3, 3]);
  });

  it("uses red for rejected or missing hours, ahead of blue for revisions", () => {
    expect(gradeDay(day({}))).toEqual({ tone: "valid", level: 0 });
    expect(gradeDay(day({ invalid: 1, corrected: 5 }))).toEqual({ tone: "rejected", level: 1 });
    expect(gradeDay(day({ invalid: 1, missing: 2 }))).toEqual({ tone: "rejected", level: 2 });
    expect(gradeDay(day({ invalid: 4 }))).toEqual({ tone: "rejected", level: 3 });
    expect(gradeDay(day({ corrected: 1 }))).toEqual({ tone: "corrected", level: 1 });
    expect(gradeDay(day({ corrected: 3 }))).toEqual({ tone: "corrected", level: 2 });
    expect(gradeDay(day({ corrected: 9 }))).toEqual({ tone: "corrected", level: 3 });
  });

  it("marks a day without any delivered hour as missing", () => {
    expect(gradeDay(day({ valid: 0, missing: 24 }))).toEqual({ tone: "missing", level: 3 });
    // A partial first day of the window (10 h inside) with all of them missing.
    expect(gradeDay(day({ expected_hours: 10, valid: 0, missing: 10 }))).toEqual({ tone: "missing", level: 3 });
  });

  it("finds the April outage in the live data", () => {
    const gaps = findGaps(fx.quality.days);
    expect(gaps).toEqual([{ from: "2026-04-10", to: "2026-04-12", days: 3, hours: 72 }]);
  });

  it("counts tones over the window", () => {
    const c = toneCounts(fx.quality.days);
    expect(c.missing).toBe(3);
    expect(c.valid + c.rejected + c.corrected + c.missing).toBe(fx.quality.days.length);
  });

  it("lays out Monday-first weeks and month rows", () => {
    const cols = weekColumns(fx.quality.days);
    expect(cols.every((c) => c.length === 7)).toBe(true);
    const placed = cols.flat().filter((c) => c.day).length;
    expect(placed).toBe(fx.quality.days.length);
    expect(new Date(`${cols[0]![0]!.date}T00:00:00Z`).getUTCDay()).toBe(1);
    const rows = monthRows(fx.quality.days);
    expect(rows).toHaveLength(13);
    expect(rows[0]!.cells[3]?.date).toBe("2025-12-04");
  });
});

describe("roles", () => {
  it("falls back to the overview for unknown values", () => {
    expect(parseRole(undefined)).toBe("uebersicht");
    expect(parseRole("hacker")).toBe("uebersicht");
    expect(parseRole(["bank", "betrieb"])).toBe("bank");
  });

  it("never hides a section: every role shows all seven", () => {
    for (const r of ROLES) expect(new Set(sectionOrder(r)).size).toBe(7);
  });

  it("numbers sections consecutively per view, starting at 02", () => {
    for (const r of ROLES) {
      const { blocks, methodNumber } = layoutFor(r);
      const nums = blocks.flatMap((b) => (b.kind === "single" ? [b.number] : b.numbers));
      expect(nums).toEqual(["02", "03", "04", "05", "06", "07", "08"]);
      expect(methodNumber).toBe("09");
    }
  });

  it("orders the bank view by certainty first", () => {
    const { blocks } = layoutFor("bank");
    expect(blocks[0]).toMatchObject({ kind: "single", id: "herleitung", number: "02" });
    expect(blocks[1]).toMatchObject({ kind: "single", id: "datenqualitaet", number: "03" });
    expect(layoutFor("betrieb").blocks[0]).toMatchObject({ id: "betrieb", number: "02" });
  });

  it("keeps month and wind rose side by side", () => {
    for (const r of ROLES) expect(layoutFor(r).blocks.some((b) => b.kind === "pair")).toBe(true);
  });
});

describe("derivation", () => {
  const steps = buildWaterfall(fx.yield);

  it("takes the P90 discount from the API values and it matches the backend method", () => {
    const { p50_mwh, p90_mwh } = fx.yield.headline;
    expect(p90Discount(fx.yield)).toBeCloseTo(1 - p90_mwh / p50_mwh, 12);
    // Documented method (methodology text and formula): P90 = P50 · (1 − 1.282 · U).
    // Tolerance covers the backend rounding P50/P90 to whole MWh.
    expect(Math.abs(p90Discount(fx.yield) - 1.282 * fx.yield.uncertainty)).toBeLessThan(5e-4);
  });

  it("p90Discount is zero without a P50", () => {
    expect(p90Discount({ ...fx.yield, headline: { ...fx.yield.headline, p50_mwh: 0, p90_mwh: 0 } })).toBe(0);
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
    expect(totalLossFraction(fx.yield)).toBeCloseTo(1 - 0.97 * 0.98 * 0.94, 12);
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

  it("chooses readable axis steps with a zero baseline", () => {
    expect(axisScale(8513, 4).ticks).toEqual([0, 2000, 4000, 6000, 8000]);
    expect(axisScale(1255, 3).ticks).toEqual([0, 400, 800, 1200]);
    expect(axisScale(1255, 3).top).toBeGreaterThan(1255);
    expect(axisScale(0).ticks).toEqual([0]);
  });
});

describe("changelog", () => {
  it("describes causes in German", () => {
    expect(describeChange(fx.changelog.entries[1]!)).toEqual({
      label: "Neue Messwerte",
      detail: "Eine neue Messstunde übernommen.",
    });
    expect(describeChange(fx.changelog.entries[0]!)).toEqual({
      label: "Mehrere Ursachen in dieser Rechnung",
      detail:
        "Lückenregel geändert, Rechenverfahren geändert. Lückenregel: Jahresmittel → Monatsmittel und Interpolation. Rechenverfahren v1 → v2.",
    });
    expect(
      describeChange({ cause: "method_changed: v1→v2", causes: [], details: { method_change: { from_version: 1, to_version: 2 } } }),
    ).toEqual({ label: "Rechenverfahren geändert", detail: "Rechenverfahren v1 → v2." });
    expect(describeChange(fx.changelog.entries.at(-1)!).label).toBe("Erstberechnung");
    expect(
      describeChange({ cause: "", causes: ["new_measurements"], details: { new_hours: 2 } }).detail,
    ).toBe("2 neue Messstunden übernommen.");
    const multi = describeChange({
      cause: "",
      causes: ["revised_measurements", "master_data_changed: site v49→v50"],
      details: { revised_hours: 3, master_changes: [{ entity: "site", from_version: 49, to_version: 50 }] },
    });
    expect(multi.label).toBe("Mehrere Ursachen in dieser Rechnung");
    expect(multi.detail).toContain("3 Messstunden nachträglich korrigiert.");
    expect(multi.detail).toContain("Standort: v49 → v50.");
  });

  it("summarises the middle of a long list and keeps the initial calculation", () => {
    const v = changelogView(fx.changelog.entries, 6);
    expect(v.shown).toHaveLength(6);
    expect(v.initial?.calculation_id).toBe(1);
    expect(v.omitted).toMatchObject({ from: 2, to: fx.changelog.entries[6]!.calculation_id });
  });

  it("computes P50 deltas from consecutive history points", () => {
    const d = p50Deltas(fx.history.points, 40);
    expect(d[0]!.delta).toBeNull();
    const pts = fx.history.points;
    expect(d.at(-1)!.delta).toBeCloseTo(pts.at(-1)!.p50_mwh - pts.at(-2)!.p50_mwh, 9);
  });
});

describe("runs and status", () => {
  const base = fx.runs.items[0]!;
  it("classifies run outcomes", () => {
    expect(runOutcome({ ...base, status: "ok", calculation_status: "created", retries: 0 })).toBe("created");
    expect(runOutcome({ ...base, status: "ok", calculation_status: "unchanged", retries: 0 })).toBe("unchanged");
    expect(runOutcome({ ...base, status: "ok", calculation_status: "unchanged", retries: 2 })).toBe("retried");
    expect(runOutcome({ ...base, status: "failed" })).toBe("failed");
    expect(runOutcome({ ...base, status: "running" })).toBe("running");
    expect(runOutcome({ ...base, status: "ok", calculation_status: "failed" })).toBe("calcFailed");
  });

  it("derives a duration when the field is missing", () => {
    expect(
      runDuration({ ...base, duration_s: undefined, started_at: "2026-12-04T12:00:00Z", finished_at: "2026-12-04T12:00:01.5Z" }),
    ).toBe(1.5);
    expect(runDuration({ ...base, duration_s: null, finished_at: null })).toBeNull();
  });

  it("translates status reasons", () => {
    const st = {
      ...fx.status,
      status: "degraded" as const,
      consecutive_failures: 3,
      newest_measurement_age_s: 9000,
      reasons: ["3 consecutive failed runs", "newest measurement is older than 2 h", "something new"],
    };
    expect(statusReasons(st)).toEqual([
      "3 Abrufe in Folge sind fehlgeschlagen.",
      "Der jüngste Messwert ist 2 h 30 min alt und überschreitet die Grenze von 2 h.",
      "Die Statusprüfung liefert keine nähere Begründung.",
    ]);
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
    expect(mostEnergeticSector(s)).not.toBeNull();
  });

  it("finds the rated wind speed on the power curve", () => {
    expect(ratedSpeed(fx.powerCurve)).toBe(14);
  });
});
