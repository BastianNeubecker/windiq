#!/usr/bin/env bash
# Deploy (or redeploy) the WindIQ backend on the production host.
#
#   Usage: deploy.sh <image-tag>        e.g. deploy.sh 3f2c1d0...   (git SHA pushed to GHCR)
#
# Runs as user `deploy` in /opt/windiq (expects docker-compose.prod.yml and .env there).
# Steps: pull -> postgres up -> migrate -> up -d -> wait for api health (/readyz) -> prune.
# If the new release does not become healthy, the previous tag is started again and the
# script exits non-zero. Migrations are NOT rolled back: they must stay backward compatible
# with the previous release (expand/contract).
set -euo pipefail

readonly APP_DIR="${APP_DIR:-/opt/windiq}"
readonly IMAGE_REPO="ghcr.io/bastianneubecker/windiq-backend"
readonly HEALTH_TIMEOUT="${HEALTH_TIMEOUT:-90}"
readonly KEEP_IMAGES=3

log() { printf '%s deploy: %s\n' "$(date -u +%FT%TZ)" "$*" >&2; }
die() { log "ERROR: $*"; exit 1; }

[[ $# -eq 1 ]] || die "usage: $0 <image-tag>"
NEW_TAG="$1"
[[ "$NEW_TAG" =~ ^[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}$ ]] || die "invalid image tag: $NEW_TAG"

cd "$APP_DIR"
[[ -f docker-compose.prod.yml && -f .env ]] || die "missing docker-compose.prod.yml or .env in $APP_DIR"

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

api_health() {
  local cid
  cid="$(docker compose ps -q api 2>/dev/null || true)"
  [[ -n "$cid" ]] || { echo "missing"; return; }
  docker inspect -f '{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}' "$cid" 2>/dev/null || echo "missing"
}

wait_healthy() {
  local deadline=$((SECONDS + HEALTH_TIMEOUT)) status
  while ((SECONDS < deadline)); do
    status="$(api_health)"
    [[ "$status" == "healthy" ]] && return 0
    [[ "$status" == "unhealthy" || "$status" == "exited" ]] && break
    sleep 3
  done
  log "api did not become healthy within ${HEALTH_TIMEOUT}s (last status: ${status:-unknown})"
  return 1
}

start_release() {
  local tag="$1"
  export IMAGE_TAG="$tag"
  # Called in an `if`, where errexit is off: every step needs its own `|| return 1`.
  docker compose up -d --wait --wait-timeout 60 postgres || return 1
  docker compose run --rm --no-deps migrate || return 1
  docker compose up -d --remove-orphans || return 1
  wait_healthy
}

prune_images() {
  # Keep the newest $KEEP_IMAGES backend images plus anything a container still uses.
  local in_use ids id
  in_use="$(docker ps -a --format '{{.Image}}' | xargs -r docker image inspect -f '{{.Id}}' 2>/dev/null | sort -u || true)"
  ids="$(docker image ls "$IMAGE_REPO" --no-trunc --format '{{.CreatedAt}}|{{.ID}}' | sort -r | cut -d'|' -f2 | awk '!seen[$0]++' | tail -n +$((KEEP_IMAGES + 1)))"
  for id in $ids; do
    grep -qx "$id" <<<"$in_use" && continue
    docker image rm -f "$id" >/dev/null && log "pruned image ${id:7:12}" || true
  done
  docker image prune -f >/dev/null || true
}

PREV_TAG="$(current_tag)"
log "deploying ${NEW_TAG} (previous: ${PREV_TAG:-none})"

export IMAGE_TAG="$NEW_TAG"
docker compose pull --quiet migrate api worker

if start_release "$NEW_TAG"; then
  set_tag "$NEW_TAG"
  log "release ${NEW_TAG} is healthy"
  docker compose ps --format 'table {{.Service}}\t{{.Image}}\t{{.Status}}'
  prune_images
  exit 0
fi

log "release ${NEW_TAG} failed; recent api logs:"
docker compose logs --no-color --tail 50 api >&2 || true

if [[ -z "$PREV_TAG" || "$PREV_TAG" == "$NEW_TAG" ]]; then
  die "no previous release to roll back to"
fi

log "rolling back to ${PREV_TAG}"
if start_release "$PREV_TAG"; then
  set_tag "$PREV_TAG"
  die "deploy of ${NEW_TAG} failed; rolled back to ${PREV_TAG}"
fi
die "deploy of ${NEW_TAG} failed AND rollback to ${PREV_TAG} is unhealthy - manual action required"
