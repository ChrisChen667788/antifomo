"""Recompute 2.166.1 metrics from local traces. Emit only fixed-name public aggregates."""
from __future__ import annotations

import argparse
from datetime import UTC, datetime, timedelta
import json
from math import ceil, isfinite
from pathlib import Path
import re
from statistics import median
from uuid import UUID

from r6_target_load_receipt import distinct_overlap, timestamp
from r16_capacity_report import check_reads, expected_digest

GROUPS = ("service-cases", "quality", "search", "mixed", "batch")
ACTORS = ("admin", "editor", "delivery", "service")
DENIALS = ("service-cases", "quality", "search", "batch", "docx", "pdf")


def require(test, description):
    if not test:
        raise ValueError(description)


def metric(value):
    require(type(value) in (int, float) and isfinite(value) and value >= 0, "invalid metric")
    return value


def p95(values):
    return sorted(values)[ceil(0.95 * len(values)) - 1]


def access_checks(access):
    result = {}
    for phase in ("other_space", "after_revocation"):
        codes = access[phase]
        require(set(codes) == set(DENIALS), "missing denial probe")
        require(all(type(v) is int and 100 <= v <= 599 for v in codes.values()), "invalid denial status")
        result[phase] = {name: codes[name] for name in DENIALS}
    allowed = access["editor_after_revocation"]
    require(set(allowed) == set(DENIALS[:4]), "missing grant probe")
    result["retained_editor_verified"] = sum(v is True for v in allowed.values())
    result["passed"] = result["retained_editor_verified"] == 4 and all(
        code in (403, 404) for phase in ("other_space", "after_revocation") for code in access[phase].values()
    )
    return result


def groups(data, registration):
    """Rebuild the actual 4-person waves, including the mixed workload's fixed rotation."""
    scope = data["scope"]
    require(scope == registration, "registration differs")
    require(scope["deployment_id"] == "isolated-postgres-asgi" and scope["environment"] == "rehearsal",
            "isolated database required")
    require(re.fullmatch(r"postgres \(PostgreSQL\) 16\.\d+", data["server"]), "expected PG 16")
    require(re.fullmatch(r"[a-f0-9]{64}", scope["build_digest"]), "invalid build")
    require(scope["batch_path"] == "bundle" and scope["batch_files"] == 2 and
            scope["requests_per_endpoint"] == 20 and scope["requested_concurrency"] == 4 and
            scope["budget_p95_ms"] == 500 and tuple(scope["readers"]) == ACTORS and len(data["rounds"]) == 3,
            "expected the registered 4 x 5 x 20 x 3 workload")
    require(metric(scope["attachment_bytes"]) > 0, "empty attachment")
    for key in ("space_id", "pilot_id"):
        UUID(scope[key])
    start, end = timestamp(scope["registered_at"]), timestamp(scope["until"])
    require(timedelta(minutes=15) <= end - start <= timedelta(minutes=16), "window")
    end = min(datetime.now(UTC), end)
    seen = set()
    rounds = []
    for trial in data["rounds"]:
        require(all(trial[k] == scope[k] for k in ("deployment_id", "space_id", "pilot_id", "environment", "build_digest")),
                "scope drift")
        run_id = UUID(trial["run_id"])
        require(run_id not in seen and len(trial["observations"]) == 100, "round count")
        seen.add(run_id)
        observations = iter(trial["observations"])
        results = {}
        for group in GROUPS:
            samples = []
            failures = 0
            for wave in range(5):
                items = []
                for index, reader in enumerate(ACTORS):
                    row = next(observations)
                    request_id = UUID(row["request_id"])
                    part = GROUPS[(index + wave) % 3] if group == "mixed" else group
                    require(request_id not in seen and row["reader"] == reader and row["endpoint"] == group
                            and row["operation"] == part, "load schedule changed")
                    seen.add(request_id)
                    a, b = timestamp(row["started_at"]), timestamp(row["finished_at"])
                    require(start <= a < b <= end, "observation outside wave")
                    status = row["status_code"]
                    require(type(status) is int and (status == 0 or 100 <= status <= 599)
                            and type(row["scope_and_content_verified"]) is bool, "invalid observation")
                    failures += int(status != 200 or not row["scope_and_content_verified"]
                                    or row["file_count"] != (2 if part == "batch" else 0))
                    items.append((a, b, reader))
                start = max(b for _, b, _ in items)
                samples.extend(items)
            latency = [round((b - a).total_seconds() * 1000, 3) for a, b, _ in samples]
            overlap = distinct_overlap(samples)
            results[group] = {
                "requests": 20, "peak_distinct": overlap, "p50_ms": round(median(latency), 3),
                "p95_ms": p95(latency), "unexpected_errors": failures,
                "over_budget": sum(ms > 500 for ms in latency),
                "passed": not failures and overlap == 4 and p95(latency) <= 500,
            }
        rounds.append({"endpoints": results, "cpu_seconds": metric(trial["cpu_seconds"]),
                       "rss_peak_mb": metric(trial["rss_peak_mb"])})
    access = access_checks(data["access"])
    return {
        "engine": data["server"], "build_sha256": scope["build_digest"],
        "registered_at": timestamp(scope["registered_at"]).isoformat(),
        "finished_at": start.isoformat(), "attachment_bytes": scope["attachment_bytes"],
        "p95_limit_ms": 500, "rounds": rounds, "access": access,
        "passed": access["passed"] and all(result["passed"] for r in rounds for result in r["endpoints"].values()),
    }


