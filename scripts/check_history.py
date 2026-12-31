"""Run isolated historical workflows and verify the assertions behind the release matrix."""

from __future__ import annotations

import argparse
import ast
import json
import os
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
WAVE = ROOT / "scripts/next_wave"
OPT_IN = (
    "ENTERPRISE_TEST",
    "AMENDMENT_EXPORT_TEST",
    "ARCHIVE_EXPORT_TEST",
    "CLAUSES_EXPORT_TEST",
    "CRM_EXPORT_TEST",
    "FORECAST_EXPORT_TEST",
    "KICKOFF_EXPORT_TEST",
    "PARTNER_EXPORT_TEST",
    "PARTNER_FILES_TEST",
    "REFERENCE_EXPORT_TEST",
    "RUN_LOT_AUDIT_HTTP",
    "TEST_CLONE_SCHEMA",
)
MATRICES = (
    ("enterprise-wave/matrix", 110, 159),
    ("enterprise-wave/final-matrix", 160, 200),
    ("field-wave/matrix", 201, 300),
    ("operations-wave/matrix", 301, 400),
    ("assurance-wave/matrix", 401, 500),
    ("resolution-wave/matrix", 501, 600),
    ("retrieval-wave/matrix", 601, 700),
    ("semantic-wave/matrix", 701, 800),
    ("logic-wave/goods", 801, 850),
    ("logic-wave/settlement", 851, 900),
    ("logic-wave/ownership", 901, 950),
    ("logic-wave/review", 951, 1000),
)


def matrix(cases):
    """Reject missing, moved or skipped test targets instead of counting headings."""
    evidence = {}
    definitions = {}
    for doc, first, last in MATRICES:
        source = (ROOT / "docs" / (doc + ".md")).read_text(encoding="utf8")
        rows = re.findall(r"^\| *(\d+) *\|(.*)", source, re.MULTILINE)
        if [int(i) for i, _ in rows] != list(range(first, last + 1)):
            raise ValueError(f"Non-contiguous matrix {doc}")
        for number, row in rows:
            link = re.search(r"scripts/next_wave/(test_\w+)\.py#L(\d+)\)", row)
            if not link:
                raise ValueError(f"Missing test for {number}")
            module, line = link.groups()
            if module not in definitions:
                tree = ast.parse((WAVE / (module + ".py")).read_text(encoding="utf8"))
                definitions[module] = {
                    fn.lineno: fn.name
                    for fn in tree.body
                    if isinstance(fn, ast.FunctionDef) and fn.name.startswith("test_")
                }
            name = definitions[module].get(int(line))
            if (module, name) not in cases:
                raise ValueError(
                    f"Unverified test link at {doc} row {number}, {module}:{line}"
                )
            if doc.startswith("logic-wave/"):
                major, minor = divmod(int(number) - 801, 50)
                expected = f"{major + 21}.{minor}.0"
                if (
                    row.split("|", 1)[0].strip() != expected
                    or not name.startswith(f"test_{major + 21}{minor:02d}_")
                    or f"[{name}](" not in row
                    or f"{module}::{name}" in evidence.values()
                ):
                    raise ValueError(
                        f"Version or primary test mismatch at {doc} row {number}"
                    )
            evidence[number] = f"{module}::{name}"
    return evidence


def check(suite):
    tests = list(ET.parse(suite).iter("testcase"))
    if not tests or any(
        t.find(tag) is not None
        for t in tests
        for tag in ("failure", "error", "skipped")
    ):
        raise ValueError("Incomplete historical run")
    ids = {(t.attrib["classname"], t.attrib["name"]) for t in tests}
    if len(ids) != len(tests):
        raise ValueError("Duplicated test identities")

    # A JUnit classname may name a pytest module or a unittest class within
    # that module. Keep the full identity for duplicate detection above.
    def module(classname):
        parts = classname.split(".")
        return next(
            (part for part in reversed(parts) if part.startswith("test_")), parts[-1]
        )

    cases = {(module(m), n.split("[")[0]) for m, n in ids}
    files = {m for m, _ in cases}
    required = {p.stem for p in WAVE.glob("test_*.py")} | {p.stem for p in acceptance()}
    if required - files:
        raise ValueError(f"Missing suites {sorted(required - files)}")
    return {
        "tests": len(tests),
        "suites": len(files),
        "matrix": matrix(cases),
        "scope": "isolated synthetic workflows",
        "production_approved": False,
    }


