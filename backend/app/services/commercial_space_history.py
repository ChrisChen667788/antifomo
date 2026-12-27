"""Whole-space, restartable V3 shadow migration. Never conveys a right to read a source.

Seven commercial revision families are bound by content and immutable primary key.
The live bid/notice/formal mappings remain subject to their existing per-source guards.
Each apply handles at most one page. Clients must re-plan after interrupts.
"""

import json
from collections import Counter
from hashlib import sha256
from types import SimpleNamespace

from fastapi import HTTPException
from sqlalchemy import and_, select

from app.models.commercial_business import CommercialOpportunity as Opportunity
from app.models.commercial_intelligence import (
    IntelligenceSignal,
    IntelligenceSignalRevision,
    SourceConfigRevision,
    SourceRegistration,
)
from app.models.commercial_playbook import PlaybookRevision
from app.models.commercial_signal_evidence import SignalAttachmentRevision
from app.models.commercial_work_record import (
    WorkRecord as Record,
)
from app.models.commercial_work_record import (
    WorkRecordRevision as Revision,
)
from app.models.commercial_workspace import (
    CommercialDraft,
    CommercialDraftRevision,
    OrganizationProfileRevision,
)
from app.services import commercial_reference_inventory as inventory
from app.services import commercial_reference_preview as marking
from app.services import commercial_work_record as records
from app.services.commercial_identity import require_role
from app.services.commercial_runtime import digest

KIND = "v3_history_page"
LIMIT = 80


def hashes(db, sid):
    sources = [
        (OrganizationProfileRevision, None, None),
        (SourceConfigRevision, SourceRegistration, "source_id"),
        (IntelligenceSignalRevision, IntelligenceSignal, "signal_id"),
        (SignalAttachmentRevision, IntelligenceSignal, "signal_id"),
        (PlaybookRevision, Opportunity, "opportunity_id"),
        (CommercialDraftRevision, CommercialDraft, "draft_id"),
        (Revision, Record, "record_id"),
    ]
    for model, parent, field in sources:
        query = select(model.__table__)
        if parent is not None:
            query = query.join(parent, getattr(model, field) == parent.id).where(
                parent.space_id == sid
            )
        else:
            query = query.where(model.space_id == sid)
        if parent == Record:
            query = query.add_columns(
                Record.kind, Record.object_key, Record.opportunity_id
            ).where(Record.kind != KIND)
        for row in db.execute(
            query.order_by(model.id).execution_options(yield_per=32)
        ).mappings():
            origin = model.__tablename__
            payload = json.dumps(
                dict(row),
                sort_keys=True,
                ensure_ascii=False,
                default=str,
                allow_nan=False,
                separators=(",", ":"),
            )
            identity = digest(["history-v1", str(sid), origin, str(row["id"])])
            yield origin, identity, sha256(payload.encode()).hexdigest()


def validate_sequence(db, sid):
    query = (
        select(Record.id, Record.revision, Revision.revision)
        .outerjoin(Revision, Record.id == Revision.record_id)
        .where(Record.space_id == sid, Record.kind != KIND)
        .order_by(Record.id, Revision.revision)
    )
    last = None
    seq = limit = 0
    for rid, head, n in db.execute(query.execution_options(yield_per=500)):
        if rid != last:
            if seq != limit:
                marking.conflict()
            seq, limit, last = 0, head, rid
        seq += 1
        if n != seq:
            marking.conflict()
    if seq != limit:
        marking.conflict()


def existing(db, sid):
    found = {}
    query = (
        select(Record.object_key, Record.revision, Revision.data)
        .outerjoin(
            Revision,
            and_(Record.id == Revision.record_id, Record.revision == Revision.revision),
        )
        .where(Record.space_id == sid, Record.kind == KIND)
    )
    for key, rev, data in db.execute(query):
        if (
            rev != 1
            or not isinstance(data, dict)
            or key != digest(data)
            or not isinstance(data.get("links"), dict)
        ):
            marking.conflict()
        for identity, seal in data["links"].items():
            if identity in found:
                marking.conflict()
            found[identity] = seal
    return found


