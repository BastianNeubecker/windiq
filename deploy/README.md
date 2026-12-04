# Production deployment

WindIQ runs at **https://windiq.neubecker.dev** on a shared Hetzner host (Ubuntu, 4 GB RAM) that
also serves other production sites. Everything for WindIQ lives in `/opt/windiq`.

## Architecture

```
Internet ──443──> Caddy (neubecker-web-caddy-1, /opt/neubecker-web, shared, automatic TLS)
                    │  docker network windiq_edge (172.31.250.0/28: Caddy at .2 + WindIQ only)
                    ├─ /api/*, /healthz, /readyz, /docs, /openapi.json ─> windiq-api:8000
                    └─ everything else ─> windiq-web:3000 (Next.js)

/opt/windiq (compose project "windiq", network windiq_internal)
  postgres  postgres:17-alpine, volume windiq_pgdata, no host port        256 MB
  migrate   alembic upgrade head (one-shot, before every rollout)          256 MB
  api       uvicorn, healthcheck on /readyz                                256 MB
  worker    python -m windiq.worker (sync every 300 s), healthcheck --check 256 MB
  web       Next.js standalone (node server.js), healthcheck on /health;   256 MB
            on internal (calls http://api:8000) and edge (alias windiq-web)
  vector    log shipper: fluentd driver of the above -> Better Stack           64 MB
            (127.0.0.1:24224 only, own network, see docs/operations.md "Logs")
```

- **Edge network**: `windiq_edge` is an external bridge network (subnet `172.31.250.0/28`, gateway `.1`,
  dynamic range `.8/29`) that only the shared Caddy and WindIQ's public services join.
  WindIQ is *not* on `neubecker-web_default`, so containers of other stacks cannot reach the
  API or forge `X-Forwarded-For`; uvicorn trusts forwarded headers only from Caddy's fixed
  address `172.31.250.2` (`FORWARDED_ALLOW_IPS`). The Caddy container belongs to the
  neubecker-web compose project, whose `compose.yaml` declares `windiq_edge` as an external
  network with `ipv4_address: 172.31.250.2`, so the attachment survives a recreate there. The
  network itself is ours: it must exist before neubecker-web's `docker compose up` (otherwise
  Caddy does not start). On a fresh host: `./deploy.sh --edge-only` as `deploy` creates it and
  then stops with "Caddy container not found" (expected), start neubecker-web, run it again.
  `deploy.sh` still re-attaches Caddy idempotently on every deploy as a safety net.

- One image `ghcr.io/bastianneubecker/windiq-backend:<git sha>` (plus `main`) for api, worker
  and migrate, and `ghcr.io/bastianneubecker/windiq-web:<git sha>` for web, built from the same
  commit and always deployed and rolled back with the same tag. Containers run read-only, non-root, all capabilities dropped; logs go through
  the `fluentd` driver to `vector` (Better Stack) with a local dual-logging copy, 3 x 10 MB per
  container.
- `.github/workflows/deploy.yml` runs only for `main` and only after CI passed for that exact
  commit: triggered by `workflow_run` when the `CI` workflow completes successfully for a push
  to `main` (skipped if `main` has moved on meanwhile; the newer commit deploys), or by manual
  dispatch on `main`, which first checks via the API that CI succeeded for the SHA. The
  `production` environment additionally only accepts deployments from `main`. Then: build
  and push both images for that SHA → deploy (joins the tailnet as `tag:ci`,
  SSH to `deploy@100.100.101.1`, copies `docker-compose.prod.yml`, `Caddyfile.windiq`,
  `vector.yaml`, `deploy.sh`, `backup.sh`, runs `deploy.sh <sha>`) → smoke test of `/readyz`, `/api/v1/status` and `/` (must
  contain the rendered P50 label, not the error state).
  Runs are serialised (concurrency group `production`, never cancelled).
- `deploy.sh`: ensure `windiq_edge` + Caddy attachment → install the Caddy site block (see
  "Caddy") → pull → vector up (failure only warns) → postgres up → migrate →
  `up -d` → wait up to 90 s until **api, worker and web** are `healthy`, then 20 s more in which
  none may turn unhealthy or restart. On failure it starts the previous tag again for backend
  and web together (same checks) and fails the job. A previous tag from before the frontend has
  no web image; it is then started without `web` (pages answer 502, the API keeps working). Images are pruned (newest 3 kept) only after a release passed.
  Worker health: the loop writes a deadline to `/tmp/windiq-worker.alive` before every cycle
  (30 min budget) and pause; `python -m windiq.worker --check` fails once it has passed.
  Note: images built before this check existed have no `--check`, so rolling back to them
  reports the worker as unhealthy.
- Frontend: `web/` (see `web/README.md`). It sends its own security headers and a CSP with a
  per-request nonce; Caddy adds HSTS and the same baseline headers.

## Secrets

