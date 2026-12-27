#!/bin/bash
# Run at the root of a source checkout. Nothing is written to the project database.
set -euo pipefail
umask 077
base=$PWD
temp=$(mktemp -d /tmp/af-r22-team.XXXXXX)
trap 'if [[ "$temp" == /tmp/af-r22-team.?????? ]]; then rm -rf -- "$temp"; fi' EXIT
cd backend
export WECHAT_AGENT_AUTO_START=false PYTHONDONTWRITEBYTECODE=1 COMMERCIAL_TEAM_MODE=true
export PYTHONPATH="$PWD:$PWD/tests" DATABASE_URL="sqlite:///$temp/bootstrap.sqlite"
export TRIAL_REPORT="$temp/result.json"
.venv311/bin/python -m pytest -p no:cacheprovider -q "$base/docs/r22/release/team_trial.py" >&2
cat "$TRIAL_REPORT"
