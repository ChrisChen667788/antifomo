"""Project cutover. A restored, read-only SQLite copy must match live sources and history."""

import sqlite3
from pathlib import Path
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import create_engine, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.commercial_reference import CommercialReference as Mapping
from app.models.commercial_work_record import WorkRecord, WorkRecordRevision
from app.services import commercial_reference_inventory as inventory
from app.services import commercial_reference_preview as marking
from app.services import commercial_work_record as records
from app.services.commercial_runtime import digest

KIND = "project_reference_control"


def deny(code):
    raise HTTPException(409, {"code": code})


def current(db, sid, oid):
    row = db.execute(
        select(WorkRecord.revision, WorkRecordRevision.data)
        .outerjoin(
            WorkRecordRevision,
            (WorkRecord.id == WorkRecordRevision.record_id)
            & (WorkRecord.revision == WorkRecordRevision.revision),
        )
        .where(
            WorkRecord.space_id == sid,
            WorkRecord.kind == KIND,
            WorkRecord.opportunity_id == oid,
            WorkRecord.object_key == str(oid),
        )
    ).one_or_none()
    if row is None:
        return 0, "legacy"
    if not row.data or row.data.get("mode") not in ("legacy", "bound", "frozen"):
        deny("reference_control_inconsistent")
    return row.revision, row.data["mode"]


def snapshot(db, actor, sid, oid):
    plans = {"bid": marking._project(db, actor, sid, oid)[0]}
    for source in ("notice", "formal"):
        plans[source] = inventory._state(db, actor, sid, oid, source)[0]
    if len({(p["basis"], p["revision"]) for p in plans.values()}) != 1:
        marking.conflict()
    counts = {
        key: {k: p[k] for k in ("eligible", "mapped", "blocked")}
        for key, p in plans.items()
    }
    history = []
    for obj, event in db.execute(
        select(WorkRecord, WorkRecordRevision)
        .join(WorkRecordRevision, WorkRecord.id == WorkRecordRevision.record_id)
        .where(WorkRecord.space_id == sid, WorkRecord.opportunity_id == oid)
        .order_by(WorkRecord.id, WorkRecordRevision.revision)
    ):
        history.append(
            digest(
                [
                    str(obj.id),
                    obj.kind,
                    obj.object_key,
                    obj.revision,
                    str(event.id),
                    event.revision,
                    str(event.actor_id),
                    event.request_key,
                    event.request_digest,
                    event.data,
                ]
            )
        )
    mappings = [
        digest(
            [
                m.id,
                m.legacy_key,
                m.basis,
                m.document_digest,
                m.text_digest,
                m.locator_digest,
                m.batch_id,
                m.revision,
                str(m.actor_id),
            ]
        )
        for m in db.scalars(
            select(Mapping)
            .where(Mapping.project_id == oid, Mapping.space_id == sid)
            .order_by(Mapping.id)
        )
    ]
    return counts, digest(
        [
            str(sid),
            str(oid),
            history,
            mappings,
            {k: p["plan_id"] for k, p in plans.items()},
        ]
    )


def backup_matches(db, actor, sid, oid, seal):
    folder = get_settings().commercial_reference_backup_dir
    live = db.get_bind().url
    if (
        not folder
        or live.get_backend_name() != "sqlite"
        or not Path(folder).is_absolute()
    ):
        return False
    path = Path(folder) / f"{oid}.sqlite"
    try:
        if (
            path.is_symlink()
            or not path.is_file()
            or any(
                Path(str(path) + suffix).exists()
                for suffix in ("-wal", "-journal", "-shm")
            )
        ):
            return False
        main = db.connection().exec_driver_sql("PRAGMA database_list").first()[2]
        if main and path.samefile(main):
            return False
        url = path.resolve(strict=True).as_uri() + "?mode=ro&immutable=1"
        engine = create_engine(
            "sqlite://", creator=lambda: sqlite3.connect(url, uri=True)
        )
        try:
            with Session(engine, autoflush=False) as restored:
                if restored.connection().exec_driver_sql(
                    "PRAGMA quick_check"
                ).all() != [("ok",)]:
                    return False
                return (
                    marking._scope(restored, actor, oid) == sid
                    and snapshot(restored, actor, sid, oid)[1] == seal
                )
        finally:
            engine.dispose()
    except (
        OSError,
        sqlite3.Error,
        SQLAlchemyError,
        HTTPException,
        ValueError,
        KeyError,
        TypeError,
    ):
        return False


def status(db, actor, oid, *, recovering=False):
    sid = marking._scope(db, actor, oid)
    revision, mode = current(db, sid, oid)
    if (
        not recovering
        and not get_settings().commercial_reference_rehearsal
        and mode == "legacy"
    ):
        raise HTTPException(404, {"code": "reference_preview_disabled"})
    result = {
        "revision": revision,
        "mode": mode,
        "sources": {},
        "ready": False,
        "backup_verified": False,
    }
    if mode == "frozen" and get_settings().commercial_reference_rehearsal:
        try:
            counts, seal = snapshot(db, actor, sid, oid)
        except HTTPException as exc:
            if exc.status_code not in (403, 404, 409):
                raise
            return result
        result["sources"] = counts
        result["backup_verified"] = backup_matches(db, actor, sid, oid, seal)
        result["ready"] = (
            result["backup_verified"]
            and counts["formal"]["mapped"] > 0
            and all(
                c["mapped"] == c["eligible"] and not c["blocked"]
                for c in counts.values()
            )
        )
    return result