| Where | Name | Purpose |
|---|---|---|
| GitHub repo secrets | `TS_OAUTH_CLIENT_ID`, `TS_OAUTH_SECRET` | Tailscale OAuth client (tag `tag:ci`, ACL → 100.100.101.1:22) |
| | `DEPLOY_SSH_KEY` | ed25519 key for `deploy`; `authorized_keys` entry is `from="100.64.0.0/10",restrict` |
| | `DEPLOY_KNOWN_HOSTS` | host keys of 100.100.101.1 |
| | `GITHUB_TOKEN` (automatic) | push to GHCR; the deploy job pipes it to `docker login --password-stdin` on the server and logs out afterwards |
| Server | `/opt/windiq/vector.env` (owner deploy, 600) | `BETTERSTACK_LOGS_TOKEN`, `BETTERSTACK_LOGS_HOST`; read by the `vector` service only |
| | `/opt/windiq/.env` (owner deploy, 600) | `WINDIQ_*` API credentials, `POSTGRES_*`, `DATABASE_URL`, `GAP_POLICY`, `CORS_ORIGINS`, `LOG_LEVEL`, `HEARTBEAT_URL`, `SENTRY_DSN`, `SENTRY_ENVIRONMENT`; plus `COMPOSE_FILE`/`COMPOSE_PROJECT_NAME` and `IMAGE_TAG` (written by `deploy.sh`) |

Never commit or print these values. To change one: edit `/opt/windiq/.env` as `deploy`, then
`docker compose up -d` in `/opt/windiq`.

## Operating (on the server)

```bash
ssh neubecker-web            # admin access via Tailscale
sudo -iu deploy && cd /opt/windiq
docker compose ps            # .env sets COMPOSE_FILE and IMAGE_TAG, no flags needed
```

**Deploy**: merge to `main`, or `gh workflow run deploy.yml` (Actions → Deploy → Run workflow).

**Rollback** to any image still on the host (`docker image ls ghcr.io/bastianneubecker/windiq-backend`,
`.../windiq-web`; the tags are the same)
or in GHCR (needs `docker login ghcr.io` first while the package is private):

```bash
./deploy.sh <older-git-sha>
```

Migrations are not rolled back, so schema changes must stay compatible with the previous
release (expand first, drop later).

**Logs**

```bash
docker compose logs -f --tail 100 worker     # JSON lines; look for cycle_finished / cycle_failed
docker compose logs -f --tail 100 api
docker compose logs -f --tail 100 web        # JSON lines for failed API requests
docker logs --tail 50 neubecker-web-caddy-1  # access log of the proxy (all sites)
```

The same api/worker/migrate/postgres lines are searchable in Better Stack for 3 days (source
`windiq production`); see [docs/operations.md](../docs/operations.md#logs).

Health: `curl https://windiq.neubecker.dev/readyz` and `/api/v1/status` (`ok|degraded|down`
with reasons).

Monitoring, alerting, status page and runbook: [docs/operations.md](../docs/operations.md).

## Backups

`backup.sh` runs daily at 03:45 UTC from the `deploy` crontab (marker `# windiq-db-backup`):
`pg_dump` custom format, gzipped, to `/opt/windiq/backups/windiq-<UTC>.dump.gz`, integrity-checked, kept 7 days. Log: `/opt/windiq/backups/backup.log`. Backups stay on the
same host; copy them off-site if the data ever matters beyond what a resync recreates.

Restore (stops writers, replaces the database contents):

```bash
cd /opt/windiq
docker compose stop api worker
gunzip -c backups/windiq-<stamp>.dump.gz | docker compose exec -T postgres \
  sh -c 'pg_restore --clean --if-exists --no-owner -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
docker compose start api worker
```

All data comes from the upstream API, so an empty database also recovers by itself: the worker
does a full sync on start.

## Caddy

`Caddyfile.windiq` is the site block for the shared Caddy in `/opt/neubecker-web` (owned by
the public_presence repo, which also serves other production sites). That Caddyfile ends with
`import /etc/caddy/sites/*.caddy`; `/opt/neubecker-web/sites` (`root:deploy`, mode `2775`) is
mounted read-only there and holds one file per project. `deploy.sh` (also in `--edge-only`
mode) installs ours as `sites/windiq.caddy`:

1. skip if the file is already identical (no reload, so open connections of other sites stay);
2. back up the current file, write the new one atomically (temp file + rename);
3. `caddy validate` of the whole shared config inside `neubecker-web-caddy-1`;
4. `caddy reload` (graceful);
5. on failure of 3 or 4: restore the previous file (reload again) and fail the deploy;
6. check that the container actually sees the file (catches a Caddy without the `sites` mount).

`deploy` may write only in `sites/`; it never touches the neubecker-web `Caddyfile`, the
compose file or other projects' files there (e.g. `tentasy.caddy`). To change the block,
edit `deploy/Caddyfile.windiq` and deploy; do not edit it on the server. Manual install after a
change in `/opt/windiq/Caddyfile.windiq`: `./deploy.sh --edge-only` as `deploy`.
