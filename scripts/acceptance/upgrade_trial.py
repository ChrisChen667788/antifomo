"""Run only inside disposable synthetic SQLite and private-socket PostgreSQL instances."""

import argparse
import hashlib
import importlib
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import Session

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "output/unify"


def isolate():
    os.environ.update(
        WECHAT_AGENT_AUTO_START="false",
        PENDING_ITEM_RECOVERY_ENABLED="false",
        RESEARCH_JOB_WORKER_ENABLED="false",
        LLM_PROVIDER="mock",
        STRATEGY_LLM_PROVIDER="mock",
        DATABASE_URL="sqlite://",
        PYTHONDONTWRITEBYTECODE="1",
        LANGSMITH_TRACING="false",
        LANGCHAIN_TRACING_V2="false",
    )


HEAD = "20261227_0055"

tables = {
    "commercial_reference_mappings",
    "commercial_provider_leases",
    "commercial_inference_hosts",
    "commercial_inference_jobs",
}
init = """
import sys,os,json
from pathlib import Path
sys.path.insert(0,str(Path('scripts').resolve()))
db=os.environ['DATABASE_URL']
import r5_migration_rehearsal as old
old.upgrade(db,'head')
fixtures=old.seed(db)
bid=old.import_batch(db,fixtures)
print(json.dumps([str(fixtures[0]),str(fixtures[1]),str(bid)]))
"""


def capture(url, ids, expected):
    e = create_engine(url)
    try:
        owner, outsider, batch_id = map(uuid.UUID, ids)
        dbtables = set(inspect(e).get_table_names())
        assert (
            tables.issubset(dbtables) if expected == HEAD else not (tables & dbtables)
        )
        with Session(e) as db:
            assert (
                db.scalar(text("SELECT version_num FROM alembic_version")) == expected
            )
            if e.dialect.name == "sqlite":
                assert db.scalar(text("pragma integrity_check")) == "ok"
                assert not db.execute(text("pragma foreign_key_check")).all()
            else:
                assert db.scalar(text("SELECT inet_server_addr() IS NULL"))
                assert (
                    db.scalar(
                        text(
                            "SELECT count(*) FROM pg_constraint WHERE NOT convalidated"
                        )
                    )
                    == 0
                )
            if expected == HEAD:
                assert any(
                    i["name"] == "idx_inference_queue"
                    for i in inspect(e).get_indexes("commercial_inference_jobs")
                )
            actor = m.Principal(owner)
            batch = m.migration.batch(db, actor, batch_id)
            items = [
                m.migration.read_item(db, actor, uuid.UUID(item["id"]))
                for item in batch["items"]
            ]
            assert len(items) == 2 and {r["source_kind"] for r in items} == {
                "report",
                "focus_reference",
            }
            assert all(
                m.migration.fingerprint(r["snapshot"]) == r["source_digest"]
                for r in items
            )
            try:
                m.migration.batch(db, m.Principal(outsider), batch_id)
            except m.HTTPException as ex:
                assert ex.status_code == 403
            else:
                raise AssertionError("external account read protected batch")
            hashes = sorted(r["source_digest"] for r in items)
            values = {}
            for t in sorted(dbtables - {"alembic_version"}):
                quoted = e.dialect.identifier_preparer.quote(t)
                rows = db.execute(text(f"SELECT * FROM {quoted}")).mappings().all()
                if rows:
                    values[t] = sorted(
                        json.dumps(dict(r), sort_keys=True, default=str) for r in rows
                    )
            return len(dbtables), {
                "nonempty_tables": len(values),
                "total_rows": sum(map(len, values.values())),
                "digest": hashlib.sha256(
                    json.dumps(values, sort_keys=True).encode()
                ).hexdigest(),
                "source_digests": hashes,
                "outsider_status": 403,
            }
    finally:
        e.dispose()


