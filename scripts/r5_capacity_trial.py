"""Run or resume an isolated two-workspace capacity trial, recording real elapsed time.

The runtime, parser and checkpoint store are the application implementations. Only the
notice bytes and injected dependency faults are synthetic. No HTTP or model is called.
"""

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import UTC, datetime
import fcntl
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import resource
import sqlite3
import sys
import time
from uuid import NAMESPACE_URL, uuid5

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))


def stable_id(value):
    return uuid5(NAMESPACE_URL, "antifomo-r5-capacity/" + value)


def atomic_json(path, value):
    temporary = path.with_suffix(".new")
    temporary.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n")
    temporary.replace(path)


def quantile(values, fraction):
    if not values:
        return None
    values = sorted(values)
    return round(values[math.ceil(len(values) * fraction) - 1], 2)


@contextmanager
def workspace(folder):
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (folder / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def read_status(folder):
    receipt = folder / "receipt.json"
    result = json.loads(receipt.read_text()) if receipt.exists() else {"status": "starting"}
    lock_path = folder / ".lock"
    result["runner_active"] = False
    if lock_path.exists():
        with lock_path.open("r") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
            except BlockingIOError:
                result["runner_active"] = True
    if "updated_at" in result:
        last = datetime.fromisoformat(result["updated_at"])
        result["heartbeat_age_seconds"] = round((datetime.now(UTC) - last).total_seconds(), 2)
    failure_path = folder / "last_failure.json"
    if failure_path.exists():
        result["last_failure"] = json.loads(failure_path.read_text())
    if result["status"] != "passed" and not result["runner_active"]:
        result["status"] = "interrupted"
    return result


def prepare_db(folder):
    from sqlalchemy import create_engine, event
    from sqlalchemy.orm import sessionmaker
    from app import models
    from app.db.base import Base
    from app.db.session import configure_sqlite_connection
    from app.models.commercial_identity import CommercialCredential
    from app.models.decision_studio_entities import KnowledgeSpace
    from app.models.entities import User

    url = "sqlite:///" + str(folder / "runtime.sqlite")
    engine = create_engine(url, connect_args={"check_same_thread": False, "timeout": 30})
    event.listen(engine, "connect", configure_sqlite_connection)
    Base.metadata.create_all(engine)
    factory = sessionmaker(engine, expire_on_commit=False)
    with factory() as db:
        for team in ["a", "b"]:
            uid = stable_id("owner-" + team)
            if not db.get(User, uid):
                db.add(User(id=uid, name="Synthetic " + team))
                db.flush()
                db.add(CommercialCredential(user_id=uid, username="load-" + team, password_hash="disabled"))
                db.add(
                    KnowledgeSpace(
                        id=stable_id(team), owner_user_id=uid, name="Load " + team, status="active"
                    )
                )
        db.commit()
    return factory


def one_cycle(factory, cycle, workers):
    from app.models.commercial_runtime import CommercialRun
    from app.schemas.commercial_runtime import CommercialRunCreate
    from app.services import commercial_runtime as runtime
    from app.services.commercial_identity import Principal
    from app.services.commercial_source_parsers import parse_site_page
    from sqlalchemy import func, select

    pending = []
    for slot in range(workers):
        team = "ab"[slot % 2]
        fault = ""
        if slot == 0:
            fault = {0: "rate_limited", 1: "upstream_timeout", 2: "worker_restart", 3: "cancel"}.get(
                cycle % 12, ""
            )
        size = [4096, 32768, 131072][(slot + cycle) % 3]
        started = time.monotonic()
        actor = Principal(stable_id("owner-" + team))
        with factory() as db:
            request = CommercialRunCreate(
                space_id=stable_id(team),
                workflow_key="capacity.local",
                stages=[{"key": "parse", "version": "1"}],
                input_payload={"bytes": size},
                idempotency_key=f"cycle-{cycle}-{slot}",
            )
            job = runtime.create_run(db, principal=actor, request=request)
            assert runtime.create_run(db, principal=actor, request=request).id == job.id
            pending.append((job.id, actor, fault, size, started, (time.monotonic() - started) * 1000))
    with factory() as db:
        backlog = db.scalar(
            select(func.count()).select_from(CommercialRun).where(CommercialRun.status == "queued")
        )

    def consume(item):
        rid, actor, fault, size, start, cost_db = item
        queue_ms = (time.monotonic() - start) * 1000 - cost_db
        parsed_ms = 0.0
        recovered_ms = None

        def parse(_ctx, state):
            nonlocal parsed_ms
            if fault in ("rate_limited", "upstream_timeout"):
                raise runtime.RuntimeFailure(fault)
            began = time.monotonic()
            prefix = '<div class="vF_detail_content">'
            raw = prefix + "a" * (size - len(prefix) - 6) + "</div>"
            result = parse_site_page(
                raw, "https://www.ccgp.gov.cn/cggg/local/t20261118_1.htm", "ccgp", expected="detail"
            )
            parsed_ms = (time.monotonic() - began) * 1000
            return {"digest": hashlib.sha256(result["document"]["body"].encode()).hexdigest()}

        expected = (
            "cancelled"
            if fault == "cancel"
            else "failed"
            if fault in ("rate_limited", "upstream_timeout")
            else "succeeded"
        )

        def verify(current):
            if current.status != expected or (expected == "failed" and current.error_code != fault):
                raise RuntimeError(
                    f"Unexpected outcome in cycle {cycle}: {current.status} / {current.error_code}"
                )
            if fault == "worker_restart" and current.fence < 2:
                raise RuntimeError(f"Worker lease was not recovered in cycle {cycle}")

        lease_expiry = None
        with factory() as db:
            current = db.get(CommercialRun, rid)
            if current.status in runtime.TERMINAL:
                verify(current)
                return {
                    "resumed": True,
                    "duration_ms": 0,
                    "queue_ms": 0,
                    "db_create_ms": 0,
                    "parse_ms": 0,
                    "fault": fault,
                    "bytes": size,
                    "status": current.status,
                }
            if current.status == "running" and current.lease_expires_at:
                lease_expiry = current.lease_expires_at
            if fault == "cancel":
                runtime.cancel_run(db, principal=actor, run_id=rid, reason="isolated cancellation control")
        if lease_expiry and fault != "cancel":
            # A previous process can leave a valid lease. Reclaim only after it expires.
            if lease_expiry.tzinfo is None:
                lease_expiry = lease_expiry.replace(tzinfo=UTC)
            time.sleep(max(0, (lease_expiry - datetime.now(UTC)).total_seconds()) + 0.05)
        if fault == "worker_restart":
            before = time.monotonic()
            runtime.claim_run(factory, run_id=rid, worker_id="lost-worker", lease_seconds=1)
            time.sleep(1.05)
        if fault != "cancel":
            try:
                runtime.execute_run(
                    factory,
                    run_id=rid,
                    worker_id="capacity-worker",
                    registry={"parse": runtime.StageDefinition("1", parse)},
                )
            except runtime.RuntimeFailure as exc:
                if exc.code != fault:
                    raise
        with factory() as db:
            current = db.get(CommercialRun, rid)
            verify(current)
            if fault == "worker_restart":
                recovered_ms = (time.monotonic() - before) * 1000
        return {
            "duration_ms": round((time.monotonic() - start) * 1000, 2),
            "queue_ms": round(queue_ms, 2),
            "db_create_ms": round(cost_db, 2),
            "parse_ms": round(parsed_ms, 2),
            "recovery_ms": recovered_ms,
            "fault": fault,
            "bytes": size,
            "status": expected,
        }

    with ThreadPoolExecutor(max_workers=workers) as pool:
        rows = list(pool.map(consume, pending))
    assert rows[1]["status"] == "succeeded"
    return rows, backlog


def run(args):
    folder = args.directory.resolve()
    os.environ.update(
        DATABASE_URL="sqlite:///" + str(folder / "runtime.sqlite"),
        LANGSMITH_TRACING="false",
        LANGCHAIN_TRACING_V2="false",
        WECHAT_AGENT_AUTO_START="false",
        PENDING_ITEM_RECOVERY_ENABLED="false",
        RESEARCH_JOB_WORKER_ENABLED="false",
    )
    tracked = [
        Path(__file__),
        ROOT / "backend/app/services/commercial_runtime.py",
        ROOT / "backend/app/services/commercial_pilot.py",
        ROOT / "backend/app/services/commercial_source_parsers.py",
    ]
    profile = {
        "kind": "synthetic_local",
        "duration_seconds": args.seconds,
        "interval_seconds": args.interval,
        "workers": args.workers,
        "max_gap_seconds": max(30, args.interval * 2 + 5),
        "file_hashes": {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in tracked},
        "python": platform.python_version(),
        "sqlite": sqlite3.sqlite_version,
        "platform": platform.platform(),
        "cpus": os.cpu_count(),
        "input_bytes": [4096, 32768, 131072],
        "external_requests": 0,
        "model_calls": 0,
        "acceptance": {"unexpected_failures": 0, "other_space_progress": True},
    }
    manifest = ROOT / "frozen-manifest.json"
    if manifest.is_file():
        profile["frozen_manifest_sha256"] = hashlib.sha256(manifest.read_bytes()).hexdigest()
    with workspace(folder):
        profile_file = folder / "profile.json"
        if profile_file.exists():
            if json.loads(profile_file.read_text()) != profile:
                raise SystemExit("Frozen profile changed. Start a separate directory for this deployment.")
        else:
            atomic_json(profile_file, profile)
        factory = prepare_db(folder)
        stats = sqlite3.connect(folder / "observations.sqlite")
        stats.execute(
            "CREATE TABLE IF NOT EXISTS cycles (id INTEGER PRIMARY KEY, at REAL, segment REAL, backlog INTEGER, rows_json TEXT)"
        )
        old = stats.execute("SELECT max(id),max(at),max(segment) FROM cycles").fetchone()
        index = 0 if old[0] is None else old[0] + 1
        previous = old[1]
        segment = old[2] or 0
        receipt_file = folder / "receipt.json"
        if receipt_file.exists() and json.loads(receipt_file.read_text())["status"] == "passed":
            return
        failure_file = folder / "last_failure.json"
        while True:
            before = time.monotonic()
            try:
                rows, backlog = one_cycle(factory, index, args.workers)
            except Exception as exc:
                atomic_json(
                    failure_file,
                    {"cycle": index, "error_type": type(exc).__name__, "at": datetime.now(UTC).isoformat()},
                )
                raise
            failure_file.unlink(missing_ok=True)
            at = time.time()
            if previous is None or at - previous > profile["max_gap_seconds"] or at < previous:
                segment = at
            stats.execute(
                "INSERT INTO cycles VALUES (?,?,?,?,?)", (index, at, segment, backlog, json.dumps(rows))
            )
            stats.commit()
            aggregates = stats.execute("SELECT rows_json FROM cycles WHERE segment=?", (segment,)).fetchall()
            jobs = [row for (raw,) in aggregates for row in json.loads(raw) if not row.get("resumed")]
            elapsed = at - segment
            totals = {
                "kind": "synthetic_local",
                "status": "passed" if elapsed >= args.seconds else "running",
                "target_seconds": args.seconds,
                "continuous_observed_seconds": round(elapsed, 2),
                "max_heartbeat_gap_seconds": profile["max_gap_seconds"],
                "updated_at": datetime.fromtimestamp(at, UTC).isoformat(),
                "segment_started_at": datetime.fromtimestamp(segment, UTC).isoformat(),
                "total_cycles": index + 1,
                "continuous_cycles": len(aggregates),
                "jobs": len(jobs),
                "successful_jobs": sum(r["status"] == "succeeded" for r in jobs),
                "injected_failures": sum(r["status"] == "failed" for r in jobs),
                "verified_cancellations": sum(r["status"] == "cancelled" for r in jobs),
                "other_workspace_progress": True,
                "peak_queued": stats.execute(
                    "SELECT max(backlog) FROM cycles WHERE segment=?", (segment,)
                ).fetchone()[0],
                "duration_ms": {
                    k: {
                        "p50": quantile([r[k] for r in jobs if r.get(k) is not None], 0.5),
                        "p95": quantile([r[k] for r in jobs if r.get(k) is not None], 0.95),
                    }
                    for k in ["duration_ms", "queue_ms", "db_create_ms", "parse_ms", "recovery_ms"]
                },
                "max_rss_native_units": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                "cpu_seconds_process": round(time.process_time(), 3),
                "parser_input_bytes": sum(r["bytes"] for r in jobs if r["parse_ms"]),
                "real_model_latency_ms": None,
                "deployment": profile,
            }
            atomic_json(folder / "receipt.json", totals)
            if elapsed >= args.seconds:
                return
            previous = at
            index += 1
            time.sleep(max(0, min(args.interval - (time.monotonic() - before), args.seconds - elapsed)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--seconds", type=int, default=1800)
    parser.add_argument("--interval", type=float, default=5)
    parser.add_argument("--workers", type=int, choices=range(2, 9), default=4)
    parser.add_argument(
        "--status",
        action="store_true",
        help="Read the most recent receipt and current runner state without acquiring the execution lock",
    )
    a = parser.parse_args()
    if a.status:
        if not a.directory.is_dir():
            parser.error("The specified trial directory does not exist.")
        print(json.dumps(read_status(a.directory), ensure_ascii=False, indent=2))
        sys.exit(0)
    if a.seconds < 1 or a.interval < 0.25:
        parser.error("A positive duration and interval >=0.25s are required.")
    run(a)
