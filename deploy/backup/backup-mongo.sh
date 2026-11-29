#!/bin/sh
# Dumps the MongoDB database to /backups/mongo on a fixed interval and deletes archives older
# than BACKUP_KEEP_DAYS. Run by the mongo-backup service in docker-compose.prod.yml.
# BACKUP_RUN_ONCE=1 takes one dump and exits.
set -eu

interval="${BACKUP_INTERVAL_SECONDS:-86400}"
keep_days="${BACKUP_KEEP_DAYS:-7}"
db="${MONGO_DATABASE:-ephurin}"
dir=/backups/mongo
mkdir -p "$dir"

until mongosh "$MONGO_URI" --quiet --eval "db.adminCommand('ping').ok" >/dev/null 2>&1; do sleep 2; done

while true; do
  stamp="$(date -u +%Y%m%dT%H%M%SZ)"
  target="$dir/${db}-${stamp}.archive.gz"
  # Write to a temporary name first so a half-written archive is never taken for a backup.
  mongodump --uri="$MONGO_URI" --db="$db" --archive="$target.part" --gzip
  mv "$target.part" "$target"
  echo "mongo backup written: $target ($(wc -c < "$target") bytes)"
  find "$dir" -name '*.archive.gz' -mtime +"$keep_days" -print -delete
  [ "${BACKUP_RUN_ONCE:-0}" = "1" ] && exit 0
  sleep "$interval"
done
