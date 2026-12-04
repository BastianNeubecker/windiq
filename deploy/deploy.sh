#!/usr/bin/env bash
# Deploy (or redeploy) WindIQ (backend + web frontend) on the production host.
#
#   Usage: deploy.sh <image-tag>        e.g. deploy.sh 3f2c1d0...   (git SHA; windiq-backend and
#                                       windiq-web are pushed to GHCR under the same tag)
#          deploy.sh --edge-only        only ensure windiq_edge + Caddy attachment and the site file
#
# Runs as user `deploy` in /opt/windiq (expects docker-compose.prod.yml, Caddyfile.windiq and .env
# there). Steps: ensure edge network + Caddy attached -> install site block into the shared
# Caddy (validate, reload) -> pull -> vector (log shipper) up -> postgres up -> migrate -> up -d ->
# wait until api (/readyz), worker (liveness file) AND web (/health) are healthy -> stability
# window (all still healthy, no restarts) -> persist tag -> prune.
# The exported IMAGE_TAG also becomes WINDIQ_RELEASE in api/worker/migrate (see the compose file),
# so error events, log lines, /healthz and /api/v1/status name the release actually running.
# If the new release does not pass, the previous tag is started again for backend AND web together
# (same checks) and the script exits non-zero. A previous tag without a web image (releases from
# before the frontend) is started without web; Caddy then answers 502 for pages, the API stays up. Images are only pruned after a release passed. Migrations are NOT rolled back: they must stay backward compatible
# with the previous release (expand/contract).
set -euo pipefail

readonly APP_DIR="${APP_DIR:-/opt/windiq}"
readonly IMAGE_REPOS=("ghcr.io/bastianneubecker/windiq-backend" "ghcr.io/bastianneubecker/windiq-web")
readonly WEB_REPO="ghcr.io/bastianneubecker/windiq-web"
readonly HEALTH_TIMEOUT="${HEALTH_TIMEOUT:-90}"
readonly STABLE_SECONDS="${STABLE_SECONDS:-20}"
readonly KEEP_IMAGES=3
# Services that must be healthy for a release to pass; start_release drops web for a tag without a
# web image (see above).
CHECKED_SERVICES=(api worker web)

# Dedicated network between the shared Caddy (owned by /opt/neubecker-web) and WindIQ only.
# Dynamic addresses come from .8/29; .2 is reserved for Caddy, which FORWARDED_ALLOW_IPS trusts.
readonly EDGE_NETWORK=windiq_edge
readonly EDGE_SUBNET=172.31.250.0/28
readonly EDGE_IP_RANGE=172.31.250.8/29
readonly EDGE_GATEWAY=172.31.250.1
readonly CADDY_CONTAINER="${CADDY_CONTAINER:-neubecker-web-caddy-1}"
readonly CADDY_EDGE_IP=172.31.250.2

# Our site block in the shared Caddy: /opt/neubecker-web/sites (root:deploy, 2775) is mounted
# read-only at /etc/caddy/sites and imported by the Caddyfile of /opt/neubecker-web. We only ever
# write windiq.caddy there; the other files belong to other projects.
readonly SITE_SRC="$APP_DIR/Caddyfile.windiq"
readonly SITES_DIR="${SITES_DIR:-/opt/neubecker-web/sites}"
readonly SITE_FILE="$SITES_DIR/windiq.caddy"
readonly SITE_PREV="$SITES_DIR/.windiq.caddy.prev"
readonly CADDY_CONFIG=/etc/caddy/Caddyfile

log() { printf '%s deploy: %s\n' "$(date -u +%FT%TZ)" "$*" >&2; }
die() { log "ERROR: $*"; exit 1; }

