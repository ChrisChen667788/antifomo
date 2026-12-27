"""Versioned writes used by opportunity activities. Each caller owns its input schema and access checks."""

from collections.abc import Callable
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import and_, select, update
from sqlalchemy.exc import IntegrityError

from app.models.commercial_work_record import WorkRecord, WorkRecordRevision as Revision
from app.services.commercial_identity import require_role
from app.services.commercial_runtime import digest


def new_object_key(opportunity_id, actor, request_key):
    return digest([str(opportunity_id), str(actor.user_id), request_key])


def output(record, version):
    return {
        "id": str(record.id),
        "space_id": str(record.space_id),
        "kind": record.kind,
        "opportunity_id": str(record.opportunity_id) if record.opportunity_id else None,
        "revision": version.revision,
        "actor_id": str(version.actor_id),
        "data": version.data,
        "created_at": version.created_at,
    }


def documents(db, actor, space_id, kind, opportunity_id=None, *, object_key=None):
    require_role(db, space_id, actor)
    query = (
        select(WorkRecord, Revision)
        .join(Revision, and_(Revision.record_id == WorkRecord.id, Revision.revision == WorkRecord.revision))
        .where(
            WorkRecord.space_id == space_id, WorkRecord.kind == kind, WorkRecord.opportunity_id == opportunity_id
        )
    )
    if object_key is not None:
        query = query.where(WorkRecord.object_key == object_key)
    return [
        output(record, version)
        for record, version in db.execute(query.order_by(Revision.created_at.desc(), WorkRecord.id))
    ]


def lookup(db, actor, space_id, kind, record_id, opportunity_id=None, version=None):
    require_role(db, space_id, actor)
    record = db.get(WorkRecord, record_id)
    if not record or (record.space_id, record.kind, record.opportunity_id) != (space_id, kind, opportunity_id):
        raise HTTPException(404, "Record not found in this project")
    state = db.scalar(
        select(Revision).where(Revision.record_id == record_id, Revision.revision == (version or record.revision))
    )
    if not state:
        raise HTTPException(404, "Revision not found")
    return record, state


def write(
    db,
    actor,
    *,
    space_id,
    opportunity_id,
    kind,
    object_key,
    command,
    expected,
    create_data: Callable,
    role="reviewer",
    skill_target=None,
):
    """Build the revision and its related writes within one transaction, replay a successful request."""
    require_role(db, space_id, actor, role)
    record_query = select(WorkRecord).where(
        WorkRecord.space_id == space_id,
        WorkRecord.kind == kind,
        WorkRecord.object_key == object_key,
        WorkRecord.opportunity_id == opportunity_id,
    )
    body = command.model_dump(mode="json")
    for key in ("brief", "skill_ref"):
        if body.get(key) is None:
            body.pop(key, None)
    if skill_target is not None and "skill_ref" in body:
        body["skill_target"] = str(skill_target)
    fingerprint = digest(body)

    def prior(record):
        if record is None:
            return None
        event = db.scalar(
            select(Revision).where(
                Revision.record_id == record.id,
                Revision.actor_id == actor.user_id,
                Revision.request_key == command.idempotency_key,
            )
        )
        if event and event.request_digest != fingerprint:
            raise HTTPException(409, "This key was used with different input")
        return output(record, event) if event else None

    try:
        record = db.scalar(record_query)
        replay = prior(record)
        if replay:
            return replay
        if (record.revision if record else 0) != expected:
            raise HTTPException(409, "The record changed. Reload before editing.")
        old = None
        if record:
            old = db.scalar(select(Revision).where(Revision.record_id == record.id, Revision.revision == expected))
            changed = db.execute(
                update(WorkRecord)
                .where(WorkRecord.id == record.id, WorkRecord.revision == expected)
                .values(revision=expected + 1)
            )
            if changed.rowcount != 1:
                # A simultaneous retry may have committed the same request while this update waited.
                db.rollback()
                replay = prior(db.scalar(record_query))
                if replay is not None:
                    return replay
                raise HTTPException(409, "Concurrent revision")
        else:
            record = WorkRecord(
                id=uuid4(),
                space_id=space_id,
                kind=kind,
                object_key=object_key,
                opportunity_id=opportunity_id,
                revision=1,
            )
            db.add(record)
            db.flush()
        data = create_data(record.id, dict(old.data) if old else {})
        event = Revision(
            record_id=record.id,
            revision=expected + 1,
            actor_id=actor.user_id,
            request_key=command.idempotency_key,
            request_digest=fingerprint,
            data=data,
        )
        db.add(event)
        if body.get("skill_ref") or kind == "r12_bid_book":
            from app.services.commercial_skill_use import register
            register(db, actor, record, command, data, expected + 1, fingerprint, skill_target)
        db.commit()
        return output(record, event)
    except IntegrityError:
        db.rollback()
        replay = prior(db.scalar(record_query))
        if replay:
            return replay
        raise HTTPException(409, "Concurrent save. Reload and retry.") from None
    except Exception:
        db.rollback()
        raise
