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

echo "Sending $REF ($VERSION)"
# Only committed files are sent, so .env and .env.local can't travel by accident.
git archive --format=tar.gz "$VERSION" | ssh -i "$SSH_KEY" "$SERVER" '
  set -e
  cd ~/golden-hour
  rm -rf src.new && mkdir src.new && tar -xzf - -C src.new
  rm -rf src.old && { [ ! -d src ] || mv src src.old; } && mv src.new src'
ssh -i "$SSH_KEY" "$SERVER" 'bash ~/golden-hour/src/deploy/on_server.sh' $FINAL

for _ in $(seq 30); do
  if curl --silent --fail --max-time 5 "https://$SITE/health"; then
    echo " https://$SITE runs $VERSION"
    exit 0
  fi
  sleep 2
done
echo "https://$SITE/health doesn't answer" >&2
exit 1
