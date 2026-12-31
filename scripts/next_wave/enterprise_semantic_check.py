"""Bind milestones 701–800 to executed tests and a reversible V16–V18 snapshot."""

import argparse
import ast
import json
import re
from pathlib import Path
from xml.etree import ElementTree as ET

import enterprise_ops as ops
from forecast_io import ensure

HERE = Path(__file__).resolve().parent
DOCS = HERE.parents[1] / "docs" / "semantic-wave"
MODULES = ("reasoning", "balance", "calibration", "practicum")
SUITES = (*MODULES, "semantic_team", "semantic_check", "semantic_upgrade")


def contract():
    versions = next(
        t.value
        for t in ast.parse((HERE / "enterprise_app.py").read_text()).body
        if isinstance(t, ast.Assign) and getattr(t.targets[0], "id", None) == "VERSIONS"
    )
    releases = ast.literal_eval(versions)
    tests = {}
    for suffix in SUITES:
        filename = "test_enterprise_" + suffix
        for f in ast.parse((HERE / (filename + ".py")).read_text()).body:
            if not isinstance(f, ast.FunctionDef):
                continue
            tag = re.fullmatch(r"test_(1[78]\d\d)_.+", f.name)
            if tag:
                ensure(tag[1] not in tests)
                tests[tag[1]] = filename, f.name, f.lineno
    rows = []
    for module in ("fieldcheck", "finder"):
        for ext in ("py", "js", "css"):
            ensure((HERE / f"enterprise_{module}.{ext}").stat().st_size > 0)
    for module in MODULES:
        for ext in (
            ("py",) if module in ("reasoning", "balance") else ("py", "js", "css")
        ):
            ensure((HERE / f"enterprise_{module}.{ext}").stat().st_size > 0)
        plan = re.findall(
            r"^\| *(\d+) *\| *([\d.]+) *\|([^|]+)\|([^|]+)\|",
            (DOCS / f"{module}.md").read_text(),
            re.MULTILINE,
        )
        ensure(len(plan) == 25)
        for number, version, title, criterion in plan:
            i = len(rows)
            major, minor = 17 + i // 50, i % 50
            ensure(int(number) == 701 + i and version == f"{major}.{minor}.0")
            ensure(releases[major] == f"{major}.49.0-alpha.1")
            key = f"{major}{minor:02d}"
            ensure(key in tests)
            suite, name, line = tests.pop(key)
            rows.append(
                {
                    "id": int(number),
                    "version": version,
                    "module": module,
                    "title": title.strip(),
                    "criterion": criterion.strip(),
                    "suite": suite,
                    "case": name,
                    "line": line,
                }
            )
    ensure(not tests)
    return rows


def matrix(rows):
    lines = [
        "# 第 701–800 项开发与验收映射",
        "",
        "每行对应一个工程目标和一个主测试。运行结果、附加测试及生产边界见[本轮说明](README.md)。",
        "",
        "|序号|目标版本|功能|验收条件|回归入口|",
        "|---:|---|---|---|---|",
    ]
    for r in rows:
        lines.append(
            "|{id}|{version}|{title}|{criterion}|[{case}](../../scripts/next_wave/{suite}.py#L{line})|".format(
                **r
            )
        )
    return "\n".join(lines) + "\n"


def check_restore(r):
    ensure(r["roundtrip"] is True and r["original_unchanged"] is True)
    ensure(r["activated"] is False and r["production_approved"] is False)
    stations = r["stations"]
    ensure(len(stations) == 5 and stations == stations[::-1])
    ensure(r["digest"] == stations[2]["digest"])
    for station, n in zip(stations, (12, 13, 14, 13, 12), strict=True):
        ensure(station["schema"] == f"af.partition.{n}")
        ensure(station["projects"] == stations[0]["projects"] >= 2)
        ensure(station["attachments"] == stations[0]["attachments"] > 0)
        ensure(
            station["objects"]
            == (1 + len(ops.SCHEMAS[station["schema"]])) * station["projects"]
        )
        ensure(re.fullmatch("[a-f0-9]{64}", station["digest"]))


def verified(paths):
    runs = set()
    for path in paths:
        root = ET.parse(path).getroot()
        suites = list(root.iter("testsuite"))
        ensure(suites)
        for suite in suites:
            ensure(
                all(
                    int(suite.attrib[k]) == 0 for k in ("failures", "errors", "skipped")
                )
            )
            cases = suite.findall("testcase")
            ensure(len(cases) == int(suite.attrib["tests"]) > 0)
            for case in cases:
                ensure(
                    all(case.find(k) is None for k in ("failure", "skipped", "error"))
                )
                identity = case.attrib["classname"].split(".")[-1], case.attrib["name"]
                ensure(identity not in runs)
                runs.add(identity)
    return runs


def report(paths, receipt):
    check_restore(receipt)
    runs = verified(paths)
    rows = contract()
    ensure((DOCS / "matrix.md").read_text() == matrix(rows))
    for row in rows:
        row["passed"] = sum(
            m == row["suite"] and name.split("[", 1)[0] == row["case"]
            for m, name in runs
        )
        ensure(row["passed"] > 0)
    return {
        "contracts": ["17.49.0-alpha.1", "18.49.0-alpha.1"],
        "scope": "isolated",
        "production_approved": False,
        "tests": len(runs),
        "targets": rows,
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("xml", type=Path, nargs="*")
    p.add_argument("--restoration", type=Path)
    p.add_argument("--write-matrix", action="store_true")
    args = p.parse_args()
    if args.write_matrix:
        ensure(not args.xml and not args.restoration)
        (DOCS / "matrix.md").write_text(matrix(contract()))
    else:
        ensure(args.xml and args.restoration)
        print(
            json.dumps(
                report(args.xml, json.loads(args.restoration.read_text())),
                ensure_ascii=False,
                indent=2,
            )
        )


if __name__ == "__main__":
    main()
