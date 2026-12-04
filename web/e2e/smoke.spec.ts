import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

const FIXTURE = "http://127.0.0.1:4010";

async function setMode(page: Page, mode: string) {
  const r = await page.request.post(`${FIXTURE}/__mode/${mode}`);
  expect(r.status()).toBe(204);
}

function collectErrors(page: Page) {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("console", (m) => {
    if (m.type() === "error") errors.push(m.text());
  });
  return errors;
}

test.afterEach(async ({ page }) => setMode(page, "normal"));

const ROLES = [
  { sicht: "uebersicht", label: "Übersicht", first: "Vom Messwert zum P90" },
  { sicht: "gutachter", label: "Gutachter", first: "Vom Messwert zum P90" },
  { sicht: "projektierer", label: "Projektierer", first: "Vom Mast zur Nabe" },
  { sicht: "bank", label: "Bank", first: "Vom Messwert zum P90" },
  { sicht: "betrieb", label: "Betrieb", first: "Betrieb der Live-Rechnung" },
];

for (const r of ROLES) {
  test(`role view ${r.sicht} renders all sections`, async ({ page }) => {
    const errors = collectErrors(page);
    const res = await page.goto(`/?sicht=${r.sicht}`);
    expect(res?.status()).toBe(200);
    await expect(page.getByRole("link", { name: r.label, exact: true })).toHaveAttribute("aria-current", "page");
    await expect(page.locator("h2").first()).toContainText(r.first);
    await expect(page.locator("main section[id]")).toHaveCount(8); // key figures + 7 sections
    await expect(page.getByText("7.596").first()).toBeVisible();
    await expect(page.locator("main h2 .visually-hidden").first()).toHaveText(/^02/);
    expect(errors).toEqual([]);
  });
}

test("bank view leads with P90", async ({ page }) => {
  await page.goto("/?sicht=bank");
  await expect(page.getByTestId("p90-hero")).toHaveText("6.622");
  await expect(page.getByRole("img", { name: /Überschreitungswerte/ })).toBeVisible();
});

test("derivation shows the gap filling and compares the gap rules", async ({ page }) => {
  await page.goto("/?sicht=gutachter");
  const table = page.getByRole("table", { name: "Vergleich der Lückenregeln" });
  await expect(table).toBeVisible();
  await expect(table.getByRole("row", { name: /Monatsmittel und Interpolation · verwendet/ })).toContainText("8.501");
  await expect(table.getByRole("row", { name: /Jahresmittel/ })).toContainText("8.513");
  await expect(page.getByText("Interpolation kurzer Lücken, 102 h").first()).toBeVisible();
  await expect(page.locator("#methodik")).toContainText("Lücken bis 3 Stunden mit gültigen Nachbarstunden");
});

test("role switch works without JavaScript", async ({ browser }) => {
  const ctx = await browser.newContext({ javaScriptEnabled: false });
  const page = await ctx.newPage();
  await page.goto("/");
  await page.getByRole("navigation", { name: "Ansicht wählen" }).getByRole("link", { name: "Betrieb" }).click();
  await expect(page).toHaveURL(/sicht=betrieb/);
  await expect(page.locator("h2").first()).toContainText("Betrieb der Live-Rechnung");
  await ctx.close();
});

test("wind rose toggle is keyboard operable", async ({ page }) => {
  await page.goto("/");
  const energy = page.getByRole("button", { name: "Energieanteil" });
  await energy.focus();
  await page.keyboard.press("Enter");
  await expect(energy).toHaveAttribute("aria-pressed", "true");
});

test("stale state shows banner and pill, keeps the last calculation", async ({ page }) => {
  await setMode(page, "stale");
  await page.goto("/");
  await expect(page.getByTestId("stale-banner")).toContainText("Ergebnisstand veraltet");
  await expect(page.getByTestId("stale-banner")).toContainText("Seit 04.12.2026, 13:40 UTC als veraltet gemeldet");
  await expect(page.getByRole("link", { name: /veraltet seit 13:40 UTC/ }).first()).toBeAttached();
  await expect(page.getByTestId("p50-value")).toHaveText("7.596");
});

test("missing /runs endpoint hides only the runs table", async ({ page }) => {
  await setMode(page, "noruns");
  await page.goto("/?sicht=betrieb");
  await expect(page.getByText("Betriebsstatus ok")).toBeVisible();
  await expect(page.getByRole("table", { name: /Abrufläufe/ })).toHaveCount(0);
});

test("unreachable backend renders an error state, not a blank page", async ({ page }) => {
  await setMode(page, "down");
  const res = await page.goto("/");
  expect(res?.status()).toBe(200);
  await expect(page.getByTestId("page-error")).toContainText("Rechenstand nicht erreichbar");
  await expect(page.getByRole("navigation", { name: "Ansicht wählen" })).toBeVisible();
  await expect(page.getByText("Status unbekannt").first()).toBeAttached();
  await expect(page.getByText("Dieser Bereich konnte nicht geladen werden.").first()).toBeVisible();
});

test("no calculation yet is explained", async ({ page }) => {
  await setMode(page, "nocalc");
  await page.goto("/");
  await expect(page.getByTestId("page-error")).toContainText("Noch keine Rechnung vorhanden");
});

test("security headers are set", async ({ page }) => {
  const res = await page.goto("/");
  const h = res!.headers();
  expect(h["content-security-policy"]).toContain("frame-ancestors 'none'");
  expect(h["content-security-policy"]).toMatch(/script-src 'self' 'nonce-[^']+' 'strict-dynamic'/);
  expect(h["x-content-type-options"]).toBe("nosniff");
  expect(h["referrer-policy"]).toBe("strict-origin-when-cross-origin");
  expect(h["x-powered-by"]).toBeUndefined();
});

test("health endpoint answers", async ({ request }) => {
  const r = await request.get("/health");
  expect(r.status()).toBe(200);
  expect(await r.json()).toEqual({ status: "ok" });
});

for (const [name, width, path] of [
  ["desktop overview", 1440, "/"],
  ["desktop bank", 1440, "/?sicht=bank"],
  ["mobile overview", 390, "/"],
] as const) {
  test(`accessibility and layout: ${name}`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    await page.goto(path);
    const scrollWidth = await page.evaluate(() => document.documentElement.scrollWidth);
    expect(scrollWidth).toBeLessThanOrEqual(width);
    const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
    const summary = results.violations.map((v) => `${v.id}: ${v.nodes.length} × ${v.nodes[0]?.target.join(" ")}`);
    expect(summary).toEqual([]);
  });
}