[[ $# -eq 1 ]] || die "usage: $0 <image-tag> | --edge-only"
NEW_TAG="$1"
[[ "$NEW_TAG" == "--edge-only" || "$NEW_TAG" =~ ^[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}$ ]] || die "invalid image tag: $NEW_TAG"

cd "$APP_DIR"
[[ -f docker-compose.prod.yml && -f .env && -f "$SITE_SRC" ]] || die "missing docker-compose.prod.yml, Caddyfile.windiq or .env in $APP_DIR"

# One deploy at a time (CI concurrency already serialises, this also covers manual runs).
exec 9>"$APP_DIR/.deploy.lock"
flock -w 300 9 || die "another deploy is still running"

current_tag() { sed -n 's/^IMAGE_TAG=//p' .env | tail -n 1; }

# Persist the tag in .env so plain `docker compose ...` in $APP_DIR keeps working.
# Rewrites in place (same inode, mode 600 kept).
set_tag() {
  local tag="$1" tmp
  tmp="$(mktemp "$APP_DIR/.env.XXXXXX")"
  if grep -q '^IMAGE_TAG=' .env; then
    sed "s/^IMAGE_TAG=.*/IMAGE_TAG=${tag}/" .env >"$tmp"
  else
    { cat .env; printf 'IMAGE_TAG=%s\n' "$tag"; } >"$tmp"
  fi
  cat "$tmp" >.env
  rm -f "$tmp"
}

# Idempotent: create the edge network and make sure Caddy is on it at $CADDY_EDGE_IP.
# The Caddy container belongs to another compose project; a recreate there drops this
# attachment, which the next deploy (or `deploy.sh --edge-only`) restores. Only the edge
# attachment is touched, never the Caddy process or its other networks.
ensure_edge() {
  if ! docker network inspect "$EDGE_NETWORK" >/dev/null 2>&1; then
    docker network create --driver bridge --subnet "$EDGE_SUBNET" --gateway "$EDGE_GATEWAY" \
      --ip-range "$EDGE_IP_RANGE" --label windiq.role=edge "$EDGE_NETWORK" >/dev/null
    log "created network ${EDGE_NETWORK} (${EDGE_SUBNET})"
  fi
  local subnet ip
  subnet="$(docker network inspect -f '{{range .IPAM.Config}}{{.Subnet}}{{end}}' "$EDGE_NETWORK")"
  [[ "$subnet" == "$EDGE_SUBNET" ]] || die "network ${EDGE_NETWORK} has subnet ${subnet}, expected ${EDGE_SUBNET}"
  docker inspect "$CADDY_CONTAINER" >/dev/null 2>&1 || die "Caddy container ${CADDY_CONTAINER} not found"
  ip="$(docker inspect -f "{{with index .NetworkSettings.Networks \"${EDGE_NETWORK}\"}}{{.IPAddress}}{{end}}" "$CADDY_CONTAINER")"
  [[ "$ip" == "$CADDY_EDGE_IP" ]] && return 0
  if [[ -n "$ip" ]]; then
    log "Caddy is on ${EDGE_NETWORK} with ${ip}, expected ${CADDY_EDGE_IP}; reattaching"
    docker network disconnect "$EDGE_NETWORK" "$CADDY_CONTAINER"
  fi
  docker network connect --ip "$CADDY_EDGE_IP" "$EDGE_NETWORK" "$CADDY_CONTAINER"
  log "connected ${CADDY_CONTAINER} to ${EDGE_NETWORK} at ${CADDY_EDGE_IP}"
}

caddy_cmd() {
  docker exec "$CADDY_CONTAINER" caddy "$1" --config "$CADDY_CONFIG" --adapter caddyfile </dev/null
}

# Put the previous site file back (or remove ours if there was none).
restore_site() {
  if [[ -f "$SITE_PREV" ]]; then mv -f "$SITE_PREV" "$SITE_FILE"; else rm -f "$SITE_FILE"; fi
}

# Undo an install that was interrupted (SSH drop, runner cancel, SIGTERM) between putting the new
# file live and a successful reload, so no unvalidated file stays behind for the shared Caddy.
# shellcheck disable=SC2329 # invoked via trap
abort_site_install() {
  trap - EXIT INT TERM
  restore_site
  caddy_cmd reload >/dev/null 2>&1 || true
}

# Idempotent: install Caddyfile.windiq as $SITE_FILE, validate the whole shared config, reload
# Caddy gracefully. Nothing happens if the file is already current. On any failure the previous
# file is restored, so the shared Caddy (which also serves other sites) keeps a valid config.
install_site() {
  [[ -d "$SITES_DIR" && -w "$SITES_DIR" ]] || die "${SITES_DIR} missing or not writable for $(id -un)"
  if cmp -s "$SITE_SRC" "$SITE_FILE"; then
    log "site block unchanged"
  else
    local tmp out
    # Hidden name without the .caddy suffix: never matched by the import glob.
    tmp="$(mktemp "$SITES_DIR/.windiq.caddy.XXXXXX")"
    cat "$SITE_SRC" >"$tmp"
    chmod 644 "$tmp"
    rm -f "$SITE_PREV"
    [[ -f "$SITE_FILE" ]] && cp -p "$SITE_FILE" "$SITE_PREV"
    mv -f "$tmp" "$SITE_FILE" # atomic rename; the directory (not the file) is bind-mounted
    trap abort_site_install EXIT
    trap 'abort_site_install; exit 130' INT TERM
    if ! out="$(caddy_cmd validate 2>&1)"; then
      trap - EXIT INT TERM
      restore_site
      tail -n 5 <<<"$out" >&2
      die "shared Caddy config invalid with the new site block; previous ${SITE_FILE} restored"
    fi
    if ! out="$(caddy_cmd reload 2>&1)"; then
      trap - EXIT INT TERM
      restore_site
      caddy_cmd reload >/dev/null 2>&1 || true
      tail -n 5 <<<"$out" >&2
      die "caddy reload failed; previous ${SITE_FILE} restored"
    fi
    trap - EXIT INT TERM
    rm -f "$SITE_PREV"
    log "installed ${SITE_FILE} and reloaded Caddy"
  fi
  # Guards against a Caddy container that does not mount the sites directory (old compose file).
  docker exec "$CADDY_CONTAINER" cat "/etc/caddy/sites/windiq.caddy" </dev/null 2>/dev/null | cmp -s - "$SITE_FILE" \
    || die "${CADDY_CONTAINER} does not see ${SITE_FILE} at /etc/caddy/sites (is ./sites mounted in /opt/neubecker-web/compose.yaml?)"
}

# Prints "<health or state> <restart count>" for a service, or "missing 0".
service_state() {
  local cid
  cid="$(docker compose ps -q "$1" 2>/dev/null || true)"
  [[ -n "$cid" ]] || { echo "missing 0"; return; }
  docker inspect -f '{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}} {{.RestartCount}}' "$cid" 2>/dev/null || echo "missing 0"
}

# Every checked service must reach `healthy`, then stay healthy without a single restart
# for $STABLE_SECONDS (catches crash loops that pass one healthcheck between restarts).
wait_healthy() {
  local deadline=$((SECONDS + HEALTH_TIMEOUT)) svc status restarts pending=1
  local -A baseline=()
  while ((SECONDS < deadline)); do
    pending=0
    for svc in "${CHECKED_SERVICES[@]}"; do
      read -r status restarts <<<"$(service_state "$svc")"
      case "$status" in
        healthy) ;;
        unhealthy | exited | dead)
          log "${svc} is ${status} (restarts: ${restarts})"
          return 1
          ;;
        *) pending=1 ;;
      esac
    done
    ((pending == 0)) && break
    sleep 3
  done
  if ((pending)); then
    log "not all of ${CHECKED_SERVICES[*]} became healthy within ${HEALTH_TIMEOUT}s"
    return 1
  fi
  for svc in "${CHECKED_SERVICES[@]}"; do
    read -r _ restarts <<<"$(service_state "$svc")"
    baseline[$svc]="$restarts"
  done
  log "${CHECKED_SERVICES[*]} healthy; watching ${STABLE_SECONDS}s for restarts"
  sleep "$STABLE_SECONDS"
  for svc in "${CHECKED_SERVICES[@]}"; do
    read -r status restarts <<<"$(service_state "$svc")"
    if [[ "$status" != "healthy" || "$restarts" != "${baseline[$svc]}" ]]; then
      log "${svc} not stable: ${status}, restarts ${baseline[$svc]} -> ${restarts}"
      return 1
    fi
  done
}

