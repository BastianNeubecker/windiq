import { defineConfig, devices } from "@playwright/test";

const FIXTURE_PORT = 4010;
const WEB_PORT = 3210;

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  workers: 1, // the fixture API holds one global state
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? [["github"], ["list"]] : "list",
  use: { baseURL: `http://127.0.0.1:${WEB_PORT}`, trace: "retain-on-failure" },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: [
    {
      command: `node e2e/fixture-server.mjs`,
      env: { FIXTURE_PORT: String(FIXTURE_PORT) },
      url: `http://127.0.0.1:${FIXTURE_PORT}/api/v1/status`,
      reuseExistingServer: !process.env.CI,
    },
    {
      // The standalone production server, as in the Docker image (`pnpm build` first).
      command: "node scripts/start-standalone.mjs",
      env: {
        PORT: String(WEB_PORT),
        HOSTNAME: "127.0.0.1",
        API_INTERNAL_URL: `http://127.0.0.1:${FIXTURE_PORT}`,
        API_CACHE_SECONDS: "0",
        STATUS_PAGE_JSON_URL: `http://127.0.0.1:${FIXTURE_PORT}/status-page/index.json`,
      },
      url: `http://127.0.0.1:${WEB_PORT}/health`,
      reuseExistingServer: !process.env.CI,
      timeout: 60_000,
    },
  ],
});
