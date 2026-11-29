#!/bin/sh
# Dumps the PostgreSQL database to /backups/postgres on a fixed interval and deletes dumps older
# than BACKUP_KEEP_DAYS. Run by the postgres-backup service in docker-compose.prod.yml.
# BACKUP_RUN_ONCE=1 takes one dump and exits.
set -eu

interval="${BACKUP_INTERVAL_SECONDS:-86400}"
keep_days="${BACKUP_KEEP_DAYS:-7}"
dir=/backups/postgres
mkdir -p "$dir"

until pg_isready -q; do sleep 2; done

while true; do
  stamp="$(date -u +%Y%m%dT%H%M%SZ)"
  target="$dir/${PGDATABASE}-${stamp}.dump"
  # Write to a temporary name first so a half-written dump is never taken for a backup.
  pg_dump --format=custom --file="$target.part"
  mv "$target.part" "$target"
  echo "postgres backup written: $target ($(wc -c < "$target") bytes)"
  find "$dir" -name '*.dump' -mtime +"$keep_days" -print -delete
  [ "${BACKUP_RUN_ONCE:-0}" = "1" ] && exit 0
  sleep "$interval"
done
