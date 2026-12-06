// Minimal stand-in for the WindIQ API and the Better Stack status page JSON, serving the
// fixtures in test/fixtures. The state is switched with POST /__mode/<mode>:
//   normal | stale | failing | measold | lowcov | down | noruns | nocalc
import { readFileSync } from "node:fs";
import { createServer } from "node:http";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const dir = join(dirname(fileURLToPath(import.meta.url)), "..", "test", "fixtures");
const load = (name) => JSON.parse(readFileSync(join(dir, name), "utf8"));
const routes = {
  "/api/v1/yield": "yield.json",
  "/api/v1/yield/monthly": "yield_monthly.json",
  "/api/v1/yield/wind-rose": "yield_wind-rose.json",
  "/api/v1/yield/power-curve": "yield_power-curve.json",
  "/api/v1/quality": "quality.json",
  "/api/v1/status": "status.json",
  "/api/v1/runs": "runs.json",
  "/status-page/index.json": "statuspage.json",
};
const STALE_SINCE = "2026-12-04T13:40:00Z";
const FAILING_SINCE = "2026-12-04T12:15:00Z";
let mode = "normal";

/** 8 successful runs, then 12 failed ones (newest first), as during an outage of the source. */
function failingRuns() {
  const items = [];
  const t0 = Date.parse("2026-12-04T11:35:00Z");
  for (let i = 0; i < 20; i++) {
    const start = new Date(t0 + i * 300_000);
    const failed = i >= 8;
    items.push({
      id: 270 + i,
      started_at: start.toISOString(),
      finished_at: new Date(start.getTime() + (failed ? 45_000 : 300)).toISOString(),
      duration_s: failed ? 45 : 0.3,
      status: failed ? "failed" : "ok",
      trigger: "worker",
      sync_mode: "incremental",
      rows_seen: failed ? 0 : 1,
      rows_new: failed ? 0 : i % 12 === 0 ? 1 : 0,
      rows_revised: 0,
      rows_rejected: 0,
      http_requests: failed ? 6 : 4,
      http_errors: failed ? 6 : 0,
      retries: failed ? 5 : 0,
      calculation_status: failed ? null : i % 12 === 0 ? "created" : "unchanged",
      error_message: failed ? "ConnectError: token endpoint unreachable" : null,
      calculation_error: null,
    });
  }
  return { items: items.reverse(), summary_24h: { runs: 288, failed: 12, http_requests: 1300, http_errors: 80, retries: 70, new_calculations: 20 } };
}

function adjust(path, body) {
  if (mode === "stale" && "stale" in body) {
    body.stale = true;
    body.stale_since = STALE_SINCE;
  }
  if (mode === "failing") {
    if ("stale" in body) {
      body.stale = true;
      body.stale_since = FAILING_SINCE;
    }
    if (path === "/api/v1/status") {
      body.status = "degraded";
      body.reasons = ["12 consecutive failed runs"];
      body.consecutive_failures = 12;
      body.failed_runs_24h = 12;
    }
    if (path === "/api/v1/runs") return failingRuns();
  }
  if (mode === "measold" && path === "/api/v1/status") {
    body.status = "degraded";
    body.reasons = ["newest measurement is older than 2 h"];
    body.newest_measurement_age_s = 10_800;
  }
  if (mode === "lowcov") {
    if (path === "/api/v1/yield") {
      body.coverage = 0.874;
      body.coverage_sufficient = false;
      body.valid_hours = 7656;
    }
    if (path === "/api/v1/status") {
      body.status = "degraded";
      body.reasons = ["coverage 87.4% is below the 90% minimum for a reliable extrapolation"];
    }
  }
  return body;
}

const server = createServer((req, res) => {
  const url = new URL(req.url ?? "/", "http://x");
  if (req.method === "POST" && url.pathname.startsWith("/__mode/")) {
    mode = url.pathname.slice("/__mode/".length);
    res.writeHead(204).end();
    return;
  }
  if (mode === "down" && url.pathname.startsWith("/api/")) {
    req.socket.destroy(); // connection reset, like an unreachable backend
    return;
  }
  const file = routes[url.pathname];
  if (!file || (mode === "noruns" && url.pathname === "/api/v1/runs")) {
    res.writeHead(404, { "content-type": "application/json" }).end('{"detail":"Not Found"}');
    return;
  }
  if (mode === "nocalc" && url.pathname.startsWith("/api/") && url.pathname !== "/api/v1/status") {
    res.writeHead(503, { "content-type": "application/json" }).end('{"detail":"no calculation yet"}');
    return;
  }
  let body = load(file);
  if (mode === "nocalc" && url.pathname === "/api/v1/status") {
    Object.assign(body, { status: "down", reasons: ["no calculation available"], calculation_id: null, calculation_computed_at: null, calculation_age_s: null });
  }
  body = adjust(url.pathname, body);
  res.writeHead(200, { "content-type": "application/json" }).end(JSON.stringify(body));
});

const port = Number(process.env.FIXTURE_PORT ?? 4010);
server.listen(port, "127.0.0.1", () => console.log(`fixture API on :${port}`));
