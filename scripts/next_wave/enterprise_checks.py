"""Read back a pinned experiment receipt. No new I/O to a business system or provider."""

import json
import re
from hashlib import sha256
from math import ceil, isfinite
from pathlib import Path

import check_offline
import enterprise_offline as installer
import readiness
from forecast_io import Parser, ensure, fields, invalid, run


def exact(actual, expected):
    for key, value in expected.items():
        ensure(type(actual[key]) is type(value) and actual[key] == value)


def digest(s):
    ensure(type(s) is str and re.fullmatch("[0-9a-f]{64}", s))


def counter(n, minimum=0):
    ensure(type(n) is int and n >= minimum)
    return n


def physical(v):
    ensure(type(v) in (float, int) and isfinite(v) and v > 0)
    return v


def offline(data):
    exact(
        data,
        {
            "schema": "af.enterprise.offline.1",
            "synthetic": True,
            "production_accepted": False,
            "lock_sha256": installer.digest(installer.LOCK),
            "package_count": len(
                re.findall(
                    r"^[A-Za-z0-9_.-]+==", installer.LOCK.read_text(), re.MULTILINE
                )
            ),
            "fresh_python_install": True,
            "install_sandbox": "macOS deny network*",
            "office_and_poppler_preinstalled": True,
            "python_runtime_preinstalled": True,
        },
    )
    digest(data["media_sha256"])
    journey = data["journey"]
    check_offline.validate(journey)
    check_offline.validate_visit(journey)
    exact(
        journey["first_visit"],
        {
            "visit_count": 1,
            "assignment_count": 1,
            "same_project": True,
            "retry_equal": True,
            "source_pinned": True,
        },
    )
    exact(journey["database"], {"empty_to_head": "20261227_0055"})
    exact(
        journey, {"network_connects": 0, "provider_attempts": 0, "memory_requests": 0}
    )
    return {
        "packages": data["package_count"],
        "install_ms": counter(data["install_ms"], 1),
        "journey_ms": counter(data["journey_ms"], 1),
        "steps": len(journey["steps"]),
        "assignments": 1,
        "network": 0,
        "provider": 0,
        "memory": 0,
    }


def replica(data):
    exact(
        data,
        {
            "synthetic": True,
            "storage": "local_sqlite_wal",
            "network_partition": "simulated",
        },
    )
    iso = data["isolation"]
    n = counter(iso["attempts"], 256)
    ensure(n % 8 == 0)
    exact(
        iso,
        {
            "processes": 4,
            "concurrent_connections": 8,
            "tenants": 2,
            "committed": n // 2,
            "replayed": n // 2,
            "cross_reads_blocked": n,
            "cross_writes_blocked": n,
        },
    )
    exact(
        data["recovery"],
        {
            "committed": 3,
            "replayed_receipts": 2,
            "crash_before_commit": 1,
            "lost_ack_after_commit": 1,
            "rejoined_writer": "fenced",
            "takeover_contenders": 2,
            "elected": 1,
            "generation": 2,
        },
    )
    return {
        "attempts": n,
        "committed": n // 2,
        "replayed": n // 2,
        "cross_denied": 2 * n,
        "seconds": physical(iso["elapsed_seconds"]),
        "failover_effects": 3,
        "elected": 1,
        "partition": "simulated",
    }


def transactions(data):
    result = readiness.reopened_volume(data)
    exact(data, {"setup_revisions": 7, "final_revision": 1212})
    ensure(data["checkpoints"] == [599, 600, 599, 600])
    return dict(
        result,
        seconds=physical(data["elapsed_s"]),
        revision=data["reopened_revision"],
        approved=data["reopened_approved"],
    )


