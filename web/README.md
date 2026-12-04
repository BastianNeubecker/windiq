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

## Layout

- `src/lib/api/` - fetch client (timeout, 60 s data cache, never throws) and zod schemas. Each
  endpoint fails on its own; the page shows a notice in that section only.
- `src/lib/domain/` - pure logic: role layouts, waterfall, month classification, quality
  calendar grading, changelog wording, run outcomes. Unit tested.
- `src/content/de.ts` - all German copy in one typed module; `site.ts` holds site facts the API
  does not provide (names, coordinates, rotor diameter).
- `src/components/` - one component per section, CSS Modules, hand-built charts. Every chart has
  a text alternative and a data table.
- `src/proxy.ts` - per-request CSP nonce. Other security headers: `next.config.ts`.

Views: `?sicht=uebersicht|gutachter|projektierer|bank|betrieb`. A view changes order and
emphasis, never which numbers are shown.

## Tests

- `test/` - Vitest + Testing Library; fixtures in `test/fixtures` are real API answers.
- `e2e/` - Playwright runs the standalone server against `e2e/fixture-server.mjs`, a small
  stand-in API whose state (normal, stale, down, no runs endpoint, no calculation) the tests
  switch. `API_CACHE_SECONDS=0` turns off the data cache for that.

## Container

`Dockerfile` builds the standalone output into a non-root image (`node server.js`, port 3000,
healthcheck on `/health`). Production runs it read-only with tmpfs for `/tmp` and
`/app/.next/cache`; see `deploy/README.md`.
