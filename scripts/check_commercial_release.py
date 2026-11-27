"""Commercial checks without WeChat-related tests or desktop automation.

The user deferred that entire test area on 2026-10-30. This opt-in command keeps
the existing historical `check` command intact and reports exclusions explicitly.
"""
from pathlib import Path
import json
import os
import re
import subprocess
import tempfile
import sys
import time
from datetime import datetime, timezone
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]
MATCH = re.compile(r'wechat|weixin|公众号|微信', re.I)
test_files = sorted((ROOT / 'backend/tests').glob('test_*.py'))
front_files = sorted((ROOT / 'src').rglob('*.test.ts')) + sorted((ROOT / 'src').rglob('*.test.tsx'))
excluded = [p for p in test_files + front_files if MATCH.search(p.name) or MATCH.search(p.read_text())]
backend = [str(p.relative_to(ROOT / 'backend')) for p in test_files if p not in excluded]
frontend = [str(p.relative_to(ROOT)) for p in front_files if p not in excluded]
# The suite also opens legacy routes. Team authorization cases select team mode in their own fixtures.
env = dict(os.environ, COMMERCIAL_TEAM_MODE='false', PENDING_ITEM_RECOVERY_ENABLED='false', RESEARCH_JOB_WORKER_ENABLED='false', WECHAT_AGENT_AUTO_START='false', LANGCHAIN_TRACING_V2='false', LANGSMITH_TRACING='false')

with tempfile.TemporaryDirectory(prefix='antifomo-commercial-check-') as temporary:
    env['DATABASE_URL'] = 'sqlite:///' + str(Path(temporary) / 'import.sqlite')
    receipt = {'started_at': datetime.now(timezone.utc).isoformat(), 'policy': 'WeChat-related tests deferred by user; no desktop or mouse automation', 'excluded_files': [str(p.relative_to(ROOT)) for p in excluded], 'default_test_mode': 'legacy compatibility; trusted-team fixtures opt in explicitly', 'backend_files': len(backend), 'frontend_files': len(frontend), 'selected_backend_files': backend, 'selected_frontend_files': frontend, 'node_groups_excluded': ['collector:state:test', 'miniapp:data-source-state:test'], 'steps': []}
    commands = [
        (['npm', 'run', 'lint'], ROOT),
        (['npx', 'vitest', 'run', *frontend, '--reporter=default', '--reporter=json', '--outputFile=' + str(Path(temporary) / 'vitest.json')], ROOT),
        (['npm', 'run', 'competitive:monitor:test'], ROOT),
        (['node', '--test', 'scripts/public_url_guard.test.mjs'], ROOT),
        (['npm', 'run', 'build'], ROOT),
        ([str(ROOT / 'backend/.venv311/bin/python'), '-m', 'pytest', '-q', *backend, '-k', 'not wechat and not weixin', '--junitxml=' + str(Path(temporary) / 'pytest.xml')], ROOT / 'backend'),
    ]
    print(json.dumps({k:v for k,v in receipt.items() if k!='excluded_files'}, ensure_ascii=False), flush=True)
    status = 0
    for command, cwd in commands:
        started = time.monotonic()
        result = subprocess.run(command, cwd=cwd, env=env)
        receipt['steps'].append({'command': [part.replace(str(ROOT) + '/', '') for part in command[:5]], 'exit_code': result.returncode, 'seconds': round(time.monotonic() - started, 2)})
        if result.returncode:
            status = result.returncode
            break
    if (Path(temporary) / 'vitest.json').exists():
        report = json.loads((Path(temporary) / 'vitest.json').read_text())
        receipt['frontend'] = {key: report.get(key) for key in ('numTotalTests', 'numPassedTests', 'numFailedTests', 'numPendingTests')}
    if (Path(temporary) / 'pytest.xml').exists():
        suite = ElementTree.parse(Path(temporary) / 'pytest.xml').getroot().find('testsuite')
        receipt['backend'] = {key: value for key, value in suite.attrib.items() if key != 'hostname'}
    receipt['finished_at'] = datetime.now(timezone.utc).isoformat()
    receipt['status'] = 'passed' if status == 0 else 'failed'
    output = ROOT / os.environ.get('COMMERCIAL_CHECK_OUTPUT', 'docs/r3/non-wechat-check-result.json')
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + '\n')
    print('Receipt:', output, flush=True)
    sys.exit(status)
