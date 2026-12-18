"""Commercial checks without WeChat-related tests or desktop automation.

The user deferred that entire test area on 2026-10-30. This opt-in command keeps
the existing historical `check` command intact and reports exclusions explicitly.
"""
from pathlib import Path
from hashlib import sha256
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

# Optional, local-only provenance for a candidate. No arguments, log output, hostnames or usernames.
def source_digest():
    paths = set()
    for root, patterns in {
        "src": ("*.ts", "*.tsx", "*.css", "ai-software-track.json", "infrastructure-track.json", "customer-service-track.json"), "backend/app": ("*.py",), "backend/tests": ("*.py",),
        "backend/alembic": ("*.py",), "scripts": ("*.py", "*.mjs", "r15*.json", "r16*.json", "r18*.json", "r19*.json"),
        "public/commercial-art": ("relay-20.webp",),
        "docs/r19/search": ("holdout.tsv", "seal.json", "boundary.tsv", "material-guard.patch"),
        "docs/r19/radar": ("fresh.json", "attachment-audit.json", "recount.py"),
        "docs/r18/search": ("holdout.tsv", "seal.json"),
        "docs/r18/radar": ("labels.json", "recount.py", "public.json"),
    }.items():
        for pattern in patterns:
            paths.update((ROOT / root).rglob(pattern))
    paths.update(ROOT / name for name in (
        "package.json", "package-lock.json", "backend/requirements-r15.lock", "backend/requirements.txt",
        "tsconfig.json", "next.config.ts", "backend/alembic.ini"
    ))
    h = sha256()
    count = 0
    for p in sorted(paths):
        if p.is_symlink() or not p.is_file() or any(part in (".venv", "node_modules", "__pycache__") for part in p.parts):
            continue
        h.update(p.relative_to(ROOT).as_posix().encode() + b"\x00" + sha256(p.read_bytes()).digest())
        count += 1
    return {"files": count, "sha256": h.hexdigest()}


def partitioned_tests(command, cwd, env, temporary, count):
    """Separate per-file pytest invocations, imports, scratch stores and JUnit results."""
    from concurrent.futures import ThreadPoolExecutor
    from types import SimpleNamespace

    def execute(index):
        out = Path(temporary) / ("group-" + str(index))
        out.mkdir()
        context = dict(env, DATABASE_URL="sqlite:///" + str(out / "import.sqlite"), TMPDIR=str(out))
        tests = backend[index::count]
        group = [*command[:4], *tests, "-k", "not wechat and not weixin", "-p", "no:cacheprovider",
                 "--basetemp=" + str(out / "tmp"), "--junitxml=" + str(out / "result.xml")]
        print("Backend group", index + 1, "files", len(tests), flush=True)
        return subprocess.run(group, cwd=cwd, env=context).returncode

    start = time.monotonic()
    with ThreadPoolExecutor(max_workers=count) as pool:
        statuses = list(pool.map(execute, range(count)))
    root = ElementTree.Element("testsuites")
    combined = ElementTree.SubElement(root, "testsuite", name="pytest", time=str(round(time.monotonic() - start, 3)))
    for index in range(count):
        xml = Path(temporary) / f"group-{index}/result.xml"
        if not xml.exists():
            return SimpleNamespace(returncode=1)
        for suite in ElementTree.parse(xml).getroot().iter("testsuite"):
            for k in ("tests", "errors", "failures", "skipped"):
                combined.set(k, str(int(combined.get(k, "0")) + int(suite.get(k, "0"))))
            combined.extend(suite.findall("testcase"))
    if len(combined) != int(combined.get("tests")):
        raise ValueError("Test count does not match cases")
    ElementTree.ElementTree(root).write(Path(temporary) / "pytest.xml", encoding="utf-8")
    return SimpleNamespace(returncode=next((v for v in statuses if v), 0))


detailed = os.environ.get("COMMERCIAL_CHECK_PROVENANCE") == "1"
with tempfile.TemporaryDirectory(prefix='antifomo-commercial-check-') as temporary:
    env['DATABASE_URL'] = 'sqlite:///' + str(Path(temporary) / 'import.sqlite')
    receipt = {'started_at': datetime.now(timezone.utc).isoformat(), 'policy': 'WeChat-related tests deferred by user; no desktop or mouse automation', 'excluded_files': [str(p.relative_to(ROOT)) for p in excluded], 'default_test_mode': 'legacy compatibility; trusted-team fixtures opt in explicitly', 'backend_files': len(backend), 'frontend_files': len(frontend), 'selected_backend_files': backend, 'selected_frontend_files': frontend, 'node_groups_excluded': ['collector:state:test', 'miniapp:data-source-state:test'], 'steps': []}
    if detailed:
        receipt["source_before"] = source_digest()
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
        count = int(os.environ.get("COMMERCIAL_CHECK_GROUPS", "1"))
        if not 1 <= count <= 4:
            raise ValueError("Expected 1 to 4 backend groups")
        if count > 1 and cwd == ROOT / "backend":
            receipt["backend_groups"] = count
            result = partitioned_tests(command, cwd, env, temporary, count)
        else:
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
        if detailed:
            receipt["backend_cases"] = [
                {"suite": t.get("classname"), "name": t.get("name", "").split("[", 1)[0],
                 "status": next((s for s in ("skipped", "failure", "error") if t.find(s) is not None), "passed")}
                for t in suite.iter("testcase")
            ]
    if detailed and (Path(temporary) / "vitest.json").exists():
        receipt["frontend_suites"] = [
            {"file": str(Path(t["name"]).relative_to(ROOT)), "status": t["status"],
             "count": len(t.get("assertionResults", []))} for t in report["testResults"]
        ]
    if detailed:
        receipt["source_after"] = source_digest()
        receipt["stable_tree"] = receipt["source_before"] == receipt["source_after"]
        if not receipt["stable_tree"]:
            status = status or 2
    receipt['finished_at'] = datetime.now(timezone.utc).isoformat()
    receipt['status'] = 'passed' if status == 0 else 'failed'
    output = ROOT / os.environ.get('COMMERCIAL_CHECK_OUTPUT', 'docs/r3/non-wechat-check-result.json')
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + '\n')
    print('Receipt:', output, flush=True)
    sys.exit(status)
