import "server-only";
import type { z } from "zod";
import {
  changelogSchema,
  historySchema,
  monthlySchema,
  powerCurveSchema,
  qualitySchema,
  runsSchema,
  statusSchema,
  windRoseSchema,
  yieldSchema,
} from "./schemas";

/** Why a request produced no usable data. Each section maps this to its own fallback. */
export type FailureKind =
  | "unreachable" // network error or timeout
  | "not_found" // 404, e.g. an endpoint this backend release does not have yet
  | "no_calculation" // 503 from a result endpoint: nothing computed yet
  | "http" // any other non-2xx
  | "invalid"; // body did not match the schema

export type Result<T> = { ok: true; data: T } | { ok: false; kind: FailureKind; status?: number };

/**
 * Seconds a response may be reused (Next.js data cache). The worker syncs every 5 min.
 * API_CACHE_SECONDS=0 disables the cache (end-to-end tests switch fixture states).
 */
export const REVALIDATE_S = (() => {
  const v = Number(process.env.API_CACHE_SECONDS ?? 60);
  return Number.isFinite(v) && v >= 0 ? v : 60;
})();
const TIMEOUT_MS = 8_000;

export function apiBaseUrl(): string {
  const raw = process.env.API_INTERNAL_URL ?? "http://localhost:8000";
  const url = new URL(raw); // throws on garbage: a misconfiguration must fail loudly at startup
  if (url.protocol !== "http:" && url.protocol !== "https:") {
    throw new Error(`API_INTERNAL_URL must be http(s), got ${url.protocol}`);
  }
  return url.toString().replace(/\/$/, "");
}

/**
 * GET a JSON endpoint and validate it. Never throws: the caller decides how its section degrades.
 * `acceptErrorBody` lets /status deliver its body with 503 (status "down" is still a valid answer).
 */
export async function getJson<S extends z.ZodType>(
  path: string,
  schema: S,
  opts: { acceptErrorBody?: boolean } = {},
): Promise<Result<z.infer<S>>> {
  let res: Response;
  try {
    res = await fetch(`${apiBaseUrl()}${path}`, {
      headers: { accept: "application/json" },
      signal: AbortSignal.timeout(TIMEOUT_MS),
      ...(REVALIDATE_S > 0 ? { next: { revalidate: REVALIDATE_S } } : { cache: "no-store" as const }),
    });
  } catch (err) {
    console.error(
      JSON.stringify({ event: "api_unreachable", path, error: (err as Error).name ?? "Error" }),
    );
    return { ok: false, kind: "unreachable" };
  }

  if (!res.ok && !(opts.acceptErrorBody && res.status === 503)) {
    if (res.status !== 404) {
      console.error(JSON.stringify({ event: "api_http_error", path, status: res.status }));
    }
    const kind: FailureKind =
      res.status === 404 ? "not_found" : res.status === 503 ? "no_calculation" : "http";
    return { ok: false, kind, status: res.status };
  }

  let body: unknown;
  try {
    body = await res.json();
  } catch {
    console.error(JSON.stringify({ event: "api_invalid_json", path, status: res.status }));
    return { ok: false, kind: "invalid", status: res.status };
  }
  const parsed = schema.safeParse(body);
  if (!parsed.success) {
    console.error(
      JSON.stringify({
        event: "api_schema_mismatch",
        path,
        issues: parsed.error.issues.slice(0, 5).map((i) => `${i.path.join(".")}: ${i.message}`),
      }),
    );
    return { ok: false, kind: "invalid", status: res.status };
  }
  return { ok: true, data: parsed.data };
}

export const RUNS_LIMIT = 8;
export const HISTORY_LIMIT = 500;
export const CHANGELOG_LIMIT = 50;

/** Everything the page shows, fetched in parallel. One failing endpoint only affects its section. */
export async function loadDashboard() {
  const [yieldR, monthly, windRose, powerCurve, quality, history, changelog, status, runs] =
    await Promise.all([
      getJson("/api/v1/yield", yieldSchema),
      getJson("/api/v1/yield/monthly", monthlySchema),
      getJson("/api/v1/yield/wind-rose", windRoseSchema),
      getJson("/api/v1/yield/power-curve", powerCurveSchema),
      getJson("/api/v1/quality", qualitySchema),
      getJson(`/api/v1/history?limit=${HISTORY_LIMIT}`, historySchema),
      getJson(`/api/v1/changelog?limit=${CHANGELOG_LIMIT}`, changelogSchema),
      getJson("/api/v1/status", statusSchema, { acceptErrorBody: true }),
      getJson(`/api/v1/runs?limit=${RUNS_LIMIT}`, runsSchema),
    ]);
  return { yieldR, monthly, windRose, powerCurve, quality, history, changelog, status, runs };
}

export type Dashboard = Awaited<ReturnType<typeof loadDashboard>>;
