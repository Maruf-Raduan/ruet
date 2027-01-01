#!/usr/bin/env bash
# Deploy a version from Git to the server. Run it in Git Bash, from any folder:
#   bash deploy/deploy.sh              the newest main
#   bash deploy/deploy.sh <git ref>    another branch or commit
#   bash deploy/deploy.sh --final      the last deploy: from now on the database is never recreated
#   SSH_KEY=/path/to/key.pem bash deploy/deploy.sh
set -euo pipefail

SERVER=${SERVER:-ubuntu@52.77.23.152}
SSH_KEY=${SSH_KEY:-/e/ruet_hackathon.pem}
SITE=${SITE:-52-77-23-152.sslip.io}
FINAL=
if [ "${1:-}" = --final ]; then FINAL=--final; shift; fi
REF=${1:-origin/main}

cd "$(dirname "$0")/.."
git fetch --quiet origin
VERSION=$(git rev-parse --short "$REF")

server() { ssh -i "$SSH_KEY" -o ConnectTimeout=10 -o ServerAliveInterval=5 "$SERVER" "$@"; }
# ssh answers 255 if the connection failed. Every step below may safely run twice.
retry() {
  local code
  for _ in 1 2 3 4 5; do
    code=0; "$@" || code=$?
    [ "$code" = 255 ] || return "$code"
    sleep 2
  done
  return 255
}

send() {
  # Only committed files are sent, so .env and .env.local can't travel by accident.
  git archive --format=tar.gz "$VERSION" | server '
    set -e
    cd ~/golden-hour
    flock -n lock true || { echo "Another deploy is running" >&2; exit 1; }
    rm -rf src.new && mkdir src.new && tar -xzf - -C src.new
    rm -f deploy.log'
}

# The work runs on its own on the server, so a dropped connection can't stop it halfway.
# It moves src.new away first, so a second start does nothing.
start() {
  server "cd ~/golden-hour; [ -d src.new ] || exit 0
    setsid nohup flock -n lock bash src.new/deploy/on_server.sh $FINAL >deploy.log 2>&1 </dev/null &"
}

echo "Sending $REF ($VERSION)"
retry send
retry start
shown=0
until grep -q '^DEPLOY ' <<<"${log:-}"; do
  sleep 2
  log=$(server 'cat ~/golden-hour/deploy.log' 2>/dev/null) || continue
  [ -n "$log" ] || continue
  tail -n "+$((shown + 1))" <<<"$log"
  shown=$(wc -l <<<"$log")
done
grep -q '^DEPLOY OK' <<<"$log" || exit 1

for _ in $(seq 30); do
  if curl --silent --fail --max-time 5 "https://$SITE/health"; then
    echo " https://$SITE runs $VERSION"
    exit 0
  fi
  sleep 2
done
echo "https://$SITE/health doesn't answer" >&2
exit 1
