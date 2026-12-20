#!/bin/bash
# Run from repo root with PG_BIN pointing to a PostgreSQL installation.
set -euo pipefail
: "${PG_BIN:?set the bin directory containing initdb and pg_ctl}"
probe=$(mktemp -d /tmp/af-r21-role.XXXXXX)
"$PG_BIN/initdb" -D "$probe/db" -U r21 --auth-local=trust --auth-host=reject --no-locale -E UTF8 >"$probe/cluster.log"
"$PG_BIN/pg_ctl" -D "$probe/db" -l "$probe/running.log" -o "-h '' -k $probe -p 54852" -w start >&2
close_cluster() {
  "$PG_BIN/pg_ctl" -D "$probe/db" -m fast -w stop >&2
}
trap close_cluster EXIT
export PROBE_TMP="$probe" PROBE_DB="postgresql+pg8000://r21@/postgres?unix_sock=$probe/.s.PGSQL.54852"
export WECHAT_AGENT_AUTO_START=false DATABASE_URL="sqlite:///$probe/base.sqlite" PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH="$PWD/backend:$PWD/backend/tests"
backend/.venv311/bin/python docs/r21/people/contention.py