# True if the web image for a tag is present locally or can be pulled.
web_image_available() {
  docker image inspect "${WEB_REPO}:$1" >/dev/null 2>&1 && return 0
  IMAGE_TAG="$1" docker compose pull --quiet web >/dev/null 2>&1
}

start_release() {
  local tag="$1"
  local services=()
  export IMAGE_TAG="$tag"
  CHECKED_SERVICES=(api worker web)
  if ! web_image_available "$tag"; then
    log "WARNING: no ${WEB_REPO}:${tag}; starting ${tag} without the web frontend"
    CHECKED_SERVICES=(api worker)
    docker compose rm -sf web >/dev/null 2>&1 || true
    services=(postgres migrate api worker vector)
  fi
  # Called in an `if`, where errexit is off: every step needs its own `|| return 1`.
  # The log shipper first, so the fluentd driver of the containers below can connect right away.
  # Never fatal: they log asynchronously and keep a local copy, so shipping is best effort.
  docker compose up -d --wait --wait-timeout 30 vector || log "WARNING: vector (log shipping) did not start; continuing"
  docker compose up -d --wait --wait-timeout 60 postgres || return 1
  docker compose run --rm --no-deps migrate || return 1
  docker compose up -d --remove-orphans "${services[@]}" || return 1
  wait_healthy
}

