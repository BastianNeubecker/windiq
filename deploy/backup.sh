#!/usr/bin/env bash
# Daily PostgreSQL backup for WindIQ (cron as user `deploy`, see deploy/README.md).
# Writes /opt/windiq/backups/windiq-<UTC timestamp>.dump.gz (pg_dump custom format, gzip)
# and deletes backups older than RETENTION_DAYS.
#
# Restore: gunzip -c <file> | docker compose exec -T postgres \
#            sh -c 'pg_restore --clean --if-exists --no-owner -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
set -euo pipefail

readonly APP_DIR="${APP_DIR:-/opt/windiq}"
readonly BACKUP_DIR="${BACKUP_DIR:-$APP_DIR/backups}"
readonly RETENTION_DAYS="${RETENTION_DAYS:-7}"

log() { printf '%s backup: %s\n' "$(date -u +%FT%TZ)" "$*"; }

cd "$APP_DIR"
umask 077
mkdir -p "$BACKUP_DIR"

target="$BACKUP_DIR/windiq-$(date -u +%Y%m%dT%H%M%SZ).dump.gz"
tmp="$target.partial"
trap 'rm -f "$tmp"' EXIT

# Custom format without internal compression, gzip outside (smaller and plain `gunzip` works).
docker compose exec -T postgres \
  sh -c 'pg_dump --format=custom --compress=0 -U "$POSTGRES_USER" -d "$POSTGRES_DB"' \
  | gzip -6 >"$tmp"

# Sanity checks: intact gzip stream and pg_dump custom-format magic ("PGDMP").
gzip -t "$tmp"
[[ "$(gunzip -c "$tmp" 2>/dev/null | head -c 5 || true)" == "PGDMP" ]] || { log "ERROR: $tmp is not a pg_dump archive"; exit 1; }
mv "$tmp" "$target"
log "wrote $target ($(du -h "$target" | cut -f1))"

find "$BACKUP_DIR" -maxdepth 1 -name 'windiq-*.dump.gz' -mtime +"$((RETENTION_DAYS - 1))" -print -delete \
  | sed 's/^/removed /'
