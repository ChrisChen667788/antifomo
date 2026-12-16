"""Read operator-provided terminal receipts without starting or resuming any jobs."""

import hashlib
import json
import math
import os
import stat
from datetime import datetime
from pathlib import Path

BASELINE = Path(__file__).resolve().parents[3] / "docs" / "r5"


def number(value):
    return type(value) in (int, float) and math.isfinite(value) and value >= 0


def summary_matches(data, version):
    profile = data["deployment"]
    frozen = json.loads((BASELINE / f"{version}-capacity-30m.json").read_text())[
        "deployment"
    ]
    counts = [
        data[k]
        for k in ("successful_jobs", "injected_failures", "verified_cancellations")
    ]
    start = datetime.fromisoformat(data["segment_started_at"])
    end = datetime.fromisoformat(data["updated_at"])
    elapsed = (end - start).total_seconds()
    cycles = data["continuous_cycles"]
    return (
        data["status"] == "passed"
        and data["target_seconds"] == profile["duration_seconds"] == 86400
        and number(data["continuous_observed_seconds"])
        and data["continuous_observed_seconds"] >= 86400
        and start.utcoffset() is not None
        and end.utcoffset() is not None
        and end <= datetime.now(end.tzinfo)
        and elapsed >= 86400
        and abs(elapsed - data["continuous_observed_seconds"]) <= 0.011
        and type(cycles) is int and type(data["total_cycles"]) is int
        and 1 < cycles <= data["total_cycles"]
        and elapsed <= (cycles - 1) * 125
        and type(data["jobs"]) is int and data["jobs"] <= cycles * 2
        and profile["external_requests"] == profile["model_calls"] == 0
        and data["max_heartbeat_gap_seconds"] == profile["max_gap_seconds"] == 125
        and profile["workers"] == 2
        and profile["interval_seconds"] == 60
        and profile["file_hashes"] == frozen["file_hashes"]
        and profile.get("frozen_manifest_sha256")
        == frozen.get("frozen_manifest_sha256")
        and data["other_workspace_progress"] is True
        and all(type(n) is int and n > 0 for n in counts)
        and data["jobs"] == sum(counts)
    )


def stability(data,version):
    """Compatibility entry. Only the exact terminal report and its raw cycles may qualify."""
    from app.services.commercial_cycle_audit import checked_file, read

    folder=os.environ.get("COMMERCIAL_CAPACITY_EVIDENCE_DIR")
    if not folder or version not in ("2.20","2.21"):
        return False
    try:
        raw=checked_file(Path(folder)/f"{version}-capacity-24h.json",1_000_000)
        result=read(folder,version,summary_matches)
        return (result["status"]=="passed" and result["sha256"]==hashlib.sha256(raw).hexdigest()
                and json.loads(raw)==data)
    except (OSError,ValueError,TypeError):
        return False


def endpoint_totals_match(data):
    if "endpoints" not in data:
        # The original operator receipt consisted only of the aggregate.
        return "requests_per_endpoint" not in data
    endpoints = data["endpoints"]
    if not isinstance(endpoints, dict) or set(endpoints) != {"service-cases", "quality"}:
        return False
    required = data["requested_concurrency"]
    floor = data.get("requests_per_endpoint", required)
    if type(floor) is not int or floor < required:
        return False
    for row in endpoints.values():
        if not (
            isinstance(row, dict) and row.get("passed") is True
            and type(row.get("requests")) is int and row["requests"] >= floor
            and type(row.get("concurrency")) is int and required <= row["concurrency"] <= row["requests"]
            and number(row.get("p95_ms")) and row["p95_ms"] <= data["budget_p95_ms"]
            and type(row.get("unexpected_failures")) is int and row["unexpected_failures"] == 0
        ):
            return False
    return (
        data["requests"] == sum(row["requests"] for row in endpoints.values())
        and data["concurrency"] == min(row["concurrency"] for row in endpoints.values())
        and data["p95_ms"] == max(row["p95_ms"] for row in endpoints.values())
    )


def target_load(data, sid, pid):
    deployment = os.environ.get("COMMERCIAL_TARGET_DEPLOYMENT_ID")
    measured = datetime.fromisoformat(data["measured_at"])
    if "registered_at" in data:
        registered = datetime.fromisoformat(data["registered_at"])
        if registered.utcoffset() is None or measured.utcoffset() is None or registered > measured:
            return False
    return (
        bool(deployment)
        and data["deployment_id"] == deployment
        and data["space_id"] == str(sid)
        and data["pilot_id"] == str(pid)
        and data["status"] == "passed"
        and data["environment"] == "target"
        and measured.utcoffset() is not None
        and measured <= datetime.now(measured.tzinfo)
        and bool(data["reviewed_by"].strip())
        and type(data["requests"]) is int
        and data["requests"] > 0
        and type(data["concurrency"]) is int
        and data["concurrency"] > 0
        and type(data["requested_concurrency"]) is int
        and data["requested_concurrency"] > 0
        and data["requests"] >= data["concurrency"] >= data["requested_concurrency"]
        and number(data["p95_ms"])
        and number(data["budget_p95_ms"])
        and 0 < data["budget_p95_ms"]
        and data["p95_ms"] <= data["budget_p95_ms"]
        and type(data["unexpected_failures"]) is int and data["unexpected_failures"] == 0
        and endpoint_totals_match(data)
    )


def readiness(sid, pid):
    folder = os.environ.get("COMMERCIAL_CAPACITY_EVIDENCE_DIR")

    def receipt(name, validate):
        if not folder:
            return {"status": "missing"}
        try:
            path = Path(folder) / name
            info = path.lstat()
            if not stat.S_ISREG(info.st_mode) or info.st_size > 1_000_000:
                return {"status": "invalid"}
            raw = path.read_bytes()
            if validate(json.loads(raw)):
                return {"status": "passed", "sha256": hashlib.sha256(raw).hexdigest()}
        except FileNotFoundError:
            return {"status": "missing"}
        except (
            OSError,
            KeyError,
            ValueError,
            TypeError,
            AttributeError,
            OverflowError,
        ):
            pass
        return {"status": "invalid"}

    from app.services.commercial_cycle_audit import read
    checks = {v: read(folder,v,summary_matches) for v in ("2.20","2.21")}
    checks["target"] = receipt(
        f"target-{sid}-{pid}.json", lambda d: target_load(d, sid, pid)
    )
    rehearsal={}
    def check_short(raw):
        from app.services.commercial_capacity_rehearsal import evaluate
        if (raw["scope"]["space_id"],raw["scope"]["pilot_id"])!=(str(sid),str(pid)):
            return False
        rehearsal.update(evaluate(raw))
        return True
    short=receipt(f"rehearsal-{sid}-{pid}.json",check_short)
    return {
        "rehearsal": {"status":short["status"],**rehearsal},
        "ready": all(c["status"] == "passed" for c in checks.values()),
        "checks": checks,
    }
