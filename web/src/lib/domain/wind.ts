import type { PowerCurveData, WindRoseData } from "@/lib/api/schemas";

const SHORT = ["N", "NNO", "NO", "ONO", "O", "OSO", "SO", "SSO", "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW"];
const LONG = [
  "Nord",
  "Nordnordost",
  "Nordost",
  "Ostnordost",
  "Ost",
  "Ostsüdost",
  "Südost",
  "Südsüdost",
  "Süd",
  "Südsüdwest",
  "Südwest",
  "Westsüdwest",
  "West",
  "Westnordwest",
  "Nordwest",
  "Nordnordwest",
];

function point(deg: number): number {
  return Math.round((((deg % 360) + 360) % 360) / 22.5) % 16;
}
export function directionShort(deg: number): string {
  return SHORT[point(deg)]!;
}
export function directionLong(deg: number): string {
  return LONG[point(deg)]!;
}

export interface SectorShare {
  index: number;
  centerDeg: number;
  widthDeg: number;
  hours: number;
  frequency: number; // share of valid hours
  energyMwh: number;
  energyShare: number | null; // null when total energy is 0
  meanHubMs: number | null;
}

export function sectorShares(data: WindRoseData): SectorShare[] {
  const total = data.sectors.reduce((s, x) => s + x.energy_mwh, 0);
  return data.sectors.map((s) => ({
    index: s.index,
    centerDeg: s.center_deg,
    widthDeg: (((s.end_deg - s.start_deg) % 360) + 360) % 360 || 360 / data.sectors.length,
    hours: s.hours,
    frequency: s.frequency,
    energyMwh: s.energy_mwh,
    energyShare: total > 0 ? s.energy_mwh / total : null,
    meanHubMs: s.mean_wind_speed_hub_ms,
  }));
}

/** Lowest wind speed at which the curve reaches rated power. */
export function ratedSpeed(pc: PowerCurveData): number | null {
  const p = pc.curve.find((c) => c.power_kw >= pc.rated_power_kw - 1e-6);
  return p ? p.wind_speed_ms : null;
}

/** Power-law wind profile v(h) = v_ref · (h / h_ref)^α. */
export function profileSpeed(vRef: number, hRef: number, h: number, alpha: number): number {
  return vRef * (h / hRef) ** alpha;
}

export interface SectorWindow {
  indices: number[]; // positions in `shares`, in circular order
  first: SectorShare;
  last: SectorShare;
  energyShare: number;
  hourShare: number;
}

/**
 * The `k` neighbouring sectors with the largest combined energy share (circular). Null without
 * energy or with fewer than `k` sectors.
 */
export function dominantWindow(shares: SectorShare[], k = 4): SectorWindow | null {
  const n = shares.length;
  if (n < k || shares.every((s) => s.energyShare === null)) return null;
  const sorted = [...shares].sort((a, b) => a.centerDeg - b.centerDeg);
  let best: SectorWindow | null = null;
  for (let i = 0; i < n; i++) {
    const idx = Array.from({ length: k }, (_, j) => (i + j) % n);
    const e = idx.reduce((s, j) => s + (sorted[j]!.energyShare ?? 0), 0);
    if (!best || e > best.energyShare + 1e-12) {
      best = {
        indices: idx.map((j) => shares.indexOf(sorted[j]!)),
        first: sorted[idx[0]!]!,
        last: sorted[idx[k - 1]!]!,
        energyShare: e,
        hourShare: idx.reduce((s, j) => s + sorted[j]!.frequency, 0),
      };
    }
  }
  return best;
}

/** Hour-weighted mean hub wind speed of a set of sectors; null without hours or speeds. */
export function meanSpeed(sectors: SectorShare[]): number | null {
  let w = 0;
  let sum = 0;
  for (const s of sectors) {
    if (s.meanHubMs === null || s.hours <= 0) continue;
    w += s.hours;
    sum += s.meanHubMs * s.hours;
  }
  return w > 0 ? sum / w : null;
}

export interface CurveBar {
  speed: number;
  powerKw: number;
  mark: "cutIn" | "rated" | "cutOut" | null;
}

/** Power at every whole m/s from 0 to cut-out (linear between curve points). */
export function powerCurveBars(pc: PowerCurveData): CurveBar[] {
  const pts = [...pc.curve].sort((a, b) => a.wind_speed_ms - b.wind_speed_ms);
  const at = (v: number): number => {
    if (v < pc.cut_in_ms || v > pc.cut_out_ms) return 0;
    const hi = pts.findIndex((p) => p.wind_speed_ms >= v);
    if (hi === -1) return pts[pts.length - 1]?.power_kw ?? 0;
    const b = pts[hi]!;
    if (hi === 0 || b.wind_speed_ms === v) return b.power_kw;
    const a = pts[hi - 1]!;
    return a.power_kw + ((b.power_kw - a.power_kw) * (v - a.wind_speed_ms)) / (b.wind_speed_ms - a.wind_speed_ms);
  };
  const rated = ratedSpeed(pc);
  const max = Math.floor(pc.cut_out_ms);
  const bars: CurveBar[] = [];
  for (let v = 0; v <= max; v++) {
    let mark: CurveBar["mark"] = null;
    if (v === Math.ceil(pc.cut_in_ms)) mark = "cutIn";
    else if (rated !== null && v === Math.ceil(rated)) mark = "rated";
    else if (v === max) mark = "cutOut";
    bars.push({ speed: v, powerKw: Math.max(0, at(v)), mark });
  }
  return bars;
}