def model(data):
    """Report partial or failed runs as such. A valid receipt does not imply success."""
    exact(data, {"schema": "af.local-fifo.1", "production_approved": False})
    n = counter(data["requested"], 2)
    rows = data["rows"]
    ensure(n <= 200 and n % 2 == 0 and type(rows) is list and len(rows) <= n)
    stop = data["stopped"]
    if not rows:
        ensure(
            stop
            in {
                "preflight_refused",
                "busy",
                "preload_failed",
                "preload_not_observed",
                "timeout",
                "low_memory",
                "unavailable",
                "model_changed",
                "invalid",
            }
        )
        exact(data, {"groups": {}, "complete": False, "release_observed": False})
        return {"attempts": 0, "complete": False, "released": False, "stopped": stop}
    exact(
        data,
        {
            "synthetic": True,
            "automatic_use": False,
            "long_term_verified": False,
        },
    )
    if data["model"] == "operator-pinned-gguf":
        ensure(data["runtime"] == "llama.cpp-cpu")
    else:
        ensure(data["model"] == "qwen3.5:0.8b")
    for field in ("manifest", "model_digest", "runtime_digest"):
        digest(data[field])
    grouped = {}
    ensure(type(data["release_observed"]) is bool and type(data["groups"]) is dict)
    for i, row in enumerate(rows):
        index = i if (i // 2) % 2 == 0 else (i ^ 1)
        size = "long" if index % 2 else "short"
        exact(row, {"size": size})
        state = row["state"]
        ok = state == "ok"
        if state not in {"ok", "invalid"}:
            ensure(
                i == len(rows) - 1
                and stop == state
                and state
                in {"timeout", "low_memory", "unavailable", "model_changed", "busy"}
            )
        exact(row, {"valid": ok, "fallback": not ok})
        for field in ("exact", "resident", "native_exact"):
            ensure(type(row[field]) is bool)
        for field in ("wait_ms", "service_ms", "bytes"):
            counter(row[field], int(field == "bytes"))
        if ok:
            misses = counter(row["critical_misses"])
            ensure(misses <= 6 and (not row["exact"] or misses == 0))
        else:
            ensure(row["critical_misses"] is None and not row["exact"])
        if i % 2 == 1:
            prev = rows[i - 1]
            ensure(prev["case"] == row["case"])
            ensure(
                (prev["bytes"] > row["bytes"]) == (size == "short")
                and prev["bytes"] != row["bytes"]
            )
        grouped.setdefault(size, []).append(row)
    if rows[-1]["state"] in {"ok", "invalid"}:
        ensure(stop is None and len(rows) == n)
    exact(data, {"complete": len(rows) == n and stop is None})
    ensure(set(data["groups"]) == set(grouped))
    report = {}
    for size, sample in grouped.items():
        stats = {"attempted": len(sample)}
        for key in ("service", "wait"):
            stats[key + "_p95_ms"] = sorted(r[key + "_ms"] for r in sample)[
                ceil(0.95 * len(sample)) - 1
            ]
        for key in ("valid", "exact", "fallback", "native_exact"):
            stats[key] = sum(r[key] for r in sample)
        exact(data["groups"][size], stats)
        report[size] = stats
    return {
        "attempts": len(rows),
        "complete": data["complete"],
        "released": data["release_observed"],
        "stopped": stop,
        "groups": report,
        "critical_misses_on_valid": sum(
            r["critical_misses"] for r in rows if r["valid"]
        ),
        "long_term_verified": False,
    }


CHECKS = {
    "offline": offline,
    "replica": replica,
    "transactions": transactions,
    "model": model,
    "sqlite-upgrade": readiness.sqlite_rollback,
}


def verify(kind, path, expected):
    digest(expected)
    ensure(path.is_file() and not path.is_symlink())
    with path.open("rb") as source:
        raw = source.read(12 * 1024**2 + 1)
    ensure(len(raw) <= 12 * 1024**2 and sha256(raw).hexdigest() == expected)
    data = json.loads(raw.decode(), object_pairs_hook=fields, parse_constant=invalid)
    ensure(type(data) is dict and data.get("production_approved", False) is False)
    return {
        "kind": kind,
        "receipt_sha256": expected,
        "summary": CHECKS[kind](data),
        "production_approved": False,
    }


def main():
    parser = Parser()
    parser.add_argument("kind", choices=CHECKS)
    parser.add_argument("receipt", type=Path)
    parser.add_argument("--expected", required=True)
    args = parser.parse_args()
    return verify(args.kind, args.receipt, args.expected)


if __name__ == "__main__":
    run(main)
