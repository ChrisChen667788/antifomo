#!/bin/bash
# Standard migration rehearsal uses pg_rehearsal, which only listens on a private socket.
set -euo pipefail
umask 077
base=$PWD
stage=$(mktemp -d /tmp/af-r22-envelope.XXXXXX)
trap 'if [[ "$stage" == /tmp/af-r22-envelope.?????? ]]; then rm -rf -- "$stage"; fi' EXIT
if [[ -z "${PG_BIN:-}" ]]; then
  (cd "$stage" && npm pack --offline --ignore-scripts --silent '@embedded-postgres/darwin-arm64@16.15.0-beta.19' >&2 &&
    tar -xzf embedded-postgres-darwin-arm64-16.15.0-beta.19.tgz)
  PG_BIN="$stage/package/native/bin"
fi
[[ "$PG_BIN" == /* ]]
export ANTIFOMO_TEST_PG_BIN="$PG_BIN" WECHAT_AGENT_AUTO_START=false DATABASE_URL="sqlite:///$stage/bootstrap.sqlite" PYTHONDONTWRITEBYTECODE=1
cd backend
file=tests/test_pg_task_envelope_frozen_migration.py
test=test_upgrading_postgres_enforces_frozen_json
.venv311/bin/python -m pytest -p no:cacheprovider -q "$file::$test" --junitxml="$stage/junit.xml" >&2
.venv311/bin/python - "$file" "$test" "$stage/junit.xml" <<'PY'
import hashlib, json, sys, xml.etree.ElementTree as ET
from datetime import datetime, UTC
from pathlib import Path
file, name, path = sys.argv[1:]
tree = ET.parse(path)
case, = tree.findall('.//testcase')
counts = {k:int(tree.find('.//testsuite').get(k)) for k in ('tests','failures','errors','skipped')}
assert case.get('name') == name and counts == dict(tests=1, failures=0, errors=0, skipped=0)
print(json.dumps(dict(at_utc=datetime.now(UTC).isoformat(), test='backend/'+file+'::'+name,
                     test_sha256=hashlib.sha256(Path(file).read_bytes()).hexdigest(), status='passed',passed=1,**counts),indent=2))
PY
