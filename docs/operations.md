# Operations and monitoring

Production is watched from outside by [Better Stack](https://betterstack.com) (free plan).
There are three checks plus error tracking. Each one answers a different question:

| Check | Better Stack resource | Question it answers |
|---|---|---|
| API readiness | Monitor `WindIQ API readiness` (5349015), status check on `https://windiq.neubecker.dev/readyz` | Can the internet reach the API, and can the API reach Postgres? |
| Worker heartbeat | Heartbeat `windiq worker` (547785) | Is the sync/calculation loop still finishing cycles? |
| Data freshness | Monitor `WindIQ data freshness` (5349066), keyword check on `https://windiq.neubecker.dev/api/v1/status` | Is the data we serve current and trustworthy? |
| Errors | Better Stack error tracking (Sentry protocol), `SENTRY_DSN` | Which exceptions occur in `api` and `worker`? |

**Public status page:** <https://windiq-status.betteruptime.com> ("WindIQ Live-Ertragsrechnung",
resources "API", "Datenabruf (Worker)", "Datenaktualität").

The site root is not monitored yet: it returns 503 on purpose until the frontend ships. Add a
monitor (and a status page resource "Web-App") when the `web` service exists.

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
- coverage of the latest calculation below 90 % (extrapolation unreliable).

`down` means no successful sync for 6 h, or no calculation at all. Brief upstream hiccups are
absorbed by the worker's retries and never reach `degraded`, so this does not flap. The
heartbeat covers the case "worker is dead"; this check covers "worker runs but the data is bad".

## Where alerts go

All three checks send **e-mail** to the on-call person of the Better Stack team (the account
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

Changing them: edit `.env` as `deploy`, then `docker compose up -d --no-deps api worker`. This
reuses the `IMAGE_TAG` already in `.env`, so the running image does not change.

## Not set up (yet)

- **Log shipping.** Logs stay in Docker's json-file driver (10 MB x 3 per container). Shipping
  them to Better Stack Telemetry would need a collector (Vector) with access to the Docker
  socket or `/var/lib/docker/containers`, which is root-equivalent and would also read the
  other stacks on the host. Not worth it for this size; revisit with a dedicated host.
- **Certificate and domain expiry alerts**: paid plan only.
