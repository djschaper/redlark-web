#!/usr/bin/env bash
# Restore Redlark's database from a backup made by backup.sh.
#
#   ./restore.sh check backups/redlark-2026-12-28T101500Z.db.gz
#       Tries the backup on a scratch copy: checks it's a whole Redlark database and that this
#       version of Redlark can bring it up to date. The live site isn't touched.
#
#   ./restore.sh apply backups/redlark-2026-12-28T101500Z.db.gz
#       Does the same check, saves the current database to backups/redlark-before-restore-*.db.gz,
#       then replaces the live database with the backup and restarts the app (asks first).
#
# Takes a .db.gz from backups/ (the last week is kept there) or one downloaded from the S3 bucket.
# Song attachments aren't touched; see README.md section 5 to copy those back from S3.
set -Eeuo pipefail
cd "$(dirname "$0")"

usage() { echo "Usage: $0 check|apply BACKUP.db.gz" >&2; exit 2; }
[ $# -eq 2 ] || usage
action=$1
backup=$2
case $action in check | apply) ;; *) usage ;; esac
[ -f "$backup" ] || { echo "No such file: $backup" >&2; exit 1; }

if [ -f .env ]; then
  set -a
  # shellcheck disable=SC1091
  source ./.env
  set +a
fi
image=${REDLARK_IMAGE:-ghcr.io/djschaper/redlark-web:latest}

# The scratch copy lives here, readable by the app's user inside the container.
scratch=$(mktemp -d "${TMPDIR:-/tmp}/redlark-restore.XXXXXX")
trap 'rm -rf "$scratch"' EXIT
chmod 777 "$scratch"
case $backup in
  *.gz) gunzip -c "$backup" > "$scratch/redlark.db" ;;
  *) cp "$backup" "$scratch/redlark.db" ;;
esac
chmod 666 "$scratch/redlark.db"
cp "$scratch/redlark.db" "$scratch/pristine.db"

# 1. Is it a whole Redlark database?  2. Can this version migrate it? (on the scratch copy only)
echo "Checking $backup ..."
docker run --rm -v "$scratch:/restore" -e REDLARK_DATABASE_URL=sqlite:////restore/redlark.db "$image" sh -c \
  "uv run --no-sync redlark check-backup /restore/redlark.db && uv run --no-sync redlark migrate"
echo "The backup checked out and migrated cleanly on a scratch copy."

[ "$action" = apply ] || exit 0

echo
echo "This replaces the live database with $backup."
echo "Anything changed in Redlark since that backup was taken will be lost (a copy of the current"
echo "database is saved to backups/ first)."
read -r -p "Type restore to go ahead: " answer
[ "$answer" = restore ] || { echo "Cancelled, nothing changed."; exit 1; }

mkdir -p backups
stamp=$(date -u +%Y-%m-%dT%H%M%SZ)
before="redlark-before-restore-$stamp.db"
if docker compose run --rm --no-deps -T app test -f /data/redlark.db; then
  docker compose run --rm --no-deps -T -u 0 -v "$PWD/backups:/out" app sh -c \
    "uv run --no-sync redlark backup /out/$before && chown $(id -u):$(id -g) /out/$before"
  gzip "backups/$before"
  echo "Saved the current database to backups/$before.gz"
fi

docker compose stop app
docker compose run --rm --no-deps -T -u 0 -v "$scratch:/restore:ro" app sh -c \
  "cp /restore/pristine.db /data/redlark.db && rm -f /data/redlark.db-journal /data/redlark.db-wal /data/redlark.db-shm && chown redlark /data/redlark.db"
docker compose up -d app   # applies migrations as it starts

echo "Waiting for Redlark to come back ..."
for _ in $(seq 1 30); do
  if docker compose exec -T app python -c \
    "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=5)" 2> /dev/null; then
    echo "$(date -u +%FT%TZ) restored $backup; Redlark is up."
    exit 0
  fi
  sleep 4
done
echo "Redlark didn't pass its health check after the restore. See: docker compose logs app" >&2
echo "To go back: ./restore.sh apply backups/$before.gz" >&2
exit 1
