"""Explicit field receipts and independent, actor-scoped feedback. No text in history."""
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.models.commercial_memory_entities import (
    CommercialMemoryFeedback as Legacy,
    CommercialMemoryRecord as Card,
    CommercialSkillEvent as Event,
)
from app.models.commercial_work_record import WorkRecord
from app.schemas.commercial_memory import MemoryScope
from app.schemas.commercial_skill_use import Pin
from app.services.commercial_business import _opportunity
from app.services.commercial_identity import require_role
from app.services.commercial_memory_bridge import CommercialMemoryRuntime
from app.services.commercial_runtime import digest
from app.services.commercial_skill_view import skill_fields

FIELDS = {
    "meeting": "next_action", "r12_bid_book": "note",
    "delivery_project": "reason", "service_case": "note",
}


def pin_of(event):
    return Pin(memory_id=event.memory_id, card_revision=event.card_revision, content_digest=event.content_digest)


def current(db, actor, sid, oid, pin, *, lock=False):
    scope = MemoryScope(space_id=sid, project_id=oid, actor_id=actor.user_id)
    runtime = db.info.get("skill_runtime")
    if not isinstance(runtime, CommercialMemoryRuntime):
        return None
    service = runtime.service(scope)
    service._authorize(db, scope, actor)
    query = select(Card).where(
        Card.space_id == sid, Card.project_id == oid, Card.id == pin.memory_id,
        Card.revision == pin.card_revision, Card.content_digest == pin.content_digest,
        Card.kind == "procedure", Card.audience == "project",
    ).execution_options(populate_existing=True)
    card = db.scalar(query.with_for_update() if lock else query)
    if card and service._approved(db, scope, actor, card) and card.reviewer_user_id != card.owner_user_id:
        fields = skill_fields(card.kind, card.content)
        if fields:
            return fields["steps"], digest(card.source_refs)
    return None


def checked(db, actor, sid, oid, pin):
    result = current(db, actor, sid, oid, pin, lock=True)
    if not result:
        raise HTTPException(409, "经验已变更或无权使用，请复核同版原件")
    return result


def heads(events):
    return {e.stream: e for e in sorted(events, key=lambda e: e.position)}


def active_for(db, record_id):
    return heads(db.scalars(select(Event).where(Event.record_id == record_id))).values()


def register(db, actor, record, command, data, revision, fingerprint, subtarget):
    """Called after the mutation, before committing its revision. Never commit here."""
    kind = record.kind
    pin = getattr(command, "skill_ref", None)
    action = getattr(command, "action", None)
    if kind == "r12_bid_book" and action == "sign":
        live = {c["id"] for c in data["criteria"] if c.get("assessment")}
        for row in active_for(db, record.id):
            if row.details["target"] in live and row.kind != "remove":
                if row.kind == "review":
                    raise HTTPException(409, "请先复核本条款采用的经验")
                checked(db, actor, record.space_id, record.opportunity_id, pin_of(row))
        return
    manual_assessment = kind == "r12_bid_book" and action in {"assess", "remedy", "assign_gap"}
    if manual_assessment:
        subtarget = command.target
    elif kind == "delivery_project" and not subtarget and pin:
        raise HTTPException(422, "只有交接确认可登记移交理由")
    elif kind == "service_case" and pin:
        if action != "respond" or sum(e["action"] == "respond" for e in data["events"]) != 1:
            raise HTTPException(422, "仅可登记首次响应")
    if not pin and not manual_assessment:
        return
    field = FIELDS[kind]
    target = str(subtarget or record.id)
    stream = digest(["field", str(record.id), field, target])
    previous = db.scalar(select(Event).where(Event.stream == stream).order_by(Event.position.desc()).limit(1))
    # A later manual assessment cannot silently detach an unresolved link.
    if not pin:
        if not previous or previous.kind == "remove":
            return
        pin = pin_of(previous)
    steps, source_digest = checked(db, actor, record.space_id, record.opportunity_id, pin)
    task = data["assignment_id"] if kind == "meeting" else f"{kind}:{record.id}:{target}"
    value = command.reason if manual_assessment and action == "assign_gap" else getattr(command, field)
    row = Event(
        space_id=record.space_id, project_id=record.opportunity_id, actor_id=actor.user_id,
        **pin.model_dump(), task_ref=task, kind="adopt", stream=stream, record_id=record.id,
        position=previous.position + 1 if previous else 1, previous=previous.id if previous else None,
        request_digest=fingerprint,
        details={"target_kind": kind, "target": target, "field": field, "revision": revision,
                 "field_digest": digest(value), "edited": value.strip() != steps.strip(),
                 "source_digest": source_digest, "request_id": command.idempotency_key},
    )
    db.add(row)
    db.flush()


