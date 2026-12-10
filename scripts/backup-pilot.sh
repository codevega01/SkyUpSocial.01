#!/usr/bin/env sh
set -eu

root_dir=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
backup_dir=${BACKUP_DIR:-"$root_dir/backups"}
stamp=$(date -u +%Y%m%dT%H%M%SZ)
mkdir -p "$backup_dir"
chmod 700 "$backup_dir"

docker compose --env-file "$root_dir/.env.production" \
  -f "$root_dir/docker-compose.production.yml" exec -T db \
  sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' \
  > "$backup_dir/skyupsocial-db-$stamp.dump"
docker run --rm \
  -v skyupsocial_prod_media:/data:ro \
  -v "$backup_dir:/backup" alpine:3.21 \
  tar -czf "/backup/skyupsocial-media-$stamp.tar.gz" -C /data .
chmod 600 "$backup_dir/skyupsocial-db-$stamp.dump" "$backup_dir/skyupsocial-media-$stamp.tar.gz"
printf 'Created database and media backups in %s\n' "$backup_dir"
