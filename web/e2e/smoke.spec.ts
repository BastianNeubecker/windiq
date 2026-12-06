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

const PAGES = [
  { path: "/", nav: "Ergebnis", heading: "Vom Messwert zum P90." },
  { path: "/daten", nav: "Daten & Lücken", heading: "Wo die Lücken liegen." },
  { path: "/wind", nav: "Wind & Methode", heading: "Vom Mast zur Nabe." },
  { path: "/betrieb", nav: "Betrieb", heading: "Letzte Läufe." },
];

for (const p of PAGES) {
  test(`${p.path} renders without errors and marks its nav item`, async ({ page }) => {
    const errors = collectErrors(page);
    const res = await page.goto(p.path);
    expect(res?.status()).toBe(200);
    const nav = page.getByRole("navigation", { name: "Hauptnavigation" }).first();
    await expect(nav.getByRole("link", { name: p.nav, exact: true })).toHaveAttribute("aria-current", "page");
    await expect(page.getByRole("heading", { level: 2, name: p.heading })).toBeVisible();
    await expect(page.getByTestId("status-pill").first()).toHaveText("Live · Daten aktuell");
    await expect(page.getByText("Mit KI-Unterstützung durch Claude und Codex entwickelt.", { exact: false })).toBeVisible();
    expect(errors).toEqual([]);
  });
}

test("start page carries the monitored P50 label and the result", async ({ page, request }) => {
  const html = await (await request.get("/")).text();
  expect(html).toContain("P50 · Jahresertrag nach Verlusten");
  expect(html).not.toContain('data-testid="page-error"');
  await page.goto("/");
  await expect(page.getByTestId("p50-value")).toHaveText("7.596");
  await expect(page.getByText("6.622").first()).toBeVisible();
  await expect(page.getByRole("table", { name: /Wasserfall/ })).toBeAttached();
  await expect(page.getByText(/Verluste multiplikativ: 8\.501 × 0,97 × 0,98 × 0,94 = 7\.596/)).toBeVisible();
});

test("header navigation moves between the four pages", async ({ page }) => {
  await page.goto("/");
  const nav = page.getByRole("navigation", { name: "Hauptnavigation" }).first();
  await nav.getByRole("link", { name: "Daten & Lücken" }).click();
  await expect(page).toHaveURL(/\/daten$/);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("98,0 % der Stunden gültig.");
  await nav.getByRole("link", { name: "Wind & Methode" }).click();
  await expect(page).toHaveURL(/\/wind$/);
  await nav.getByRole("link", { name: "Betrieb" }).click();
  await expect(page).toHaveURL(/\/betrieb$/);
  await page.getByRole("link", { name: "← Ergebnis" }).click();
  await expect(page).toHaveURL(/\/$/);
});

test("Daten & Lücken shows coverage, calendar and the variant comparison", async ({ page }) => {
  await page.goto("/daten");
  await expect(page.getByText("8.586 von 8.760 Stunden im Fenster sind verwertbar.", { exact: false })).toBeVisible();
  await expect(page.getByText("91 von 366 Tagen betroffen").or(page.getByText(/von 366 Tagen betroffen/))).toBeVisible();
  const table = page.getByRole("table", { name: "Drei Varianten, ein Ergebnis." });
  await expect(table.getByRole("row", { name: /Gefüllt · verwendet/ })).toContainText("8.501");
  await expect(table.getByRole("row", { name: /Hochgerechnet/ })).toContainText("8.513");
  await expect(page.getByText(/Das betrifft 102 Stunden/)).toBeVisible();
});

test("Wind & Methode shows profile, months, sectors and assumptions", async ({ page }) => {
  await page.goto("/wind");
  await expect(page.getByRole("heading", { level: 1 })).toContainText("auf Nabenhöhe.");
  await expect(page.getByRole("figure").filter({ hasText: /Windprofil vom Messmast zur Nabe/ }).first()).toBeAttached();
  await expect(page.getByRole("table", { name: /Bruttoertrag je Monat/ })).toBeAttached();
  await expect(page.getByRole("table", { name: /Richtungssektoren/ }).first()).toBeVisible();
  await expect(page.getByText(/P50 × \(1 − 1,2816 × 0,10\)/)).toBeVisible();
});