def packet(row):
    return dict(event_id=str(row.id), prev_event_id=str(row.previous) if row.previous else None,
                actor_id=str(row.actor_id), memory_id=str(row.memory_id), card_revision=row.card_revision,
                task_ref=row.task_ref, position=row.position, kind=row.kind, at=row.created_at,
                record_id=str(row.record_id) if row.record_id else None,
                **{k:v for k,v in row.details.items() if k != "request_id"})


def replay(db, event_id, fingerprint):
    prior = db.get(Event, event_id)
    if prior and prior.request_digest != fingerprint:
        raise HTTPException(409, "事件编号已用于其他操作")
    return packet(prior) if prior else None


def append(db, row):
    key, fingerprint = row.id, row.request_digest
    try:
        db.add(row)
        db.commit()
        return packet(row)
    except IntegrityError:
        db.rollback()
        prior = replay(db, key, fingerprint)
        if prior:
            return prior
        raise HTTPException(409, "已有更新，请查看最新记录") from None


def feedback(db, actor, scope, memory_id, payload):
    oid, sid = scope.project_id, scope.space_id
    if not oid or _opportunity(db, actor, oid).space_id != sid:
        raise HTTPException(404, "请选择本项目")
    pin = Pin(memory_id=memory_id, card_revision=payload.card_revision, content_digest=payload.content_digest)
    stream = digest(["vote", str(sid), str(oid), str(actor.user_id), payload.task_ref,
                     str(memory_id), pin.card_revision])
    fingerprint = digest([stream, payload.model_dump(mode="json")])
    done = replay(db, payload.event_id, fingerprint)
    if done:
        return done
    checked(db, actor, sid, oid, pin)
    # Recheck after waiting for a concurrent writer's lock.
    done = replay(db, payload.event_id, fingerprint)
    if done:
        return done
    previous = db.scalar(select(Event).where(Event.stream == stream).order_by(Event.position.desc()).limit(1))
    if (previous.id if previous else None) != payload.prev_event_id:
        done = replay(db, payload.event_id, fingerprint)
        if done:
            return done
        raise HTTPException(409, "评价已变化，先核对前序评价")
    if payload.reference_id:
        ref = db.get(Event, payload.reference_id)
        if not ref or (ref.space_id, ref.project_id, ref.actor_id, ref.task_ref, ref.kind, pin_of(ref)) != (
            sid, oid, actor.user_id, payload.task_ref, "adopt", pin,
        ):
            raise HTTPException(409, "字段回执与评价任务不一致")
    return append(db, Event(
        id=payload.event_id, space_id=sid, project_id=oid, **pin.model_dump(), actor_id=actor.user_id,
        task_ref=payload.task_ref, stream=stream, kind="vote", previous=payload.prev_event_id,
        position=previous.position+1 if previous else 1, request_digest=fingerprint,
        details=payload.model_dump(mode="json", include={"outcome", "reason", "reference_id", "handover_to", "stop_reason"}),
    ))


def disposition(db, actor, oid, payload):
    opp = _opportunity(db, actor, oid, "editor")
    prior = db.get(Event, payload.prev_event_id)
    if not prior or prior.project_id != oid or prior.space_id != opp.space_id or not prior.record_id:
        raise HTTPException(404, "无对应字段记录")
    fingerprint = digest([str(actor.user_id), str(oid), payload.model_dump(mode="json")])
    saved = replay(db, payload.event_id, fingerprint)
    if saved:
        return saved
    obj = db.scalar(select(WorkRecord).where(WorkRecord.id == prior.record_id).with_for_update())
    if obj.revision != payload.expected_revision or prior.kind == "remove":
        raise HTTPException(409, "目标已变化")
    pin = payload.skill_ref or pin_of(prior)
    details = {**prior.details, "revision": obj.revision}
    if payload.action in {"replace", "verify"}:
        steps, source = checked(db, actor, opp.space_id, oid, pin)
        details.update(edited=digest(steps) != details["field_digest"], source_digest=source)
    return append(db, Event(
        id=payload.event_id, **pin.model_dump(), space_id=opp.space_id, project_id=oid,
        actor_id=actor.user_id, task_ref=prior.task_ref, stream=prior.stream, kind=payload.action,
        previous=prior.id, position=prior.position+1, request_digest=fingerprint,
        record_id=obj.id, details=details,
    ))


