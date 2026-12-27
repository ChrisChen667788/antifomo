"""Isolated SQLite drill. Never resolves DATABASE_URL or the host's tenant data."""

import json
import sqlite3
from base64 import b64decode, b64encode
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from hashlib import sha256
from threading import Barrier
from time import perf_counter_ns

from forecast_io import ensure

DDL = """
CREATE TABLE scope(tenant TEXT, region TEXT, maintenance INTEGER DEFAULT 0);
CREATE TABLE acl(subject TEXT PRIMARY KEY,epoch INTEGER,active INTEGER);
CREATE TABLE docs(id INTEGER PRIMARY KEY,source TEXT,attachment BLOB);
CREATE TABLE events(code TEXT);
CREATE TABLE jobs(id INTEGER PRIMARY KEY,subject TEXT,epoch INTEGER,priority TEXT,
    created_at INTEGER,deadline INTEGER,status TEXT,leased_at INTEGER,lease_until INTEGER,token INTEGER,retries INTEGER);
CREATE TABLE results(job INTEGER PRIMARY KEY);
"""


def fingerprint(value):
    return sha256(
        json.dumps(
            value, separators=(",", ":"), sort_keys=True, allow_nan=False
        ).encode()
    ).hexdigest()


def pack(index, source, attachment):
    return {
        "id": index,
        "source": source,
        "source_digest": sha256(source.encode()).hexdigest(),
        "attachment": b64encode(attachment).decode(),
        "attachment_digest": sha256(attachment).hexdigest(),
    }


def verify(raw):
    ensure(
        set(raw) == {"schema_version", "tenant", "region", "documents", "digest"}
        and raw["schema_version"] == "af.drill.1"
        and raw["tenant"] in ("example", "other")
        and raw["region"] in ("GB", "SG")
        and isinstance(raw["documents"], list)
        and 1 <= len(raw["documents"]) <= 3000
        and fingerprint({k: v for k, v in raw.items() if k != "digest"})
        == raw["digest"]
    )
    rows = []
    for i, item in enumerate(raw["documents"], 1):
        ensure(
            type(item) is dict
            and type(item["id"]) is int
            and item["id"] == i
            and isinstance(item["source"], str)
            and item["source"].strip()
            and isinstance(item["attachment"], str)
        )
        binary = b64decode(item["attachment"], validate=True)
        ensure(binary and item == pack(i, item["source"], binary))
        rows.append((i, item["source"], binary))
    return rows


def create(path, tenant, region, rows):
    # Never open an existing database for initialization.
    with path.open("xb"):
        pass
    with closing(sqlite3.connect(path)) as db:
        db.executescript(DDL)
        with db:
            db.execute("INSERT INTO scope(tenant,region) VALUES(?,?)", (tenant, region))
            db.execute("INSERT INTO acl VALUES('reviewer',1,1)")
            db.executemany("INSERT INTO docs VALUES(?,?,?)", rows)
        ensure(db.execute("PRAGMA integrity_check").fetchall() == [("ok",)])


def sample(n, region="GB"):
    ensure(type(n) is int and 1 <= n <= 3000)
    return [
        (
            i,
            f"{region} synthetic source {i}",
            b"\x00\xff" + region.encode() + i.to_bytes(4, "big"),
        )
        for i in range(1, n + 1)
    ]


class Denied(ValueError):
    pass


@contextmanager
def access(path, tenant, region, *, write=False, operator=False):
    # No arbitrary path accepted by CLI. Each region/tenant has a different
    # database. A handle mistakenly pointed at another file must still fail.
    uri = path.resolve(strict=True).as_uri() + ("?mode=rw" if write else "?mode=ro")
    with closing(sqlite3.connect(uri, uri=True, timeout=10)) as db, db:
        db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        scope = db.execute("SELECT * FROM scope").fetchall()
        if len(scope) != 1 or scope[0][:2] != (tenant, region):
            raise Denied("scope")
        if not operator:
            if write and scope[0][2]:
                raise Denied("maintenance")
            if db.execute(
                "SELECT active FROM acl WHERE subject='reviewer'"
            ).fetchone() != (1,):
                raise Denied("revoked")
        yield db


