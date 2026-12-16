"""Recompute a three-round candidate rehearsal; never grants a production release."""

import math
from datetime import UTC, datetime
from uuid import UUID

ENDPOINTS = ("service-cases", "quality", "search", "mixed", "batch")
SCOPE = ("deployment_id", "space_id", "pilot_id", "build_digest", "environment")


def time_of(value):
    dt = datetime.fromisoformat(value)
    if dt.utcoffset() is None:
        raise ValueError("missing timezone")
    return dt


def number(value):
    if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
        raise ValueError("invalid measurement")
    return value


def peak(entries):
    counts = {}
    high = 0
    for _, delta, user in sorted(
        (point, d, user) for a, b, user, _ in entries for point, d in [(a, 1), (b, -1)]
    ):
        counts[user] = counts.get(user, 0) + delta
        if not counts[user]:
            del counts[user]
        high = max(high, len(counts))
    return high


def evaluate(raw):
    scope = raw["scope"]
    for key in ("space_id", "pilot_id"):
        UUID(scope[key])
    if (
        scope["environment"] != "rehearsal"
        or not scope["deployment_id"].strip()
        or len(scope["build_digest"]) != 64
    ):
        raise ValueError("deployment")
    int(scope["build_digest"], 16)
    registration = time_of(scope["registered_at"])
    end = time_of(scope["until"])
    count = scope["requests_per_endpoint"]
    target = scope["requested_concurrency"]
    budget = number(scope["budget_p95_ms"])
    if (
        type(count) != int
        or type(target) != int
        or not 1 <= target <= count
        or not budget
        or len(raw["rounds"]) != 3
        or len(set(scope["readers"])) != target
        or scope["batch_files"] != 2
        or not number(scope["attachment_bytes"])
    ):
        raise ValueError("scope changed")
    seen = set()
    runs = set()
    summaries = []
    now = datetime.now(UTC)
    after = registration
    for run in raw["rounds"]:
        if any(run[key] != scope[key] for key in SCOPE) or not run["run_id"] or run["run_id"] in runs:
            raise ValueError("run mismatch")
        runs.add(run["run_id"])
        endpoints = {key: [] for key in ENDPOINTS}
        for row in run["observations"]:
            key = row["request_id"]
            if key in seen or not key.strip() or row["reader"] not in scope["readers"]:
                raise ValueError("request mismatch")
            seen.add(key)
            a, b = time_of(row["started_at"]), time_of(row["finished_at"])
            if not after <= a < b <= min(end, now):
                raise ValueError("window")
            status = row["status_code"]
            if (
                type(status) != int
                or (status and not 100 <= status <= 599)
                or type(row["scope_and_content_verified"]) != bool
            ):
                raise ValueError("response")
            valid = status == 200 and row["scope_and_content_verified"]
            if row["endpoint"] == "batch" and row["file_count"] != scope["batch_files"]:
                valid = False
            endpoints[row["endpoint"]].append((a, b, row["reader"], valid))
        output = {}
        for key, entries in endpoints.items():
            if not entries:
                raise ValueError("missing endpoint")
            latency = sorted((b - a).total_seconds() * 1000 for a, b, _, _ in entries)
            p95 = latency[math.ceil(0.95 * len(entries)) - 1]
            readers = peak(entries)
            failures = sum(not valid for *_, valid in entries)
            output[key] = {
                "requests": len(entries),
                "p95_ms": round(p95, 3),
                "concurrency": readers,
                "unexpected_failures": failures,
                "passed": len(entries) >= count and readers >= target and failures == 0 and p95 <= budget,
            }
        after = max(b for group in endpoints.values() for _, b, _, _ in group)
        summaries.append(
            {
                "endpoints": output,
                "rss_peak_mb": number(run["rss_peak_mb"]),
                "cpu_seconds": number(run["cpu_seconds"]),
                "passed": all(item["passed"] for item in output.values()),
                "p95_ms": max(output[k]["p95_ms"] for k in ENDPOINTS[:2]),
                "concurrency": min(output[k]["concurrency"] for k in ENDPOINTS[:2]),
            }
        )
    recovery = raw["recovery"]
    if any(recovery[key] != scope[key] for key in SCOPE):
        raise ValueError("recovery scope")
    start = time_of(recovery["started_at"])
    finish = time_of(recovery["verified_at"])
    consistent = time_of(recovery["last_consistent_at"])
    backup = time_of(recovery["backup_at"])
    if not after <= backup <= consistent <= start <= finish <= now:
        raise ValueError("restore order")
    elapsed = (finish - start).total_seconds()
    loss = (start - consistent).total_seconds()
    recovery_counts = {
        k: number(recovery[k]) for k in ("readable", "revoked_visible", "pending", "resends")
    }
    integrity = all(
        recovery[k] is True
        for k in ("acl_applied", "digests_match", "revision_match", "no_manifest_blocked")
    )
    checks = {
        "authorization": integrity
        and recovery_counts == {"readable": 2, "revoked_visible": 0, "pending": 1, "resends": 0},
        "rto": elapsed <= number(scope["rto_s"]),
        "rpo": loss <= number(scope["rpo_s"]),
    }
    restored = all(checks.values())
    return {
        "environment": "rehearsal",
        "scope_sha": scope["build_digest"],
        "tested_at": after.isoformat(),
        "attachment_bytes": scope["attachment_bytes"],
        "budget_p95_ms": budget,
        "target": target,
        "requests_per_endpoint": count,
        "rounds": summaries,
        "passed": restored and all(r["passed"] for r in summaries),
        "restore": {
            "passed": restored,
            "checks": checks,
            "rto_s": round(elapsed, 3),
            "rpo_s": round(loss, 3),
            **recovery_counts,
        },
    }


def validate_restore(expected, actual):
    """A backup alone cannot authorize access. Require an independent current ACL replay record."""
    if not actual or set(expected) != {"space_id", "member", "at", "backup", "files"} or actual != expected:
        raise ValueError("quarantine restore")
