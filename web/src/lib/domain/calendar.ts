import type { QualityDay } from "@/lib/api/schemas";

export type Tone = "valid" | "rejected" | "corrected" | "missing";
/** 1 = one hour, 2 = two to three hours, 3 = four or more (or a whole missing day). */
export type Level = 0 | 1 | 2 | 3;

export interface DayGrade {
  tone: Tone;
  level: Level;
}

export function levelFor(count: number): Level {
  if (count <= 0) return 0;
  if (count === 1) return 1;
  if (count <= 3) return 2;
  return 3;
}

/**
 * Colour of a calendar day. Red (rejected or missing hours) wins over blue (revised hours);
 * the strength follows the number of affected hours. A day without any delivered hour is
 * "missing" at full strength.
 */
export function gradeDay(day: QualityDay): DayGrade {
  if (day.expected_hours > 0 && day.missing >= day.expected_hours) {
    return { tone: "missing", level: 3 };
  }
  const red = day.invalid + day.missing;
  if (red > 0) return { tone: "rejected", level: levelFor(red) };
  if (day.corrected > 0) return { tone: "corrected", level: levelFor(day.corrected) };
  return { tone: "valid", level: 0 };
}

export interface Gap {
  from: string; // first fully missing day (YYYY-MM-DD)
  to: string; // last fully missing day
  days: number;
  hours: number;
}

/** Runs of consecutive days without any delivered hour. */
export function findGaps(days: QualityDay[]): Gap[] {
  const gaps: Gap[] = [];
  let cur: Gap | null = null;
  let prev: number | null = null;
  for (const d of days) {
    const full = d.expected_hours > 0 && d.missing >= d.expected_hours;
    const t = Date.parse(`${d.date}T00:00:00Z`);
    const contiguous = prev !== null && t - prev === 86_400_000;
    if (full) {
      if (cur && contiguous) {
        cur.to = d.date;
        cur.days += 1;
        cur.hours += d.missing;
      } else {
        cur = { from: d.date, to: d.date, days: 1, hours: d.missing };
        gaps.push(cur);
      }
    } else {
      cur = null;
    }
    prev = t;
  }
  return gaps;
}

export interface CalendarCell {
  day: QualityDay | null; // null = outside the window (padding)
  date: string;
}

/** Columns of Monday-first weeks for the desktop grid (7 rows each). */
export function weekColumns(days: QualityDay[]): CalendarCell[][] {
  if (days.length === 0) return [];
  const byDate = new Map(days.map((d) => [d.date, d]));
  const first = Date.parse(`${days[0]!.date}T00:00:00Z`);
  const last = Date.parse(`${days[days.length - 1]!.date}T00:00:00Z`);
  const dow = (t: number) => (new Date(t).getUTCDay() + 6) % 7; // Monday = 0
  const start = first - dow(first) * 86_400_000;
  const end = last + (6 - dow(last)) * 86_400_000;
  const cols: CalendarCell[][] = [];
  for (let t = start; t <= end; t += 7 * 86_400_000) {
    const col: CalendarCell[] = [];
    for (let i = 0; i < 7; i++) {
      const date = new Date(t + i * 86_400_000).toISOString().slice(0, 10);
      col.push({ date, day: byDate.get(date) ?? null });
    }
    cols.push(col);
  }
  return cols;
}

/** Rows per calendar month for the mobile grid (index = day of month - 1). */
export function monthRows(days: QualityDay[]): { month: string; cells: (QualityDay | null)[] }[] {
  const rows = new Map<string, (QualityDay | null)[]>();
  for (const d of days) {
    const month = d.date.slice(0, 7);
    let row = rows.get(month);
    if (!row) {
      row = Array.from({ length: 31 }, () => null);
      rows.set(month, row);
    }
    row[Number(d.date.slice(8, 10)) - 1] = d;
  }
  return [...rows.entries()].map(([month, cells]) => ({ month, cells }));
}

/** How many days fall into each tone (for the legend). */
export function toneCounts(days: QualityDay[]): Record<Tone, number> {
  const c: Record<Tone, number> = { valid: 0, rejected: 0, corrected: 0, missing: 0 };
  for (const d of days) c[gradeDay(d).tone] += 1;
  return c;
}

/** The day to preselect in the detail panel: the worst one, most recent on ties. */
export function worstDay(days: QualityDay[]): QualityDay | null {
  let best: QualityDay | null = null;
  let bestScore = -1;
  for (const d of days) {
    const score = d.invalid + d.missing;
    if (score > 0 && score >= bestScore && d.missing < d.expected_hours) {
      best = d;
      bestScore = score;
    }
  }
  return best;
}
