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

