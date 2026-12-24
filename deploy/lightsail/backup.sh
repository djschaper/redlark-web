#!/usr/bin/env bash
# Nightly backup: takes a consistent copy of the SQLite database and uploads it to S3, then copies
# any new song attachments (audio and PDF files) to the same bucket.
# Needs REDLARK_BACKUP_BUCKET in .env and AWS credentials in ~/.aws (see README.md).
# Cron, as the ubuntu user:  15 10 * * * $HOME/redlark-web/deploy/lightsail/backup.sh >> $HOME/redlark-web/deploy/lightsail/backup.log 2>&1
set -euo pipefail
cd "$(dirname "$0")"
set -a
# shellcheck disable=SC1091
source ./.env
set +a
: "${REDLARK_BACKUP_BUCKET:?Set REDLARK_BACKUP_BUCKET in .env}"

stamp=$(date -u +%Y-%m-%dT%H%M%SZ)
file="redlark-$stamp.db"
mkdir -p backups

# sqlite3's backup API gives a consistent copy even while the app is running.
docker compose exec -T app python -c \
  "import sqlite3; s = sqlite3.connect('/data/redlark.db'); d = sqlite3.connect('/data/backup.db'); s.backup(d); d.close(); s.close()"
docker compose cp app:/data/backup.db "backups/$file"
docker compose exec -T app rm -f /data/backup.db
gzip "backups/$file"

docker run --rm \
  -v "$PWD/backups:/backups:ro" \
  -v "$HOME/.aws:/root/.aws:ro" \
  amazon/aws-cli s3 cp "/backups/$file.gz" "s3://$REDLARK_BACKUP_BUCKET/db/$file.gz"

# Attachments: only new or changed files are sent. Files deleted in Redlark stay in the bucket.
if docker compose exec -T app test -d /data/attachments; then
  docker run --rm \
    --volumes-from "$(docker compose ps -q app)":ro \
    -v "$HOME/.aws:/root/.aws:ro" \
    amazon/aws-cli s3 sync /data/attachments "s3://$REDLARK_BACKUP_BUCKET/attachments/" --only-show-errors
fi

# Keep a week of copies on the server too.
find backups -name 'redlark-*.db.gz' -mtime +7 -delete
echo "$(date -u +%FT%TZ) backed up $file.gz"
