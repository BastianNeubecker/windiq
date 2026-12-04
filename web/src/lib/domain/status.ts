import { de } from "@/content/de";
import type { StatusData } from "@/lib/api/schemas";
import { fmtAge, fmtDate, fmtNumber, fmtPercent, fmtTime, tpl } from "@/lib/format";

/** Translate the backend's English status reasons into German sentences with current numbers. */
export function statusReasons(st: StatusData): string[] {
  const r = de.operations.reasons;
  return st.reasons.map((reason) => {
    const t = reason.toLowerCase();
    if (t.includes("database")) return r.database;
    if (t.startsWith("no successful sync yet")) return "Bisher war kein Abruf erfolgreich.";
    if (t.startsWith("no successful sync")) {
      return st.last_successful_run_at
        ? tpl(r.noSuccess, { date: fmtDate(st.last_successful_run_at), time: fmtTime(st.last_successful_run_at) })
        : "Seit längerer Zeit war kein Abruf erfolgreich.";
    }
    if (t.startsWith("no calculation")) return de.state.noCalculation;
    if (t.includes("consecutive failed")) return tpl(r.failures, { n: fmtNumber(st.consecutive_failures) });
    if (t.startsWith("newest measurement")) {
      const limit = st.thresholds?.measurement_age_degraded_s;
      return st.newest_measurement_age_s != null && limit != null
        ? tpl(r.measurementAge, { age: fmtAge(st.newest_measurement_age_s), limit: fmtAge(limit) })
        : "Der jüngste Messwert ist älter als zulässig.";
    }
    if (t.startsWith("coverage")) {
      const min = st.thresholds?.min_coverage_for_extrapolation;
      return min != null
        ? `Die Abdeckung liegt unter der Mindestabdeckung von ${fmtPercent(min)} für eine belastbare Hochrechnung.`
        : "Die Abdeckung liegt unter der Mindestabdeckung für eine belastbare Hochrechnung.";
    }
    return r.unknown;
  });
}
