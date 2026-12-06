/**
 * German number and time formatting. All times are shown in UTC.
 * Minus signs use U+2212, units are separated by a no-break space.
 */

export const NBSP = " ";
export const MINUS = "−";

const nfCache = new Map<number, Intl.NumberFormat>();
function nf(digits: number): Intl.NumberFormat {
  let f = nfCache.get(digits);
  if (!f) {
    f = new Intl.NumberFormat("de-DE", {
      minimumFractionDigits: digits,
      maximumFractionDigits: digits,
      useGrouping: true,
    });
    nfCache.set(digits, f);
  }
  return f;
}

/** 7605.2 -> "7.605"; 5.536, 2 -> "5,54"; negative values with a typographic minus. */
export function fmtNumber(value: number, digits = 0): string {
  // Avoid "−0" after rounding.
  const factor = 10 ** digits;
  const rounded = Math.round(value * factor) / factor;
  const v = Object.is(rounded, -0) || rounded === 0 ? 0 : rounded;
  const s = nf(digits).format(Math.abs(v));
  return v < 0 ? `${MINUS}${s}` : s;
}

/** Always signed: +1,98 / −0,29 / 0,00 (zero gets no sign). */
export function fmtSigned(value: number, digits = 0): string {
  const s = fmtNumber(value, digits);
  if (s.startsWith(MINUS)) return s;
  const isZero = Math.round(Math.abs(value) * 10 ** digits) === 0;
  return isZero ? s : `+${s}`;
}

/** Fraction 0.9801 -> "98,0 %". */
export function fmtPercent(fraction: number, digits = 1): string {
  return `${fmtNumber(fraction * 100, digits)}${NBSP}%`;
}

export function fmtMwh(value: number, digits = 0): string {
  return `${fmtNumber(value, digits)}${NBSP}MWh`;
}

export function fmtHours(value: number): string {
  return `${fmtNumber(value, 0)}${NBSP}h`;
}

export function fmtSpeed(value: number, digits = 2): string {
  return `${fmtNumber(value, digits)}${NBSP}m/s`;
}

function utcParts(iso: string | Date) {
  const d = typeof iso === "string" ? new Date(iso) : iso;
  const p = (n: number) => String(n).padStart(2, "0");
  return {
    date: `${p(d.getUTCDate())}.${p(d.getUTCMonth() + 1)}.${d.getUTCFullYear()}`,
    shortDate: `${p(d.getUTCDate())}.${p(d.getUTCMonth() + 1)}.`,
    time: `${p(d.getUTCHours())}:${p(d.getUTCMinutes())}`,
  };
}

/** "04.12.2026" */
export function fmtDate(iso: string | Date): string {
  return utcParts(iso).date;
}
/** "12:10" (UTC) */
export function fmtTime(iso: string | Date): string {
  return utcParts(iso).time;
}
/** "04.12.2026, 12:10 UTC" */
export function fmtDateTime(iso: string | Date): string {
  const p = utcParts(iso);
  return `${p.date}, ${p.time}${NBSP}UTC`;
}
/** "04.12. 12:10" (table cells, UTC stated in the column header) */
export function fmtShortDateTime(iso: string | Date): string {
  const p = utcParts(iso);
  return `${p.shortDate} ${p.time}`;
}

/** Durations for ages: "12 min", "2 h 5 min", "3 d 4 h". */
export function fmtAge(seconds: number): string {
  const s = Math.max(0, Math.round(seconds));
  if (s < 60) return `${s}${NBSP}s`;
  const min = Math.round(s / 60);
  if (min < 60) return `${min}${NBSP}min`;
  const h = Math.floor(min / 60);
  if (h < 48) {
    const rest = min % 60;
    return rest ? `${h}${NBSP}h ${rest}${NBSP}min` : `${h}${NBSP}h`;
  }
  const d = Math.floor(h / 24);
  const rh = h % 24;
  return rh ? `${d}${NBSP}d ${rh}${NBSP}h` : `${d}${NBSP}d`;
}

/** Seconds with two decimals: "0,28 s". */
export function fmtSeconds(seconds: number): string {
  return `${fmtNumber(seconds, 2)}${NBSP}s`;
}

const MONTHS_SHORT = ["Jan", "Feb", "Mär", "Apr", "Mai", "Jun", "Jul", "Aug", "Sep", "Okt", "Nov", "Dez"];
const MONTHS_LONG = [
  "Januar",
  "Februar",
  "März",
  "April",
  "Mai",
  "Juni",
  "Juli",
  "August",
  "September",
  "Oktober",
  "November",
  "Dezember",
];

/** "2026-01" -> { short: "Jan", long: "Januar 2026", year2: "26" } */
export function monthLabel(month: string) {
  const [y, m] = month.split("-").map(Number);
  const i = (m ?? 1) - 1;
  return {
    short: MONTHS_SHORT[i] ?? month,
    long: `${MONTHS_LONG[i] ?? month} ${y}`,
    longName: MONTHS_LONG[i] ?? month,
    year2: String(y).slice(2),
    year: y,
    index: i,
  };
}


/** Fill {placeholders} in a template. Missing keys stay visible so gaps are noticed in review. */
export function tpl(template: string, values: Record<string, string | number>): string {
  return template.replace(/\{([a-z0-9-]+)\}/gi, (m, k: string) =>
    k in values ? String(values[k]) : m,
  );
}

/** "vor 12 min" */
export function fmtAgo(seconds: number): string {
  return `vor ${fmtAge(seconds)}`;
}

/** Long durations in words for sentences: "3 Stunden" from two hours on, otherwise "45 min". */
export function fmtDurationWords(seconds: number): string {
  const h = Math.floor(seconds / 3600);
  if (h >= 48) return `${Math.floor(h / 24)} Tagen`;
  if (h >= 2) return `${h} Stunden`;
  return fmtAge(seconds);
}

/** "5 h 30 min" for incident lengths. */
export function fmtSpan(seconds: number): string {
  const min = Math.max(0, Math.round(seconds / 60));
  const h = Math.floor(min / 60);
  const m = min % 60;
  if (h === 0) return `${m}${NBSP}min`;
  return m ? `${h}${NBSP}h ${m}${NBSP}min` : `${h}${NBSP}h`;
}

/**
 * A point in time relative to `now`: "14:05 UTC" within the last 20 hours, otherwise
 * "05.12., 14:05 UTC".
 */
export function fmtWhen(iso: string, now: number): string {
  const t = Date.parse(iso);
  const p = utcParts(iso);
  return now - t < 20 * 3600 * 1000 ? `${p.time}${NBSP}UTC` : `${p.shortDate}, ${p.time}${NBSP}UTC`;
}

/** "06.12." */
export function fmtShortDate(iso: string | Date): string {
  return utcParts(iso).shortDate;
}

/** "10. bis 12. April" (same month) or "30. März bis 2. April" for two YYYY-MM-DD dates. */
export function fmtDayRange(from: string, to: string): string {
  const [, fm, fd] = from.split("-").map(Number) as [number, number, number];
  const [, tm, td] = to.split("-").map(Number) as [number, number, number];
  const name = (m: number) => MONTHS_LONG[m - 1] ?? "";
  return fm === tm ? `${fd}. bis ${td}. ${name(tm)}` : `${fd}. ${name(fm)} bis ${td}. ${name(tm)}`;
}
