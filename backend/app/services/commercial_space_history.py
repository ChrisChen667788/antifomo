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
from sqlalchemy import select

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
    OrganizationProfile,
    OrganizationProfileRevision,
)
from app.services import commercial_reference_inventory as inventory
from app.services import commercial_reference_preview as marking
from app.services import commercial_work_record as records
from app.services.commercial_identity import require_role
from app.services.commercial_runtime import digest

KIND = "v3_history_page"
# Disk format v1 accepts the original page capacity even if a worker uses
# smaller batches when resuming a migration.
PAGE_CAPACITY = 80
LIMIT = PAGE_CAPACITY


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
            if (
                model is SignalAttachmentRevision
                and sha256(row["content"]).hexdigest() != row["sha256"]
            ):
                marking.conflict()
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


def _chain(rows, *, optional=False):
    """Rows ordered by parent (including attachment URL) and increasing revision."""
    last, seq, expected = None, 0, None
    for key, head, number in rows:
        if last != key:
            if expected is not None and seq != expected:
                marking.conflict()
            last, seq, expected = key, 0, head
        if number is None and optional and head in (None, 0):
            continue
        if number != seq + 1 or head != expected:
            marking.conflict()
        seq += 1
    if expected is not None and seq != expected:
        marking.conflict()


def validate_sequence(db, sid):
    """Check physical history before hashing it, including empty parent joins."""

    def stream(query):
        return db.execute(query.execution_options(yield_per=500))

    for parent, key, head, child, fk in (
        (Record, Record.id, Record.revision, Revision, Revision.record_id),
        (
            SourceRegistration,
            SourceRegistration.id,
            SourceRegistration.revision,
            SourceConfigRevision,
            SourceConfigRevision.source_id,
        ),
        (
            CommercialDraft,
            CommercialDraft.id,
            CommercialDraft.revision,
            CommercialDraftRevision,
            CommercialDraftRevision.draft_id,
        ),
        (
            OrganizationProfile,
            OrganizationProfile.space_id,
            OrganizationProfile.revision,
            OrganizationProfileRevision,
            OrganizationProfileRevision.space_id,
        ),
    ):
        q = (
            select(key, head, child.revision)
            .select_from(parent)
            .outerjoin(child, key == fk)
            .where(parent.space_id == sid)
        )
        _chain(stream(q.order_by(key, child.revision)))
    if db.scalar(
        select(OrganizationProfileRevision.id)
        .where(
            OrganizationProfileRevision.space_id == sid,
            ~select(OrganizationProfile.space_id)
            .where(OrganizationProfile.space_id == sid)
            .exists(),
        )
        .limit(1)
    ):
        marking.conflict()
    sig, rev = IntelligenceSignal, IntelligenceSignalRevision
    q = (
        select(
            sig.id, sig.version, rev.version, sig.current_revision_id, rev.revision_id
        )
        .outerjoin(rev, sig.id == rev.signal_id)
        .where(sig.space_id == sid)
        .order_by(sig.id, rev.version)
    )

    def signals():
        for key, head, n, target, actual in stream(q):
            if (head == 0 and target is not None) or (head == n and target != actual):
                marking.conflict()
            yield key, head, n

    _chain(signals(), optional=True)
    att = SignalAttachmentRevision
    attachments = (
        select(att.signal_id, att.url_key, att.version)
        .join(sig, att.signal_id == sig.id)
        .where(sig.space_id == sid)
        .order_by(att.signal_id, att.url_key, att.version)
    )
    _chain(((key, url), None, n) for key, url, n in stream(attachments))
    book = PlaybookRevision
    books = (
        select(book.opportunity_id, book.revision)
        .join(Opportunity, book.opportunity_id == Opportunity.id)
        .where(Opportunity.space_id == sid)
        .order_by(book.opportunity_id, book.revision)
    )
    _chain((key, None, n) for key, n in stream(books))


def existing(db, sid):
    found = {}
    query = (
        # Inspect every revision, including any hidden past the recorded head.
        select(
            Record.object_key,
            Record.opportunity_id,
            Record.revision,
            Revision.revision,
            Revision.data,
        )
        .outerjoin(Revision, Record.id == Revision.record_id)
        .where(Record.space_id == sid, Record.kind == KIND)
    )
    for key, project, head, rev, data in db.execute(query):
        if (
            project is not None
            or head != 1
            or rev != 1
            or not isinstance(data, dict)
            or data.get("space") != str(sid)
            or set(data) != {"space", "links"}
            or not isinstance(data.get("links"), dict)
            or not 1 <= len(data["links"]) <= PAGE_CAPACITY
            or key != digest(data)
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
        elif len(pending) < min(LIMIT, PAGE_CAPACITY):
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