def export(scope):
    with access(*scope) as db:
        payload = {
            "schema_version": "af.drill.1",
            "tenant": scope[1],
            "region": scope[2],
            "documents": [
                pack(*r)
                for r in db.execute("SELECT id,source,attachment FROM docs ORDER BY id")
            ],
        }
        return {**payload, "digest": fingerprint(payload)}


def scrub(code):
    # Fixed vocabulary only. Do not interpolate identifiers, exceptions or payloads.
    if code not in ("lease", "complete", "stale", "queued"):
        code = "operation_failed"
    return code


def telemetry(db, code):
    db.execute("INSERT INTO events VALUES(?)", (scrub(code),))


def submit(scope, job, priority, stamp, deadline):
    ensure(priority in ("urgent", "normal") and deadline > stamp)
    with access(*scope, write=True) as db:
        db.execute(
            "INSERT INTO jobs SELECT ?,subject,epoch,?,?,?,'queued',0,0,0,0 FROM acl WHERE subject='reviewer' AND active=1",
            (job, priority, stamp, deadline),
        )
        telemetry(db, "queued")


def authorize(db, job):
    live = db.execute(
        """SELECT a.active=1 AND a.epoch=j.epoch FROM jobs j
        LEFT JOIN acl a ON a.subject=j.subject WHERE j.id=?""",
        (job,),
    ).fetchone()
    if live != (1,):
        count = db.execute(
            "UPDATE jobs SET status='stale' WHERE id=? AND status IN ('running','queued')",
            (job,),
        ).rowcount
        if count:
            telemetry(db, "stale")
        return False
    return True


def claim(scope, job, stamp):
    with access(*scope, write=True, operator=True) as db:
        if db.execute("SELECT maintenance FROM scope").fetchone()[0]:
            raise Denied("maintenance")
        if not authorize(db, job):
            return None
        cursor = db.execute(
            """UPDATE jobs SET status='running',leased_at=?,lease_until=min(deadline,?),
            token=token+1,retries=retries+(status='running')
            WHERE id=? AND created_at<=? AND deadline>?
              AND (status='queued' OR (status='running' AND lease_until<=?)) RETURNING token""",
            (stamp, stamp + 90, job, stamp, stamp, stamp),
        )
        row = cursor.fetchone()
        if row:
            telemetry(db, "lease")
            return row[0]
        return None


def finish(scope, job, token, stamp):
    with access(*scope, write=True, operator=True) as db:
        if db.execute("SELECT maintenance FROM scope").fetchone()[0]:
            raise Denied("maintenance")
        if not authorize(db, job):
            return False
        written = db.execute(
            """UPDATE jobs SET status='complete' WHERE id=? AND status='running'
          AND token=? AND deadline>? AND lease_until>? AND leased_at<=?""",
            (job, token, stamp, stamp, stamp),
        ).rowcount
        if written:
            db.execute("INSERT INTO results VALUES(?)", (job,))
            telemetry(db, "complete")
        return bool(written)


def backlog(scope, now):
    with access(*scope) as db:
        result = {}
        for priority, queued, oldest, expired, retries in db.execute(
            """
            SELECT priority,sum(status='queued'),min(CASE WHEN status='queued' THEN created_at END),
            sum(status='running' AND lease_until<=?),sum(retries)
            FROM jobs WHERE status IN ('queued','running') AND created_at<=? AND deadline>?
            GROUP BY priority ORDER BY priority DESC""",
            (now, now, now),
        ):
            wait = 0 if oldest is None else now - oldest
            result[priority] = {
                "waiting": queued,
                "oldest_seconds": wait,
                "lost": expired,
                "retries": retries,
                "alert": bool(
                    expired or retries or wait >= (60 if priority == "urgent" else 300)
                ),
            }
        return result


def toggle(scope, enabled):
    with access(*scope, write=True, operator=True) as db:
        db.execute("UPDATE scope SET maintenance=?", (int(enabled),))


