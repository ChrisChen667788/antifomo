"""Project-local shadow mapping. V2 remains authoritative for every business operation."""

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.core.config import get_settings
from app.models.commercial_reference import CommercialReference as Mapping
from app.services import commercial_bidroom as bids
from app.services.commercial_identity import require_role
from app.services.commercial_list_scope import project_list
from app.services.commercial_r7_sales import require_open_space
from app.services.commercial_runtime import digest

LIMIT = 80


def conflict():
    raise HTTPException(409, {"code": "reference_plan_changed"})


def _scope(db, actor, oid, writing=False):
    with project_list(db, actor, oid) as ctx:
        sid = ctx.opp.space_id
        require_role(db, sid, actor, "owner")
        if writing:
            require_open_space(db, sid)
        return sid


def _values(sid, oid, basis, item):
    value = {
        "space_id": sid,
        "project_id": oid,
        "basis": basis,
        "legacy_key": item["legacy_key"],
        "document_digest": item["document_digest"],
        "text_digest": item["text_digest"],
        "locator_digest": digest(
            [item["book_id"], item["lot"], item["line"], item["location"]]
        ),
    }
    return {
        "id": digest(["reference-v1", {k: str(v) for k, v in value.items()}]),
        **value,
    }


def _project(db, actor, sid, oid):
    from app.services.commercial_reference_ledger import live_candidates
    board = bids.read(db, actor, oid)
    basis = board["basis"]
    source = sorted(
        live_candidates(db, actor, sid, oid, board), key=lambda c: (c["book_id"], c["line"], c["legacy_key"])
    )
    # Never list mappings on their own. Old references must vanish with old source access.
    existing = {}
    for offset in range(0, len(source), 200):
        visible = [
            c["legacy_key"] for c in source[offset : offset + 200] if not c["reason"]
        ]
        if not visible:
            continue
        query = select(Mapping).where(
            Mapping.project_id == oid,
            Mapping.space_id == sid,
            Mapping.basis == basis,
            Mapping.legacy_key.in_(visible),
        )
        existing.update(
            {
                r.legacy_key: r
                for r in db.scalars(query.execution_options(populate_existing=True))
            }
        )
    pending, entries = [], []
    blocked = mapped = 0
    prior = set()
    for item in source:
        row = {k: item[k] for k in ("book_id", "lot", "line", "location", "reason")}
        row["reference_id"] = None
        entries.append(row)
        if row["reason"]:
            blocked += 1
            continue
        data = _values(sid, oid, basis, item)
        previous = existing.get(item["legacy_key"])
        if previous is None:
            pending.append(data)
        elif any(getattr(previous, k) != v for k, v in data.items()):
            blocked += 1
            row["reason"] = "conflict_document"
        else:
            mapped += 1
            row["reference_id"] = previous.id
            if (
                previous.actor_id == actor.user_id
                and previous.revision == board["revision"]
            ):
                prior.add(previous.batch_id)
    snapshot = digest(
        [
            "shadow-v1",
            str(sid),
            str(oid),
            str(actor.user_id),
            basis,
            board["revision"],
            source,
        ]
    )
    batch = pending[:LIMIT]
    result = {
        "revision": board["revision"],
        "basis": basis,
        "plan_id": digest([snapshot, [r["id"] for r in batch]]),
        "mapped": mapped,
        "eligible": len(entries) - blocked,
        "blocked": blocked,
        "entries": entries,
    }
    return result, batch, prior, snapshot


def preview(db, actor, oid, cmd=None):
    if not get_settings().commercial_reference_rehearsal:
        raise HTTPException(404, {"code": "reference_preview_disabled"})
    sid = _scope(db, actor, oid, cmd is not None)
    result, batch, prior, snapshot = _project(db, actor, sid, oid)
    if cmd is None:
        _scope(db, actor, oid)
        return result
    if cmd.expected_revision != result["revision"]:
        conflict()
    if cmd.plan_id != result["plan_id"]:
        # A retry of a committed batch must never advance to the next page.
        if cmd.plan_id in prior:
            _scope(db, actor, oid)
            return result
        conflict()
    if not batch:
        return result
    try:
        for values in batch:
            db.add(
                Mapping(
                    **values,
                    batch_id=cmd.plan_id,
                    actor_id=actor.user_id,
                    revision=cmd.expected_revision,
                )
            )
        db.flush()
        after, _, _, current = _project(db, actor, sid, oid)
        if current != snapshot or after["mapped"] != result["mapped"] + len(batch):
            conflict()
        _scope(db, actor, oid)
        db.commit()
        return after
    except IntegrityError:
        db.rollback()
        conflict()
    except Exception:
        db.rollback()
        raise
