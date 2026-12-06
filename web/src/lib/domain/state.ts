import { de } from "@/content/de";
import type { Result } from "@/lib/api/client";
import type { StatusData, YieldData } from "@/lib/api/schemas";
import { fmtAge, fmtAgo, fmtDurationWords, fmtNumber, fmtPercent, fmtWhen, tpl } from "@/lib/format";

/**
 * What the page says about the freshness and reliability of the result. Derived only from
 * /api/v1/status and /api/v1/yield; thresholds come from the status response (with the backend
 * defaults as fallback).
 */
export type StateKind =
  | "ok"
  | "unknown" // result present, /status not reachable
  | "degraded" // status degraded for another reason
  | "lowCoverage"
  | "measurementOld"
  | "stale"
  | "failing"
  | "empty" // no calculation yet
  | "error"; // API unreachable or unusable

export type Tone = "ok" | "amber" | "red" | "neutral";

export interface Banner {
  tone: "amber" | "red";
  icon: "clock" | "alert" | "info";
  title: string;
  body: string;
  link: "status" | "daten" | "betrieb";
}

export interface PageState {
  kind: StateKind;
  tone: Tone;
  pill: string;
  banner: Banner | null;
  /** Show the numbers muted: they belong to an older calculation. */
  muted: boolean;
  /** Coverage below the minimum: the result is computed but flagged uncertain. */
  uncertain: boolean;
}

export const DEFAULTS = {
  consecutiveFailures: 3,
  minCoverage: 0.9,
  measurementAgeS: 7200,
} as const;

export function thresholds(st: StatusData | null) {
  const t = st?.thresholds ?? {};
  return {
    consecutiveFailures: t.consecutive_failures_degraded ?? DEFAULTS.consecutiveFailures,
    minCoverage: t.min_coverage_for_extrapolation ?? DEFAULTS.minCoverage,
    measurementAgeS: t.measurement_age_degraded_s ?? DEFAULTS.measurementAgeS,
  };
}

export function isUncertain(y: YieldData, minCoverage: number): boolean {
  return !y.coverage_sufficient || y.coverage < minCoverage;
}

const runsWord = (n: number) => (n === 1 ? "1 Lauf" : `${fmtNumber(n)} Läufe`);

