import { describe, expect, it } from "vitest";
import type { Result } from "@/lib/api/client";
import type { QualityDay, Run, StatusData, YieldData } from "@/lib/api/schemas";
import { fmtAvailability, monitors } from "@/components/betrieb/Availability";
import { rowLabel } from "@/components/daten/DayCalendar";
import { lossChainText } from "@/components/start/Waterfall";
import { monthlySubtitle, partialRanges } from "@/components/wind/MonthBars";
import { de } from "@/content/de";
import { DOCUMENTED_INCIDENT } from "@/content/incident";
import { dayLevel, longestOutage, monthRows } from "@/lib/domain/calendar";
import { incidentView, latestFailureStreak, runFailed } from "@/lib/domain/incident";
import { classifyMonths } from "@/lib/domain/monthly";
import { deriveState } from "@/lib/domain/state";
import { dominantWindow, meanSpeed, powerCurveBars, sectorShares } from "@/lib/domain/wind";
import { fmtDayRange, fmtDurationWords, fmtSpan, fmtWhen, NBSP } from "@/lib/format";
import { legacyTarget } from "@/proxy";
import { fx } from "./fixtures";

const ok = <T>(data: T): Result<T> => ({ ok: true, data });
const NOW = Date.parse("2026-12-04T13:12:00Z");
const status = (p: Partial<StatusData>): Result<StatusData> => ok({ ...fx.status, ...p });
const yieldWith = (p: Partial<YieldData>): Result<YieldData> => ok({ ...fx.yield, ...p });

describe("page state", () => {
  it("is ok with a fresh result and a healthy backend", () => {
    const s = deriveState(ok(fx.yield), ok(fx.status), NOW);
    expect(s).toMatchObject({ kind: "ok", tone: "ok", banner: null, muted: false });
    expect(s.pill).toBe(de.pill.ok);
  });

  it("is unknown when only /status is unreachable", () => {
    const s = deriveState(ok(fx.yield), { ok: false, kind: "unreachable" }, NOW);
    expect(s).toMatchObject({ kind: "unknown", tone: "neutral", banner: null });
  });

  it("is stale with the time since the first failure", () => {
    const s = deriveState(ok(fx.yield), status({ stale: true, stale_since: "2026-12-04T10:05:00Z" }), NOW);
    expect(s).toMatchObject({ kind: "stale", tone: "amber", muted: true });
    expect(s.pill).toContain(`10:05${NBSP}UTC`);
    expect(s.banner?.link).toBe("status");
  });

  it("is failing after the configured number of consecutive failures and wins over stale", () => {
    const s = deriveState(
      ok(fx.yield),
      status({ stale: true, stale_since: "2026-12-03T12:15:00Z", consecutive_failures: 12, status: "degraded" }),
      NOW,
    );
    expect(s).toMatchObject({ kind: "failing", tone: "red", muted: true });
    expect(s.pill).toContain(`03.12., 12:15${NBSP}UTC`);
    expect(s.banner?.body).toContain("12 Läufe");
  });

  it("flags an old measurement with its age", () => {
    const s = deriveState(ok(fx.yield), status({ newest_measurement_age_s: 10_800, status: "degraded" }), NOW);
    expect(s.kind).toBe("measurementOld");
    expect(s.banner?.title).toContain("3 Stunden");
  });

  it("flags coverage below the threshold as uncertain but not muted", () => {
    const s = deriveState(yieldWith({ coverage: 0.874 }), status({ status: "degraded" }), NOW);
    expect(s).toMatchObject({ kind: "lowCoverage", uncertain: true, muted: false });
    expect(s.banner?.link).toBe("daten");
  });

  it("reports other degraded reasons in German", () => {
    const s = deriveState(ok(fx.yield), status({ status: "degraded", reasons: ["database unreachable"] }), NOW);
    expect(s.kind).toBe("degraded");
    expect(s.banner?.body).toBe(de.reasons.database);
  });

  it("distinguishes 'no calculation yet' from an unreachable API", () => {
    const empty = deriveState({ ok: false, kind: "no_calculation" }, status({ calculation_id: null, status: "down" }), NOW);
    expect(empty.kind).toBe("empty");
    const err = deriveState({ ok: false, kind: "unreachable" }, { ok: false, kind: "unreachable" }, NOW);
    expect(err.kind).toBe("error");
  });
});

const day = (date: string, missing = 0): QualityDay => ({
  date,
  expected_hours: 24,
  valid: 24 - missing,
  invalid: 0,
  missing,
  corrected: 0,
});

