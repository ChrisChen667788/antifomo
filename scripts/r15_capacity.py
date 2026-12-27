"""Authenticated ASGI and private socket-only PostgreSQL memory capacity trials.

No network provider, existing database or existing profile is accepted.
The in-flight probe pauses the real second authorization path with no adapter.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from hashlib import sha256
import json
from math import ceil
import os
from pathlib import Path
import platform
import secrets
from statistics import median
import subprocess
from tempfile import TemporaryDirectory
from threading import Barrier, Event, Thread
from time import perf_counter
from unittest.mock import patch
from uuid import UUID

from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import Session

os.environ.update(
    COMMERCIAL_MEMORY_CONFIG_PATH="",
    COMMERCIAL_TEAM_MODE="true",
    PENDING_ITEM_RECOVERY_ENABLED="false",
    LANGCHAIN_TRACING_V2="false",
    LANGSMITH_TRACING="false",
)
from r15_capacity_fixture import (
    SEED,
    OWNER,
    PEER,
    OTHER,
    SPACE,
    actors,
    expected,
    insert,
    key,
    pg_rehearsal,
    upgrade,
)
from app.api.commercial_memory import router
from app.db.session import get_db
from app.models.commercial_identity import CommercialSession
from app.services import commercial_intelligence as intel
from app.services import commercial_memory as memory
from app.services.commercial_identity import token_digest
from app.services.commercial_memory_bridge import CommercialMemoryRuntime

BUDGET_MS = 45_000
SIZES = (1, 4, 16, 64, 10_000)
LEVELS = (1, 4, 10)
ROOT = Path(__file__).resolve().parents[1]
LABEL = {OWNER: "owner", PEER: "peer", OTHER: "other"}


def digest(ids):
    return sha256(b"".join(i.bytes for i in sorted(ids))).hexdigest()


def build():
    files = [Path(__file__), Path(__file__).with_name("r15_capacity_fixture.py")]
    files.extend(
        ROOT / "backend/app/services" / f"commercial_{name}.py"
        for name in ("memory", "memory_access", "memory_bridge", "experience_rank", "identity")
    )
    return sha256(b"".join(p.read_bytes() for p in files)).hexdigest()


def now(start):
    return round(1000 * (perf_counter() - start), 3)


class Probe:
    def __init__(self, engine, tokens):
        self.engine = engine
        self.tokens = tokens
        self.calls = {}
        self.examples = {}
        self.wait = None
        self.route = f"/api/commercial/spaces/{SPACE}/memories/recall"
        app = FastAPI()
        app.state.commercial_memory_runtime = CommercialMemoryRuntime(
            source_guard=intel.source_guard, source_subject_allowed=intel.source_subject_allowed
        )
        app.include_router(router)

        def session(request: Request):
            stats = self.calls[request.headers["x-fixture"]]
            # The endpoint can commit before dependency cleanup. Keep the
            # observed connection alive for the whole request.
            with engine.connect() as conn, Session(conn) as db:
                db.info["probe"] = conn.info["probe"] = stats
                try:
                    yield db
                finally:
                    conn.info.pop("probe", None)

        app.dependency_overrides[get_db] = session
        self.client = TestClient(app)
        event.listen(engine, "before_cursor_execute", self.observe)
        self.original = memory.approved_records

    def observe(self, conn, cursor, stmt, params, *_):
        stats = conn.info.get("probe")
        if stats is None or not stmt.lstrip().upper().startswith("SELECT"):
            return
        stats["selects"] += 1
        for table in (
            "commercial_memory_records",
            "collector_document_revisions",
            "commercial_review_bindings",
        ):
            if table in stmt:
                stats[table] = stats.get(table, 0) + 1
                if "/* candidate-size */" not in stmt:
                    self.examples.setdefault(table, (stmt, params))

    def trace(self, service, db, scope, principal, destinations, audiences, original=None, **kwargs):
        # Observe only the exact IDs yielded by the unmodified production function.
        stats = db.info["probe"]
        start = perf_counter()
        count = stats["selects"]
        rows = []
        for row in self.original(service, db, scope, principal, destinations, audiences, original, **kwargs):
            rows.append(row.id)
            yield row
        if getattr(kwargs.get("scan"), "narrowed", False):
            stats["narrowed"] = True
        label = "first" if original is None else "recheck"
        stats[label] = {
            "ms": now(start),
            "selects": stats["selects"] - count,
            "rows": len(rows),
            "batches": stats.get("batch_count", 0),
            "sha256": digest(rows),
        }
        stats["batch_count"] = 0
        stats["ids"] = set(rows)
        stats["duplicates"] += len(rows) - len(stats["ids"])
        if original is None and self.wait is not None:
            if principal.user_id == OWNER.user_id:
                stats["item_200"] = str(rows[199])
            self.wait[0].wait(timeout=90)
            if not self.wait[1].wait(timeout=90):
                raise TimeoutError("synthetic barrier")

    @contextmanager
    def active(self):
        from app.services import commercial_memory_access as access

        original = access.checked_batches

        def batches(service, db, *args, **kw):
            for data in original(service, db, *args, **kw):
                stats = db.info["probe"]
                stats["batch_count"] = stats.get("batch_count", 0) + 1
                yield data

        with (
            self.client,
            patch.object(memory, "approved_records", self.trace),
            patch.object(access, "checked_batches", batches),
        ):
            yield self

    def read(self, actor, target, allowed, *, check=False, expected_status=200, barrier=None):
        trace = secrets.token_hex(8)
        stats = {"actor": LABEL[actor], "target": target, "selects": 0, "duplicates": 0}
        self.calls[trace] = stats
        if barrier:
            barrier.wait(timeout=60)
        start = perf_counter()
        try:
            res = self.client.post(
                self.route,
                headers={"authorization": "Bearer " + self.tokens[actor], "x-fixture": trace},
                json={"query": f"fixture_{target:05}", "limit": 1, "use_providers": check},
            )
            stats["ms"] = now(start)
            stats["status"] = res.status_code
            payload = res.json()
            items = payload.get("items", [])
            actual = {UUID(row["id"]) for row in items}
            authorized = stats.pop("ids", set()) if res.status_code == 200 else set()
            desired = {key(6, target)} & allowed
            # R16 may discard lexical nonmatches in SQL. The synthetic query
            # is unique, so the exact expected authorized subset is independent
            # of application output. Keep the full oracle hash separately.
            wanted = allowed
            if stats.get("narrowed"):
                stats["full_expected_sha256"] = digest(allowed)
                wanted = desired
            stats.update(
                result_sha256=digest(actual),
                expected_sha256=digest(wanted),
                leaked=len((authorized | actual) - wanted),
                missing=len(wanted - authorized),
                target_error=int(desired != actual),
            )
            stats["ok"] = (
                res.status_code == expected_status
                and not (
                    stats["leaked"] or stats["missing"] or stats["target_error"] or stats["duplicates"]
                )
                and not payload.get("provider_status")
                and (res.status_code == 200 or "fixture_" not in res.text)
            )
        except Exception as exc:
            stats.update(ms=now(start), ok=False, status=type(exc).__name__)
        finally:
            stats.pop("ids", None)
            self.calls.pop(trace)
        stats["timeout"] = stats["ms"] > BUDGET_MS
        if stats["timeout"]:
            stats["ok"] = False
        stats["other_ms"] = round(
            stats["ms"] - sum(stats.get(k, {}).get("ms", 0) for k in ("first", "recheck")), 3
        )
        return stats


def measure(probe, size, level, cold=False):
    tasks = []
    for i in range(level if (size == 10000 or cold) else 12):
        actor = OWNER if i % 2 == 0 else PEER
        target = (1, size, min(size, 200), min(size, 7), max(1, size - 1))[i % 5]
        tasks.append((actor, target, expected(size, actor)))
    # Sample the backend process RSS and ungranted PG locks throughout this batch.
    stop = Event()
    locks = []
    peaks = []
    ready = Event()

    def monitor():
        with probe.engine.connect().execution_options(isolation_level="AUTOCOMMIT") as c:
            while True:
                locks.append(c.exec_driver_sql("SELECT count(*) FROM pg_locks WHERE NOT granted").scalar())
                peaks.append(int(subprocess.check_output(["ps", "-o", "rss=", "-p", str(os.getpid())])))
                ready.set()
                if stop.wait(0.20):
                    break

    thread = Thread(target=monitor, daemon=True)
    thread.start()
    assert ready.wait(10)
    sync = Barrier(level)
    try:
        with ThreadPoolExecutor(max_workers=level) as pool:
            rows = list(
                pool.map(lambda t: probe.read(*t, barrier=sync if len(tasks) % level == 0 else None), tasks)
            )
    finally:
        stop.set()
        thread.join()
    values = sorted(row["ms"] for row in rows)
    result = {
        "concurrency": level,
        "temperature": "first_after_insert" if cold else "warm",
        "n": len(rows),
        "p50_ms": median(values),
        "p95_ms": values[ceil(0.95 * len(values)) - 1],
        "peak_rss_kib": max(peaks),
        "lock_samples": len(locks),
        "max_waiting_locks": max(locks),
        "failed": sum(not x["ok"] for x in rows),
        "rows": rows,
    }
    print(
        size, level, result["temperature"], "p95", result["p95_ms"], "failed", result["failed"], flush=True
    )
    return result


def interleave(probe, n):
    old = expected(n, OWNER)
    removed = {key(6, i) for i in (199, 200, 201, 202)}
    fresh = old - removed
    probe.wait = (Barrier(3), Event())
    with ThreadPoolExecutor(max_workers=2) as pool:
        a = pool.submit(probe.read, OWNER, 200, fresh, check=True)
        b = pool.submit(probe.read, PEER, 199, set(), check=True, expected_status=401)
        try:
            probe.wait[0].wait(timeout=90)
            writer = perf_counter()
            with probe.engine.begin() as con:
                for statement, uid in [
                    ("UPDATE commercial_sources SET access_revoked=true WHERE id=:id", key(1, 199)),
                    (
                        "UPDATE commercial_memory_records SET revoked_at=now(),status='revoked' WHERE id=:id",
                        key(6, 200),
                    ),
                    ("UPDATE decision_review_threads SET decision='rejected' WHERE id=:id", key(8, 201)),
                    (
                        "UPDATE commercial_memory_records SET content_digest=repeat('e',64) WHERE id=:id",
                        key(6, 202),
                    ),
                    ("UPDATE commercial_sessions SET revoked_at=now() WHERE id=:id", PEER.session_id),
                ]:
                    assert con.execute(text(statement), dict(id=uid)).rowcount == 1
                insert(con, n + 1, n + 1)
            write_ms = now(writer)
        finally:
            probe.wait[1].set()
        owner, peer = a.result(), b.result()
    probe.wait = None
    with Session(probe.engine) as db:
        probe.tokens[PEER] = secrets.token_urlsafe(32)
        db.add(
            CommercialSession(
                user_id=PEER.user_id,
                token_hash=token_digest(probe.tokens[PEER]),
                expires_at=datetime.now(UTC) + timedelta(hours=1),
            )
        )
        db.commit()
    renewed = probe.read(PEER, n + 1, expected(n + 1, PEER) - removed)
    after = probe.read(OWNER, n + 1, expected(n + 1, OWNER) - removed)
    foreign = probe.read(OTHER, n + 1, set(), expected_status=403)
    checks = [owner, peer, renewed, after, foreign]
    ok = (
        all(r["ok"] for r in checks)
        and owner.get("item_200") == str(key(6, 200))
        and owner["first"]["sha256"] == digest(old)
    )
    print("interleaved", ok, [c["status"] for c in checks], flush=True)
    return {"ok": ok, "write_ms": write_ms, "checks": checks}


def plans(probe):
    result = {}
    with probe.engine.connect() as conn:
        result["indexes"] = (
            conn.exec_driver_sql("""SELECT indexdef FROM pg_indexes WHERE schemaname='public'
            AND tablename IN ('commercial_memory_records','commercial_review_bindings','collector_document_revisions',
            'commercial_sources','commercial_signal_revisions','commercial_intelligence_signals','commercial_evidence_scopes')
            ORDER BY indexname""")
            .scalars()
            .all()
        )
        for name, (sql, params) in probe.examples.items():
            rows = conn.exec_driver_sql("EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + sql, params).scalar()[
                0
            ]

            def reduce(node):
                return {
                    **{
                        key: node[key]
                        for key in (
                            "Relation Name",
                            "Node Type",
                            "Actual Rows",
                            "Actual Loops",
                            "Index Name",
                            "Actual Total Time",
                            "Shared Read Blocks",
                            "Shared Hit Blocks",
                            "Sort Space Used",
                            "Sort Space Type",
                            "Temp Read Blocks",
                            "Temp Written Blocks",
                        )
                        if key in node
                    },
                    "children": [reduce(k) for k in node.get("Plans", [])],
                }

            result[name] = reduce(rows["Plan"])
    return result


def run(url, trial):
    upgrade(url, "head")
    engine = create_engine(url, pool_size=14, pool_timeout=45)
    try:
        tokens = actors(engine)
        samples = []
        n = 0
        with Probe(engine, tokens).active() as probe:
            for size in SIZES:
                targets = {LABEL[p]: digest(expected(size, p)) for p in (OWNER, PEER)}
                with engine.begin() as conn:
                    insert(conn, n + 1, size)
                    conn.exec_driver_sql("ANALYZE")
                    counts = conn.exec_driver_sql("""SELECT (SELECT count(*) FROM commercial_memory_records),
                        (SELECT count(DISTINCT source_id) FROM commercial_evidence_scopes),
                        (SELECT count(*) FROM commercial_review_bindings),
                        (SELECT count(*) FROM collector_document_revisions)""").one()
                    assert tuple(counts) == (size,) * 4
                n = size
                probe.examples.clear()
                batches = [measure(probe, size, 1, cold=True)]
                for level in LEVELS:
                    batches.append(measure(probe, size, level))
                samples.append(
                    {
                        "size": size,
                        "sources": counts[1],
                        "reviews": counts[2],
                        "documents": counts[3],
                        "expected_sets": targets,
                        "batches": batches,
                    }
                )
                if size == 1 and any(x["failed"] for x in batches):
                    raise RuntimeError(batches[0]["rows"][0])
            info = plans(probe)
            assert len(info) == 4
            race = interleave(probe, n)
        return {"trial": trial, "samples": samples, "plans": info, "interleaved": race}
    finally:
        engine.dispose()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--pg-bin", type=Path, required=True)
    args = parser.parse_args()
    result = {
        "seed": SEED,
        "build": build(),
        "system": platform.system(),
        "machine": platform.machine(),
        "logical_cores": os.cpu_count(),
        "budget_ms": BUDGET_MS,
        "route": "authenticated ASGI, local only",
        "trials": [],
        "assisted": "not_run",
    }
    for i in (1, 2, 3):
        with TemporaryDirectory(prefix="af147multi-", dir="/tmp") as d:
            item = pg_rehearsal(Path(d), args.pg_bin.resolve(), lambda url, _: run(url, i))
        result["trials"].append(item)
        args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    assert all(
        t["interleaved"]["ok"] and not any(b["failed"] for s in t["samples"] for b in s["batches"])
        for t in result["trials"]
    )


if __name__ == "__main__":
    main()