def run_legacy(folder, base, rev, expected, engine, pg_bin):
    def exercise(url, restore):
        t = time.monotonic()
        proc = subprocess.run(
            [sys.executable, "-B", "-c", init],
            cwd=base,
            env={**os.environ, "DATABASE_URL": str(url)},
            capture_output=True,
            text=True,
            timeout=360,
            check=False,
        )
        if proc.returncode:
            raise RuntimeError(proc.stderr[-2600:])
        ids = json.loads(proc.stdout.splitlines()[-1])
        old_count, old = capture(url, ids, expected)
        t0 = time.monotonic()
        m.upgrade(url, "head")
        elapsed = time.monotonic() - t0
        new_count, new = capture(url, ids, HEAD)
        assert old == new
        m.upgrade(url, "head")
        assert capture(url, ids, HEAD) == (new_count, new)
        copied = restore()
        assert capture(copied, ids, HEAD) == (new_count, new)
        return {
            "old_commit": rev,
            "engine": engine,
            "start": expected,
            "head": HEAD,
            "tables_before": old_count,
            "tables_after": new_count,
            "before": old,
            "after": new,
            "reapply_head_unchanged": True,
            "restored_identical": True,
            "queue_index_verified": True,
            "upgrade_seconds": round(elapsed, 3),
            "total_seconds": round(time.monotonic() - t, 3),
            "result": "passed",
        }

    if engine == "postgresql":
        return m.pg_rehearsal(folder, pg_bin, exercise)
    source = folder / "source.sqlite"
    dest = folder / "backup.sqlite"

    def snapshot():
        with sqlite3.connect(source) as src, sqlite3.connect(dest) as dst:
            src.backup(dst)
        return f"sqlite:///{dest}"

    return dict(
        server="SQLite " + sqlite3.sqlite_version,
        **exercise(f"sqlite:///{source}", snapshot),
    )


def main():
    global m
    if not __debug__:
        raise SystemExit("Run without -O so all integrity checks are active")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--pg-bin",
        type=Path,
        required=True,
        help="Directory containing postgres, pg_ctl, and initdb",
    )
    pg_bin = parser.parse_args().pg_bin.resolve(strict=True)
    if any(not (pg_bin / exe).is_file() for exe in ("postgres", "initdb", "pg_ctl")):
        parser.error("Incomplete PostgreSQL installation")
    isolate()
    sys.path.insert(0, str(ROOT / "scripts"))
    m = importlib.import_module("r5_migration_rehearsal")
    OUT.mkdir(parents=True, exist_ok=True)
    summary = {
        "synthetic": True,
        "scope": "Two original Git source trees each bootstrapped an isolated database with two imported sources, one authorized and one unrelated account. Upgraded via merged Alembic, re-applied head and verified SQLite file backup or PostgreSQL stopped-cluster copy on a private socket.",
        "started": datetime.now(timezone.utc).isoformat(),
        "cases": [],
    }
    for rev, expected in [
        ("2d616a1224c027c01c6886fcb44ea9cf958a7553", "20261118_0048"),
        ("e44181eb18237bc7b569102e346e6c819caf9987", "20261213_0052"),
    ]:
        with tempfile.TemporaryDirectory(dir=OUT, prefix="u") as folder:
            path = Path(folder)
            base = path / "code"
            base.mkdir()
            data = subprocess.check_output(
                [
                    "git",
                    "archive",
                    rev,
                    "backend/alembic.ini",
                    "backend/alembic",
                    "backend/app",
                    "scripts/r5_migration_rehearsal.py",
                    "backend/tests/fixtures/commercial_legacy",
                ],
                cwd=ROOT,
            )
            subprocess.run(["tar", "xf", "-"], cwd=base, input=data, check=True)
            for engine in ("sqlite", "postgresql"):
                print(engine, expected, "starting", flush=True)
                entry = run_legacy(path, base, rev, expected, engine, pg_bin)
                print(
                    entry["result"],
                    entry["upgrade_seconds"],
                    entry["tables_before"],
                    entry["tables_after"],
                    flush=True,
                )
                summary["cases"].append(entry)
    summary.update(finished=datetime.now(timezone.utc).isoformat(), result="passed")
    encoded = json.dumps(summary, indent=2)
    (OUT / "upgrade.json").write_text(encoded + "\n")


if __name__ == "__main__":
    main()
