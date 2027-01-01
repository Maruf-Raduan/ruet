#!/usr/bin/env bash
# Runs on the server, called by deploy.sh: build, restart, wait until healthy, clean up.
# Docker volumes are never touched. deploy.sh waits for the last line, DEPLOY OK or DEPLOY FAILED.
set -euo pipefail
trap '[ $? = 0 ] && echo "DEPLOY OK" || echo "DEPLOY FAILED"' EXIT

cd ~/golden-hour
rm -rf src.old
if [ -d src ]; then mv src src.old; fi
mv src.new src
cd src/deploy

# The Next.js front end brings its own Dockerfile. Older versions don't have it.
if [ -f ../frontend/Dockerfile ]; then
  grep -q '^COMPOSE_PROFILES=.*web' ~/golden-hour/.env ||
    sed -i 's/^COMPOSE_PROFILES=/&web,/' ~/golden-hour/.env
fi

# Put the files and images of the running version back, so that a later `dc up` starts it again.
keep_old_version() {
  for image in golden-hour-app golden-hour-web; do
    docker tag $image:previous $image:latest 2>/dev/null || true
  done
  cd ~/golden-hour
  if [ -d src.old ]; then rm -rf src.rejected; mv src src.rejected; mv src.old src; fi
  echo "Nothing was deployed." >&2
  exit 1
}

for image in golden-hour-app golden-hour-web; do
  docker tag $image:latest $image:previous 2>/dev/null || true
done
./dc build --quiet || keep_old_version
./database.sh || keep_old_version
mkdir -p ~/golden-hour/caddy
cp caddy/Caddyfile ~/golden-hour/caddy/Caddyfile
./dc --progress quiet up -d --remove-orphans
./dc exec -T caddy caddy reload --config /etc/caddy/Caddyfile 2>/dev/null ||
  ./dc restart caddy

for _ in $(seq 60); do
  if ./dc exec -T app python -c \
    'import urllib.request as u; u.urlopen("http://localhost:9000/health", timeout=3)' 2>/dev/null; then
    if [ "${1:-}" = --final ]; then touch ~/golden-hour/FINAL; fi
    docker rmi golden-hour-app:previous golden-hour-web:previous >/dev/null 2>&1 || true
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
