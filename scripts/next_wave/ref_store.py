"""Isolated, resumable dual-read register for scoped evidence addresses.

Only stores identifiers and digests. The live service remains the authority on
access. The DB is a dedicated local file, never the application's database.
"""

import json
import os
import secrets
import sqlite3
import stat
from contextlib import closing
from hashlib import sha256
from pathlib import Path

from forecast_io import Parser, ensure, load, run
from references import Address, Batch, catalogue, propose, resolve

APP = 0x41465232


def encode(value):
    return json.dumps(value, sort_keys=True, allow_nan=False, separators=(",", ":"))


def seal(value):
    return sha256(encode(value).encode()).hexdigest()


def snapshot(data):
    batch = Batch.model_validate(data)
    lookup = catalogue(batch.projects)
    ensure(all(type(v[0].get("can_rebuild")) is bool for v in lookup.values()))
    projects = {s + "/" + p: seal(v[0]) for (s, p), v in lookup.items()}
    lines = [seal(item.model_dump()) for item in batch.legacy]
    return batch, lookup, {"projects": projects, "lines": lines}


def differences(before, after):
    left, right = before["projects"], after["projects"]
    changed = sorted(k for k in right if left.get(k) != right.get(k))
    a, b = before["lines"], after["lines"]
    positions = [
        i + 1 for i in range(max(len(a), len(b))) if a[i : i + 1] != b[i : i + 1]
    ]
    return {
        "changed_projects": changed,
        "removed_project_count": len(left.keys() - right.keys()),
        "changed_lines": positions,
    }


def must_match(before, after):
    if before != after:
        raise Changed(differences(before, after))


class Changed(Exception):
    def __init__(self, diff):
        self.diff = diff


def lookup_rows(batch, lookup):
    for i, item in enumerate(batch.legacy, 1):
        state, address = propose(lookup, item)
        yield (i, state, encode(address.model_dump()) if address else None)


def create(path, manifest):
    batch, _, stamp = snapshot(load(manifest))
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(fd)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute(f"PRAGMA application_id={APP}")
        db.execute(
            "CREATE TABLE checkpoint(id INTEGER PRIMARY KEY CHECK (id=1), inputs TEXT NOT NULL, phase TEXT NOT NULL, cursor INTEGER NOT NULL)"
        )
        db.execute(
            "CREATE TABLE shadow(line INTEGER PRIMARY KEY,state TEXT NOT NULL,address TEXT)"
        )
        db.execute("INSERT INTO checkpoint VALUES(1,?,'building',0)", (encode(stamp),))
    return {"phase": "building", "total": len(batch.legacy), "cursor": 0}


def transaction(path, manifest, mode, size=100, request=None):
    path = Path(path)
    ensure(not path.is_symlink() and path.is_file() and path.stat().st_nlink == 1)
    ensure(type(size) is int and 1 <= size <= 500)
    with (
        closing(
            sqlite3.connect(path.resolve().as_uri() + "?mode=rw", uri=True, timeout=5)
        ) as db,
        db,
    ):
        db.execute("PRAGMA trusted_schema=OFF")
        ensure(db.execute("PRAGMA application_id").fetchone() == (APP,))
        db.execute("BEGIN IMMEDIATE")
        raw, phase, done = db.execute(
            "SELECT inputs,phase,cursor FROM checkpoint WHERE id=1"
        ).fetchone()
        ensure(phase in ("building", "active", "rolled_back"))
        # Rollback must work even if the current export is broken or gone.
        if mode == "rollback":
            ensure(phase == "active")
            db.execute("UPDATE checkpoint SET phase='rolled_back'")
            return {"phase": "rolled_back", "access_granted": False}
        batch, lookup, stamp = snapshot(load(manifest))
        must_match(json.loads(raw), stamp)
        expected = list(lookup_rows(batch, lookup))
        rows = db.execute(
            "SELECT line,state,address FROM shadow ORDER BY line"
        ).fetchall()
        ensure(0 <= done <= len(expected) and rows == expected[:done])
        if mode == "step":
            ensure(phase == "building")
            portion = expected[done : done + size]
            db.executemany("INSERT INTO shadow VALUES (?,?,?)", portion)
            done += len(portion)
            db.execute("UPDATE checkpoint SET cursor=?", (done,))
            ensure(
                db.execute(
                    "SELECT line,state,address FROM shadow ORDER BY line"
                ).fetchall()
                == expected[:done]
            )
        elif mode == "switch":
            ensure(
                phase == "building"
                and done == len(expected)
                and all(t[2] for t in rows)
            )
            phase = "active"
            db.execute("UPDATE checkpoint SET phase='active'")
        elif mode == "read":
            ensure(phase == "active" and done == len(expected))
            ensure(
                isinstance(request, dict)
                and set(request) == {"address", "start", "end"}
            )
            address = Address.model_validate(request["address"])
            ensure(encode(address.model_dump()) in {r[2] for r in rows})
            result = resolve(batch.projects, **request)
            must_match(stamp, snapshot(load(manifest))[2])
            return result
        else:
            ensure(mode == "compare")
        # Reject an export replaced by another node while we were writing.
        must_match(stamp, snapshot(load(manifest))[2])
        return {
            "phase": phase,
            "cursor": done,
            "total": len(expected),
            "blocked": [
                {"line": i, "state": s} for i, s, a in expected[:done] if a is None
            ],
            "dual_read_match": done == len(expected) and all(t[2] for t in expected),
            "access_granted": False,
        }