test("Betrieb shows status strip, runs, availability and the last incident", async ({ page }) => {
  await page.goto("/betrieb");
  await expect(page.getByTestId("status-strip")).toContainText("OK");
  await expect(page.getByRole("table", { name: /Abrufläufe/ })).toBeVisible();
  await expect(page.getByText("Datenabruf")).toBeVisible();
  await expect(page.getByText("93,3 %")).toBeVisible();
  await expect(page.getByRole("link", { name: /Zur Statusseite/ })).toHaveAttribute("href", "https://windiq-status.betteruptime.com");
  await expect(page.getByTestId("incident")).toHaveAttribute("data-source", "report");
  await expect(page.getByTestId("incident")).toContainText("Quelle nicht erreichbar");
});

test("missing /runs endpoint degrades only the runs block", async ({ page }) => {
  await setMode(page, "noruns");
  await page.goto("/betrieb");
  await expect(page.getByTestId("status-strip")).toContainText("OK");
  await expect(page.getByRole("table", { name: /Abrufläufe/ })).toHaveCount(0);
  await expect(page.getByText("Dieser Bereich konnte nicht geladen werden.", { exact: false })).toBeVisible();
});

test("legacy role views redirect to the matching page", async ({ page }) => {
  for (const [sicht, path] of [
    ["uebersicht", "/"],
    ["gutachter", "/daten"],
    ["projektierer", "/wind"],
    ["bank", "/"],
    ["betrieb", "/betrieb"],
  ] as const) {
    const res = await page.request.get(`/?sicht=${sicht}`, { maxRedirects: 0 });
    expect(res.status()).toBe(308);
    expect(new URL(res.headers()["location"]!, "http://x").pathname).toBe(path);
  }
  await page.goto("/?sicht=gutachter");
  await expect(page).toHaveURL(/\/daten$/);
  for (const sicht of ["foo", "constructor", "__proto__"]) {
    const res = await page.request.get(`/?sicht=${sicht}`, { maxRedirects: 0 });
    expect(res.status()).toBe(308);
    expect(new URL(res.headers()["location"]!, "http://x").pathname).toBe("/");
  }
  const sub = await page.request.get("/wind?sicht=gutachter", { maxRedirects: 0 });
  expect(sub.status()).toBe(200);
});

test("mobile menu opens, traps focus, closes on Escape and on navigation", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  const toggle = page.getByRole("button", { name: "Menü öffnen" });
  await expect(toggle).toHaveAttribute("aria-expanded", "false");
  await toggle.click();
  const dialog = page.getByRole("dialog", { name: "Navigation" });
  await expect(dialog).toBeVisible();
  await expect(toggle).toHaveAttribute("aria-expanded", "true");
  await expect(dialog.getByText("7.596 MWh/a P50")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(dialog).toBeHidden();
  await expect(toggle).toBeFocused();
  await toggle.click();
  await dialog.getByRole("link", { name: /Betrieb/ }).click();
  await expect(page).toHaveURL(/\/betrieb$/);
  await expect(page.getByRole("dialog", { name: "Navigation" })).toBeHidden();
});

test("stale: banner and pill, numbers kept and muted", async ({ page }) => {
  await setMode(page, "stale");
  await page.goto("/");
  await expect(page.getByTestId("state-banner")).toContainText(/Ergebnisstand veraltet seit .*13:40\sUTC/);
  await expect(page.getByTestId("status-pill").first()).toContainText(/Daten veraltet · seit .*13:40\sUTC/);
  await expect(page.getByTestId("hero")).toHaveAttribute("data-state", "stale");
  await expect(page.getByTestId("p50-value")).toHaveText("7.596");
  await page.goto("/daten");
  await expect(page.getByTestId("state-banner")).toBeVisible();
});

test("failing source: red banner with real failure count and a derived incident", async ({ page }) => {
  await setMode(page, "failing");
  await page.goto("/");
  const banner = page.getByTestId("state-banner");
  await expect(banner).toHaveAttribute("data-tone", "red");
  await expect(banner).toContainText(/seit .*12:15\sUTC fehl/);
  await expect(banner).toContainText("12 Läufe in Folge fehlgeschlagen");
  await expect(page.getByTestId("status-pill").first()).toContainText("Quelle gestört");
  await page.goto("/betrieb");
  await expect(page.getByTestId("incident")).toHaveAttribute("data-source", "runs");
  await expect(page.getByTestId("incident")).toContainText("Läuft noch");
});

