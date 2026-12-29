"""Run only inside disposable synthetic SQLite and private-socket PostgreSQL instances."""

import argparse
import hashlib
import importlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import uuid
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import URL, create_engine, inspect, text
from sqlalchemy.orm import Session

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "output/unify"


def isolate():
    os.environ.update(
        WECHAT_AGENT_AUTO_START="false",
        WECHAT_URL_SEARCH_ENABLED="false",
        GIT_NO_LAZY_FETCH="1",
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
            assert db.scalars(
                text("SELECT version_num FROM alembic_version")
            ).all() == [expected]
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


read_old = """
import sys,os,json
from uuid import UUID
from pathlib import Path
sys.path.insert(0,str(Path('scripts').resolve()))
# The historical module resets DATABASE_URL while importing its app.
target=os.environ['DATABASE_URL']
import r5_migration_rehearsal as old
if not __debug__:
    raise RuntimeError("assertions disabled")
owner, outsider, batch_id = map(UUID, json.loads(sys.stdin.read()))
engine = old.create_engine(target)
with old.Session(engine) as db:
    revision = db.scalars(old.text("SELECT version_num FROM alembic_version")).all()
    actor = old.Principal(owner)
    batch = old.migration.batch(db, actor, batch_id)
    rows = [old.migration.read_item(db, actor, UUID(item["id"])) for item in batch["items"]]
    assert len(rows) == 2 and {row["source_kind"] for row in rows} == {"report","focus_reference"}
    assert all(old.migration.fingerprint(r["snapshot"]) == r["source_digest"] for r in rows)
    try:
        old.migration.batch(db, old.Principal(outsider), batch_id)
    except old.HTTPException as exc:
        assert exc.status_code == 403
    else:
        raise AssertionError("Restored archive allowed a foreign user")
    print(json.dumps({"versions":revision,"source_digests":sorted(row["source_digest"] for row in rows),"outsider_status":403}))
engine.dispose()
"""


def archived(base, url, command, ids=None):
    """Run the historical checkout against the isolated database, never current code."""
    proc = subprocess.run(
        [sys.executable, "-B", "-c", command],
        cwd=base,
        env={**os.environ, "PYTHONPATH": "", "DATABASE_URL": str(url)},
        input=json.dumps(ids),
        capture_output=True,
        text=True,
        timeout=360,
        check=False,
    )
    if proc.returncode:
        raise RuntimeError(
            "Historical application check failed: " + proc.stderr[-1600:]
        )
    return json.loads(proc.stdout.splitlines()[-1])


def clone(source, target, engine):
    """Only operates with all engines disposed and any temporary PostgreSQL stopped."""
    if target.exists() or target.is_symlink() or source.is_symlink():
        raise ValueError("Refusing existing destination or symlink")
    if engine == "sqlite":
        with target.open("xb"):
            pass
        with (
            closing(
                sqlite3.connect(
                    source.resolve(strict=True).as_uri() + "?mode=ro", uri=True
                )
            ) as src,
            closing(sqlite3.connect(target)) as dst,
        ):
            src.backup(dst)
        return
    if engine != "postgresql" or (source / "postmaster.pid").exists():
        raise ValueError("Expected stopped PostgreSQL cluster")
    shutil.copytree(source, target)


@contextmanager
def active(path, engine, pg_bin):
    if engine == "sqlite":
        if not path.is_file() or path.is_symlink():
            raise ValueError("Missing database")
        yield URL.create("sqlite", database=str(path))
        return
    if (
        engine != "postgresql"
        or path.is_symlink()
        or not (path / "PG_VERSION").is_file()
        or (path / "postmaster.pid").exists()
    ):
        raise ValueError("Only an offline temporary cluster can be started")
    # Separate short private socket paths keep macOS well below sun_path limits.
    with tempfile.TemporaryDirectory(prefix="af-rev-", dir="/tmp") as tmp:
        folder = Path(tmp)
        ctl = [pg_bin / "pg_ctl", "-D", path]
        m.run(
            [
                *ctl,
                "-l",
                folder / "pg.log",
                "-o",
                f"-h '' -k '{folder}' -p 55493",
                "-w",
                "start",
            ]
        )
        try:
            url = URL.create(
                "postgresql+pg8000",
                username="r5_actor",
                database="postgres",
                query={"unix_sock": str(folder / ".s.PGSQL.55493")},
            )
            e = create_engine(url)
            try:
                with e.connect() as db:
                    assert Path(db.scalar(text("SHOW data_directory"))).samefile(path)
                    assert db.scalar(text("SHOW listen_addresses")) == ""
            finally:
                e.dispose()
            yield url
        finally:
            m.run([*ctl, "-m", "fast", "-w", "stop"])


def marker(url, present):
    """Only the post-upgrade copy has this row. It must not survive a rollback."""
    e = create_engine(url)
    try:
        with e.begin() as db:
            if present:
                db.execute(
                    text(
                        "INSERT INTO commercial_inference_hosts(id,serial,state) VALUES ('rollback-marker',1,'{}')"
                    )
                )
            count = db.scalar(
                text(
                    "SELECT count(*) FROM commercial_inference_hosts WHERE id='rollback-marker'"
                )
            )
            assert count == int(present)
    finally:
        e.dispose()


def run_legacy(folder, base, rev, expected, engine, pg_bin):
    t = time.monotonic()
    source, backup, head, restored = [
        folder / (engine + "-" + name)
        for name in ("source", "before", "after", "rollback")
    ]
    if engine == "postgresql":
        version = m.run([pg_bin / "postgres", "--version"])
        m.run(
            [
                pg_bin / "initdb",
                "-D",
                source,
                "-U",
                "r5_actor",
                "--auth-local=trust",
                "--auth-host=reject",
                "--no-locale",
                "-E",
                "UTF8",
            ]
        )
    elif engine == "sqlite":
        version = "SQLite " + sqlite3.sqlite_version
        with source.open("xb"):
            pass
    else:
        raise ValueError("Unsupported engine")

    with active(source, engine, pg_bin) as url:
        ids = archived(base, url, init)
        old_count, old = capture(url, ids, expected)
    # A cold backup of the original schema is taken BEFORE the upgrade.
    clone(source, backup, engine)
    with active(source, engine, pg_bin) as url:
        t0 = time.monotonic()
        m.upgrade(url, "head")
        elapsed = time.monotonic() - t0
        new_count, new = capture(url, ids, HEAD)
        assert old == new
        m.upgrade(url, "head")
        assert capture(url, ids, HEAD) == (new_count, new)
    clone(source, head, engine)
    with active(head, engine, pg_bin) as url:
        assert capture(url, ids, HEAD) == (new_count, new)
    with active(source, engine, pg_bin) as url:
        marker(url, True)

    # Rebuild a separate database from the first frozen copy. Never run a
    # migration on the original backup or revert a real user's active schema.
    start_restore = time.monotonic()
    clone(backup, restored, engine)
    with active(restored, engine, pg_bin) as url:
        count, recovered = capture(url, ids, expected)
        assert (count, recovered) == (old_count, old)
        app_receipt = archived(base, url, read_old, ids)
        assert app_receipt == {
            "versions": [expected],
            "source_digests": old["source_digests"],
            "outsider_status": 403,
        }
        restore_seconds = time.monotonic() - start_restore
        m.upgrade(url, "head")
        count, again = capture(url, ids, HEAD)
        assert (count, again) == (new_count, new)
        marker(url, False)
    return {
        "server": version,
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
        "rollback": {
            "pre_upgrade_backup": True,
            "restored_revision": expected,
            "restored": recovered,
            "old_application_verified": True,
            "old_application": app_receipt,
            "reupgraded_revision": HEAD,
            "reupgraded": again,
            "head_only_write_absent": True,
            "restore_and_check_seconds": round(restore_seconds, 3),
        },
        "upgrade_seconds": round(elapsed, 3),
        "total_seconds": round(time.monotonic() - t, 3),
        "result": "passed",
    }


def main():
    global m
    if not __debug__:
        raise SystemExit("Run without -O so all integrity checks are active")
    parser = argparse.ArgumentParser(description=__doc__)
    methods = parser.add_mutually_exclusive_group(required=True)
    methods.add_argument(
        "--sqlite-only",
        action="store_true",
        help="Exercise both archived SQLite baselines only, in TMPDIR",
    )
    methods.add_argument(
        "--pg-bin",
        type=Path,
        help="Directory containing postgres, pg_ctl, and initdb",
    )
    parser.add_argument(
        "--output", type=Path, help="New receipt path. Existing files are refused."
    )
    args = parser.parse_args()
    target = args.output or (OUT / "upgrade.json")
    if args.output and (target.exists() or target.is_symlink()):
        parser.error("Choose a new receipt path")
    if args.sqlite_only and not args.output:
        parser.error("Explicit --output required in SQLite mode")
    pg_bin = args.pg_bin.resolve(strict=True) if args.pg_bin else None
    if pg_bin and any(
        not (pg_bin / exe).is_file() for exe in ("postgres", "initdb", "pg_ctl")
    ):
        parser.error("Incomplete PostgreSQL installation")
    isolate()
    sys.path.insert(0, str(ROOT / "scripts"))
    m = importlib.import_module("r5_migration_rehearsal")
    target.parent.mkdir(parents=True, exist_ok=True)
    summary = {
        "synthetic": True,
        "scope": "Two original Git source trees each bootstrapped an isolated database with two imported sources, one authorized and one unrelated account. Pre-upgrade backup, migrated and verified HEAD copy, then independently restored each original baseline, reopened it with the archived application and upgraded again. Post-upgrade-only writes are deliberately absent on recovery.",
        "started": datetime.now(timezone.utc).isoformat(),
        "cases": [],
    }
    engines = ("sqlite",) if args.sqlite_only else ("sqlite", "postgresql")
    summary["tested_engines"] = list(engines)
    summary["production_approved"] = False
    for rev, expected in [
        ("2d616a1224c027c01c6886fcb44ea9cf958a7553", "20261118_0048"),
        ("e44181eb18237bc7b569102e346e6c819caf9987", "20261213_0052"),
    ]:
        with tempfile.TemporaryDirectory(
            prefix="af-upgrade-", dir=None if args.sqlite_only else "/tmp"
        ) as folder:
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
            for engine in engines:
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
    with target.open("x" if args.output else "w", encoding="utf8") as stream:
        stream.write(encoded + "\n")


if __name__ == "__main__":
    main()
