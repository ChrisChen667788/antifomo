"""Check the 301–400 delivery against actual test identities and restoration receipts.

Use only locally generated JUnit documents from the synthetic development suites.
"""

import argparse
import ast
import json
import re
from pathlib import Path
from xml.etree import ElementTree as ET

import enterprise_ops as ops
from forecast_io import ensure

HERE = Path(__file__).resolve().parent
DOCS = HERE.parents[1] / "docs" / "operations-wave"
SUITES = (
    "sourcing",
    "strategy",
    "success",
    "intake",
    "actions",
    "operations_upgrade",
    "operations_team",
    "operations_check",
)


def contract():
    plan = re.findall(
        r"^\|(\d+)\|(\d+)\.(\d+)\.0\|([^|]+)\|([^|]+)\|",
        (DOCS / "plan.md").read_text(),
        re.MULTILINE,
    )
    ensure(len(plan) == 100)
    versions = next(
        item.value
        for item in ast.parse((HERE / "enterprise_app.py").read_text()).body
        if isinstance(item, ast.Assign)
        and getattr(item.targets[0], "id", None) == "VERSIONS"
    )
    releases = ast.literal_eval(versions)
    tests = {}
    for suffix in SUITES:
        filename = "test_enterprise_" + suffix
        for f in ast.parse((HERE / (filename + ".py")).read_text()).body:
            if not isinstance(f, ast.FunctionDef):
                continue
            tag = re.fullmatch(r"test_(9\d\d|10\d\d)_.+", f.name)
            if tag:
                tests.setdefault(tag[1], []).append((filename, f.name, f.lineno))
    rows = []
    for i, (number, generation, minor, title, criterion) in enumerate(plan):
        major = int(generation)
        ensure(int(number) == 301 + i and major == 9 + i // 50 and int(minor) == i % 50)
        ensure(releases[major] == f"{major}.49.0-alpha.1")
        tag = f"{major}{int(minor):02d}"
        cases = tests.pop(tag)
        rows.append(
            {
                "id": int(number),
                "version": f"{major}.{minor}.0",
                "title": title,
                "criterion": criterion,
                "checks": cases,
            }
        )
    ensure(not tests)
    return rows


def check_restore(receipt):
    ensure(receipt["roundtrip"] is True and receipt["original_unchanged"] is True)
    ensure(receipt["activated"] is False and receipt["production_approved"] is False)
    stations = receipt["stations"]
    ensure(stations == stations[::-1] and len(stations) == 5)
    ensure(receipt["digest"] == stations[2]["digest"])
    for station, n in zip(stations, (4, 5, 6, 5, 4), strict=True):
        ensure(station["schema"] == f"af.partition.{n}")
        ensure(
            station["projects"] == stations[0]["projects"] > 0
            and station["attachments"] == stations[0]["attachments"]
        )
        ensure(
            station["objects"]
            == (1 + len(ops.SCHEMAS[station["schema"]])) * station["projects"]
        )
        ensure(re.fullmatch("[a-f0-9]{64}", station["digest"]))


def verified(tests):
    runs = set()
    for path in tests:
        suite = ET.parse(path).getroot().find("testsuite")
        ensure(
            suite is not None
            and all(
                int(suite.attrib[k]) == 0 for k in ("failures", "errors", "skipped")
            )
        )
        cases = suite.findall("testcase")
        ensure(len(cases) == int(suite.attrib["tests"]) > 0)
        for case in cases:
            ensure(
                not any(
                    case.find(k) is not None for k in ("failure", "skipped", "error")
                )
            )
            identity = case.attrib["classname"].split(".")[-1], case.attrib["name"]
            ensure(identity not in runs)
            runs.add(identity)
    return runs


def report(paths, receipt):
    check_restore(receipt)
    runs = verified(paths)
    rows = contract()
    for row in rows:
        hits = 0
        for suite, name, _ in row["checks"]:
            count = sum(
                f == suite and test.split("[", 1)[0] == name for f, test in runs
            )
            ensure(count > 0)
            hits += count
        row["passed"] = hits
    return {
        "contracts": ["9.49.0-alpha.1", "10.49.0-alpha.1"],
        "scope": "isolated",
        "release_approved": False,
        "tests": len(runs),
        "targets": rows,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("xml", type=Path, nargs="+")
    parser.add_argument("--restoration", required=True, type=Path)
    args = parser.parse_args()
    print(
        json.dumps(
            report(args.xml, json.loads(args.restoration.read_text())),
            indent=2,
            ensure_ascii=False,
        )
    )
