"""Business backup, out-of-band revocation, restore, and read-only archive controls.

Used only with disposable synthetic databases created by r15_handoff.py.
"""

from __future__ import annotations

import json
import shutil
import sqlite3
from base64 import b64decode
from contextlib import closing
from hashlib import sha256
from uuid import UUID
from zipfile import ZipFile


def digest(data):
    return sha256(data).hexdigest()


def stamp(obj):
    return digest(json.dumps(obj, sort_keys=True, separators=(",", ":")).encode())


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def reader(path):
    return closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True))


def copy_db(src, dest):
    with dest.open("xb"):
        pass
    with reader(src) as original, closing(sqlite3.connect(dest)) as copied:
        original.backup(copied)
        # Persist a standalone image. A read-only open on a WAL-mode copy would
        # create -wal/-shm sidecars outside the immutable attachment inventory.
        require(
            copied.execute("PRAGMA journal_mode=DELETE").fetchone() == ("delete",), "backup_not_portable"
        )


def revision(db):
    require(db.execute("PRAGMA integrity_check").fetchall() == [("ok",)], "database_integrity")
    require(not db.execute("PRAGMA foreign_key_check").fetchall(), "database_references")
    heads = db.execute("SELECT version_num FROM alembic_version").fetchall()
    require(len(heads) == 1, "ambiguous_schema")
    return heads[0][0]


def acl(db):
    return db.execute("""SELECT space_id,member_id,role FROM decision_space_memberships
                        ORDER BY space_id,member_id""").fetchall()


def verify_case(db, case):
    sid = UUID(case["space_id"]).hex
    oid = UUID(case["opportunity_id"]).hex
    require(
        db.execute(
            "SELECT count(*) FROM commercial_opportunities WHERE id=? AND space_id=?", (oid, sid)
        ).fetchone()
        == (1,),
        "missing_opportunity",
    )
    for record_id, text in db.execute(
        """
        SELECT w.id, v.data FROM commercial_work_records w JOIN commercial_work_record_revisions v
        ON w.id=v.record_id AND w.revision=v.revision
        WHERE w.space_id=? AND w.opportunity_id=? AND w.kind='bid_publication'""",
        (sid, oid),
    ):
        issued = json.loads(text)
        manifest = issued["manifest"]
        if record_id != UUID(case["receipt_id"]).hex:
            continue
        require(
            manifest["receipt_id"] == case["business_receipt_id"]
            and manifest["book_revision"] == case["issued_version"]
            and issued["stage"] == "issued"
            and issued["reviewed_by"] != issued["prepared_by"]
            and issued["docx_sha256"] == case["word_sha256"]
            and issued["pdf_sha256"] == case["pdf_sha256"] == digest(b64decode(issued["pdf"])),
            "signature_mismatch",
        )
        return {
            "bid_id": manifest["bid_id"],
            "receipt_id": manifest["receipt_id"],
            "template": manifest["template"],
            "template_revision": manifest["template_revision"],
            "book_revision": manifest["book_revision"],
            "business_sha256": manifest["business_sha256"],
            "manifest_sha256": issued["manifest_sha256"],
        }
    raise ValueError("missing_issued_document")


def pending_writes(db):
    # Never expose operation keys or provider IDs in the diagnostic.
    rows = db.execute(
        "SELECT * FROM commercial_memory_receipts "
        "WHERE status IN ('unknown','dispatching','pending','sending','in_flight') ORDER BY id"
    ).fetchall()
    count = db.execute("SELECT COUNT(*) FROM commercial_memory_receipts WHERE status='unknown'").fetchone()[0]
    return {"unknown": count, "unresolved": len(rows), "sha256": stamp(rows)}


def backup(live, files, case, folder, build, *, expect_unknown=False):
    # The source and credentials belong to this run. Never accept an application URL.
    folder.mkdir(mode=0o700)
    copy_db(live, folder / "business.sqlite")
    checks = {}
    for name, key in (("issued.docx", "word_sha256"), ("issued.pdf", "pdf_sha256")):
        body = (files / name).read_bytes()
        require(digest(body) == case[key], "file_signature")
        (folder / name).write_bytes(body)
        checks[name] = digest(body)
    with reader(folder / "business.sqlite") as db:
        require(revision(db) == build["schema_revision"], "backup_version")
        issue = verify_case(db, case)
        before = acl(db)
        if expect_unknown:
            pending = pending_writes(db)
            require(pending["unknown"] == 1, "missing_lost_ack")
    target = (UUID(case["space_id"]).hex, str(UUID(case["member_id"])))
    # Simulate a revocation arriving after the physical copy. Independently bind the
    # latest ACL to this database. A backup cannot grant itself permission to reopen.
    with closing(sqlite3.connect(live)) as db, db:
        require(
            db.execute(
                "DELETE FROM decision_space_memberships WHERE space_id=? AND member_id=?", target
            ).rowcount
            == 1,
            "revocation_missing",
        )
        current = acl(db)
        require([a for a in before if a[:2] != target] == current, "unexpected_acl_change")
    return {
        "kind": "writable-business",
        **({"pending_writes": pending} if expect_unknown else {}),
        "build_digest": build["build_digest"],
        "schema_revision": build["schema_revision"],
        "fixture_digest": build["fixture_digest"],
        "attachment_manifest": checks,
        "issued": issue,
        "database_sha256": digest((folder / "business.sqlite").read_bytes()),
        "prior_acl": stamp(before),
        "current_acl": stamp(current),
        "removed": target,
    }


