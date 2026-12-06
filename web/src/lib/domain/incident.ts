import { de } from "@/content/de";
import { DOCUMENTED_INCIDENT } from "@/content/incident";
import { fmtDate, fmtNumber, fmtSpan, fmtTime, tpl } from "@/lib/format";
import type { Run } from "@/lib/api/schemas";

/** Same rule as the backend's consecutive-failure count (api/health.py): `partial` is a success. */
export function runFailed(run: Run): boolean {
  return run.status.toLowerCase() === "failed" || run.calculation_status === "failed";
}

function isRunning(run: Run): boolean {
  const s = run.status.toLowerCase();
  return s === "running" || s === "started";
}

export interface FailureStreak {
  first: Run; // first failed run
  last: Run; // last failed run
  count: number;
  recovery: Run | null; // first successful run after the streak, null while it lasts
  /** False when the oldest loaded run already failed: the streak may have begun earlier. */
  complete: boolean;
}

/**
 * The most recent streak of at least `min` consecutive failed runs (the backend's
 * `consecutive_failures_degraded` threshold). `runs` arrive newest first,
 * as /api/v1/runs returns them; running runs are skipped.
 */
export function latestFailureStreak(runs: Run[], min = 3): FailureStreak | null {
  const asc = runs.filter((r) => !isRunning(r)).slice().reverse();
  let best: FailureStreak | null = null;
  let i = 0;
  while (i < asc.length) {
    if (!runFailed(asc[i]!)) {
      i++;
      continue;
    }
    let j = i;
    while (j + 1 < asc.length && runFailed(asc[j + 1]!)) j++;
    const count = j - i + 1;
    if (count >= min) {
      best = { first: asc[i]!, last: asc[j]!, count, recovery: asc[j + 1] ?? null, complete: i > 0 };
    }
    i = j + 1;
  }
  return best;
}


export interface IncidentView {
  date: string;
  duration: string;
  title: string;
  tag: { text: string; tone: "blue" | "red" };
  events: { time: string; head: string; body: string }[];
  note: string;
  source: "runs" | "report";
}

const hoursText = (n: number) => (n === 1 ? "1 neue Stunde" : `${fmtNumber(n)} neue Stunden`);

/** The latest incident: derived from the loaded runs if they contain one, else the documented one. */
export function incidentView(runs: Run[] | null, loaded: number, now: number, minStreak = 3): IncidentView {
  const streak = runs ? latestFailureStreak(runs, minStreak) : null;
  if (!streak) {
    const d = DOCUMENTED_INCIDENT;
    return {
      date: d.date,
      duration: d.duration,
      title: d.title,
      tag: { text: de.betrieb.incidentNoIntervention, tone: "blue" },
      events: d.events.map((e) => ({ ...e })),
      note: tpl(de.betrieb.incidentNoteStatic, { date: d.reportDate, n: loaded }),
      source: "report",
    };
  }
  const b = de.betrieb;
  const start = streak.first.started_at;
  const lastAt = streak.last.finished_at ?? streak.last.started_at;
  const end = streak.recovery?.started_at ?? null;
  const span = ((end ? Date.parse(end) : now) - Date.parse(start)) / 1000;
  const retries = streak.first.retries ?? 0;
  const events: IncidentView["events"] = [
    {
      time: fmtTime(start),
      head: b.incidentStart,
      body:
        retries > 0
          ? tpl(b.incidentStartBodyRetries, { id: streak.first.id, retries: fmtNumber(retries) })
          : tpl(b.incidentStartBody, { id: streak.first.id }),
    },
    {
      time: `${fmtTime(start)}–${fmtTime(lastAt)}`,
      head: tpl(b.incidentDuring, { n: fmtNumber(streak.count) }),
      body: b.incidentDuringBody,
    },
  ];
  if (streak.recovery) {
    const r = streak.recovery;
    events.push({
      time: fmtTime(r.started_at),
      head: b.incidentEnd,
      body: tpl(r.calculation_status === "created" ? b.incidentEndBodyCalc : b.incidentEndBody, {
        id: r.id,
        hours: hoursText(r.rows_new ?? 0),
      }),
    });
  }
  return {
    date: fmtDate(start),
    duration: end ? fmtSpan(span) : tpl(b.incidentDurationOpen, { span: fmtSpan(span) }),
    title: end
      ? tpl(b.incidentDerivedTitle, { n: fmtNumber(streak.count) })
      : tpl(b.incidentOngoingTitle, { n: fmtNumber(streak.count) }),
    tag: end ? { text: b.incidentRecovered, tone: "blue" } : { text: b.incidentOngoing, tone: "red" },
    events,
    note: tpl(streak.complete ? b.incidentNoteDerived : b.incidentNoteIncomplete, { n: loaded }),
    source: "runs",
  };
}
