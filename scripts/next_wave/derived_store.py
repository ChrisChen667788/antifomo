"""One private local preview store per document, lot and subject. POSIX only.

A trusted caller supplies current retention snapshots. No workers are started.
Only sync creates previews. A separately invoked sweep removes expected files.
"""

import fcntl
import json
import os
import secrets
import sqlite3
import stat
from contextlib import closing, contextmanager
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path

import retention
from forecast_io import Parser, ensure, identifier, instant, load, run
from lot_audit import root

APP = 0x41465032
DB = "preview.sqlite"
MAX_AGE = timedelta(minutes=5)
LIMIT = 65536


def fingerprint(value):
    return sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def now():
    return datetime.now(UTC)


def stamp(t):
    return t.astimezone(UTC).isoformat(timespec="microseconds")


def authority(raw):
    obj = retention.Review.model_validate(raw)
    scope = fingerprint(
        [
            obj.subject,
            obj.address.space_id,
            obj.address.project_id,
            obj.address.lot,
            obj.address.document,
        ]
    )
    at = instant(obj.as_of)
    current = now()
    decision = retention.review(raw)
    allowed = (
        decision["decision"] != "unavailable"
        and obj.grant is not None
        and current < instant(obj.grant.expires_at)
    )
    # A stale grant can never reopen a preview. Explicit denials are still useful.
    ensure(at <= current and (not allowed or current - at <= MAX_AGE))
    hold = any(
        r.kind == "hold" or (r.kind == "keep_until" and instant(r.at) > current)
        for r in obj.rules
    )
    hold |= bool(
        {"policy_conflict", "incomplete_inventory", "missing_policy"}
        & set(decision.get("reasons", []))
    )
    copies = {}
    if allowed:
        rows = {r["ref"]: r["text"] for r in raw["projects"][0]["ledger"]["entries"]}
        decisions = {d["id"]: d for d in decision["copies"]}
        for item in obj.copies:
            verdict = decisions[item.copy_id]
            until = instant(verdict["expires_at"])
            if verdict["action"] != "reauthorize" or current >= until:
                continue
            text = rows[item.address.ref]
            if sha256(text.encode()).hexdigest() != item.address.expected_text:
                text = text.strip()
            encoded = text.encode()
            ensure(
                0 < len(encoded) <= LIMIT
                and sha256(encoded).hexdigest() == item.address.expected_text
            )
            copies[fingerprint(item.copy_id)] = (
                fingerprint(item.address.model_dump()),
                stamp(until),
                encoded,
            )
        ensure(sum(len(row[2]) for row in copies.values()) <= 1024 * 1024)
    return scope, stamp(at), allowed, hold, copies


def safe(meta, mode):
    return (
        stat.S_ISREG(meta.st_mode)
        and meta.st_uid == os.getuid()
        and meta.st_nlink == 1
        and stat.S_IMODE(meta.st_mode) == mode
    )


def identity(path):
    folder = path.stat()
    ensure(folder.st_uid == os.getuid() and stat.S_IMODE(folder.st_mode) == 0o700)
    info = (path / DB).lstat()
    ensure(safe(info, 0o600))
    return fingerprint([folder.st_dev, folder.st_ino, info.st_dev, info.st_ino])