def acceptance():
    # role_acceptance is a standalone CLI with a separate receipt.
    return sorted(
        p for p in WAVE.glob("*_acceptance.py") if p.name != "role_acceptance.py"
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output", type=Path, help="New directory for the report and JUnit results"
    )
    parser.add_argument(
        "--jobs",
        type=int,
        default=1,
        choices=range(1, 5),
        help="Isolated pytest processes (default 1)",
    )
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="af-history-") as tmp:
        folder = args.output.resolve() if args.output else Path(tmp) / "results"
        folder.mkdir(parents=True, exist_ok=False)
        xml = folder / "tests.xml"
        sources = [
            ROOT / s
            for s in ("backend", "backend/tests", "scripts", "scripts/next_wave", ".")
        ]
        env = dict(
            os.environ,
            PYTHONPATH=os.pathsep.join(map(str, sources)),
            DATABASE_URL="sqlite://",
            PYTEST_ADDOPTS="",
            WECHAT_AGENT_AUTO_START="false",
            WECHAT_URL_SEARCH_ENABLED="false",
            PENDING_ITEM_RECOVERY_ENABLED="false",
            RESEARCH_JOB_WORKER_ENABLED="false",
            COMMERCIAL_TEAM_MODE="false",
            LANGSMITH_TRACING="false",
            LANGCHAIN_TRACING_V2="false",
            LLM_PROVIDER="mock",
            STRATEGY_LLM_PROVIDER="mock",
            HF_HUB_OFFLINE="1",
            TRANSFORMERS_OFFLINE="1",
            TMPDIR=tmp,
            PYTHONDONTWRITEBYTECODE="1",
        )
        for key in (
            "AF_R15_REAL_PDF",
            "AF_LIVE_TED",
            "AF_OFFICE_REPORT",
            "AF_ORDER_ENABLED",
            "COMMERCIAL_TEST_POSTGRES_URL",
        ):
            env.pop(key, None)
        env.update({"AF_" + name: "1" for name in OPT_IN})
        files = sorted(
            p
            for d in ("next_wave", "next", "acceptance")
            for p in (ROOT / "scripts" / d).glob("test_*.py")
        )
        suites = files + acceptance()

        def run_group(index):
            with tempfile.TemporaryDirectory(dir=tmp) as scratch:
                result = Path(scratch) / "results.xml"
                subprocess.run(
                    [
                        sys.executable,
                        "-m",
                        "pytest",
                        "-q",
                        "--tb=short",
                        "-p",
                        "no:cacheprovider",
                        *map(str, suites[index :: args.jobs]),
                        "-k",
                        "not wechat and not weixin",
                        "--junitxml=" + str(result),
                    ],
                    cwd=ROOT,
                    env=dict(env, TMPDIR=scratch),
                    check=True,
                )
                return ET.parse(result).getroot()

        with ThreadPoolExecutor(max_workers=args.jobs) as pool:
            groups = list(pool.map(run_group, range(args.jobs)))
        merged = ET.Element("testsuites")
        for group in groups:
            if group.tag != "testsuites" or not group.findall("testsuite"):
                raise ValueError("Missing group tests")
            merged.extend(list(group))
        ET.ElementTree(merged).write(xml, encoding="utf-8", xml_declaration=True)
        report = check(xml)
        (folder / "summary.json").write_text(
            json.dumps(report, indent=2) + "\n", encoding="utf8"
        )
        print(
            f"{report['tests']} tests, {len(report['matrix'])} linked targets, isolated scope"
        )


if __name__ == "__main__":
    main()