def supplemental(data):
    """Keep 1–10k-card retrieval as a separate experiment, never a substitute for the mixed wave."""
    require(__debug__, "enable the R16 verifier's assertions")
    sizes = [1, 4, 16, 64, 10000]
    require(data["seed"] == 14702 and data["requests_per_warm_level"] == 20 and data["budget_ms"] == 45000,
            "search protocol")
    require([r["trial"] for r in data["trials"]] == [1, 2, 3], "search rounds")
    require(re.fullmatch(r"postgres \(PostgreSQL\) 16\.\d+", data["pg_version"]), "search engine")
    stats = []
    for trial in data["trials"]:
        race = trial["interleaved"]
        require(race["ok"] and [c["status"] for c in race["checks"]] == [200, 401, 200, 200, 403] and
                all(c["ok"] and not c["leaked"] for c in race["checks"]), "revocation")
        require([sample["size"] for sample in trial["samples"]] == sizes and
                trial["server"] == data["pg_version"], "search scope")
        summary = []
        for sample in trial["samples"]:
            n = sample["size"]
            require(sample["expected_sets"] == {key: expected_digest(n, key) for key in ("owner", "peer")}
                    and n == sample["documents"] == sample["reviews"] == sample["sources"], "scope")
            require(len(sample["batches"]) == 4, "missing search batch")
            for i, batch in enumerate(sample["batches"]):
                count = 20 if i else 1
                rows = batch["rows"]
                require(batch["concurrency"] == (1, 1, 4, 10)[i] and batch["n"] == len(rows) == count and
                        batch["temperature"] == ("warm" if i else "first_after_insert"), "search batch shape")
                for pos, row in enumerate(rows):
                    target = (1, n, min(n, 200), min(n, 7), max(1, n-1))[pos % 5]
                    require(row["actor"] == ("owner", "peer")[pos % 2] and row["target"] == target,
                            "search schedule")
                check_reads(rows, n)
                value = p95([metric(row["ms"]) for row in rows])
                errors = sum(not row["ok"] or row["timeout"] for row in rows)
                require(value == batch["p95_ms"] and errors == batch["failed"], "search metrics")
                summary.append({"size": n, "concurrency": batch["concurrency"], "requests": count,
                                "p95_ms": value, "unexpected_errors": errors})
        stats.append(summary)
    return {"engine": data["pg_version"], "rounds": stats, "authorization_races_verified": 3, "p95_limit_ms": 45000,
            "passed": all(not item["unexpected_errors"] and item["p95_ms"] <= 45000 for r in stats for item in r)}


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", required=True, action="append", type=Path)
    parser.add_argument("--retrieval", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    trials = [groups(read(folder / "observations.json"), read(folder / "registration.json")) for folder in args.run]
    require(len({r["registered_at"] for r in trials}) == len(trials), "repeated capture")
    extra = supplemental(read(args.retrieval))
    report = {"version": "2.166.1", "deployment": "local-rehearsal", "five_groups": trials,
              "supplemental_search": extra, "passed": all(r["passed"] for r in trials) and extra["passed"]}
    with args.out.open("x") as destination:
        json.dump(report, destination, indent=2)
        destination.write("\n")
    print("Capacity gates:", "passed" if report["passed"] else "not met")
    raise SystemExit(0 if report["passed"] else 2)