def inspect(db, actor, sid):
    if not marking.get_settings().commercial_reference_rehearsal:
        raise HTTPException(404)
    require_role(db, sid, actor, "owner")
    validate_sequence(db, sid)
    projects = list(
        db.scalars(
            select(Opportunity.id)
            .where(Opportunity.space_id == sid)
            .order_by(Opportunity.id)
        )
    )
    known = existing(db, sid)
    verified = len(known)
    pending = {}
    totals = Counter()
    fingerprint = sha256()
    for origin, identity, seal in hashes(db, sid):
        totals[origin] += 1
        fingerprint.update((identity + seal).encode())
        if identity in known:
            if known.pop(identity) != seal:
                marking.conflict()
        elif len(pending) < LIMIT:
            pending[identity] = seal
    if known:
        marking.conflict()
    plans = []
    next_batch = None
    blocked = mapped = missing = 0
    for oid in projects:
        for source in ("bid", "notice", "formal"):
            try:
                result = (
                    marking.preview(db, actor, oid)
                    if source == "bid"
                    else inventory.inventory(db, actor, oid, source)
                )
            except HTTPException as exc:
                if exc.status_code not in (403, 404, 409):
                    raise
                blocked += 1
                plans.append([str(oid), source, "blocked", exc.status_code])
                continue
            plans.append(
                [
                    str(oid),
                    source,
                    result["plan_id"],
                    result["revision"],
                    result["mapped"],
                    result["blocked"],
                ]
            )
            mapped += result["mapped"]
            blocked += result["blocked"]
            delta = result["eligible"] - result["mapped"]
            missing += delta
            if delta and next_batch is None:
                next_batch = (
                    oid,
                    source,
                    SimpleNamespace(
                        plan_id=result["plan_id"], expected_revision=result["revision"]
                    ),
                )
    seal = digest(
        [
            str(sid),
            str(actor.user_id),
            fingerprint.hexdigest(),
            plans,
            verified,
            pending,
        ]
    )
    require_role(db, sid, actor, "owner")
    return (
        {
            "plan_id": seal,
            "projects": len(projects),
            "families": dict(totals),
            "history": sum(totals.values()),
            "verified": verified,
            "live_mapped": mapped,
            "live_pending": missing,
            "blocked": blocked,
            "state": "pending"
            if pending or next_batch
            else "blocked"
            if blocked
            else "verified",
        },
        pending,
        next_batch,
    )


def advance(db, actor, sid, cmd=None):
    if cmd is not None:
        # One transaction-scoped lock per space, released even on lost connections.
        require_role(db, sid, actor, "owner")
        if db.get_bind().dialect.name == "postgresql":
            from sqlalchemy import text

            db.execute(
                text("SELECT pg_advisory_xact_lock(:key)"),
                {"key": sid.int & ((1 << 63) - 1)},
            )
        elif db.get_bind().dialect.name == "sqlite":
            from sqlalchemy import text

            if not db.connection().connection.driver_connection.in_transaction:
                db.execute(text("BEGIN IMMEDIATE"))
    result, pending, live = inspect(db, actor, sid)
    if cmd is None:
        return result
    if result["plan_id"] != cmd.plan_id:
        marking.conflict()
    marking.require_open_space(db, sid)
    if pending:
        data = {"space": str(sid), "links": pending}
        records.write(
            db,
            actor,
            space_id=sid,
            opportunity_id=None,
            kind=KIND,
            object_key=digest(data),
            command=cmd,
            expected=0,
            create_data=lambda *_: data,
            role="owner",
        )
    elif live:
        oid, source, batch = live
        if source == "bid":
            marking.preview(db, actor, oid, batch)
        else:
            inventory.inventory(db, actor, oid, source, batch)
    else:
        return result
    return inspect(db, actor, sid)[0]
