import type { ChangelogEntry, HistoryData } from "@/lib/api/schemas";
import { de } from "@/content/de";
import { fmtNumber, tpl } from "@/lib/format";

const ENTITY: Record<string, string> = { mast: "Messmast", site: "Standort", turbine: "Anlage" };

const GAP_POLICY: Record<string, string> = {
  fill: "Monatsmittel und Interpolation",
  extrapolate: "Jahresmittel",
  measured_only: "nur Messwerte",
};

function causeKey(cause: string): string {
  return cause.split(":")[0]!.trim();
}

const CAUSE_LABEL: Record<string, string> = {
  new_measurements: "Neue Messwerte",
  revised_measurements: "Korrigierte Messwerte",
  master_data_changed: "Stammdaten geändert",
  gap_policy_changed: "Lückenregel geändert",
  calculation_changed: "Rechenverfahren geändert",
  method_changed: "Rechenverfahren geändert",
  inputs_changed: "Jahresfenster verschoben",
  initial: "Erstberechnung",
};

function num(v: unknown): number | null {
  return typeof v === "number" && Number.isFinite(v) ? v : null;
}

/** "Neue Messwerte · Eine neue Messstunde übernommen." built from cause list and details. */
export function describeChange(e: Pick<ChangelogEntry, "cause" | "causes" | "details">): {
  label: string;
  detail: string;
} {
  const causes = e.causes.length > 0 ? e.causes : e.cause.split(",").map((c) => c.trim()).filter(Boolean);
  const keys = [...new Set(causes.map(causeKey))];
  if (keys.length === 0) return { label: de.changelog.causes.unknown!, detail: "" };

  const details: string[] = [];
  for (const k of keys) {
    if (k === "initial") details.push(de.changelog.initial);
    if (k === "new_measurements") {
      const n = num(e.details.new_hours);
      if (n !== null) details.push(n === 1 ? de.changelog.newOne : tpl(de.changelog.newMany, { n: fmtNumber(n) }));
    }
    if (k === "revised_measurements") {
      const n = num(e.details.revised_hours);
      if (n !== null) details.push(n === 1 ? de.changelog.revisedOne : tpl(de.changelog.revisedMany, { n: fmtNumber(n) }));
    }
    if (k === "master_data_changed") {
      const changes = Array.isArray(e.details.master_changes) ? e.details.master_changes : [];
      const parts = changes
        .map((c) => {
          if (typeof c !== "object" || c === null) return null;
          const r = c as Record<string, unknown>;
          const name = ENTITY[String(r.entity)] ?? String(r.entity);
          const to = num(r.to_version);
          const from = num(r.from_version);
          if (to === null) return null;
          return from === null ? `${name}: jetzt v${to}` : `${name}: v${from} → v${to}`;
        })
        .filter((p): p is string => p !== null);
      if (parts.length) details.push(`${parts.join(", ")}.`);
    }
    if (k === "method_changed" || k === "calculation_changed") {
      const m = e.details.method_change;
      const r = typeof m === "object" && m !== null ? (m as Record<string, unknown>) : {};
      const from = num(r.from_version);
      const to = num(r.to_version);
      if (from !== null && to !== null) details.push(tpl(de.changelog.method, { from, to }));
    }
    if (k === "gap_policy_changed") {
      const g = e.details.gap_policy_change;
      const r = typeof g === "object" && g !== null ? (g as Record<string, unknown>) : {};
      const from = GAP_POLICY[String(r.from)];
      const to = GAP_POLICY[String(r.to)];
      if (from && to) details.push(tpl(de.changelog.gapPolicy, { from, to }));
    }
  }
  const label = keys.length > 1 ? de.changelog.multiple : (CAUSE_LABEL[keys[0]!] ?? de.changelog.causes.unknown!);
  const detail =
    keys.length > 1
      ? `${keys.map((k) => CAUSE_LABEL[k] ?? k).join(", ")}. ${details.join(" ")}`.trim()
      : details.join(" ");
  return { label, detail };
}

export interface DeltaBar {
  id: number;
  computedAt: string;
  delta: number | null; // null for the first stored calculation
}

/** P50 change per calculation from consecutive history points (oldest first), last `n` only. */
export function p50Deltas(points: HistoryData["points"], n = 40): DeltaBar[] {
  const bars: DeltaBar[] = points.map((p, i) => ({
    id: p.calculation_id,
    computedAt: p.computed_at,
    delta: i === 0 ? null : p.p50_mwh - points[i - 1]!.p50_mwh,
  }));
  return bars.slice(-n);
}

export interface ChangelogView {
  shown: ChangelogEntry[];
  omitted: { from: number; to: number; minP50: number; maxP50: number } | null;
  initial: ChangelogEntry | null;
}

/**
 * Table rows: the newest `head` calculations, a summary line for the rest of the loaded entries
 * and the initial calculation if it is among them. Entries arrive newest first.
 */
export function changelogView(entries: ChangelogEntry[], head = 6): ChangelogView {
  if (entries.length <= head + 1) return { shown: entries, omitted: null, initial: null };
  const shown = entries.slice(0, head);
  const last = entries[entries.length - 1]!;
  const initial = last.previous_calculation_id === null ? last : null;
  const middle = entries.slice(head, initial ? -1 : undefined);
  if (middle.length === 0) return { shown, omitted: null, initial };
  const p50s = middle.map((e) => e.p50_mwh);
  return {
    shown,
    initial,
    omitted: {
      from: middle[middle.length - 1]!.calculation_id,
      to: middle[0]!.calculation_id,
      minP50: Math.min(...p50s),
      maxP50: Math.max(...p50s),
    },
  };
}
