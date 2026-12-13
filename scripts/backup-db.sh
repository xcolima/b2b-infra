#!/bin/sh
# Dumps the colima database to backups/colima-<date>.sql.gz; cron-friendly
set -eu
cd "$(dirname "$0")/.."
mkdir -p backups
file="backups/colima-$(date +%Y%m%d-%H%M%S).sql.gz"
docker exec "${COMPOSE_PROJECT_NAME:-colima}-b2b-db-1" pg_dump -U postgres colima | gzip > "$file"
echo "$file"
# keep the last 14 dumps
ls -1t backups/colima-*.sql.gz | tail -n +15 | xargs -r rm --