test("old measurement: amber banner names the age", async ({ page }) => {
  await setMode(page, "measold");
  await page.goto("/");
  await expect(page.getByTestId("state-banner")).toContainText("Seit 3 Stunden keine neue Messstunde.");
  await expect(page.getByTestId("status-pill").first()).toContainText("letzte Messung vor 3 h");
});

test("coverage below the threshold flags the result as uncertain", async ({ page }) => {
  await setMode(page, "lowcov");
  await page.goto("/");
  await expect(page.getByTestId("state-banner")).toContainText("Nur 87,4 % der Stunden im Fenster sind gültig. Die Schwelle liegt bei 90 %.");
  await expect(page.getByTestId("status-pill").first()).toContainText("Abdeckung 87,4 % · Ergebnis unsicher");
  await expect(page.getByRole("heading", { level: 1 })).toContainText("unsicher");
  await expect(page.getByTestId("state-banner").getByRole("link", { name: /Daten & Lücken/ })).toHaveAttribute("href", "/daten");
});

test("unreachable backend renders an error state on every page, not a blank page", async ({ page }) => {
  await setMode(page, "down");
  for (const path of ["/", "/daten", "/wind", "/betrieb"]) {
    const res = await page.goto(path);
    expect(res?.status()).toBe(200);
    await expect(page.getByTestId("status-pill").first()).toHaveText("Status unbekannt");
    if (path !== "/betrieb") await expect(page.getByTestId("page-error")).toContainText("Rechenstand nicht erreichbar");
  }
  const html = await (await page.request.get("/")).text();
  expect(html).not.toContain("P50 · Jahresertrag nach Verlusten");
});

test("no calculation yet is explained", async ({ page }) => {
  await setMode(page, "nocalc");
  await page.goto("/");
  await expect(page.getByTestId("page-empty")).toContainText("Noch keine Rechnung.");
  await expect(page.getByTestId("status-pill").first()).toHaveText("Erster Abruf läuft");
});

test("security headers are set", async ({ page }) => {
  for (const path of ["/", "/betrieb"]) {
    const res = await page.goto(path);
    const h = res!.headers();
    expect(h["content-security-policy"]).toContain("frame-ancestors 'none'");
    expect(h["content-security-policy"]).toMatch(/script-src 'self' 'nonce-[^']+' 'strict-dynamic'/);
    expect(h["content-security-policy"]).toContain("font-src 'self'");
    expect(h["x-content-type-options"]).toBe("nosniff");
    expect(h["referrer-policy"]).toBe("strict-origin-when-cross-origin");
    expect(h["x-powered-by"]).toBeUndefined();
  }
});

test("health endpoint answers", async ({ request }) => {
  const r = await request.get("/health");
  expect(r.status()).toBe(200);
  expect(await r.json()).toEqual({ status: "ok" });
});

for (const width of [1440, 390]) {
  for (const p of PAGES) {
    test(`accessibility and layout: ${p.path} at ${width}`, async ({ page }) => {
      await page.setViewportSize({ width, height: 900 });
      await page.goto(p.path);
      const scrollWidth = await page.evaluate(() => document.documentElement.scrollWidth);
      expect(scrollWidth).toBeLessThanOrEqual(width);
      const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
      const summary = results.violations.map((v) => `${v.id}: ${v.nodes.length} × ${v.nodes[0]?.target.join(" ")}`);
      expect(summary).toEqual([]);
    });
  }
}

for (const mode of ["stale", "failing", "lowcov", "down", "nocalc"]) {
  test(`accessibility in state ${mode}`, async ({ page }) => {
    await setMode(page, mode);
    await page.setViewportSize({ width: 390, height: 900 });
    await page.goto("/");
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
    await page.setViewportSize({ width: 1440, height: 900 });
    const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
    expect(results.violations.map((v) => `${v.id}: ${v.nodes[0]?.target.join(" ")}`)).toEqual([]);
  });
}