def expect_denied(reason, fn):
    try:
        fn()
    except Denied as exc:
        ensure(str(exc) == reason)
        return
    raise ValueError("unexpected_access")


def exercise(scope):
    for i in range(1, 6):
        submit(scope, i, "urgent" if i < 4 else "normal", i, 800)
    original = claim(scope, 1, 5)
    ensure(original == 1 and claim(scope, 1, 94) is None)
    before = backlog(scope, 95)
    barrier = Barrier(3)

    def contender(_):
        barrier.wait(timeout=15)
        return claim(scope, 1, 95)

    with ThreadPoolExecutor(max_workers=3) as pool:
        tokens = [t for t in pool.map(contender, range(3)) if t is not None]
    ensure(tokens == [2] and not finish(scope, 1, original, 96))
    after = backlog(scope, 96)
    toggle(scope, True)
    snapshot = export(scope)
    expect_denied("maintenance", lambda: submit(scope, 6, "normal", 97, 200))
    expect_denied("maintenance", lambda: claim(scope, 2, 97))
    expect_denied("maintenance", lambda: finish(scope, 1, tokens[0], 97))
    toggle(scope, False)
    ensure(
        export(scope) == snapshot
        and finish(scope, 1, 2, 98)
        and not finish(scope, 1, 2, 99)
    )
    token = claim(scope, 2, 99)
    ensure(token == 1)
    with access(*scope, write=True, operator=True) as db:
        db.execute("UPDATE acl SET epoch=epoch+1,active=0")
    expect_denied("revoked", lambda: export(scope))
    ensure(not finish(scope, 2, token, 100))
    with access(*scope, write=True, operator=True) as db:
        db.execute("UPDATE acl SET active=1")
    ensure(claim(scope, 3, 101) is None)
    with access(*scope) as db:
        committed = db.execute("SELECT count(*) FROM results").fetchone()[0]
        stale = db.execute("SELECT count(*) FROM jobs WHERE status='stale'").fetchone()[
            0
        ]
    ensure(committed == 1 and stale == 2)
    return {
        "lease_contenders": 3,
        "takeovers": len(tokens),
        "committed": committed,
        "stale": stale,
        "blocked_during_maintenance": ["submit", "claim", "finish"],
        "before": before,
        "after": after,
    }


def logs(scope):
    with access(*scope) as db:
        return [scrub(row[0]) for row in db.execute("SELECT code FROM events")]


def drill(folder, n):
    ensure(folder.is_dir())
    primary = (folder / "main.sqlite", "example", "GB")
    secondary = (folder / "other.sqlite", "example", "SG")
    destination = (folder / "restored.sqlite", "example", "GB")
    create(*primary, sample(n))
    create(*secondary, sample(1, "SG"))
    payload = export(primary)
    start = perf_counter_ns()
    rows = verify(payload)
    create(*destination, rows)
    restored = export(destination)
    ensure(restored == payload)
    elapsed = perf_counter_ns() - start
    with access(*primary, write=True) as db:
        db.execute(
            "INSERT INTO docs VALUES(?,?,?)",
            sample(n + 1)[-1] if n < 3000 else (3001, "later", b"later"),
        )
    gap = len(export(primary)["documents"]) - len(restored["documents"])
    ensure(gap == 1)
    for scope in (primary, secondary):
        wrong = (scope[0], "example", "GB" if scope[2] == "SG" else "SG")
        for request in (export, logs):
            expect_denied("scope", lambda req=request, s=wrong: req(s))
            expect_denied(
                "scope",
                lambda req=request, p=scope[0], r=scope[2]: req((p, "other", r)),
            )
    queue = exercise(primary)
    ensure(logs(primary) and not logs(secondary))
    return {
        "documents": n,
        "attachments": len(rows),
        "restore_ms": round(elapsed / 1e6, 3),
        "payload_bytes": len(json.dumps(payload).encode()),
        "lost_at_snapshot": 0,
        "post_snapshot_gap": gap,
        "region_checks": 8,
        "queue": queue,
    }