def switch(db, actor, oid, cmd):
    sid = marking._scope(db, actor, oid, True)
    _, mode = current(db, sid, oid)

    def apply(_, old):
        if cmd.action == "freeze" and mode in ("bound", "legacy"):
            if mode == "legacy" and not get_settings().commercial_reference_rehearsal:
                deny("reference_preview_disabled")
            return {"mode": "frozen", "previous": mode}
        if mode == "frozen" and cmd.action == "rollback":
            return {"mode": "legacy", "previous": old["previous"]}
        if (
            mode == "frozen"
            and cmd.action == "activate"
            and get_settings().commercial_reference_rehearsal
        ):
            if not ready:
                deny("reference_cutover_not_ready")
            return {"mode": "bound", "seal": seal, "previous": old["previous"]}
        deny("reference_transition_invalid")

    ready = False
    if (
        cmd.action == "activate"
        and mode == "frozen"
        and get_settings().commercial_reference_rehearsal
    ):
        counts, seal = snapshot(db, actor, sid, oid)
        ready = (
            counts["formal"]["mapped"] > 0
            and all(
                c["mapped"] == c["eligible"] and not c["blocked"]
                for c in counts.values()
            )
            and backup_matches(db, actor, sid, oid, seal)
        )
    records.write(
        db,
        actor,
        space_id=sid,
        opportunity_id=oid,
        kind=KIND,
        object_key=str(oid),
        command=cmd,
        expected=cmd.expected_revision,
        role="owner",
        create_data=apply,
    )
    return status(db, actor, oid, recovering=True)


def options(db, actor, oid, bid_id, targets, revision):
    from app.services import commercial_business as business
    from app.services import commercial_formal_candidates as formal
    from app.services import commercial_r12_bid as book

    opp = business._opportunity(db, actor, oid, "editor")
    sid = opp.space_id
    epoch, mode = current(db, sid, oid)
    if mode != "bound" or len(set(targets)) != len(targets) or not targets:
        deny("reference_transition_invalid")
    if revision is not None and book.stored(db, actor, opp, bid_id)[0] != revision:
        deny("bid_revision_changed")
    board = inventory.read(db, actor, oid)
    if board["closed"]:
        deny("reference_source_unavailable")
    from app.services.commercial_reference_ledger import ensure_live, state

    ledger = state(db, actor, sid, oid)[1]
    ids = []
    for target in targets:
        raw = formal.collect(db, actor, oid, criterion_scope=(bid_id, target))
        if not any(r["source_kind"] == "formal_clause" for r in raw):
            deny("reference_source_unavailable")
        for row in inventory._normalize("formal", raw):
            if row["reason"]:
                deny("reference_source_unavailable")
            value = {
                "space_id": sid,
                "project_id": oid,
                "basis": board["basis"],
                "legacy_key": row["legacy_key"],
                **{k: row[k] for k in inventory.FIELDS},
            }
            ref = digest(["inventory-ref-v1", {k: str(v) for k, v in value.items()}])
            item = db.get(Mapping, ref, populate_existing=True)
            if not item or any(getattr(item, k) != v for k, v in value.items()):
                deny("reference_mapping_required")
            ensure_live(ledger, [item.document_digest])
            ids.append(ref)
    return {"epoch": epoch, "reference_ids": sorted(ids)}


def guard(db, actor, opp, bid_id, cmd):
    epoch, mode = current(db, opp.space_id, opp.id)
    if mode == "frozen":
        deny("reference_writes_frozen")
    bound = hasattr(cmd, "reference_ids")
    accept = cmd.action in ("review", "review_many") and cmd.decision == "accept"
    if bound and (not accept or mode != "bound" or cmd.epoch != epoch):
        deny("reference_transition_invalid")
    if mode == "bound" and accept and not bound:
        deny("reference_ids_required")
    if cmd.action == "sign":
        check_release(db, actor, opp, bid_id)
    if not bound:
        return None
    targets = cmd.targets if cmd.action == "review_many" else [cmd.target]
    selection = options(db, actor, opp.id, bid_id, targets, None)
    if selection["reference_ids"] != sorted(cmd.reference_ids):
        deny("reference_selection_changed")
    return {
        **selection,
        "targets": [str(t) for t in targets],
        "actor_id": str(actor.user_id),
    }


def check_release(db, actor, opp, bid_id):
    from app.services import commercial_formal_candidates as formal
    from app.services import commercial_r12_bid as book
    from app.services.commercial_reference_ledger import ensure_live, state
    from app.services.commercial_response_collaboration import live_sources

    _, data = book.stored(db, actor, opp, bid_id)
    if data.get("collab"):
        live_sources(book.load_sources(db, actor, opp, bid_id), data)
    _, mode = current(db, opp.space_id, opp.id)
    ledger = state(db, actor, opp.space_id, opp.id)[1]
    if not ledger.get("events") and mode != "bound":
        return
    rows = formal.collect(db, actor, opp.id, reading=True)
    relevant = [row for row in rows if row.get("package") == str(bid_id)]
    ensure_live(ledger, [r["document_digest"] for r in relevant])
    if mode == "bound":
        from app.services import commercial_r12_bid as book

        view = book.read(db, actor, opp.id, bid_id,check_references=False)
        targets = [UUID(c["id"]) for c in view["criteria"] if c["status"] != "retired"]
        if targets:
            options(db, actor, opp.id, bid_id, targets, None)