describe("day calendar", () => {
  it("maps filled hours to three levels", () => {
    expect([0, 1, 3, 4, 24].map((m) => dayLevel(day("2026-01-01", m)))).toEqual([0, 1, 1, 2, 2]);
  });

  it("builds one row per month with the days at their day-of-month position", () => {
    const rows = monthRows(fx.quality.days);
    expect(rows[0]!.month).toBe("2025-12");
    expect(rows.at(-1)!.month).toBe("2026-12");
    expect(rows).toHaveLength(13);
    const feb = rows.find((r) => r.month === "2026-02")!;
    expect(feb.daysInMonth).toBe(28);
    expect(feb.cells.every((c) => c !== null)).toBe(true);
    expect(rows[0]!.cells[0]).toBeNull(); // window starts after 1 December
  });

  it("labels the repeated December rows with their year", () => {
    const rows = monthRows(fx.quality.days);
    expect(rowLabel(rows, 0)).toMatch(/2025$/);
    expect(rowLabel(rows, rows.length - 1)).toMatch(/2026$/);
    expect(rowLabel(rows, 4)).not.toMatch(/\d/);
  });

  it("finds the longest outage of consecutive heavy days", () => {
    expect(longestOutage(fx.quality.days)).toMatchObject({ from: "2026-04-10", to: "2026-04-12" });
    const days = [day("2026-01-01", 5), day("2026-01-02", 5), day("2026-01-03"), day("2026-01-04", 24), day("2026-01-05", 24)];
    expect(longestOutage(days)).toMatchObject({ from: "2026-01-04", to: "2026-01-05", days: 2, hours: 48 });
    expect(longestOutage([day("2026-01-01", 24)])).toBeNull();
    // not contiguous: a missing calendar day breaks the run
    expect(longestOutage([day("2026-01-01", 24), day("2026-01-03", 24)])).toBeNull();
  });
});

const run = (id: number, status: string, started: string, p: Partial<Run> = {}): Run => ({
  ...fx.runs.items[0]!,
  id,
  status,
  started_at: started,
  finished_at: started,
  retries: 0,
  calculation_status: status === "ok" ? "unchanged" : null,
  ...p,
});

describe("last incident", () => {
  // newest first, as the API returns them
  const runs = [
    run(10, "ok", "2026-12-04T08:25:00Z", { calculation_status: "created", rows_new: 66 }),
    run(9, "failed", "2026-12-04T08:20:00Z"),
    run(8, "failed", "2026-12-04T05:00:00Z"),
    run(7, "failed", "2026-12-04T02:50:00Z", { retries: 3 }),
    run(6, "ok", "2026-12-04T02:45:00Z"),
  ];

  it("treats a failed calculation as a failed run", () => {
    expect(runFailed(run(1, "ok", "2026-12-04T00:00:00Z", { calculation_status: "failed" }))).toBe(true);
    expect(runFailed(run(1, "running", "2026-12-04T00:00:00Z"))).toBe(false);
    expect(runFailed(run(1, "partial", "2026-12-04T00:00:00Z"))).toBe(false);
  });

  it("finds the latest streak of at least three failures and its recovery", () => {
    const s = latestFailureStreak(runs)!;
    expect(s).toMatchObject({ count: 3, complete: true });
    expect(s.first.id).toBe(7);
    expect(s.recovery?.id).toBe(10);
    expect(latestFailureStreak(runs.slice(0, 1).concat(runs.slice(4)))).toBeNull();
    expect(latestFailureStreak(runs, 4)).toBeNull();
    const partial = runs.map((r) => (r.status === "failed" ? { ...r, status: "partial" } : r));
    expect(latestFailureStreak(partial)).toBeNull();
  });

  it("derives the view from the runs when they contain an incident", () => {
    const v = incidentView(runs, 100, NOW);
    expect(v.source).toBe("runs");
    expect(v.duration).toBe(`5${NBSP}h 35${NBSP}min`);
    expect(v.events).toHaveLength(3);
    expect(v.events[0]!.time).toBe("02:50");
    expect(v.tag.tone).toBe("blue");
  });

  it("marks a streak without recovery as ongoing", () => {
    const v = incidentView(runs.slice(1), 100, NOW);
    expect(v.tag.tone).toBe("red");
    expect(v.events).toHaveLength(2);
  });

  it("falls back to the documented incident and says so", () => {
    const v = incidentView(fx.runs.items, 100, NOW);
    expect(v.source).toBe("report");
    expect(v.date).toBe(DOCUMENTED_INCIDENT.date);
    expect(v.note).toContain(DOCUMENTED_INCIDENT.reportDate);
    expect(incidentView(null, 100, NOW).source).toBe("report");
  });
});

