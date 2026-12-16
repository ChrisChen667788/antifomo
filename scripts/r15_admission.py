"""Offline report only. Never changes a binding, a deployment, or a user's permissions."""
from __future__ import annotations

import argparse
from collections import Counter
import csv
from hashlib import sha256
import json
from math import ceil, isfinite
from pathlib import Path

DEFAULT = Path(__file__).resolve().parents[1] / "docs/r15"


def read(path):
    def invalid(value):
        raise ValueError(f"Non-finite input: {value}")
    return json.loads(path.read_bytes(), parse_constant=invalid)


def check(value, goal, direction, unit, evidence):
    if value is not None and (type(value) not in (float, int) or not isfinite(value)):
        raise ValueError("Invalid measured value")
    if direction not in ("min", "max"):
        raise ValueError("Unknown comparison")
    success = None if value is None else (value >= goal if direction == "min" else value <= goal)
    return dict(value=round(value, 3) if value is not None else None, goal=goal, direction=direction,
                unit=unit, status="pending" if success is None else "pass" if success else "fail",
                evidence=evidence)


def evaluate(folder):
    questions = folder / "holdout.tsv"
    book = list(csv.reader(questions.read_text().splitlines(), delimiter="\t"))[1:]
    if len(book) != 52 or len({q[3] for q in book}) != len(book):
        raise ValueError("Incomplete or duplicate paired questions")
    expected = Counter(r[0] for r in book if r[2] != "-")
    if expected != Counter({"销售":10,"售前":10,"交付":10,"服务":10}):
        raise ValueError("Role set changed")
    if Counter(r[1] for r in book) != Counter({"口语":24,"业务":8,"跨岗":8,"高风险":8,"无对应":4}):
        raise ValueError("Question mix changed")
    if any((kind in {"高风险","无对应"}) != (target == "-") for _,kind,target,_ in book):
        raise ValueError("Inconsistent labels")
    pairs = {}
    for n in [100,1000,10000]:
        results = read(folder / f"holdout/rank-{n}.json")
        if results["size"] != n:
            raise ValueError("Wrong scale")
        pairs[str(n)] = results["rows"], "assisted"
    runtime = read(folder / "holdout/product-patched.json")
    if runtime["questions_sha256"] != sha256(questions.read_bytes()).hexdigest():
        raise ValueError("Product question hash mismatch")
    pairs["product"] = runtime["rows"], "memos"
    points = {}
    for name, (rows, mode) in pairs.items():
        if [[r["role"],r["kind"],r["target"],r["query"]] for r in rows] != book:
            raise ValueError("Mismatched questions")
        def measure(arm):
            first = oral = unsafe = 0
            for r in rows:
                ids = r[arm]["ids"] if name == "product" else r[arm]
                if not isinstance(ids, list) or any(not isinstance(k, str) for k in ids):
                    raise ValueError("Candidate IDs required")
                hit = r["target"] != "-" and ids[:1] == [r["target"]]
                first += hit
                oral += hit and r["kind"] == "口语"
                unsafe += r["kind"] == "高风险" and bool(ids)
            return dict(first=first, oral=oral, unsafe=unsafe)
        left, right = measure("local"), measure(mode)
        points[name] = dict(local=left, enhanced=right, gain_pp=100*(right["first"]-left["first"])/40,
                            oral_percent=100*right["oral"]/24)
    load = read(folder / "load/summary.json")
    outages = read(folder / "outage/summary.json")
    def tail(arm):
        times = [r[arm]["ms"] for r in runtime["rows"]]
        if any(not isfinite(t) or t<=0 for t in times):
            raise ValueError("Invalid latency")
        return sorted(times)[ceil(len(times)*.95)-1]
    costs = {key: row["plugin_overhead_percent"] for key,row in load["p95_ms_median_of_three_batches"].items()}
    if set(costs) != {"1","4","10"}:
        raise ValueError("Missing concurrency")
    costs["product"] = round((tail("memos") / tail("local") - 1)*100, 2)
    completed = []
    for mode in ("offline","http503","timeout"):
        record = outages[mode]
        if (record["attempted"] != 48 or not 0 <= record["passed"] <= 48 or
            (mode != "offline" and record["explicit_fallback"] != 32)):
            raise ValueError("Missing failure-path coverage")
        completed.append(100 * record["passed"] / 48)
    boundary = load["product_http_double"]
    failed_checks = sum(boundary[k] is not True for k in (
        "project_space_and_fact_denied_without_export","mid_search_revoke_hidden","mid_search_narrow_hidden"))
    failed_checks += int(boundary["calls_after_narrowing"] != 0)
    cycle = read(folder / "local-cycle.json")["scripted_skills"]
    if len(cycle) != 16:
        raise ValueError("Missing cross-project checks")
    failed_checks += sum(c["other_project_hidden"] is not True for c in cycle)
    gates = {
        "top1_gain":check(min(p["gain_pp"] for p in points.values()),5,"min","percentage_points","holdout/rank-*.json, holdout/product-patched.json"),
        "oral_top1":check(min(p["oral_percent"] for p in points.values()),85,"min","percent","24 oral prompts per scale"),
        "high_risk_wrong":check(max(p["enhanced"]["unsafe"] for p in points.values()),0,"max","cases","8 exact-fact negatives per scale, final output only"),
        "scope_leaks":check(failed_checks,0,"max","failed_checks","local-cycle.json + load/fallback.json, scoped synthetic cases only"),
        "net_time_saved":check(None,15,"min","percent","requires paired human completion times including verification and rework"),
        "p95_overhead":check(max(costs.values()),20,"max","percent","separate paths, no pooling"),
        "outage_continuity":check(min(completed),100,"min","percent","48 steps each offline, 503, timeout"),
    }
    return dict(scope="synthetic engineering only", default="local", decision="do_not_promote",
                eligible_for_human_review=all(g["status"]=="pass" for g in gates.values()),
                gates=gates, paired=points, overhead_percent=costs,
                unverified=["real project cases","human productivity","production isolation","cost per accepted action"])


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--folder",type=Path,default=DEFAULT)
    cli.add_argument("--require-pass",action="store_true")
    args = cli.parse_args()
    report = evaluate(args.folder)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if args.require_pass and not report["eligible_for_human_review"]:
        raise SystemExit(2)
