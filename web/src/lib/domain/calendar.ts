import type { QualityDay } from "@/lib/api/schemas";

/**
 * Day calendar of the year window. A day's level follows the number of hours that had to be
 * filled (rejected + missing): 0 = all valid, 1 = one to three hours, 2 = more than three.
 */
export type DayLevel = 0 | 1 | 2;

export function filledHours(day: QualityDay): number {
  return day.invalid + day.missing;
}

export function dayLevel(day: QualityDay): DayLevel {
  const n = filledHours(day);
  if (n <= 0) return 0;
  return n <= 3 ? 1 : 2;
}

export interface MonthRow {
  month: string; // YYYY-MM
  daysInMonth: number;
  /** Index = day of month − 1; null for days outside the window. */
  cells: (QualityDay | null)[];
  affectedDays: number;
  filledHours: number;
}

function daysIn(month: string): number {
  const [y, m] = month.split("-").map(Number) as [number, number];
  return new Date(Date.UTC(y, m, 0)).getUTCDate();
}

/** One row per calendar month of the window, oldest first. */
export function monthRows(days: QualityDay[]): MonthRow[] {
  const rows = new Map<string, MonthRow>();
  for (const d of days) {
    const month = d.date.slice(0, 7);
    let row = rows.get(month);
    if (!row) {
      const n = daysIn(month);
      row = { month, daysInMonth: n, cells: Array.from({ length: n }, () => null), affectedDays: 0, filledHours: 0 };
      rows.set(month, row);
    }
    row.cells[Number(d.date.slice(8, 10)) - 1] = d;
    const f = filledHours(d);
    row.filledHours += f;
    if (f > 0) row.affectedDays += 1;
  }
  return [...rows.values()];
}

export function affectedDays(days: QualityDay[]): number {
  return days.filter((d) => filledHours(d) > 0).length;
}

export interface Outage {
  from: string; // first day (YYYY-MM-DD)
  to: string; // last day
  days: number;
  hours: number;
}

/**
 * The longest run of consecutive days with more than three filled hours each, or null if there is
 * none of at least two days. Used for the sentence about where the long outage lies.
 */
export function longestOutage(days: QualityDay[]): Outage | null {
  let best: Outage | null = null;
  let cur: Outage | null = null;
  let prev: number | null = null;
  for (const d of days) {
    const t = Date.parse(`${d.date}T00:00:00Z`);
    const heavy = dayLevel(d) === 2;
    const contiguous = prev !== null && t - prev === 86_400_000;
    if (heavy) {
      if (cur && contiguous) {
        cur.to = d.date;
        cur.days += 1;
        cur.hours += filledHours(d);
      } else {
        cur = { from: d.date, to: d.date, days: 1, hours: filledHours(d) };
      }
      if (!best || cur.hours > best.hours) best = { ...cur };
    } else {
      cur = null;
    }
    prev = t;
  }
  return best && best.days >= 2 ? best : null;
}
