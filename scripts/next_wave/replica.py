"""Local concurrency and failover proof using only generated SQLite databases."""

import json
import multiprocessing
import os
import sqlite3
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

# Two companies share project number, request keys and local sequence numbers.
TENANTS = ("one", "two")
PROJECT = "P-001"
DDL = """
CREATE TABLE members(actor TEXT PRIMARY KEY, tenant TEXT NOT NULL, active INT NOT NULL);
CREATE TABLE projects(tenant TEXT, project TEXT, revision INT NOT NULL,
    PRIMARY KEY(tenant,project));
CREATE TABLE receipts(tenant TEXT,project TEXT,request TEXT,body TEXT NOT NULL,
    revision INT NOT NULL,receipt TEXT NOT NULL UNIQUE,
    PRIMARY KEY(tenant,project,request),UNIQUE(tenant,project,revision),
    FOREIGN KEY(tenant,project) REFERENCES projects(tenant,project));
CREATE TABLE effects(tenant TEXT,project TEXT,request TEXT,commit_nonce TEXT NOT NULL UNIQUE,
    PRIMARY KEY(tenant,project,request),
    FOREIGN KEY(tenant,project,request) REFERENCES receipts(tenant,project,request));
CREATE TABLE authority(tenant TEXT,project TEXT,owner TEXT,generation INT,expires INT,
    PRIMARY KEY(tenant,project),FOREIGN KEY(tenant,project) REFERENCES projects(tenant,project));
CREATE TABLE clock(tick INT);
INSERT INTO clock VALUES(0);
"""


class Refused(ValueError):
    pass


def require(ok, reason="invariant"):
    if not ok:
        raise Refused(reason)


def init(path):
    with path.open("xb"):
        pass
    with closing(sqlite3.connect(path)) as db:
        require(db.execute("PRAGMA journal_mode=WAL").fetchone()[0] == "wal")
        db.executescript(DDL)
        with db:
            for tenant in TENANTS:
                db.execute(
                    "INSERT INTO members VALUES(?,?,1)", ("user-" + tenant, tenant)
                )
                db.execute("INSERT INTO projects VALUES(?,?,0)", (tenant, PROJECT))
                db.execute(
                    "INSERT INTO authority VALUES(?,?,'initial',1,10)",
                    (tenant, PROJECT),
                )


@contextmanager
def connection(path):
    uri = path.resolve(strict=True).as_uri() + "?mode=rw"
    with closing(sqlite3.connect(uri, uri=True, timeout=20)) as db:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA synchronous=FULL")
        db.execute("PRAGMA cache_size=-384")
        yield db


def scope(db, actor, target):
    current = db.execute(
        "SELECT tenant FROM members WHERE actor=? AND active=1", (actor,)
    ).fetchone()
    require(current == (target,), "tenant")


def tick(db, value):
    with db:
        require(
            db.execute("UPDATE clock SET tick=? WHERE tick<?", (value, value)).rowcount
            == 1
        )


def takeover(db, node):
    with db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            """UPDATE authority SET owner=?,generation=generation+1,
            expires=(SELECT tick FROM clock)+10 WHERE tenant='one' AND project=?
            AND expires<=(SELECT tick FROM clock) RETURNING generation""",
            (node, PROJECT),
        ).fetchone()
        require(row, "leased")
        return row[0]


def fingerprint(*parts):
    return sha256(
        json.dumps(parts, separators=(",", ":"), allow_nan=False).encode()
    ).hexdigest()


def store(db, actor, target, key, body, owner, generation, *, before_commit=None):
    with db:
        db.execute("BEGIN IMMEDIATE")
        scope(db, actor, target)
        authority = db.execute(
            """SELECT owner,generation FROM authority
            WHERE tenant=? AND project=? AND expires>(SELECT tick FROM clock)""",
            (target, PROJECT),
        ).fetchone()
        require(authority == (owner, generation), "fenced")
        original = db.execute(
            """SELECT body,receipt FROM receipts WHERE tenant=? AND project=? AND request=?""",
            (target, PROJECT, key),
        ).fetchone()
        if original:
            require(original[0] == body, "replay_conflict")
            return original[1], False
        rev = db.execute(
            """UPDATE projects SET revision=revision+1
            WHERE tenant=? AND project=? RETURNING revision""",
            (target, PROJECT),
        ).fetchone()
        require(rev)
        receipt = fingerprint(target, PROJECT, key, body, rev[0])
        db.execute(
            "INSERT INTO receipts VALUES(?,?,?,?,?,?)",
            (target, PROJECT, key, body, rev[0], receipt),
        )
        db.execute(
            "INSERT INTO effects VALUES(?,?,?,?)",
            (target, PROJECT, key, os.urandom(16).hex()),
        )
        if before_commit:
            before_commit()
        return receipt, True