describe("wind helpers", () => {
  const shares = sectorShares(fx.windRose);

  it("finds the four neighbouring sectors with the most energy", () => {
    const w = dominantWindow(shares)!;
    expect(w.indices).toHaveLength(4);
    const best = Math.max(
      ...shares.map((_, i) => [0, 1, 2, 3].reduce((s, j) => s + (shares[(i + j) % shares.length]!.energyShare ?? 0), 0)),
    );
    expect(w.energyShare).toBeCloseTo(best, 9);
    expect(dominantWindow(shares.slice(0, 3))).toBeNull();
  });

  it("weights the mean speed with the hours", () => {
    const v = meanSpeed(shares)!;
    expect(v).toBeGreaterThan(Math.min(...shares.map((s) => s.meanHubMs ?? Infinity)));
    expect(v).toBeLessThan(Math.max(...shares.map((s) => s.meanHubMs ?? 0)));
    expect(meanSpeed([])).toBeNull();
  });

  it("samples the power curve at whole m/s with marks", () => {
    const bars = powerCurveBars(fx.powerCurve);
    expect(bars[0]).toMatchObject({ speed: 0, powerKw: 0 });
    expect(bars.at(-1)!.speed).toBe(Math.floor(fx.powerCurve.cut_out_ms));
    expect(bars.at(-1)!.mark).toBe("cutOut");
    expect(bars.find((b) => b.mark === "cutIn")!.speed).toBe(Math.ceil(fx.powerCurve.cut_in_ms));
    expect(bars.filter((b) => b.mark === "rated")).toHaveLength(1);
    const max = Math.max(...fx.powerCurve.curve.map((p) => p.power_kw));
    expect(bars.every((b) => b.powerKw >= 0 && b.powerKw <= max)).toBe(true);
  });
});

describe("monthly chart texts", () => {
  it("names the cut months at both ends of the window", () => {
    expect(partialRanges("2025-12-06T00:00:00Z", "2026-12-06T00:00:00Z")).toEqual({
      first: "06.–31.12.2025",
      last: "01.–05.12.2026",
      day: "06.12.",
    });
  });

  it("compares the strongest with the weakest full month", () => {
    const rows = classifyMonths(fx.monthly.months, fx.monthly.window_start, fx.monthly.window_end);
    const text = monthlySubtitle(rows);
    expect(text).not.toBe(de.wind.monthlySubPlain);
    expect(text).not.toMatch(/\{/);
    expect(monthlySubtitle(rows.slice(0, 2))).toBe(de.wind.monthlySubPlain);
  });
});

describe("waterfall chain", () => {
  it("writes the multiplicative loss chain with German decimals", () => {
    const text = lossChainText(fx.yield);
    expect(text.startsWith(new Intl.NumberFormat("de-DE", { maximumFractionDigits: 0 }).format(fx.yield.headline.gross_mwh))).toBe(true);
    expect(text.split(" × ")).toHaveLength(fx.yield.headline.loss_chain.length + 1);
    expect(text).toMatch(/0,\d\d/);
  });
});

describe("availability", () => {
  it("lists the monitors in a fixed order without the parenthesised suffix", () => {
    const m = monitors(fx.statusPage);
    expect(m.items.length).toBeGreaterThan(0);
    expect(m.items.every((i) => !i.name.includes("("))).toBe(true);
    expect(m.items[0]!.name).toBe("API");
    expect(m.since).toMatch(/^\d{4}-\d{2}-\d{2}$/);
  });

  it("formats availabilities", () => {
    expect(fmtAvailability(1)).toBe(`100${NBSP}%`);
    expect(fmtAvailability(0.9333)).toBe(`93,3${NBSP}%`);
  });
});

describe("time formats", () => {
  it("shows only the time within 20 hours, else the date too", () => {
    expect(fmtWhen("2026-12-04T10:05:00Z", NOW)).toBe(`10:05${NBSP}UTC`);
    expect(fmtWhen("2026-12-03T10:05:00Z", NOW)).toBe(`03.12., 10:05${NBSP}UTC`);
  });

  it("writes spans, durations and day ranges", () => {
    expect(fmtSpan(5.5 * 3600)).toBe(`5${NBSP}h 30${NBSP}min`);
    expect(fmtSpan(7200)).toBe(`2${NBSP}h`);
    expect(fmtSpan(600)).toBe(`10${NBSP}min`);
    expect(fmtDurationWords(3 * 3600)).toBe("3 Stunden");
    expect(fmtDurationWords(50 * 3600)).toBe("2 Tagen");
    expect(fmtDayRange("2026-04-10", "2026-04-12")).toBe("10. bis 12. April");
    expect(fmtDayRange("2026-03-30", "2026-04-02")).toBe("30. März bis 2. April");
  });
});

describe("legacy view links", () => {
  it("maps old start-page views and ignores other paths and prototype keys", () => {
    expect(legacyTarget("/", "gutachter")).toBe("/daten");
    expect(legacyTarget("/", "projektierer")).toBe("/wind");
    expect(legacyTarget("/", "constructor")).toBe("/");
    expect(legacyTarget("/", "__proto__")).toBe("/");
    expect(legacyTarget("/", null)).toBeNull();
    expect(legacyTarget("/wind", "gutachter")).toBeNull();
  });
});
