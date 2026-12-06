# Operations and monitoring

Production is watched from outside by [Better Stack](https://betterstack.com) (free plan).
There are four checks plus error tracking. Each one answers a different question:

| Check | Better Stack resource | Question it answers |
|---|---|---|
| API readiness | Monitor `WindIQ API readiness` (5349015), status check on `https://windiq.neubecker.dev/readyz` | Can the internet reach the API, and can the API reach Postgres? |
| Worker heartbeat | Heartbeat `windiq worker` (547785) | Is the sync/calculation loop still finishing cycles? |
| Data freshness | Monitor `WindIQ data freshness` (5349066), keyword check on `https://windiq.neubecker.dev/api/v1/status` | Is the data we serve current and trustworthy? |
| Web page | Monitor `WindIQ web page` (5355558), keyword check on `https://windiq.neubecker.dev/` for `P50 · Jahresertrag nach Verlusten` | Does the page render with data? It answers 200 with an error state when the API is unreachable, so the status code alone says little. |
| Errors | Better Stack error tracking (Sentry protocol), `SENTRY_DSN` | Which exceptions occur in `api` and `worker`? |

**Public status page:** <https://windiq-status.betteruptime.com> ("WindIQ Live-Ertragsrechnung",
resources "API", "Datenabruf (Worker)", "Datenaktualität", "Webseite").

The deploy smoke test checks the same keyword after every rollout.

## Thresholds and why

**API readiness**: checked every 180 s (free-plan minimum; the API accepts 60 s but the plan
caps the effective frequency) from EU, US, AS and AU, with a 60 s confirmation period. `/readyz`
returns 503 when the database is unreachable, so this catches host, Caddy, container and
database outages. TLS errors fail the check because SSL verification is on. (A separate
certificate-expiry alert needs a paid plan; Caddy renews certificates automatically.)

**Worker heartbeat**: the worker requests the heartbeat URL after every successful cycle and
`<url>/fail` after a failed one (`HEARTBEAT_URL`, see `backend/src/windiq/worker.py`). Period
300 s matches `SYNC_INTERVAL_SECONDS`; grace 600 s lets a cycle with upstream retries finish
before it counts as missing. Result: an alert about 15 minutes after the last good cycle, or
right away when a cycle reports `/fail`.

**Data freshness**: alerts when the response body does not contain `{"status":"ok"`. The
response is compact JSON and `status` is the first key, so the leading `{` anchors the match to
the top-level field (the nested `last_run` object also has a `"status":"ok"`). Checked every
180 s with a 300 s confirmation period.

`degraded` deliberately alerts like `down`, because both mean the numbers on the page may be
wrong, which is the one thing a yield calculation must not hide. The API only reports `degraded`
after a slow signal that is already debounced:

- newest measurement older than 2 h,
- 3 consecutive failed runs (about 15 min),
- coverage of the latest calculation below 90 % (gap filling unreliable).

`down` means no successful sync for 6 h, or no calculation at all. Brief upstream hiccups are
absorbed by the worker's retries and never reach `degraded`, so this does not flap. The
heartbeat covers the case "worker is dead"; this check covers "worker runs but the data is bad".

## Logs

All logs of `api`, `worker`, `migrate` and `postgres` go to Better Stack Telemetry, source
**`windiq production`** (id 2870558, platform Vector, region `us`, the only region the account
offers). Search them in Better Stack → Telemetry → Live tail / Explore. Useful fields: `service`
(`api|worker|migrate|postgres`), `level`, `message` (the structlog `event`, e.g.
`cycle_finished`), `release` (git SHA of the image, on every backend line),
`env=production`, `container_name`, `source` (`stdout|stderr`). Fields of structlog's JSON lines
are top-level; non-JSON lines (Postgres, uvicorn start-up) stay in `message`.

**How**: the four services use Docker's `fluentd` logging driver, which sends each line to a
small `vector` container of this stack (`deploy/vector.yaml`, published on `127.0.0.1:24224`
only, 64 MB limit, read-only, non-root, no capabilities). Vector adds `service`/`env`, parses
JSON and posts batches to Better Stack.

**Why not a host collector**: reading `/var/lib/docker/containers` or the Docker socket is
root-equivalent and would also see the neubecker-web and tentasy stacks. The logging driver is
set per container, so Vector receives WindIQ lines only and needs no host access.

