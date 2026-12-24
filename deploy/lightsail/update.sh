#!/usr/bin/env bash
# Keeps the server on the latest v2: pulls the repo and the newest image, and restarts the app
# only when the image changed. Safe to run often; does nothing when there's nothing new.
# Cron, as the ubuntu user (every 5 minutes):
#   */5 * * * * $HOME/redlark-web/deploy/lightsail/update.sh >> $HOME/redlark-web/deploy/lightsail/update.log 2>&1
set -euo pipefail
cd "$(dirname "$0")"

# Skip if the previous run is still going (a slow image pull, for example).
exec 9>/tmp/redlark-update.lock
flock -n 9 || exit 0

git -C ../.. pull --quiet --ff-only

# Print docker's output only when a step fails, so the log stays quiet otherwise.
run() {
  local out
  if ! out=$("$@" 2>&1); then
    echo "$(date -u +%FT%TZ) failed: $*"
    echo "$out"
    exit 1
  fi
}

before=$(docker compose images -q app 2>/dev/null || true)
run docker compose pull --quiet
run docker compose up -d --remove-orphans
after=$(docker compose images -q app)

if [ "$before" != "$after" ]; then
  echo "$(date -u +%FT%TZ) updated app image to ${after:0:12} (repo at $(git -C ../.. rev-parse --short HEAD))"
  docker image prune -f > /dev/null   # remove the old image so the disk doesn't fill up
fi
