import type { MonthlyData } from "@/lib/api/schemas";

export type PartialKind = "start" | "current" | null;

export interface MonthRow {
  month: string; // YYYY-MM
  grossMwh: number;
  validHours: number;
  /** Gap hours of the month and the energy the fill policy assigned to them (0 if not reported). */
  filledHours: number;
  filledMwh: number;
  partial: PartialKind;
}

function monthBounds(month: string): { start: number; end: number } {
  const [y, m] = month.split("-").map(Number) as [number, number];
  return { start: Date.UTC(y, m - 1, 1), end: Date.UTC(y, m, 1) };
}

/**
 * Mark months the window [windowStart, windowEnd) does not fully contain. The first month is
 * cut at the window start, the last one is still running. Both must not enter a monthly mean.
 */
export function classifyMonths(
  months: MonthlyData["months"],
  windowStart: string,
  windowEnd: string,
): MonthRow[] {
  const ws = Date.parse(windowStart);
  const we = Date.parse(windowEnd);
  return months.map((m) => {
    const { start, end } = monthBounds(m.month);
    let partial: PartialKind = null;
    if (start < ws) partial = "start";
    else if (end > we) partial = "current";
    return {
      month: m.month,
      grossMwh: m.gross_measured_mwh,
      validHours: m.valid_hours,
      filledHours: m.filled_hours ?? 0,
      filledMwh: m.filled_mwh ?? 0,
      partial,
    };
  });
}

/** Arithmetic mean of fully contained months; null if there is none. */
export function meanOfFullMonths(rows: MonthRow[]): { mean: number; from: string; to: string; count: number } | null {
  const full = rows.filter((r) => r.partial === null);
  if (full.length === 0) return null;
  const mean = full.reduce((s, r) => s + r.grossMwh, 0) / full.length;
  return { mean, from: full[0]!.month, to: full[full.length - 1]!.month, count: full.length };
}
