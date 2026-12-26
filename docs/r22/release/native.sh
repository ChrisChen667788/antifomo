#!/bin/bash
# From the repository root, using the existing offline caches. Only temporary installations are removed.
set -euo pipefail
umask 077
export WECHAT_AGENT_AUTO_START=false NEXT_TELEMETRY_DISABLED=1 PYTHONDONTWRITEBYTECODE=1
: "${WHEELS:?Absolute path to the wheelhouse matching backend/requirements-r15.lock}"
: "${FONTS:?Absolute path to the Noto Sans Hans font pair}"
[[ "$WHEELS" == /* && "$FONTS" == /* && -d "$WHEELS" && -d "$FONTS" ]]
mkdir -p output
out=$(mktemp -d "$PWD/output/r22-recheck.XXXXXX")
work=$(mktemp -d /tmp/af-r22-install.XXXXXX)
trap 'if [[ "$work" == /tmp/af-r22-install.?????? ]]; then rm -rf -- "$work"; fi' EXIT
echo "$out"
archive="$out/Anti-FOMO-commercial-native-2.302.2.zip"
python3.11 scripts/r15_handoff.py pack "$archive" --version 2.302.2 | tee "$out/pack.log"
sha=$(cut -d' ' -f1 "$out/pack.log")
python3.11 scripts/r15_handoff.py verify "$archive" --sha256 "$sha"
args=("$archive" --sha256 "$sha" --wheels "$WHEELS" --fonts "$FONTS")
python3.11 scripts/r16_native.py recover "${args[@]}" --output "$out/recover.json"
python3.11 scripts/r16_native.py install "${args[@]}" --output "$out/install.json" --destination "$work/accepted"
cd "$work/accepted/source"
node_modules/.bin/vitest run src/components/commercial/r22-*.test.tsx --reporter=default --reporter=json --outputFile.json="$out/installed-front.json"
cd backend
DATABASE_URL="sqlite:///$work/temporary.sqlite" "$work/accepted/empty-env/bin/python" -m pytest -q -p no:cacheprovider tests/test_r22_*.py --junitxml="$out/installed-back.xml"