export function deriveState(
  yieldR: Result<YieldData>,
  statusR: Result<StatusData>,
  now: number,
): PageState {
  const st = statusR.ok ? statusR.data : null;
  const t = thresholds(st);

  if (!yieldR.ok) {
    const empty = yieldR.kind === "no_calculation" || (st !== null && st.calculation_id == null && st.database === "ok");
    return empty
      ? { kind: "empty", tone: "neutral", pill: de.pill.empty, banner: null, muted: false, uncertain: false }
      : { kind: "error", tone: "neutral", pill: st ? pillForStatus(st) : de.pill.unknown, banner: null, muted: false, uncertain: false };
  }

  const y = yieldR.data;
  const uncertain = isUncertain(y, t.minCoverage);
  const computed = fmtWhen(y.computed_at, now);
  const base = { uncertain };

  if (st && (st.consecutive_failures >= t.consecutiveFailures || st.status === "down")) {
    const sinceIso = st.stale_since ?? st.last_successful_run_at ?? null;
    const since = sinceIso ? fmtWhen(sinceIso, now) : null;
    const body =
      st.consecutive_failures > 0
        ? tpl(de.banner.failingBody, { runs: runsWord(st.consecutive_failures), id: y.calculation_id, computed })
        : tpl(de.banner.downBody, { since: since ?? "längerer Zeit", id: y.calculation_id, computed });
    return {
      ...base,
      kind: "failing",
      tone: "red",
      pill: since ? tpl(de.pill.failing, { since }) : de.pill.failingNoTime,
      banner: {
        tone: "red",
        icon: "alert",
        title: since ? tpl(de.banner.failingTitle, { since }) : de.banner.failingTitleNoTime,
        body,
        link: "status",
      },
      muted: true,
    };
  }

  if (st?.stale || y.stale) {
    const sinceIso = st?.stale_since ?? y.stale_since ?? st?.last_successful_run_at ?? y.computed_at;
    const since = fmtWhen(sinceIso, now);
    return {
      ...base,
      kind: "stale",
      tone: "amber",
      pill: tpl(de.pill.stale, { since }),
      banner: {
        tone: "amber",
        icon: "clock",
        title: tpl(de.banner.staleTitle, { since }),
        body: tpl(de.banner.staleBody, { since, id: y.calculation_id, computed }),
        link: "status",
      },
      muted: true,
    };
  }

  if (st && st.newest_measurement_age_s != null && st.newest_measurement_age_s > t.measurementAgeS) {
    const age = st.newest_measurement_age_s;
    return {
      ...base,
      kind: "measurementOld",
      tone: "amber",
      pill: tpl(de.pill.measurementOld, { ago: fmtAgo(age) }),
      banner: {
        tone: "amber",
        icon: "clock",
        title: tpl(de.banner.measurementOldTitle, { duration: fmtDurationWords(age) }),
        body: tpl(de.banner.measurementOldBody, { id: y.calculation_id, computed }),
        link: "status",
      },
      muted: true,
    };
  }

  if (uncertain) {
    const coverage = fmtPercent(y.coverage);
    return {
      ...base,
      kind: "lowCoverage",
      tone: "amber",
      pill: tpl(de.pill.lowCoverage, { coverage }),
      banner: {
        tone: "amber",
        icon: "info",
        title: tpl(de.banner.lowCoverageTitle, { coverage, threshold: fmtPercent(t.minCoverage, 0) }),
        body: de.banner.lowCoverageBody,
        link: "daten",
      },
      muted: false,
    };
  }

  if (st?.status === "degraded") {
    return {
      ...base,
      kind: "degraded",
      tone: "amber",
      pill: de.pill.degraded,
      banner: {
        tone: "amber",
        icon: "info",
        title: de.banner.degradedTitle,
        body: statusReasons(st, now).join(" "),
        link: "betrieb",
      },
      muted: false,
    };
  }

  if (!st) {
    return { ...base, kind: "unknown", tone: "neutral", pill: de.pill.unknown, banner: null, muted: false };
  }
  return { ...base, kind: "ok", tone: "ok", pill: de.pill.ok, banner: null, muted: false };
}

function pillForStatus(st: StatusData): string {
  if (st.status === "ok") return de.pill.ok;
  if (st.status === "degraded") return de.pill.degraded;
  return de.pill.unknown;
}

/** Translate the backend's English status reasons into German sentences with current numbers. */
export function statusReasons(st: StatusData, now: number): string[] {
  const r = de.reasons;
  return st.reasons.map((reason) => {
    const s = reason.toLowerCase();
    if (s.includes("database")) return r.database;
    if (s.startsWith("no successful sync yet")) return r.noSuccessYet;
    if (s.startsWith("no successful sync")) {
      return st.last_successful_run_at
        ? tpl(r.noSuccess, { since: fmtWhen(st.last_successful_run_at, now) })
        : r.noSuccessYet;
    }
    if (s.startsWith("no calculation")) return r.noCalculation;
    if (s.includes("consecutive failed")) return tpl(r.failures, { n: fmtNumber(st.consecutive_failures) });
    if (s.startsWith("newest measurement") && st.newest_measurement_age_s != null) {
      return tpl(r.measurementAge, {
        age: fmtAge(st.newest_measurement_age_s),
        limit: fmtAge(thresholds(st).measurementAgeS),
      });
    }
    if (s.startsWith("coverage")) return tpl(r.coverage, { min: fmtPercent(thresholds(st).minCoverage, 0) });
    return r.unknown;
  });
}
