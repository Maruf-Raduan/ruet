#!/usr/bin/env bash
# Runs on the server, called by on_server.sh after the build and before the restart.
# The app creates missing tables but never changes existing ones. So if the new version has
# other tables, recreate the database and load the prepared documents and rules from a dump.
set -euo pipefail
cd "$(dirname "$0")"
HOME_DIR=~/golden-hour
LIBRARY=$HOME_DIR/library.csv
DB=golden_hour
COLUMNS="document_id, issuer, title, issued, effective, replaces, withdraws, text, pdf, content_hash, extraction"

sql() { ./dc exec -T db psql -U golden -v ON_ERROR_STOP=1 -qAt "$@"; }
tables_of() { ./dc exec -T db pg_dump -U golden --schema-only "$1" | grep -vE '^\\(un)?restrict '; }

create_tables() {
  ./dc --progress quiet run --rm --no-deps -T -e TARGET="$1" app sh -c \
    'DATABASE_URL="${DATABASE_URL%/*}/$TARGET" python -c "
import asyncio, os
from app.db import create_engine, create_tables
asyncio.run(create_tables(create_engine(os.environ[\"DATABASE_URL\"])))"' </dev/null
}

may_recreate() {
  [ ! -e "$HOME_DIR/FINAL" ] && grep -q '^CITY_URL=http://test-runner:12027$' "$HOME_DIR/.env"
}

save_library() {
  [ -n "$(sql -d $DB -c "SELECT to_regclass('documents')" </dev/null)" ] || return 0
  sql -d $DB -c "COPY (SELECT $COLUMNS FROM documents WHERE run_id IS NULL
    AND extraction IS NOT NULL ORDER BY document_id) TO STDOUT (FORMAT csv, HEADER)" \
    </dev/null >"$LIBRARY.new"
  # Keep the older dump if the library is empty now.
  if [ "$(wc -l <"$LIBRARY.new")" -gt 1 ]; then mv "$LIBRARY.new" "$LIBRARY"; else rm "$LIBRARY.new"; fi
}

load_library() {
  [ -s "$LIBRARY" ] || return 0
  sql -d $DB -c "COPY documents ($COLUMNS) FROM STDIN (FORMAT csv, HEADER)" <"$LIBRARY"
}

./dc up -d --wait db 2>/dev/null
save_library

sql -d postgres -c "SET client_min_messages = warning" -c "DROP DATABASE IF EXISTS table_check" -c "CREATE DATABASE table_check" </dev/null
create_tables table_check
create_tables $DB
if difference=$(diff <(tables_of $DB) <(tables_of table_check)); then
  echo "Tables: unchanged, or only new ones"
else
  echo "Tables changed:"
  echo "$difference" | grep '^[<>]' | head -20
  if ! may_recreate; then
    echo "The database may not be recreated any more. The old version keeps running." >&2
    sql -d postgres -c "DROP DATABASE table_check" </dev/null
    exit 1
  fi
  mkdir -p "$HOME_DIR/backups"
  ./dc --progress quiet stop app
  ./dc exec -T db pg_dump -U golden -Fc $DB </dev/null >"$HOME_DIR/backups/$(date +%Y%m%d-%H%M%S).dump"
  ls -t "$HOME_DIR"/backups/*.dump | tail -n +4 | xargs -r rm
  sql -d postgres -c "DROP DATABASE $DB WITH (FORCE)" -c "CREATE DATABASE $DB" </dev/null
  create_tables $DB
  load_library
  echo "Database recreated"
fi
sql -d postgres -c "DROP DATABASE table_check" </dev/null
echo "Documents with rules: $(sql -d $DB -c 'SELECT count(*) FROM documents WHERE run_id IS NULL' </dev/null)"