def validate_files(folder, manifest, build):
    require(
        manifest.get("kind") == "writable-business" and (folder / "business.sqlite").is_file(),
        "writable_business_backup_required",
    )
    require(
        all(build[k] == manifest[k] for k in ("build_digest", "schema_revision", "fixture_digest")),
        "wrong_release",
    )
    checks = manifest["attachment_manifest"]
    require(set(checks) == {"issued.docx", "issued.pdf"}, "attachment_inventory")
    expected = {**checks, "business.sqlite": manifest["database_sha256"]}
    require({p.name for p in folder.iterdir()} == set(expected), "backup_inventory")
    for name, fingerprint in expected.items():
        path = folder / name
        require(
            path.is_file() and not path.is_symlink() and digest(path.read_bytes()) == fingerprint,
            "digest_mismatch:" + name,
        )


def recover(folder, target, meta, build, case, trusted):
    require(stamp(meta) == trusted, "untrusted_backup_manifest")
    validate_files(folder, meta, build)
    target.mkdir(mode=0o700)
    try:
        for filename in meta["attachment_manifest"]:
            shutil.copyfile(folder / filename, target / filename)
        # First verify the exact bytes copied into the private recovery directory.
        shutil.copyfile(folder / "business.sqlite", target / "business.sqlite")
        validate_files(target, meta, build)
        with closing(sqlite3.connect(target / "business.sqlite")) as db, db:
            require(revision(db) == build["schema_revision"], "restore_version")
            require(stamp(acl(db)) == meta["prior_acl"], "prior_acl_drift")
            require(verify_case(db, case) == meta["issued"], "issued_version_drift")
            require(
                db.execute(
                    "DELETE FROM decision_space_memberships WHERE space_id=? AND member_id=?",
                    meta["removed"],
                ).rowcount
                == 1,
                "revocation_missing",
            )
            require(stamp(acl(db)) == meta["current_acl"], "stale_acl")
            if "pending_writes" in meta:
                require(pending_writes(db) == meta["pending_writes"], "pending_outbox_drift")
        return {
            "attachment_manifest": meta["attachment_manifest"],
            "issued": meta["issued"],
            "acl_sha256": meta["current_acl"],
            "withdrawn_members": 1,
            "verified": True,
        }
    except BaseException:
        target.rename(target.with_suffix(".quarantine"))
        raise


def readonly_control(folder, case, build):
    import r5_workspace_archive as archive

    uid = case["member_id"]
    obj = case["opportunity_id"]
    body = archive.canonical({"id": obj, "label": "合成商机只读历史"})
    key = digest(body)
    data = {
        "format": archive.FORMAT,
        "space_id": case["space_id"],
        "members": {uid: {"role": "viewer"}},
        "objects": [
            {
                "key": f"opportunity/{obj}/1",
                "kind": "opportunity",
                "id": obj,
                "revision": 1,
                "views": {uid: key},
                "links": {uid: []},
            }
        ],
        "blobs": {key: len(body)},
        "counts": {"opportunity": 1},
    }
    data["digest"] = digest(archive.canonical(data))
    with ZipFile(folder / "archive.zip", "x") as z:
        z.writestr("manifest.json", archive.canonical(data))
        z.writestr("blobs/" + key, body)
    dest = folder / "read-only"
    archive.restore(folder / "archive.zip", dest)
    with closing(archive.open_reader(dest)) as db:
        require(len(archive.entries(db, uid)) == 1, "archive_member_view")
        try:
            db.execute("DELETE FROM objects")
        except sqlite3.OperationalError as exc:
            require("readonly" in str(exc), "archive_not_readonly")
        else:
            raise ValueError("archive_writable")
    try:
        validate_files(dest, data, build)
    except ValueError as exc:
        require(str(exc) == "writable_business_backup_required", "unexpected_archive_error")
        return {"readable": True, "write_blocked": True, "business_accepted": False, "reason": str(exc)}
    raise ValueError("archive_used_as_business_database")
