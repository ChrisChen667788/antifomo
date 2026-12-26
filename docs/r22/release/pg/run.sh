#!/bin/bash
# Run from the checkout root. Requires local pg8000, pytest and cached native server.
set -euo pipefail
umask 077
base="$PWD"
out=docs/r22/release/pg
scratch=$(mktemp -d /tmp/af-r22-test.XXXXXX)
if [[ -z "${PG_BIN:-}" ]]; then
  (cd "$scratch" && npm pack --offline --ignore-scripts --silent '@embedded-postgres/darwin-arm64@16.15.0-beta.19' >&2 && tar -xzf embedded-postgres-darwin-arm64-16.15.0-beta.19.tgz)
  PG_BIN="$scratch/package/native/bin"
fi
[[ "$PG_BIN" == /* ]]
stop(){
  if [[ -f "$scratch/pg/postmaster.pid" ]]; then
    "$PG_BIN/pg_ctl" -D "$scratch/pg" -m fast -w stop >&2 || return 1
  fi
  [[ "$scratch" == /tmp/af-r22-test.?????? ]] && rm -rf "$scratch"
}
trap stop EXIT
mkdir -p "$scratch/backend"
# Copy Python sources and migration metadata only. Keep application settings outside the working tree.
(cd backend && rsync -ra --include='*/' --include='*.py' --include='*.ini' --include='*.mako' --exclude='*' app alembic alembic.ini tests "$scratch/backend/")
"$PG_BIN/initdb" -D "$scratch/pg" -U r22 --auth-local=trust --auth-host=reject --no-locale -E UTF8 >"$scratch/init.log"
"$PG_BIN/pg_ctl" -D "$scratch/pg" -l "$scratch/server.log" -o "-h '' -k $scratch -p 54852" -w start >&2
(cd "$scratch/backend" && env -i HOME="$scratch" TMPDIR="$scratch" PATH="/usr/bin:/bin" LC_ALL=C PYTHONUTF8=1 \
  PYTHONPATH="$PWD:$PWD/tests" PYTHONNOUSERSITE=1 PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 WECHAT_AGENT_AUTO_START=false \
  DATABASE_URL="sqlite:///$scratch/bootstrap.sqlite" \
  "$base/backend/.venv311/bin/python" "$base/$out/exercise.py") >"$scratch/report.json"
cat "$scratch/report.json"
