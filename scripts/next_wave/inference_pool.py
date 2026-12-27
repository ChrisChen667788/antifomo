"""Opt-in disposable local benchmark pool, without a background worker."""

import json
import os
import sqlite3
import time
from contextlib import closing
from pathlib import Path
from uuid import uuid4

from forecast_io import ensure, identifier

POOL_ID = 0x41465034


def init(path):
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(fd)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute(f"PRAGMA application_id={POOL_ID}")
        db.execute(
            "CREATE TABLE jobs(id TEXT PRIMARY KEY, kind TEXT NOT NULL, lease TEXT, expires INTEGER, result TEXT)"
        )
        db.execute(
            "CREATE TABLE version(id INTEGER PRIMARY KEY CHECK(id=1), current TEXT, prior TEXT)"
        )
        db.execute("INSERT INTO version VALUES (1,'native_rules',NULL)")
    return {"selected": "native_rules", "interactive_reserve": 1, "total_slots": 2}


def connect(path):
    path = Path(path)
    ensure(path.is_file() and not path.is_symlink() and path.stat().st_nlink == 1)
    db = sqlite3.connect(path.resolve().as_uri() + "?mode=rw", uri=True)
    try:
        db.execute("PRAGMA trusted_schema=OFF")
        ensure(db.execute("PRAGMA application_id").fetchone() == (POOL_ID,))
        return db
    except Exception:
        db.close()
        raise


def run_job(path, key, kind, measure):
    ensure(kind in {"interactive", "batch"})
    identifier(key)
    with closing(connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        now = int(time.time())
        old = db.execute(
            "SELECT kind,expires,result FROM jobs WHERE id=?", (key,)
        ).fetchone()
        if old:
            ensure(old[0] == kind)
            if old[2]:
                return {"state": "replayed", "metrics": json.loads(old[2])}
            if old[1] > now:
                return {"state": "running"}
        active = [
            r[0]
            for r in db.execute(
                "SELECT kind FROM jobs WHERE expires>? AND result IS NULL", (now,)
            )
        ]
        if len(active) >= 2 or (kind == "batch" and "batch" in active):
            return {"state": "busy", "native_available": True}
        lease = str(uuid4())
        db.execute(
            "INSERT OR REPLACE INTO jobs VALUES (?,?,?,?,NULL)",
            (key, kind, lease, now + 150),
        )
    # Do not hold the sqlite writer lock during inference. An expired job
    # cannot overwrite a later worker's result.
    try:
        result = measure("baseline" if kind == "interactive" else "compare")
        final = "done"
    except (ValueError, RuntimeError, OSError, TimeoutError):
        result = measure("baseline")
        final = "fallback"
    record = {
        "state": final,
        "native_ms": result["baseline"]["elapsed_ms"],
        "input_upper_bound": result["budget"]["input"],
        "available": False,
    }
    if kind == "batch":
        model = result.get("model")
        if (
            final == "done"
            and model
            and result.get("verified")
            and not model["unavailable"]
        ):
            record.update(
                available=True,
                pin=result["readiness"]["pin"],
                exact=model["exact"],
                samples=model["samples"],
                elapsed_ms=model["elapsed_ms"],
            )
        else:
            record["state"] = "fallback"
    with closing(connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        updated = db.execute(
            "UPDATE jobs SET result=?,expires=0,lease=NULL WHERE id=? AND lease=? AND expires>?",
            (json.dumps(record), key, lease, int(time.time())),
        ).rowcount
        if updated != 1:
            return {"state": "lost_lease"}
        if kind == "batch":
            current, prior = db.execute("SELECT current,prior FROM version").fetchone()
            # Select a benchmark profile only if it matched every test case.
            if record["available"] and record["exact"] == record["samples"] == 8:
                if current != record["pin"]:
                    db.execute(
                        "UPDATE version SET current=?,prior=?", (record["pin"], current)
                    )
            elif current != "native_rules":
                db.execute(
                    "UPDATE version SET current=?,prior=NULL",
                    (prior or "native_rules",),
                )
        return {"state": record["state"], "metrics": record}


def status(path, rollback=False):
    with closing(connect(path)) as db, db:
        if rollback:
            db.execute("BEGIN IMMEDIATE")
            ensure(
                db.execute(
                    "UPDATE version SET current=prior,prior=NULL WHERE prior IS NOT NULL"
                ).rowcount
                == 1
            )
        current, prior = db.execute("SELECT current,prior FROM version").fetchone()
        count = db.execute(
            "SELECT COUNT(*) FROM jobs WHERE result IS NOT NULL"
        ).fetchone()[0]
        return {
            "completed": count,
            "benchmark_profile": current,
            "can_rollback": prior is not None,
            "application_changed": False,
        }
