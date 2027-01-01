#!/usr/bin/env bash
# Runs on the server, called by deploy.sh: build, restart, wait until healthy, clean up.
# Docker volumes are never touched.
set -euo pipefail
cd "$(dirname "$0")"

# The Next.js front end brings its own Dockerfile. Older versions don't have it.
if [ -f ../frontend/Dockerfile ]; then
  grep -q '^COMPOSE_PROFILES=.*web' ~/golden-hour/.env ||
    sed -i 's/^COMPOSE_PROFILES=/&web,/' ~/golden-hour/.env
fi

./dc build --quiet
./database.sh
./dc up -d --remove-orphans
./dc exec -T caddy caddy reload --config /etc/caddy/Caddyfile 2>/dev/null ||
  ./dc restart caddy

for _ in $(seq 60); do
  if ./dc exec -T app python -c \
    'import urllib.request as u; u.urlopen("http://localhost:9000/health", timeout=3)' 2>/dev/null; then
    if [ "${1:-}" = --final ]; then touch ~/golden-hour/FINAL; fi
    docker image prune -af >/dev/null
    docker builder prune -af >/dev/null
    ./dc ps --format 'table {{.Service}}\t{{.Status}}'
    df -h / | tail -1
    exit 0
  fi
  sleep 1
done
echo "The app is not healthy. Its last log lines:" >&2
./dc logs --tail 30 app >&2
exit 1
