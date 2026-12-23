#!/usr/bin/env bash
# Put it back with:  gunzip -c FILE | sudo docker compose exec -T db psql -q -U radar radar   (into an empty database)
set -euo pipefail
cd "$(dirname "$0")/.."
umask 077
to="$(dirname "$PWD")/backups"; mkdir -p "$to"
sudo docker compose exec -T db pg_dump -U radar radar | gzip > "$to/.part"
mv "$to/.part" "$to/radar-$(date +%F).sql.gz"
find "$to" -name 'radar-*.sql.gz' -mtime +14 -delete
