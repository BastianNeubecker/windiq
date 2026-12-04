// Minimal stand-in for the WindIQ API: serves the JSON fixtures in test/fixtures.
// The state is switched with POST /__mode/<normal|stale|down|noruns|nocalc>.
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
  "/api/v1/history": "history.json",
  "/api/v1/changelog": "changelog.json",
  "/api/v1/status": "status.json",
  "/api/v1/runs": "runs.json",
};
const STALE_SINCE = "2026-12-04T13:40:00Z";
let mode = "normal";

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
  if (mode === "nocalc" && url.pathname !== "/api/v1/status") {
    res.writeHead(503, { "content-type": "application/json" }).end('{"detail":"no calculation yet"}');
    return;
  }
  const body = load(file);
  if (mode === "stale") {
    if ("stale" in body) {
      body.stale = true;
      body.stale_since = STALE_SINCE;
    }
  }
  res.writeHead(200, { "content-type": "application/json" }).end(JSON.stringify(body));
});

const port = Number(process.env.FIXTURE_PORT ?? 4010);
server.listen(port, "127.0.0.1", () => console.log(`fixture API on :${port}`));
