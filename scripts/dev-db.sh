#!/usr/bin/env bash
# A local PostgreSQL for development, owned by you, without Docker or sudo.
#
#   scripts/dev-db.sh start    create on first use, start, ensure the database exists
#   scripts/dev-db.sh stop
#   scripts/dev-db.sh status
#
# Data lives in var/postgres (gitignored). It listens on 127.0.0.1 only, with
# trust auth, matching ADRENALINE_DATABASE_URL in .env.example. If you already
# run PostgreSQL elsewhere, point ADRENALINE_DATABASE_URL at it instead.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
DATA="$ROOT/var/postgres"
PORT="${ADRENALINE_DEV_DB_PORT:-5432}"
DATABASE="adrenaline"

find_bin() {
  if command -v pg_ctl >/dev/null; then dirname "$(command -v pg_ctl)"; return; fi
  local candidate
  for candidate in /usr/lib/postgresql/*/bin /opt/homebrew/opt/postgresql*/bin; do
    [ -x "$candidate/pg_ctl" ] && latest="$candidate"
  done
  [ -n "${latest:-}" ] || { echo "PostgreSQL binaries not found (pg_ctl, initdb)." >&2; exit 1; }
  echo "$latest"
}
BIN="$(find_bin)"

running() { "$BIN/pg_ctl" -D "$DATA" status >/dev/null 2>&1; }

case "${1:-}" in
  start)
    if [ ! -f "$DATA/PG_VERSION" ]; then
      mkdir -p "$DATA"
      "$BIN/initdb" -D "$DATA" -U postgres --auth=trust -E UTF8 >/dev/null
      echo "created cluster in var/postgres"
    fi
    if running; then
      echo "already running"
    else
      "$BIN/pg_ctl" -D "$DATA" -l "$DATA/server.log" -w \
        -o "-c listen_addresses=127.0.0.1 -p $PORT -k ''" start >/dev/null
      echo "started on 127.0.0.1:$PORT"
    fi
    if ! "$BIN/psql" -h 127.0.0.1 -p "$PORT" -U postgres -Atqc \
      "SELECT 1 FROM pg_database WHERE datname = '$DATABASE'" postgres | grep -q 1; then
      "$BIN/createdb" -h 127.0.0.1 -p "$PORT" -U postgres "$DATABASE"
      echo "created database $DATABASE"
    fi
    ;;
  stop)
    if running; then "$BIN/pg_ctl" -D "$DATA" -w stop >/dev/null; echo "stopped"; else echo "not running"; fi
    ;;
  status)
    if running; then echo "running on 127.0.0.1:$PORT"; else echo "not running"; fi
    ;;
  *)
    echo "usage: $0 start|stop|status" >&2
    exit 2
    ;;
esac
