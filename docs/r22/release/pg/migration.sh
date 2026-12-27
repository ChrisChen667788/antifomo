#!/bin/bash
# From the repository root. No existing database URL is used.
set -euo pipefail
umask 077
base="$PWD"
scratch=$(mktemp -d /tmp/af-r22-migration.XXXXXX)
stop(){
  if [[ -f "$scratch/pg/postmaster.pid" ]]; then
    "$PG_BIN/pg_ctl" -D "$scratch/pg" -m fast -w stop >&2 || return 1
  fi
  if [[ "$scratch" == /tmp/af-r22-migration.?????? ]]; then
    "$base/backend/.venv311/bin/python" -I -c 'import shutil, sys; shutil.rmtree(sys.argv[1])' "$scratch"
  fi
}
trap stop EXIT
if [[ -z "${PG_BIN:-}" ]]; then
  (cd "$scratch" && npm pack --offline --ignore-scripts --silent '@embedded-postgres/darwin-arm64@16.15.0-beta.19' >&2 &&
    tar -xzf embedded-postgres-darwin-arm64-16.15.0-beta.19.tgz)
  PG_BIN="$scratch/package/native/bin"
fi
[[ "$PG_BIN" == /* ]]
mkdir -p "$scratch/backend/tests"
cp backend/tests/test_commercial_migrations.py "$scratch/backend/tests/"
(cd backend && rsync -ra --include='*/' --include='*.py' --include='*.ini' --include='*.mako' --exclude='*' app alembic alembic.ini "$scratch/backend/")
"$PG_BIN/initdb" -D "$scratch/pg" -U r22migration --auth-local=trust --auth-host=reject --no-locale -E UTF8 >"$scratch/init.log"
"$PG_BIN/pg_ctl" -D "$scratch/pg" -l "$scratch/server.log" -o "-h '' -k $scratch -p 54853" -w start >&2
cd "$scratch/backend"
env -i HOME="$scratch" TMPDIR="$scratch" PATH="/usr/bin:/bin" LC_ALL=C PYTHONUTF8=1 \
  PYTHONPATH="$PWD" PYTHONNOUSERSITE=1 PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 WECHAT_AGENT_AUTO_START=false \
  DATABASE_URL="sqlite:///$scratch/bootstrap.sqlite" \
  "$base/backend/.venv311/bin/python" - <<'PY'
import hashlib
import json
import os
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import create_engine, inspect, text

file = Path("tests/test_commercial_migrations.py")
target = "test_fresh_postgres_migration_when_explicitly_configured"
node = f"{file}::{target}"
assert not re.search("wechat|weixin|公众号|微信", file.read_text(), re.I)
root = Path.cwd().parent
assert re.fullmatch(r"/(?:private/)?tmp/af-r22-migration\.[a-zA-Z0-9]{6}", str(root))
assert (root / "pg/postmaster.pid").is_file()
uri = f"postgresql+pg8000://r22migration@/postgres?unix_sock={root}/.s.PGSQL.54853"
db = create_engine(uri)
with db.connect() as session:
    version = session.scalar(text("show server_version"))
    assert session.scalar(text("show listen_addresses")) == ""
    assert session.scalar(text("select inet_server_addr() is null"))
    assert Path(session.scalar(text("show data_directory"))).resolve() == root / "pg"
    assert not inspect(session).get_table_names()
db.dispose()
suite = root / "test.xml"
subprocess.run(
    [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", node,
     f"--junitxml={suite}", "--tb=short"],
    env=dict(os.environ, COMMERCIAL_TEST_POSTGRES_URL=uri),
    check=True, stdout=sys.stderr, timeout=180,
)
tree = ET.parse(suite)
test, = tree.findall(".//testcase")
assert test.get("name") == target
counts = {k: int(tree.find(".//testsuite").get(k)) for k in ("tests", "failures", "errors", "skipped")}
assert counts == {"tests": 1, "failures": 0, "errors": 0, "skipped": 0}
with db.connect() as session:
    revision = session.scalar(text("select version_num from alembic_version"))
    assert revision == "20261030_0045"
    tables = set(inspect(session).get_table_names())
    required = {"commercial_runs", "commercial_graph_checkpoints", "collector_sources",
                "commercial_opportunities", "commercial_memory_records"}
    assert required <= tables
db.dispose()
print(json.dumps({
    "at_utc": datetime.now(UTC).isoformat(),
    "engine": version,
    "transport": "private unix socket, TCP disabled",
    "test": "backend/" + node,
    "test_sha256": hashlib.sha256(file.read_bytes()).hexdigest(),
    "status": "passed", "passed": 1, **counts,
    "initial_tables": 0, "final_tables": len(tables),
    "migration": revision, "required_tables": sorted(required),
}, indent=2))
PY