def initialize(path, raw):
    scope, at, allowed, hold, _ = authority(raw)
    ensure(allowed)
    path = Path(path)
    root(path.parent)
    path.mkdir(mode=0o700)
    dbfile = path / DB
    os.close(
        os.open(dbfile, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    )
    with closing(sqlite3.connect(dbfile)) as db, db:
        db.executescript(f"""
            PRAGMA application_id={APP};
            CREATE TABLE control(id INTEGER PRIMARY KEY CHECK(id=1), identity TEXT, scope TEXT,
                                 checked TEXT,closed INTEGER,hold INTEGER);
            CREATE TABLE cache(slot TEXT PRIMARY KEY, address TEXT, expires TEXT,
                               name TEXT UNIQUE, dev TEXT, ino TEXT, digest TEXT, state TEXT);
            CREATE TABLE lookup(term TEXT, slot TEXT, PRIMARY KEY(term,slot));
        """)
        db.execute(
            "INSERT INTO control VALUES(1,?,?,?,0,?)",
            (identity(path), scope, at, int(hold)),
        )
    return {"created": True, "copies": 0}


@contextmanager
def session(directory):
    path = root(directory)
    one = identity(path)
    fd = os.open(path, os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        ensure(one == identity(path))
        names = set(os.listdir(fd))
        ensure(not any(DB + suffix in names for suffix in ("-wal", "-shm", "-journal")))
        uri = (path / DB).as_uri()
        # Never create, recover or migrate an unrecognised database.
        with closing(sqlite3.connect(uri + "?mode=ro&immutable=1", uri=True)) as check:
            check.execute("PRAGMA trusted_schema=OFF")
            ensure(check.execute("PRAGMA application_id").fetchone() == (APP,))
            ensure(
                check.execute("SELECT identity FROM control WHERE id=1").fetchone()
                == (one,)
            )
        with closing(sqlite3.connect(uri + "?mode=rw", uri=True)) as db:
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("PRAGMA secure_delete=ON")
            db.row_factory = sqlite3.Row
            ensure(one == identity(path))
            yield db, fd
    finally:
        os.close(fd)


def incarnation(meta):
    return fingerprint([meta.st_ino, meta.st_ctime_ns, meta.st_mtime_ns])


def pair(meta, row):
    return (
        safe(meta, 0o600)
        and str(meta.st_dev) == row["dev"]
        and incarnation(meta) == row["ino"]
    )


def probe(fd, row):
    """No path from a caller or a grant is used for file operations."""
    name = row["name"]
    if not (
        len(name) == 40
        and name.endswith(".preview")
        and all(c in "0123456789abcdef" for c in name[:32])
    ):
        return "blocked", None
    try:
        if not pair(os.stat(name, dir_fd=fd, follow_symlinks=False), row):
            return "blocked", None
        flags = os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW
        with os.fdopen(os.open(name, flags, dir_fd=fd), "rb") as stream:
            before = os.fstat(stream.fileno())
            if not pair(before, row) or not 0 < before.st_size <= LIMIT:
                return "blocked", None
            data = stream.read(LIMIT + 1)
            if (
                len(data) != before.st_size
                or sha256(data).hexdigest() != row["digest"]
                or not pair(os.stat(name, dir_fd=fd, follow_symlinks=False), row)
            ):
                return "blocked", None
            return "matched", data
    except FileNotFoundError:
        return "absent", None
    except OSError:
        return "blocked", None


def remove_index(db, slot, state="pending"):
    db.execute("DELETE FROM lookup WHERE slot=?", (slot,))
    db.execute("UPDATE cache SET state=? WHERE slot=?", (state, slot))


def expire(db):
    with db:
        for row in db.execute(
            "SELECT slot FROM cache WHERE state='active' AND expires<=?",
            (stamp(now()),),
        ).fetchall():
            remove_index(db, row[0])


def freeze_team_store(directory, subject, address):
    """An owner-configured store only. A later offline snapshot cannot release this hold."""
    expected = fingerprint(
        [subject, address.space_id, address.project_id, address.lot, address.document]
    )
    with session(directory) as (db, _), db:
        ensure(
            db.execute("SELECT scope FROM control WHERE id=1").fetchone()[0] == expected
        )
        db.execute("UPDATE control SET hold=2 WHERE id=1")


def reconcile(db, policy):
    scope, at, allowed, hold, copies = policy
    ctl = db.execute("SELECT * FROM control").fetchone()
    ensure(ctl["scope"] == scope and ctl["checked"] <= at)
    # Closed stores and retired IDs stay fenced, even under an old snapshot.
    carry_hold = ctl["hold"] and (not allowed or at <= ctl["checked"])
    with db:
        db.execute(
            "UPDATE control SET checked=?,closed=max(closed,?),hold=? WHERE id=1",
            (at, int(not allowed), 2 if ctl["hold"] == 2 else int(hold or carry_hold)),
        )
        for row in db.execute("SELECT * FROM cache WHERE state='active'").fetchall():
            candidate = copies.get(row["slot"])
            if not candidate or candidate[0] != row["address"]:
                remove_index(db, row["slot"])
            else:
                db.execute(
                    "UPDATE cache SET expires=min(expires,?) WHERE slot=?",
                    (candidate[1], row["slot"]),
                )
    expire(db)
    return allowed and not ctl["closed"]


def terms(text):
    text = " ".join(text.casefold().split())
    ensure(text)
    # Small candidate index. Search confirms the entire normalised phrase in memory.
    for i in range(len(text) - 1):
        yield fingerprint(text[i : i + 2])


def write_preview(db, fd, slot, content):
    address, until, body = content
    name = secrets.token_hex(16) + ".preview"
    with os.fdopen(
        os.open(
            name, os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_WRONLY, 0o600, dir_fd=fd
        ),
        "wb",
    ) as out:
        out.write(body)
        out.flush()
        os.fsync(out.fileno())
        meta = os.fstat(out.fileno())
    os.fsync(fd)
    with db:
        db.execute(
            "INSERT INTO cache VALUES(?,?,?,?,?,?,?,'active')",
            (
                slot,
                address,
                until,
                name,
                str(meta.st_dev),
                incarnation(meta),
                sha256(body).hexdigest(),
            ),
        )
        db.executemany(
            "INSERT INTO lookup VALUES(?,?)",
            ((key, slot) for key in set(terms(body.decode()))),
        )


def sync(path, raw):
    with session(path) as (db, fd):
        expire(db)
        policy = authority(raw)
        if not reconcile(db, policy):
            return retention.denied()
        known = {row[0] for row in db.execute("SELECT slot FROM cache")}
        added = 0
        for key, value in policy[-1].items():
            if key not in known and value[1] > stamp(now()):
                write_preview(db, fd, key, value)
                added += 1
        return {
            "created": added,
            "active": db.execute(
                "SELECT count(*) FROM cache WHERE state='active'"
            ).fetchone()[0],
        }


def query(path, raw, *, copy_id=None, phrase=None):
    ensure((copy_id is None) != (phrase is None))
    with session(path) as (db, fd):
        expire(db)
        if not reconcile(db, authority(raw)):
            return retention.denied()
        term = None
        if copy_id is not None:
            rows = db.execute(
                "SELECT * FROM cache WHERE state='active' AND slot=?",
                (fingerprint(identifier(copy_id)),),
            ).fetchall()
        else:
            term = " ".join(phrase.casefold().split())
            ensure(2 <= len(term) <= 256)
            rows = db.execute(
                "SELECT * FROM cache JOIN lookup USING(slot) WHERE term=? AND state='active'",
                (next(terms(term)),),
            ).fetchall()
        matches = []
        for row in rows:
            status, data = probe(fd, row)
            if status != "matched":
                with db:
                    remove_index(
                        db, row["slot"], "blocked" if status == "blocked" else "pending"
                    )
                continue
            text = data.decode()
            if term is None or term in " ".join(text.casefold().split()):
                matches.append((row["expires"], text))
        cutoff = stamp(now())
        current = [value for expiry, value in matches if expiry > cutoff]
        if len(current) != len(matches):
            expire(db)
        if copy_id is not None:
            return {"preview": current[0]} if current else retention.denied()
        return {"matches": current}


def sweep(path, limit=50):
    """Explicit, bounded worker invocation. No scheduler and no new daemon."""
    ensure(type(limit) is int and 1 <= limit <= 500)
    with session(path) as (db, fd):
        expire(db)
        if db.execute("SELECT hold FROM control").fetchone()[0]:
            return {"held": True, "processed": 0}
        jobs = db.execute(
            "SELECT * FROM cache WHERE state='pending' ORDER BY rowid LIMIT ?", (limit,)
        ).fetchall()
        for row in jobs:
            status, _ = probe(fd, row)
            if status == "matched":
                try:
                    os.unlink(row["name"], dir_fd=fd)
                    os.fsync(fd)
                    status, _ = probe(fd, row)
                except OSError:
                    status = "blocked"
            with db:
                remove_index(
                    db, row["slot"], "removed" if status == "absent" else "blocked"
                )
        return {"processed": len(jobs), "held": False}


def verify(path, *, manifest=False):
    with session(path) as (db, fd):
        expire(db)
        counts = {key: 0 for key in ("active", "pending", "removed", "blocked")}
        rows = db.execute("SELECT * FROM cache ORDER BY rowid").fetchall()
        receipts = []
        known = {DB}
        for row in rows:
            known.add(row["name"])
            status, _ = probe(fd, row)
            state = row["state"]
            if (
                (state == "active" and status != "matched")
                or (state == "removed" and status != "absent")
                or status == "blocked"
            ):
                state = "blocked"
                with db:
                    remove_index(db, row["slot"], state)
            counts[state] += 1
            if manifest:
                receipts.append(
                    {
                        "slot": row["slot"],
                        "state": state,
                        "physical": status,
                        "expires": row["expires"],
                    }
                )
        unknown = len(set(os.listdir(fd)) - known)
        left = db.execute(
            "SELECT count(*) FROM lookup LEFT JOIN cache USING(slot) WHERE state IS NULL OR state!='active'"
        ).fetchone()[0]
        ctl = db.execute("SELECT closed,hold FROM control").fetchone()
        return {
            "files": counts,
            **({"manifest": receipts} if manifest else {}),
            "unmanaged": unknown,
            "inactive_index_entries": left,
            "closed": bool(ctl["closed"]),
            "held": bool(ctl["hold"]),
            "purged": bool(rows)
            and counts["removed"] == len(rows)
            and not (unknown or left),
        }


def main():
    parser = Parser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    for name in ("init", "sync", "read", "find", "sweep", "manifest", "verify"):
        entry = sub.add_parser(name)
        entry.add_argument("store")
        if name in ("init", "sync", "read", "find"):
            entry.add_argument("review")
        if name == "read":
            entry.add_argument("copy_id")
        if name == "find":
            entry.add_argument("phrase")
        if name == "sweep":
            entry.add_argument("--limit", type=int, default=50)
    args = parser.parse_args()
    try:
        if args.cmd == "sweep":
            return sweep(args.store, args.limit)
        if args.cmd in ("verify", "manifest"):
            return verify(args.store, manifest=args.cmd == "manifest")
        raw = load(args.review)
        if args.cmd == "init":
            return initialize(args.store, raw)
        if args.cmd == "sync":
            return sync(args.store, raw)
        if args.cmd == "read":
            return query(args.store, raw, copy_id=args.copy_id)
        return query(args.store, raw, phrase=args.phrase)
    except sqlite3.Error:
        raise ValueError("invalid_store") from None


if __name__ == "__main__":
    run(main)
