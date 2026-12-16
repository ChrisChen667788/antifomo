"""R16. Run the same authorized ASGI requests against three disposable PostgreSQL clusters.

The unmodified R15 fixture defines the logical data, principals, expected UUIDs and
revocation race. The timing wrappers never supply or filter records. Only a Unix
socket under a private temporary directory is used.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from contextvars import ContextVar
from hashlib import sha256
import json
from math import ceil
import os
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from threading import Barrier
from time import perf_counter, thread_time
from unittest.mock import patch

import r15_capacity as base
from app.services import commercial_memory_access as access
from sqlalchemy import event


ROOT = Path(__file__).resolve().parents[1]
REQUEST = ContextVar("fixture", default=None)
REPEATS = 20
TRIALS = 3


def fingerprint():
    paths = [Path(__file__), *(ROOT / "scripts").glob("r15_capacity*.py"),
             ROOT / "scripts/r5_migration_rehearsal.py",
             ROOT / "backend/app/api/commercial_memory.py"]
    paths += [ROOT / "backend/app/services" / f"commercial_{s}.py"
              for s in ("identity", "intelligence", "memory", "memory_access",
                        "memory_bridge", "experience_rank", "memory_policy")]
    return {str(p.relative_to(ROOT)): sha256(p.read_bytes()).hexdigest() for p in sorted(paths)}


def observe_duration(stats, flag, start):
    stats[flag] = round(stats.get(flag, 0) + 1000 * (perf_counter() - start), 4)


class Probe(base.Probe):
    def __init__(self, engine, tokens):
        super().__init__(engine, tokens)
        def session(request: base.Request):
            stats = self.calls[request.headers["x-fixture"]]
            # Bind to a live connection across commit and session finalization.
            with engine.connect() as conn, base.Session(conn) as db:
                conn.info["probe"] = db.info["probe"] = stats
                try:
                    yield db
                finally:
                    conn.info.pop("probe", None)

        self.client.app.dependency_overrides[base.get_db] = session
        event.listen(engine, "after_cursor_execute", self.finish)

    def observe(self, conn, cursor, stmt, params, *args):
        super().observe(conn, cursor, stmt, params, *args)
        if stats := conn.info.get("probe"):
            stats["_sql"] = perf_counter()
            REQUEST.set(stats)
            stats.setdefault("_cpu", thread_time())

    def finish(self, conn, cursor, stmt, params, *_):
        stats = conn.info.get("probe")
        if stats is not None and "_sql" in stats:
            observe_duration(stats, "cursor_ms", stats.pop("_sql"))

    @contextmanager
    def active(self):
        rank = base.memory.rank_experience
        verify = access.ApprovalScan.revalidate

        def timed_rank(*args, **kw):
            stats = REQUEST.get()
            start = perf_counter()
            result = rank(*args, **kw)
            if stats:
                observe_duration(stats, "ranking_ms", start)
                stats["rankable"] = len(result[0])
            return result

        def timed_verify(scan, service, db, *args, **kw):
            start = perf_counter()
            result = verify(scan, service, db, *args, **kw)
            observe_duration(db.info["probe"], "return_check_ms", start)
            return result

        with (super().active(),
              patch.object(base.memory, "rank_experience", timed_rank),
              patch.object(access.ApprovalScan, "revalidate", timed_verify)):
            yield self

    def trace(self, service, db, *args, **kw):
        stats = db.info["probe"]
        REQUEST.set(stats)
        start = thread_time()
        yield from super().trace(service, db, *args, **kw)
        stats["authorization_thread_cpu_ms"] = round(1000 * (thread_time() - start), 3)

    def read(self, *args, **kw):
        result = super().read(*args, **kw)
        result.pop("_sql", None)
        result.pop("_cpu", None)
        return result


def measure(probe, size, level, cold=False):
    tasks = []
    for i in range(level if cold else REPEATS):
        actor = base.OWNER if i % 2 == 0 else base.PEER
        target = (1, size, min(size, 200), min(size, 7), max(1, size - 1))[i % 5]
        tasks.append((actor, target, base.expected(size, actor)))
    sync = Barrier(level)
    with ThreadPoolExecutor(max_workers=level) as pool:
        rows = list(pool.map(lambda args: probe.read(*args, barrier=sync), tasks))
    values = sorted(row["ms"] for row in rows)
    result = {
        "concurrency": level, "temperature": "first_after_insert" if cold else "warm",
        "n": len(rows), "p50_ms": median(values), "p95_ms": values[ceil(.95 * len(rows)) - 1],
        "failed": sum(not r["ok"] for r in rows), "rows": rows,
    }
    print(size, level, result["temperature"], "p95", result["p95_ms"], "failed", result["failed"], flush=True)
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--pg-bin", type=Path, required=True)
    args = parser.parse_args()
    assert not args.out.exists()
    result = {
        "seed": base.SEED, "source": fingerprint(), "cpu": os.cpu_count(), "pg_version": base.subprocess.check_output(
            [args.pg_bin / "postgres", "--version"], text=True).strip(),
        "budget_ms": base.BUDGET_MS, "requests_per_warm_level": REPEATS,
        "baseline": base.build(), "trials": [],
    }
    with patch.object(base, "Probe", Probe), patch.object(base, "measure", measure):
        for i in range(TRIALS):
            with TemporaryDirectory(prefix="af158-", dir="/tmp") as d:
                data = base.pg_rehearsal(Path(d), args.pg_bin.resolve(), lambda url, _: base.run(url, i+1))
            result["trials"].append(data)
            assert fingerprint() == result["source"]
            args.out.write_text(json.dumps(result, ensure_ascii=False, separators=(",", ":"))+"\n")
    assert all(t["interleaved"]["ok"] and not any(b["failed"] for s in t["samples"] for b in s["batches"])
               for t in result["trials"])


if __name__ == "__main__":
    main()
