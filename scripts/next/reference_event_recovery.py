"""Replay exactly one existing bound review into a fresh offline rehearsal copy."""

import json
import re
import sqlite3
from contextlib import closing
from pathlib import Path
from uuid import UUID

from rehearse_reference_restore import TABLES, backup, reconcile, require


def _hex(value):
    return isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value)


def _check_review(db, previous, event, record):
    """Constrain the change to the bound review, without executing it again."""
    prior = json.loads(previous["data"])
    amended = json.loads(event["data"])
    binding = amended.get("last_bound_review") or {}
    refs = binding.get("reference_ids", [])
    require(
        previous["revision"] + 1 == event["revision"] == binding.get("revision")
        and _hex(event["request_digest"])
        and event["request_key"]
        and event["created_at"]
        and _hex(binding.get("inventory_id"))
        and isinstance(refs, list)
        and 2 <= len(refs) <= 80
        and all(map(_hex, refs))
        and len(set(refs)) == len(refs),
        "invalid_event_binding",
    )
    for ref in refs:
        match = db.execute(
            "SELECT id FROM commercial_reference_mappings "
            "WHERE id=? AND project_id=? AND space_id=?",
            (ref, record["opportunity_id"], record["space_id"]),
        ).fetchone()
        require(match, "reference_not_in_snapshot")
    key = binding["target"]
    outgoing = [c for c in prior["criteria"] if c["id"] == key]
    incoming = [c for c in amended["criteria"] if c["id"] == key]
    require(len(incoming) == len(outgoing) == 1, "ambiguous_review_target")
    review = incoming[0].get("review") or {}
    require(
        review.get("decision") == "accept"
        and review.get("at")
        and UUID(review["by"]) == UUID(event["actor_id"])
        and review["by"] != outgoing[0]["assessment"]["by"]
        and record["object_key"] == prior["bid_id"],
        "unexpected_review",
    )
    # Model a permissible JSON delta for comparison only. Replay the exact
    # stored revision below, never a re-serialized or regenerated payload.
    outgoing[0].update(edition=outgoing[0]["edition"] + 1, review=review)
    prior.update(last_bound_review=binding, active=None)
    require(prior == amended, "unrelated_review_changes")


def _replay(db, after):
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    db.execute("ATTACH DATABASE ? AS newer", (after.as_uri() + "?mode=ro",))
    db.execute("BEGIN")
    # A single new immutable revision and one matching parent increment.
    # No deletion, replacement, other parent change or mapping mutation.
    for name, add, remove in zip(TABLES, (1, 1, 0), (1, 0, 0), strict=True):
        gained = db.execute(
            f"SELECT * FROM newer.{name} EXCEPT SELECT * FROM main.{name} LIMIT 2"
        ).fetchall()
        lost = db.execute(
            f"SELECT * FROM main.{name} EXCEPT SELECT * FROM newer.{name} LIMIT 2"
        ).fetchall()
        require(len(gained) == add and len(lost) == remove, "unexpected_revision_delta")
        if name == TABLES[0]:
            head, old = dict(gained[0]), dict(lost[0])
        elif name == TABLES[1]:
            event = gained[0]

    require(
        old["kind"] == "r12_bid_book"
        and head == {**old, "revision": old["revision"] + 1}
        and event["record_id"] == old["id"]
        and event["revision"] == head["revision"],
        "unexpected_record",
    )
    previous = db.execute(
        "SELECT * FROM main.commercial_work_record_revisions WHERE record_id=? AND revision=?",
        (old["id"], old["revision"]),
    ).fetchone()
    require(previous, "missing_parent_revision")
    _check_review(db, previous, event, old)
    updated = db.execute(
        "UPDATE main.commercial_work_records SET revision=? WHERE id=? AND revision=?",
        (head["revision"], old["id"], old["revision"]),
    )
    require(updated.rowcount == 1, "stale_parent")
    inserted = db.execute(
        "INSERT INTO main.commercial_work_record_revisions "
        "SELECT * FROM newer.commercial_work_record_revisions WHERE id=?",
        (event["id"],),
    )
    require(inserted.rowcount == 1, "event_not_replayed")
    db.commit()


def recover(directory, before, after, expected_before, expected_after) -> Path:
    """No CLI or path defaults. All files belong to the caller's isolated directory."""
    directory = directory.resolve(strict=True)
    for path in (before, after):
        require(
            path.parent.resolve(strict=True) == directory
            and path.is_file()
            and not path.is_symlink()
            and path.stat().st_nlink == 1,
            "invalid_snapshot_path",
        )
    require(not before.samefile(after), "identical_snapshots")
    before, after = before.resolve(), after.resolve()
    require(expected_before["schema"] == expected_after["schema"], "schema_changed")
    reconcile(before, expected_before)
    reconcile(after, expected_after)
    target = directory / "recovered-review.sqlite"
    # backup uses exclusive creation. Never delete or replace an existing path.
    backup(before, target)
    try:
        reconcile(target, expected_before)
        with closing(sqlite3.connect(target, uri=True)) as db:
            _replay(db, after)
        reconcile(target, expected_after)
        reconcile(before, expected_before)
        reconcile(after, expected_after)
        return target
    except Exception:
        target.unlink(missing_ok=True)
        raise
