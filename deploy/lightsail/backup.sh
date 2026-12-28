#!/usr/bin/env bash
# Nightly backup: takes a consistent, checked copy of the SQLite database and uploads it to S3,
# then copies any new song attachments (audio and PDF files) to the same bucket.
# Needs REDLARK_BACKUP_BUCKET in .env and AWS credentials in ~/.aws (see README.md).
# Optional REDLARK_BACKUP_PING_URL (a healthchecks.io check, for example) is pinged when the backup
# works and pinged at /fail when it doesn't, so a missed or failed backup sends you an email.
# Cron, as the ubuntu user:  15 10 * * * $HOME/redlark-web/deploy/lightsail/backup.sh >> $HOME/redlark-web/deploy/lightsail/backup.log 2>&1
# Every run writes one line to backup.log: "backed up ..." or "backup FAILED ...". It exits non-zero on failure.
set -Eeuo pipefail
cd "$(dirname "$0")"

ping() {  # never lets a monitoring hiccup fail the backup itself
  [ -n "${REDLARK_BACKUP_PING_URL:-}" ] || return 0
  curl -fsS -m 10 --retry 3 -o /dev/null "$REDLARK_BACKUP_PING_URL$1" ||
    echo "$(date -u +%FT%TZ) couldn't reach REDLARK_BACKUP_PING_URL"
}
failed() {
  echo "$(date -u +%FT%TZ) backup FAILED (exit $1) at line $2: $3"
  ping /fail
}
trap 'failed $? $LINENO "$BASH_COMMAND"' ERR

set -a
# shellcheck disable=SC1091
source ./.env
set +a

if [ -z "${REDLARK_BACKUP_BUCKET:-}" ]; then
  echo "$(date -u +%FT%TZ) backup FAILED: set REDLARK_BACKUP_BUCKET in .env"
  ping /fail
  exit 1
fi

stamp=$(date -u +%Y-%m-%dT%H%M%SZ)
file="redlark-$stamp.db"
mkdir -p backups

# SQLite's backup API gives a consistent copy even while the app is running; the command also runs
# SQLite's integrity check on the copy and fails if it doesn't pass.
docker compose exec -T app uv run --no-sync redlark backup /data/backup.db
docker compose cp app:/data/backup.db "backups/$file"
docker compose exec -T app rm -f /data/backup.db
gzip "backups/$file"
gzip -t "backups/$file.gz"

docker run --rm \
  -v "$PWD/backups:/backups:ro" \
  -v "$HOME/.aws:/root/.aws:ro" \
  amazon/aws-cli s3 cp "/backups/$file.gz" "s3://$REDLARK_BACKUP_BUCKET/db/$file.gz" --only-show-errors

# Attachments: only new or changed files are sent. With REDLARK_BACKUP_PRUNE=1 (after the bucket
# steps in README.md section 5), files deleted in Redlark are deleted from attachments/ too; the
# bucket's versioning keeps them for 30 days, then its lifecycle rule removes them for good.
# Without it, files deleted in Redlark stay in the bucket.
if docker compose exec -T app test -d /data/attachments; then
  prune=()
  [ "${REDLARK_BACKUP_PRUNE:-}" = "1" ] && prune=(--delete)
  docker run --rm \
    --volumes-from "$(docker compose ps -q app)":ro \
    -v "$HOME/.aws:/root/.aws:ro" \
    amazon/aws-cli s3 sync /data/attachments "s3://$REDLARK_BACKUP_BUCKET/attachments/" --only-show-errors "${prune[@]}"
fi

# Keep a week of copies on the server too.
find backups -name 'redlark-*.db.gz' -mtime +7 -delete
echo "$(date -u +%FT%TZ) backed up $file.gz ($(du -h "backups/$file.gz" | cut -f1))"
ping ""