def read(db, actor, target):
    with db:
        db.execute("BEGIN")
        scope(db, actor, target)
        return db.execute(
            """SELECT r.request,r.body,r.revision,r.receipt FROM receipts r
          JOIN effects e USING(tenant,project,request)
          WHERE r.tenant=? AND r.project=? ORDER BY r.revision""",
            (target, PROJECT),
        ).fetchall()


def blocked(reason, fn, *args):
    try:
        fn(*args)
    except Refused as exc:
        require(str(exc) == reason)
        return
    raise Refused("expected_rejection")


def check_rows(rows, tenant, expected):
    require(len(rows) == len(expected) and {r[0]: r[1] for r in rows} == expected)
    for n, (key, value, revision, receipt) in enumerate(rows, 1):
        require(
            revision == n and receipt == fingerprint(tenant, PROJECT, key, value, n)
        )


def check_disk(db, tenant, expected):
    require(db.execute("PRAGMA integrity_check").fetchall() == [("ok",)])
    require(not db.execute("PRAGMA foreign_key_check").fetchall())
    rows = read(db, "user-" + tenant, tenant)
    check_rows(rows, tenant, expected)
    for table in ("receipts", "effects"):
        count = db.execute(
            "SELECT count(*) FROM " + table + " WHERE tenant=? AND project=?",
            (tenant, PROJECT),
        ).fetchone()
        require(count == (len(expected),))
    require(
        db.execute(
            "SELECT revision FROM projects WHERE tenant=? AND project=?",
            (tenant, PROJECT),
        ).fetchone()
        == (len(expected),)
    )


def pressure(path, gate, index, count):
    def work(lane):
        tenant = TENANTS[index % 2]
        other = TENANTS[1 - index % 2]
        actor = "user-" + tenant
        installed = 0
        with connection(path) as db:
            gate.wait(timeout=50)
            for n in range(count):
                key = f"{lane}/{n}"
                value = f"{tenant}/{key}"
                # Two independent processes per company submit each key.
                receipt, fresh = store(db, actor, tenant, key, value, "initial", 1)
                installed += fresh
                rows = read(db, actor, tenant)
                require(all(r[1] == tenant + "/" + r[0] for r in rows))
                require(any(r[0] == key and r[3] == receipt for r in rows))
                blocked("tenant", read, db, actor, other)
                blocked("tenant", store, db, actor, other, key, value, "initial", 1)
        return installed

    with ThreadPoolExecutor(max_workers=2) as pool:
        return sum(pool.map(work, range(2)))


def crash():
    # Used exclusively inside a child handling a scratch database.
    require(multiprocessing.parent_process() is not None)
    os._exit(73)


def worker(pipe, mode, path, args):
    try:
        if mode == "pressure":
            result = pressure(path, *args)
        else:
            with connection(path) as db:
                if mode == "partition":
                    previous = db.execute(
                        "SELECT owner,generation FROM authority WHERE tenant='one' AND project=?",
                        (PROJECT,),
                    ).fetchone()
                    require(previous == ("initial", 1))
                    db.close()
                    pipe.send("isolated")
                    require(pipe.poll(50) and pipe.recv() == "rejoin")
                    with connection(path) as resumed:
                        for key, body in (("first", "a"), ("late", "old")):
                            blocked(
                                "fenced",
                                store,
                                resumed,
                                "user-one",
                                "one",
                                key,
                                body,
                                *previous,
                            )
                    result = "fenced"
                elif mode == "claim":
                    node, gate = args
                    gate.wait(timeout=40)
                    try:
                        result = (node, takeover(db, node))
                    except Refused as denied:
                        require(str(denied) == "leased")
                        result = (node, None)
                elif mode in ("drop_before", "drop_after", "apply"):
                    key, body, node, epoch = args
                    result = store(
                        db,
                        "user-one",
                        "one",
                        key,
                        body,
                        node,
                        epoch,
                        before_commit=crash if mode == "drop_before" else None,
                    )
                    if mode == "drop_after":
                        crash()
                else:
                    raise Refused("worker")
        pipe.send(result)
    except (ValueError, OSError, sqlite3.Error, EOFError, RuntimeError, TimeoutError):
        pipe.send({"error": "child_failed"})
    finally:
        pipe.close()


