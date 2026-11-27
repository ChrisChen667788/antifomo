"""Calculate a pilot load receipt from pre-registered scope and exported, authenticated HTTP observations."""

import argparse
from collections import Counter
from datetime import datetime, timezone
from hashlib import sha256
import json
from math import ceil, isfinite
from pathlib import Path
from uuid import UUID

ENDPOINTS = ("service-cases", "quality")
SCOPE = ("deployment_id", "space_id", "pilot_id", "environment")


def timestamp(value):
    moment = datetime.fromisoformat(value)
    if moment.utcoffset() is None:
        raise ValueError("Timestamps require an explicit time zone")
    return moment


def distinct_overlap(intervals):
    # Count concurrent distinct readers. A reader's own duplicate requests count once.
    events = [(start, 1, reader) for start, _, reader in intervals]
    events.extend((end, -1, reader) for _, end, reader in intervals)
    active = Counter()
    peak = 0
    for _, delta, reader in sorted(
        events
    ):  # Half-open interval; end before next start.
        active[reader] += delta
        if active[reader] == 0:
            del active[reader]
        peak = max(peak, len(active))
    return peak


def summarize(scope, log, reviewer):
    if not reviewer.strip() or not scope["deployment_id"].strip():
        raise ValueError("An identified deployment and reviewer are required")
    UUID(scope["space_id"])
    UUID(scope["pilot_id"])
    if any(scope[key] != log[key] for key in SCOPE) or scope["environment"] not in {
        "target",
        "rehearsal",
    }:
        raise ValueError("The measured scope differs from the registered scope")
    floor = scope["requests_per_endpoint"]
    concurrency = scope["requested_concurrency"]
    budget = scope["budget_p95_ms"]
    if (
        type(floor) is not int
        or type(concurrency) is not int
        or not 1 <= concurrency <= floor
    ):
        raise ValueError("Invalid registered concurrency or sample count")
    if type(budget) not in (int, float) or not isfinite(budget) or budget <= 0:
        raise ValueError("A positive finite latency budget is required")
    registered = timestamp(scope["registered_at"])
    now = datetime.now(timezone.utc)
    seen = set()
    groups = {name: [] for name in ENDPOINTS}
    for row in log["observations"]:
        key = row["request_id"]
        if not key.strip() or key in seen:
            raise ValueError("Missing or duplicate request ID")
        seen.add(key)
        endpoint = row["endpoint"]
        if endpoint not in groups or not row["reader"].strip():
            raise ValueError("Unknown endpoint or missing pseudonymous reader")
        start, end = timestamp(row["started_at"]), timestamp(row["finished_at"])
        if not registered <= start < end <= now:
            raise ValueError("The observation falls outside the registered window")
        status = row["status_code"]
        if type(status) is not int or (status and not 100 <= status <= 599):
            raise ValueError("Use HTTP status, or zero for a transport failure")
        if type(row["scope_and_content_verified"]) is not bool:
            raise ValueError("Record the result of the scope and content assertion")
        groups[endpoint].append(
            (
                start,
                end,
                row["reader"],
                status == 200 and row["scope_and_content_verified"],
            )
        )
    by_endpoint = {}
    for endpoint, rows in groups.items():
        if not rows:
            raise ValueError("Missing required endpoint " + endpoint)
        durations = sorted(
            (end - start).total_seconds() * 1000 for start, end, _, _ in rows
        )
        p95 = durations[ceil(0.95 * len(rows)) - 1]
        peak = distinct_overlap(
            [(start, end, reader) for start, end, reader, _ in rows]
        )
        failures = sum(not passed for *_, passed in rows)
        by_endpoint[endpoint] = dict(
            requests=len(rows),
            concurrency=peak,
            p95_ms=p95,
            unexpected_failures=failures,
            passed=len(rows) >= floor
            and peak >= concurrency
            and failures == 0
            and p95 <= budget,
        )
    return {
        **{k: scope[k] for k in SCOPE},
        "reviewed_by": reviewer.strip(),
        "registered_at": registered.isoformat(),
        "measured_at": max(
            end for rows in groups.values() for _, end, _, _ in rows
        ).isoformat(),
        "requested_concurrency": concurrency,
        "requests_per_endpoint": floor,
        "budget_p95_ms": budget,
        "requests": len(seen),
        "concurrency": min(row["concurrency"] for row in by_endpoint.values()),
        "p95_ms": max(row["p95_ms"] for row in by_endpoint.values()),
        "unexpected_failures": sum(
            row["unexpected_failures"] for row in by_endpoint.values()
        ),
        "status": (
            "passed" if all(row["passed"] for row in by_endpoint.values()) else "failed"
        ),
        "endpoints": by_endpoint,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--registration", required=True, type=Path)
    parser.add_argument("--observations", required=True, type=Path)
    parser.add_argument("--reviewed-by", required=True)
    parser.add_argument("--output-dir", required=True, type=Path)
    args = parser.parse_args()
    registration, observations = (
        args.registration.read_bytes(),
        args.observations.read_bytes(),
    )
    report = summarize(
        json.loads(registration), json.loads(observations), args.reviewed_by
    )
    report.update(
        registration_sha256=sha256(registration).hexdigest(),
        observations_sha256=sha256(observations).hexdigest(),
    )
    args.output_dir.mkdir(parents=True, exist_ok=True)
    output = (
        args.output_dir
        / f"{report['environment']}-{report['space_id']}-{report['pilot_id']}.json"
    )
    with output.open("x") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
        f.write("\n")
    print(output)