def ledger(db, actor, oid):
    opp = _opportunity(db, actor, oid, "reviewer")
    sid = opp.space_id
    events = list(db.scalars(select(Event).where(Event.space_id == sid, Event.project_id == oid)
                             .order_by(Event.created_at, Event.position, Event.id)))
    latest = list(heads(events).values())
    votes = [packet(e) for e in latest if e.kind == "vote"]
    fields = [e for e in latest if e.record_id and e.kind != "remove"]
    revisions = dict(db.execute(select(WorkRecord.id, WorkRecord.revision)
                                .where(WorkRecord.id.in_({e.record_id for e in fields}))).all())
    valid = {}
    references = []
    for e in fields:
        key = (e.memory_id, e.card_revision, e.content_digest)
        if key not in valid:
            valid[key] = bool(current(db, actor, sid, oid, pin_of(e)))
        references.append(dict(**packet(e), needs_review=e.kind == "review" or not valid[key],
                               current_revision=revisions[e.record_id]))
    old = db.execute(select(Legacy).join(Card).where(
        Card.space_id == sid, Card.project_id == oid, Card.audience == "project",
        Legacy.actor_user_id == actor.user_id,
    )).scalars().all()
    groups = {}
    for item in old:
        groups.setdefault((item.memory_id, item.task_ref), set()).add(item.outcome)
    return {
        "funnel": funnel(db, actor, sid, oid, fields, votes),
        "viewer_id": str(actor.user_id), "references": references, "votes": votes, "history": [packet(e) for e in events],
        "legacy": [{"memory_id": str(key[0]), "card_revision": None, "task_ref": key[1],
                    "outcome": next(iter(values)) if len(values) == 1 else None, "ambiguous": len(values)>1}
                   for key, values in groups.items()],
        "counts": {"votes": len(votes), "adopted_tasks": len({e.task_ref for e in fields}),
                   "pending": sum(r["needs_review"] for r in references),
                   "handover": len({v["task_ref"] for v in votes if v["reason"] == "handover"})},
    }


def trace_lookup(db, actor, scope, task_ref, result):
    """Task-linked only on explicit request. Never store the user's search string."""
    from app.services import commercial_work_record as records
    from pydantic import BaseModel
    from uuid import uuid4
    if not scope.project_id or _opportunity(db, actor, scope.project_id, "reviewer").space_id != scope.space_id:
        raise HTTPException(404, "请选择当前商机")
    candidates = [[str(i.id), i.revision] for i in result.items if i.skill_fields and i.audience == "project"]

    class Lookup(BaseModel):
        idempotency_key: str
        task_ref: str

    cmd = Lookup(idempotency_key=str(uuid4()), task_ref=task_ref)
    return records.write(
        db, actor, space_id=scope.space_id, opportunity_id=scope.project_id, kind="skill_query",
        object_key=cmd.idempotency_key, command=cmd, expected=0,
        create_data=lambda *_: {"task_ref":task_ref, "candidates":candidates, "route":result.choice},
    )["id"]


def trace_read(db, actor, card, lookup_id):
    from app.services import commercial_work_record as records
    from pydantic import BaseModel

    _, query = records.lookup(db, actor, card.space_id, "skill_query", lookup_id, card.project_id)
    if query.actor_id != actor.user_id or [str(card.id),card.revision] not in query.data["candidates"]:
        raise HTTPException(404, "未找到对应办理任务")

    class SourceRead(BaseModel):
        idempotency_key: str

    key = digest([str(lookup_id), str(card.id), card.revision])
    records.write(
        db, actor, space_id=card.space_id, opportunity_id=card.project_id, kind="skill_original",
        object_key=key, command=SourceRead(idempotency_key=key), expected=0,
        create_data=lambda *_: {"task_ref":query.data["task_ref"], "card":[str(card.id),card.revision]},
    )


def funnel(db, actor, sid, oid, fields, votes):
    from app.services import commercial_work_record as records
    queries = records.documents(db, actor, sid, "skill_query", oid)
    reads = records.documents(db, actor, sid, "skill_original", oid)
    started = {x["data"]["task_ref"] for x in queries}
    available, first = {}, {}
    for row in reversed(queries):
        data = row["data"]
        if candidates := data["candidates"]:
            first.setdefault(data["task_ref"], candidates[0])
            available.setdefault(data["task_ref"], set()).update(map(tuple, candidates))
    adopted = {e.task_ref for e in fields}
    paired = {e.task_ref for e in fields if
              (str(e.memory_id),e.card_revision) in available.get(e.task_ref, set())}
    top = {e.task_ref for e in fields if [str(e.memory_id), e.card_revision] == first.get(e.task_ref)}
    return dict(queries=len(started), candidates=len(available), first_adopted=len(top),
                opened=len({x["data"]["task_ref"] for x in reads}), adopted=len(paired),
                missing_query=len(adopted-started), missing_candidate=len(adopted-paired),
                adoption_rate=len(paired)/len(available) if available else None,
                stopped=len({v["task_ref"] for v in votes if v["reason"]=="handover"}),
                abandoned=len({v["task_ref"] for v in votes if v["reason"]=="abandoned"}))
