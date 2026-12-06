# WindIQ web

Next.js frontend for the WindIQ Live-Ertragsrechnung. Server components read the backend
(`API_INTERNAL_URL`, default `http://localhost:8000`) and render the page; the browser never
calls the API itself.

```bash
pnpm install
API_INTERNAL_URL=https://windiq.neubecker.dev pnpm dev   # against the live API (read-only)
pnpm lint && pnpm typecheck && pnpm test                  # ESLint, tsc, Vitest
pnpm build && pnpm e2e                                    # Playwright + axe against fixtures
```

## Pages

| Route | Content |
|---|---|
| `/` | Ergebnis: P50, P90 and AEP brutto, the waterfall from measurement to P90, links to the detail pages |
| `/daten` | Daten & Lücken: coverage, a day calendar of filled hours, the gap rule and the three variants |
| `/wind` | Wind & Methode: measurement mast vs. hub height, monthly yield, wind direction, power curve, assumptions and limits |
| `/betrieb` | Betrieb: the last 100 runs, availability from the public Better Stack status page, the last incident |

The header shows a status pill from `/api/v1/status`. Stale data, a failing source, an old
measurement, coverage below the threshold, no calculation yet and an unreachable API each get
their own banner and pill text (`src/lib/domain/state.ts`); all numbers and thresholds come from
the API. Pages render per request (CSP nonce) and refresh themselves every 60 s while the tab is
visible (`AutoRefresh`). Old `?sicht=` links redirect with 308 to the matching page.

"Letzte Störung" on `/betrieb` is derived from the loaded runs when they contain three or more
consecutive failures. Otherwise it shows the documented incident from
`src/content/incident.ts` (taken from `docs/betriebsbericht.md`) and says so below the timeline.

## Layout

- `src/lib/api/` - fetch client (timeout, short data cache, never throws) and zod schemas. Each
  endpoint fails on its own; the page shows a notice in that section only.
- `src/lib/domain/` - pure logic: page state, waterfall, month classification, day calendar,
  wind sectors and power curve, incident from runs. Unit tested.
- `src/content/de.ts` - all German copy in one typed module; `site.ts` holds site facts the API
  does not provide (names, coordinates, rotor diameter); `incident.ts` the documented incident.
- `src/components/` - shell (header, mobile menu, banner, footer) plus one folder per page.
  CSS Modules with the v2 design tokens in `src/app/globals.css`, hand-built charts. Every chart
  has a text alternative and a data table.
- `src/proxy.ts` - per-request CSP nonce and the legacy `?sicht=` redirects. Other security
  headers: `next.config.ts`.

Environment: `API_INTERNAL_URL` (backend, server side only), `API_CACHE_SECONDS` (data cache,
`0` = off), `STATUS_PAGE_JSON_URL` (Better Stack `index.json`, default the public WindIQ status
page).

## Tests

- `test/` - Vitest + Testing Library; fixtures in `test/fixtures` are real API answers.
- `e2e/` - Playwright runs the standalone server against `e2e/fixture-server.mjs`, a small
  stand-in API whose state (normal, stale, failing, old measurement, low coverage, down, no
  runs endpoint, no calculation) the tests switch. It also serves a copy of the status page JSON. `API_CACHE_SECONDS=0` turns off the data cache for that.

## Container

`Dockerfile` builds the standalone output into a non-root image (`node server.js`, port 3000,
healthcheck on `/health`). Production runs it read-only with tmpfs for `/tmp` and
`/app/.next/cache`; see `deploy/README.md`.