prune_images() {
  # Per repository: keep the newest $KEEP_IMAGES images plus anything a container still uses.
  local in_use ids id repo
  in_use="$(docker ps -a --format '{{.Image}}' | xargs -r docker image inspect -f '{{.Id}}' 2>/dev/null | sort -u || true)"
  for repo in "${IMAGE_REPOS[@]}"; do
    ids="$(docker image ls "$repo" --no-trunc --format '{{.CreatedAt}}|{{.ID}}' | sort -r | cut -d'|' -f2 | awk '!seen[$0]++' | tail -n +$((KEEP_IMAGES + 1)))"
    for id in $ids; do
      grep -qx "$id" <<<"$in_use" && continue
      docker image rm -f "$id" >/dev/null && log "pruned image ${id:7:12}" || true
    done
  done
  docker image prune -f >/dev/null || true
}

ensure_edge
install_site
if [[ "$NEW_TAG" == "--edge-only" ]]; then
  log "edge network and site block ensured, nothing else to do"
  exit 0
fi

PREV_TAG="$(current_tag)"
log "deploying ${NEW_TAG} (previous: ${PREV_TAG:-none})"

export IMAGE_TAG="$NEW_TAG"
docker compose pull --quiet migrate api worker web vector

if start_release "$NEW_TAG"; then
  set_tag "$NEW_TAG"
  log "release ${NEW_TAG} is healthy"
  docker compose ps --format 'table {{.Service}}\t{{.Image}}\t{{.Status}}'
  prune_images
  exit 0
fi

log "release ${NEW_TAG} failed; recent api/worker/web logs:"
docker compose logs --no-color --tail 50 api worker web >&2 || true

if [[ -z "$PREV_TAG" || "$PREV_TAG" == "$NEW_TAG" ]]; then
  die "no previous release to roll back to"
fi

log "rolling back to ${PREV_TAG}"
if start_release "$PREV_TAG"; then
  set_tag "$PREV_TAG"
  die "deploy of ${NEW_TAG} failed; rolled back to ${PREV_TAG}"
fi
die "deploy of ${NEW_TAG} failed AND rollback to ${PREV_TAG} is unhealthy - manual action required"