**Failure behaviour**: shipping is best effort and never blocks the app. Containers log with
`fluentd-async`, so they start and run even when Vector is down. Vector keeps at most 1000
events in memory and drops new ones when Better Stack is unreachable (batches retried for up to
60 s). Docker's dual logging keeps a local copy (3 x 10 MB per container), so
`docker compose logs` keeps working and is the fallback for gaps.

**Retention**: free plan, 3 GB ingest per month, kept for **3 days**. Current volume is a few
MB per day. Use `docker compose logs` on the server for anything older.

**Credentials**: `/opt/windiq/vector.env` (owner `deploy`, mode 600, not in git) holds
`BETTERSTACK_LOGS_TOKEN` and `BETTERSTACK_LOGS_HOST`. It is a separate file on purpose:
`.env` is the `env_file` of api/worker/migrate, so a token there would reach the app's
environment. Rotate: create a new token for the source in Better Stack, edit the file as
`deploy`, then `docker compose up -d --force-recreate vector`.

**Check shipping**: `docker compose ps vector` (running), `docker compose logs --tail 50 vector`
(sink errors appear as `HTTP error` / `Retrying`; the occasional single retry is a dropped
keep-alive connection and harmless).

## Where alerts go

All four checks send **e-mail** to the on-call person of the Better Stack team (the account
owner). No SMS, calls or push: this is a case-study service without a 24/7 rota. Incidents also
show up on the public status page automatically.

## Runbook

Start on the server:

```bash
ssh neubecker-web
sudo -iu deploy && cd /opt/windiq
docker compose ps
```

**Heartbeat missing or failing** (`windiq worker`)

1. `docker compose logs --tail 200 worker` and look for `cycle_failed`, `http_retry`,
   `heartbeat_failed`.
2. Worker unhealthy or restarting: check memory (`docker stats --no-stream`) and the database
   (`docker compose ps postgres`).
3. Upstream errors (`status_5xx`, auth errors): the WindIQ source API is down or the
   credentials in `.env` changed. Nothing to fix locally; the worker retries every cycle.
4. Cycles succeed but `heartbeat_failed` is logged: outbound HTTPS to Better Stack is blocked, or
   `HEARTBEAT_URL` is wrong.

**Data freshness alert** (status `degraded` or `down`)

1. `curl -s https://windiq.neubecker.dev/api/v1/status | jq '{status, reasons, last_run, consecutive_failures, newest_measurement_age_s}'`
2. The `reasons` field names the cause. Failed runs: continue as for the heartbeat.
   Old measurements while runs succeed: the source has no new data (check `rows_new`).
   Low coverage: gaps in the source data; the calculation is flagged, not wrong.
3. It clears by itself after the next good cycle; no restart needed.

**API down** (`WindIQ API readiness`)

1. `curl -si https://windiq.neubecker.dev/readyz`. 503 with JSON means the database is
   unreachable: `docker compose ps postgres` and `docker compose logs --tail 100 postgres`.
2. 502 or timeout: the `api` container is down or Caddy cannot reach it.
   `docker compose logs --tail 100 api`, then `docker compose up -d api`.
3. TLS or connection error: Caddy (`docker logs --tail 50 neubecker-web-caddy-1`) or the host.
4. Broken after a deploy: roll back with `./deploy.sh <previous-sha>` (see `deploy/README.md`).