def matches(directory, name, digest):
    try:
        # Only digest-derived filenames; refuse symlinks, FIFOs and hard links.
        with os.fdopen(
            os.open(directory / name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb"
        ) as f:
            meta = os.fstat(f.fileno())
            if (
                not stat.S_ISREG(meta.st_mode)
                or meta.st_nlink != 1
                or not 0 < meta.st_size <= 128 * 1024 * 1024
            ):
                return "unavailable"
            h = sha256()
            for part in iter(lambda: f.read(65536), b""):
                h.update(part)
            return "verified" if h.hexdigest() == digest else "changed"
    except OSError:
        return "missing"


def audit(data, folder, size):
    folder = Path(folder)
    ensure(
        folder.is_dir()
        and not folder.is_symlink()
        and type(size) is int
        and 1 <= size <= 500
    )
    batch, lookup, _ = snapshot(data)
    sample = secrets.SystemRandom().sample(
        list(lookup_rows(batch, lookup)), min(size, len(batch.legacy))
    )
    findings = []
    for number, state, encoded in sorted(sample):
        row = {"line": number, "state": state}
        if encoded:
            a = Address.model_validate_json(encoded)
            row["text"] = matches(folder, a.expected_text + ".txt", a.expected_text)
            row["attachment"] = matches(folder, a.document + ".bin", a.document)
        findings.append(row)
    return {
        "sample": findings,
        "all_verified": all(
            r.get("text") == r.get("attachment") == "verified" for r in findings
        ),
        "access_granted": False,
    }


def main():
    cli = Parser(description=__doc__)
    cli.add_argument(
        "mode",
        choices=["init", "step", "compare", "switch", "rollback", "read", "audit"],
    )
    cli.add_argument("path")
    cli.add_argument("manifest", nargs="?")
    cli.add_argument("--request")
    cli.add_argument("--size", type=int, default=100)
    a = cli.parse_args()
    ensure(
        (a.mode == "read") == bool(a.request)
        and (a.mode == "rollback") == (a.manifest is None)
    )
    try:
        if a.mode == "init":
            return create(a.path, a.manifest)
        if a.mode == "audit":
            return audit(load(a.manifest), a.path, a.size)
        try:
            return transaction(
                a.path,
                a.manifest,
                a.mode,
                a.size,
                load(a.request) if a.request else None,
            )
        except ValueError:
            if a.mode == "read":
                print(
                    encode(
                        {
                            "error": "scoped_address_required_or_unavailable",
                            "example": {
                                "address": {
                                    "schema_version": "af.ref.2",
                                    "space_id": "UUID",
                                    "project_id": "UUID",
                                    "lot": "L",
                                    "document": "SHA256",
                                    "expected_text": "SHA256",
                                    "revision": "SHA256",
                                    "ref": "SHA256",
                                },
                                "start": 0,
                                "end": 1,
                            },
                        }
                    )
                )
                raise SystemExit(2) from None
            raise
    except sqlite3.Error:
        raise ValueError("invalid_store") from None
    except Changed as e:
        # Limit the report to authorized keys still present in the current input.
        print(encode({"error": "export_changed", **e.diff}))
        raise SystemExit(3) from None


if __name__ == "__main__":
    run(main)