class Children:
    def __init__(self):
        self.context = multiprocessing.get_context("spawn")
        self.active = []

    def start(self, mode, path, *args):
        rx, tx = self.context.Pipe()
        proc = self.context.Process(target=worker, args=(tx, mode, path, args))
        proc.start()
        tx.close()
        self.active.append((proc, rx))
        return proc, rx

    def finish(self, child, lost=False):
        proc, rx = child
        proc.join(timeout=75)
        require(not proc.is_alive(), "timeout")
        require(proc.exitcode == (73 if lost else 0), "exit")
        if lost:
            # No worker acknowledgement may have reached the caller.
            if rx.poll(1):
                try:
                    rx.recv()
                except EOFError:
                    return None
                raise Refused("unexpected_ack")
            return None
        require(rx.poll(3), "missing_ack")
        result = rx.recv()
        require(not isinstance(result, dict), "failed")
        return result

    def close(self):
        for proc, rx in self.active:
            if proc.is_alive():
                proc.terminate()
                proc.join(timeout=5)
            rx.close()
            if not proc.is_alive():
                proc.close()


def isolation(path, children, count):
    init(path)
    gate = children.context.Barrier(8)
    start = time.perf_counter()
    nodes = [children.start("pressure", path, gate, index, count) for index in range(4)]
    installed = sum(children.finish(child) for child in nodes)
    require(installed == 4 * count)
    with connection(path) as db:
        for tenant in TENANTS:
            expected = {
                f"{lane}/{n}": f"{tenant}/{lane}/{n}"
                for lane in range(2)
                for n in range(count)
            }
            check_disk(db, tenant, expected)
    return {
        "processes": 4,
        "concurrent_connections": 8,
        "tenants": 2,
        "attempts": 8 * count,
        "committed": installed,
        "replayed": 8 * count - installed,
        "cross_reads_blocked": 8 * count,
        "cross_writes_blocked": 8 * count,
        "elapsed_seconds": round(time.perf_counter() - start, 3),
    }


def failover(path, children):
    init(path)

    def call(mode, *args, lost=False):
        return children.finish(children.start(mode, path, *args), lost)

    first = call("apply", "first", "a", "initial", 1)
    require(first[1])
    call("drop_before", "before", "b", "initial", 1, lost=True)
    call("drop_after", "after", "c", "initial", 1, lost=True)
    with connection(path) as db:
        check_disk(db, "one", {"first": "a", "after": "c"})
        records = dict(db.execute("SELECT request,commit_nonce FROM effects"))
        before_ack = read(db, "user-one", "one")[-1][3]
        blocked("leased", takeover, db, "second")
    old = children.start("partition", path)
    pipe = old[1]
    require(pipe.poll(40) and pipe.recv() == "isolated")
    with connection(path) as db:
        tick(db, 10)
        blocked("fenced", store, db, "user-one", "one", "late", "old", "initial", 1)
    gate = children.context.Barrier(2)
    candidates = [
        children.start("claim", path, node, gate) for node in ("second", "third")
    ]
    outcomes = [children.finish(child) for child in candidates]
    elected = [(node, token) for node, token in outcomes if token is not None]
    require(len(elected) == 1 and elected[0][1] == 2)
    winner, generation = elected[0]
    pipe.send("rejoin")
    require(children.finish(old) == "fenced")
    require(call("apply", "first", "a", winner, 2) == (first[0], False))
    require(call("apply", "after", "c", winner, 2) == (before_ack, False))
    require(call("apply", "before", "b", winner, 2)[1])
    with connection(path) as db:
        blocked(
            "replay_conflict",
            store,
            db,
            "user-one",
            "one",
            "after",
            "changed",
            winner,
            2,
        )
        blocked("leased", takeover, db, "third")
        check_disk(db, "one", {"first": "a", "before": "b", "after": "c"})
        check_disk(db, "two", {})
        final = dict(db.execute("SELECT request,commit_nonce FROM effects"))
        require(all(final[k] == v for k, v in records.items()))
    return {
        "committed": 3,
        "replayed_receipts": 2,
        "crash_before_commit": 1,
        "lost_ack_after_commit": 1,
        "rejoined_writer": "fenced",
        "takeover_contenders": 2,
        "elected": len(elected),
        "generation": generation,
    }


def run(count=32):
    require(type(count) is int and 1 <= count <= 100)
    with TemporaryDirectory(prefix="antifomo-drill-") as root:
        children = Children()
        try:
            return {
                "synthetic": True,
                "storage": "local_sqlite_wal",
                "network_partition": "simulated",
                "isolation": isolation(
                    Path(root) / "isolation.sqlite", children, count
                ),
                "recovery": failover(Path(root) / "failover.sqlite", children),
            }
        finally:
            children.close()


if __name__ == "__main__":
    if sys.argv[1:] in (["-h"], ["--help"]):
        print("replica.py drill")
    elif sys.argv[1:] != ["drill"]:
        raise SystemExit(2)
    else:
        try:
            print(json.dumps(run(), indent=2))
        except (
            ValueError,
            OSError,
            sqlite3.Error,
            EOFError,
            RuntimeError,
            TimeoutError,
        ):
            print('{"error":"isolated_drill_failed"}')
            raise SystemExit(2) from None