**Web page broken** (`/` shows "Rechenstand nicht erreichbar", sections say "konnte nicht
geladen werden", or Caddy answers 502)

1. 502: the `web` container is down. `docker compose ps web`, `docker compose logs --tail 100 web`,
   then `docker compose up -d web`.
2. Page renders with error notices: `web` cannot reach the API or got an unexpected answer.
   `docker compose logs --tail 100 web` shows one JSON line per failed request
   (`api_unreachable`, `api_http_error`, `api_schema_mismatch` with the path). A schema mismatch
   after a backend change means web and backend disagree on a field; roll back both together.
3. Single sections only: that endpoint fails; the rest of the page is meant to stay usable.
   Responses are cached for 60 s, so a fix needs up to a minute to show.

**Clients get HTTP 429** (rate limit): the API limits each client IP to 120 requests/minute
(bursts of 60) and `/api/v1/measurements` additionally to 10/minute (bursts of 10); the answer
carries `Retry-After`. `/healthz`, `/readyz` and clients from loopback/private networks (the
`web` container, healthchecks) are never limited. The limiter is in-process (one uvicorn
process), keyed on the client IP that Caddy forwards, and tracks at most 20 000 buckets. If
many 429s show up in Caddy's log for legitimate traffic, raise `RATE_LIMIT_*` (below).
Beyond 256 concurrent connections uvicorn itself answers 503 (`--limit-concurrency`), and that
includes `/healthz` and `/readyz`. The limit sits far above normal load (the DB pool caps real work
at 10 queries anyway) and only serves as a memory backstop. The container healthcheck needs three
failures 15 s apart before it marks the API unhealthy, and Docker does not restart unhealthy
containers, so a short spike shows up as a readiness alert at most, not as a restart.

**Run status `partial`**: the sync committed, but some input was rejected. `rows_rejected`
counts measurement rows the source models refused (unparseable or out-of-range timestamp,
value too large for its column such as `version`/`wind_direction_deg` > 2^31 or `unit` > 32
characters); the worker logs `measurement_rows_rejected` with the first reason. If a master
data payload (mast, turbine, site) is invalid (wrong shape, NaN/Infinity, out-of-range values),
the previously stored version stays current, `error_message` says `master data rejected,
previous version kept: <entity>: ...` and the worker logs `master_data_rejected`; the next valid
payload is picked up automatically. Rows with an `updated_at` more than 2 h in the future are
stored but never move the sync watermark (`future_updated_at_ignored_for_watermark`). Database
errors are stored in `error_message` without SQL or parameters; the full statement is in the
worker log (`ingest_database_error`).

**New error in error tracking**: open the event in Better Stack; the `component` tag says
`api` or `worker`, and `release` is the git SHA of the image that raised it. Events carry no
request bodies or user data.

**Which release is running?** `curl -s https://windiq.neubecker.dev/healthz` (or the `version`
field of `/api/v1/status`) returns the full git SHA. Every log line carries the same value as
`release`. `deploy.sh` passes the image tag as `WINDIQ_RELEASE` into api, worker and migrate;
locally it defaults to `dev`.

## Configuration

Set in `/opt/windiq/.env` (owner `deploy`, mode 600, never in git):

| Variable | Purpose |
|---|---|
| `HEARTBEAT_URL` | Better Stack heartbeat ping URL (secret: anyone with it can fake liveness) |
| `SENTRY_DSN` | Better Stack error tracking DSN |
| `SENTRY_ENVIRONMENT` | `production`, read by sentry-sdk directly |
| `RATE_LIMIT_ENABLED` | `true` (default) / `false` |
| `RATE_LIMIT_PER_MINUTE`, `RATE_LIMIT_BURST` | Per-IP limit of the API, default 120 and 60 |
| `RATE_LIMIT_MEASUREMENTS_PER_MINUTE`, `RATE_LIMIT_MEASUREMENTS_BURST` | Extra limit for `/api/v1/measurements`, default 10 and 10 |
| `RATE_LIMIT_EXEMPT_NETWORKS` | Comma-separated CIDRs never limited, default loopback and private ranges |

Changing them: edit `.env` as `deploy`, then `docker compose up -d --no-deps api worker`. This
reuses the `IMAGE_TAG` already in `.env`, so the running image does not change.

### Gap policy and calculation method

`GAP_POLICY` selects which of the three always-computed variants is the headline P50/P90:

| Value | Gap hours (missing or rejected) are |
|---|---|
| `fill` (default) | runs of at most 3 h between two valid hours: linearly interpolated hub-height speed through the power curve; all others: mean energy per valid hour of the same UTC calendar month, pooled over the window (both Decembers count); annual mean if that month has fewer than 168 valid hours |
| `extrapolate` | measured sum scaled by 8760 / valid hours (every gap hour gets the annual mean) |
| `measured_only` | left out |

Constants live in `backend/src/windiq/core/aep.py` (`MAX_INTERPOLATION_GAP_HOURS`,
`MIN_VALID_HOURS_FOR_MONTH_FILL`, `MIN_COVERAGE_FOR_EXTRAPOLATION`). `/api/v1/yield` returns
all three variants (`measured_only`, `extrapolated`, `filled`) and the breakdown `gap_fill`;
`/api/v1/yield/monthly` adds `filled_hours`/`filled_mwh` per month.

`CALC_VERSION` in `backend/src/windiq/calc/service.py` is part of the input hash. Bumping it
(or changing `GAP_POLICY`) makes the next worker cycle store a new snapshot with cause
`method_changed: vN→vM` (or `gap_policy_changed: a→b`) and its P50/P90 delta in the
changelog. A `.env` that still pins `GAP_POLICY=extrapolate` keeps the old headline; remove
the line to use the default.

## Not set up (yet)

- **Certificate and domain expiry alerts**: paid plan only.
