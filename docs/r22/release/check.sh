#!/bin/bash
# Run at the repository root. The two PostgreSQL tests use separate empty clusters.
set -euo pipefail
umask 077
export WECHAT_AGENT_AUTO_START=false NEXT_TELEMETRY_DISABLED=1
scratch=$(mktemp -d /tmp/af-r22-full.XXXXXX)
stop() {
  if [[ -f "$scratch/pg/postmaster.pid" ]]; then
    "$PG_BIN/pg_ctl" -D "$scratch/pg" -m fast -w stop >&2 || return 1
  fi
  if [[ "$scratch" == /tmp/af-r22-full.?????? ]]; then rm -rf -- "$scratch"; fi
}
trap stop EXIT
if [[ -z "${PG_BIN:-}" ]]; then
  (cd "$scratch" && npm pack --offline --ignore-scripts --silent '@embedded-postgres/darwin-arm64@16.15.0-beta.19' >&2 &&
    tar -xzf embedded-postgres-darwin-arm64-16.15.0-beta.19.tgz)
  PG_BIN="$scratch/package/native/bin"
fi
[[ "$PG_BIN" == /* ]]
"$PG_BIN/initdb" -D "$scratch/pg" -U r22check --auth-local=trust --auth-host=reject --no-locale -E UTF8 >"$scratch/init.log"
"$PG_BIN/pg_ctl" -D "$scratch/pg" -l "$scratch/server.log" -o "-h '' -k $scratch -p 54854" -w start >&2
export ANTIFOMO_TEST_PG_BIN="$PG_BIN"
export COMMERCIAL_TEST_POSTGRES_URL="postgresql+pg8000://r22check@/postgres?unix_sock=$scratch/.s.PGSQL.54854"
export COMMERCIAL_CHECK_PROVENANCE=1 COMMERCIAL_CHECK_GROUPS=4
export COMMERCIAL_CHECK_OUTPUT="${COMMERCIAL_CHECK_OUTPUT:-output/r22/recheck.json}"
npm run check:commercial
