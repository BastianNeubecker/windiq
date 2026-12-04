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

/** Sector where energy share exceeds the hour share the most (the example sentence). */
export function mostEnergeticSector(shares: SectorShare[]): SectorShare | null {
  let best: SectorShare | null = null;
  for (const s of shares) {
    if (s.energyShare === null) continue;
    if (!best || s.energyShare - s.frequency > best.energyShare! - best.frequency) best = s;
  }
  return best;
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
