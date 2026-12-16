"""Offline, read-only audit of frozen cycles. No imports of worker or scheduler modules."""

import hashlib
import json
import math
import sqlite3
import stat
from collections import Counter
from contextlib import closing
from datetime import datetime
from pathlib import Path

MANIFESTS = {
    "2.20": "d9bb64bdc92a5e749d629dc375271f16665520a79816308197d64d9ed88a4eaa",
    "2.21": "aaa71d44eb68ae9cc9a6819c46d4f80f61356f0fefccb5f3b0ecbc5d661de6fd",
}
FAULTS = {0: "rate_limited", 1: "upstream_timeout", 2: "worker_restart", 3: "cancel"}
MAX_GAP = 125


def audit(rows):
    """Only the last continuous segment supplies the duration and counts."""
    previous = last_segment = last_id = None
    first = 0
    longest = gap = 0
    n = other = 0
    counts = Counter()
    issues = []
    for index, at, segment, text in rows:
        if (
            type(index) != int
            or index < 0
            or not all(type(t) in (int, float) and math.isfinite(t) and 0 <= t for t in (at, segment))
        ):
            raise ValueError("invalid clock")
        if previous is not None:
            delta = at - previous
            gap = max(gap, delta)
            reason = (
                "missing_cycle"
                if index != last_id + 1
                else "reversed"
                if delta <= 0
                else "different_segment"
                if segment != last_segment
                else "heartbeat_gap"
                if delta > MAX_GAP
                else None
            )
            if reason:
                issues.append({"cycle": index, "reason": reason})
                counts.clear()
                n = other = 0
        if not n:
            first = at
            if abs(first - segment) > 0.00001:
                issues.append({"cycle": index, "reason": "segment_origin"})
        previous, last_segment, last_id = at, segment, index
        longest = max(longest, at - first)
        n += 1
        jobs = json.loads(text)
        if not isinstance(jobs, list) or len(jobs) != 2:
            raise ValueError("expected two slots")
        for slot, row in enumerate(jobs):
            fault = FAULTS.get(index % 12, "") if slot == 0 else ""
            expected = (
                "cancelled"
                if fault == "cancel"
                else "failed"
                if fault in ("rate_limited", "upstream_timeout")
                else "succeeded"
            )
            if (
                row["fault"] != fault
                or row["status"] != expected
                or type(row.get("resumed", False)) != bool
            ):
                raise ValueError("invalid slot outcome")
            if not row.get("resumed"):
                counts[expected] += 1
                other += int(slot == 1)
    if previous is None:
        raise ValueError("empty cycle table")
    return {
        "last_id": last_id,
        "first_at": first,
        "last_at": previous,
        "continuous_cycles": n,
        "observed_max_gap_seconds": round(gap, 6),
        "longest_seconds": round(longest, 6),
        "continuous_seconds": round(previous - first, 6),
        "jobs": sum(counts.values()),
        "successful_jobs": counts["succeeded"],
        "injected_failures": counts["failed"],
        "verified_cancellations": counts["cancelled"],
        "other_progress": other,
        "breakpoint": issues[0] if issues else None,
    }


def checked_file(path, limit):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_size > limit:
        raise ValueError("invalid evidence file")
    return path.read_bytes()


def inspect(folder, version, data, receipt_digest):
    """Input is an operator-exported closed database, never a live worker directory."""
    root = Path(folder) / version
    if root.is_symlink():
        raise ValueError("unexpected symlink")
    path = root / "observations.sqlite"
    if any(Path(str(path) + suffix).exists() for suffix in ("-wal", "-journal")):
        raise ValueError("unfinished snapshot")
    info = json.loads(checked_file(root / "manifest.json", 4096))
    checksum = hashlib.sha256(checked_file(path, 128 * 1024 * 1024)).hexdigest()
    if info != {
        "version": version,
        "frozen_manifest_sha256": MANIFESTS[version],
        "receipt_sha256": receipt_digest,
        "observations_sha256": checksum,
    }:
        raise ValueError("snapshot binding differs")
    start = datetime.fromisoformat(data["segment_started_at"]).timestamp()
    end = datetime.fromisoformat(data["updated_at"]).timestamp()
    with closing(sqlite3.connect(path.absolute().as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        if db.execute("SELECT type FROM sqlite_master WHERE name='cycles'").fetchone() != ("table",):
            raise ValueError("missing cycle table")
        last = db.execute("select id,at,segment from cycles order by id desc limit 1").fetchone()
        if not last or abs(last[2] - start) > 0.000001 or last[0] + 1 != data["total_cycles"]:
            raise ValueError("missing terminal segment")
        rows = db.execute(
            "select id,at,segment,rows_json from cycles where id>=? order by id",
            (data["total_cycles"] - data["continuous_cycles"],),
        )
        result = audit(rows)
    ok = (
        not result["breakpoint"]
        and abs(result["first_at"] - start) <= 0.000001
        and abs(result["last_at"] - end) <= 0.000001
        and result["continuous_seconds"] >= 86400
        and result["other_progress"] > 0
        and all(
            result[key] == data[key]
            for key in (
                "continuous_cycles",
                "jobs",
                "successful_jobs",
                "injected_failures",
                "verified_cancellations",
            )
        )
    )
    return {
        "status": "passed" if ok else "invalid",
        "sha256": receipt_digest,
        "frozen_manifest_sha256": MANIFESTS[version],
        "observations_sha256": checksum,
        **result,
    }


def read(folder, version, validate):
    empty = {"status": "deferred", "frozen_manifest_sha256": MANIFESTS[version]}
    if not folder:
        return empty
    try:
        raw = checked_file(Path(folder) / f"{version}-capacity-24h.json", 1_000_000)
        data = json.loads(raw)
        if not validate(data, version):
            return {**empty, "status": "invalid"}
        try:
            return inspect(folder, version, data, hashlib.sha256(raw).hexdigest())
        except FileNotFoundError:
            return {**empty, "status": "missing"}
    except FileNotFoundError:
        return empty
    except (
        sqlite3.Error,
        OSError,
        KeyError,
        ValueError,
        TypeError,
        AttributeError,
        IndexError,
        OverflowError,
    ):
        return {**empty, "status": "invalid"}
