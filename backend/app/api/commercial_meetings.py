from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import AwareDatetime, Field
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas.commercial_workspace import StrictModel
from app.services import commercial_work_record as records
from app.services.commercial_meeting_guide import meeting_guide
from app.services.commercial_business import _opportunity, _owner, procurement
from app.services.commercial_identity import Principal, current_principal

router = APIRouter(prefix="/api/commercial/opportunities/{oid}", tags=["commercial-meetings"])
DB = Annotated[Session, Depends(get_db)]
Actor = Annotated[Principal, Depends(current_principal)]
Text = Annotated[str, Field(min_length=1, max_length=4000, pattern=r"\S")]
Role = Literal["sales", "sa"]


class Command(StrictModel):
    idempotency_key: str = Field(min_length=1, max_length=120)


class Meeting(Command):
    role: Role
    customer_facts: Text
    unconfirmed: str = Field(default="", max_length=4000)
    next_contact: str = Field(default="", max_length=240)
    next_action: Text
    owner_id: UUID
    due_at: AwareDatetime | None = None


class Comment(Command):
    expected_revision: int = Field(ge=1)
    field: Literal["customer_facts", "unconfirmed", "next_contact", "next_action"]
    comment: Text


class Decision(Command):
    expected_revision: int = Field(ge=0)
    choice: Literal["continue", "partner", "defer", "verify"]
    qualification: Literal["met", "unknown", "failed"]
    buyer_role: Text
    gaps: str = Field(default="", max_length=4000)
    reason: Text


@router.get("/meeting-guide")
def guide(oid: UUID, role: Role, db: DB, actor: Actor):
    return meeting_guide(db, actor, oid, role)


@router.get("/meetings")
def meetings(oid: UUID, db: DB, actor: Actor):
    opp = _opportunity(db, actor, oid)
    return {"items": records.documents(db, actor, opp.space_id, "meeting", oid)}


@router.post("/meetings")
def save_meeting(oid: UUID, payload: Meeting, db: DB, actor: Actor):
    opp = _opportunity(db, actor, oid, "reviewer")
    _owner(db, actor, opp.space_id, payload.owner_id)

    def create(record_id, _old):
        from app.services.commercial_playbook import add_assignment

        assignment = add_assignment(
            db,
            actor,
            oid,
            origin_key=f"visit:{record_id}",
            title=payload.next_action,
            owner_id=payload.owner_id,
            due_at=payload.due_at,
        )
        return {
            **payload.model_dump(mode="json", exclude={"idempotency_key"}),
            "assignment_id": str(assignment.id),
            "comments": [],
        }

    return records.write(
        db,
        actor,
        space_id=opp.space_id,
        opportunity_id=oid,
        kind="meeting",
        object_key=records.new_object_key(oid, actor, payload.idempotency_key),
        command=payload,
        expected=0,
        create_data=create,
    )


@router.post("/meetings/{meeting_id}/comments")
def comment(oid: UUID, meeting_id: UUID, payload: Comment, db: DB, actor: Actor):
    opp = _opportunity(db, actor, oid, "editor")
    doc, _ = records.lookup(db, actor, opp.space_id, "meeting", meeting_id, oid)

    def annotate(_key, previous):
        note = {
            "field": payload.field,
            "comment": payload.comment,
            "actor_id": str(actor.user_id),
            "at": datetime.now(UTC).isoformat(),
        }
        return {**previous, "comments": [*previous.get("comments", []), note]}

    return records.write(
        db,
        actor,
        space_id=opp.space_id,
        opportunity_id=oid,
        kind="meeting",
        object_key=doc.object_key,
        command=payload,
        expected=payload.expected_revision,
        create_data=annotate,
        role="editor",
    )


@router.get("/bid-decision")
def current_decision(oid: UUID, db: DB, actor: Actor):
    opp = _opportunity(db, actor, oid)
    prior = records.documents(db, actor, opp.space_id, "bid_decision", oid)
    facts = procurement(db, actor, oid)
    submissions = [
        datetime.fromisoformat(d["at"])
        for d in [*facts["deadlines"], *facts["notice_deadlines"]]
        if d["kind"] == "submission" and d["status"] == "upcoming" and d["at"]
    ]
    start = opp.created_at.replace(tzinfo=UTC) if opp.created_at.tzinfo is None else opp.created_at
    schedule = []
    for days, owner, task in [
        (5, "销售", "确认采购角色及硬性资格"),
        (10, "售前", "核实接口、证明和伙伴分工"),
        (15, "商务", "复核报价与提交资料"),
    ]:
        target = start + timedelta(days=days)
        schedule.append(
            {
                "offset_days": days,
                "role": owner,
                "task": task,
                "suggested_at": target,
                "requires_reschedule": bool(submissions and min(submissions) <= target),
            }
        )
    return {
        "current": prior[0] if prior else None,
        "procurement": facts,
        "schedule": [] if facts["deadline_status"] == "ended" else schedule,
        "qualification_states": ["unknown", "met", "failed"],
    }


@router.post("/bid-decision")
def save_decision(oid: UUID, payload: Decision, db: DB, actor: Actor):
    opp = _opportunity(db, actor, oid, "reviewer")

    def decide(_id, _previous):
        facts = procurement(db, actor, oid)
        if facts["deadline_status"] == "ended" and payload.choice != "defer":
            raise HTTPException(409, "公告已结束，须暂缓")
        if payload.qualification == "failed" and payload.choice != "defer":
            raise HTTPException(422, "硬性资格未满足，须暂缓")
        if payload.qualification == "unknown" and (payload.choice == "continue" or not payload.gaps.strip()):
            raise HTTPException(422, "资格待核，须填写缺口并选择核实、伙伴或暂缓")
        task_id = None
        if payload.qualification == "unknown" and payload.choice in {"verify", "partner"}:
            from app.services.commercial_playbook import add_assignment
            from app.services.commercial_runtime import digest
            gap = payload.gaps.strip()
            task = add_assignment(db, actor, oid, origin_key=f"qualification:{digest([gap, str(opp.owner_id)])}",
                                  title=("核实投标资格 · " + gap)[:400], owner_id=opp.owner_id)
            task_id = str(task.id)
        return {
            **payload.model_dump(mode="json", exclude={"expected_revision", "idempotency_key"}),
            "assignment_id": task_id,
            "deadline_status_at_decision": facts["deadline_status"],
        }

    return records.write(
        db,
        actor,
        space_id=opp.space_id,
        opportunity_id=oid,
        kind="bid_decision",
        object_key=str(oid),
        command=payload,
        expected=payload.expected_revision,
        create_data=decide,
    )


class FollowupPriority(Command):
    expected_revision: int = Field(ge=0)
    basis: str = Field(pattern=r"^[a-f0-9]{64}$")
    preference: Literal["first", "normal", "later"]
    reason: Text


@router.post("/followup-priority")
def followup_priority(oid: UUID, cmd: FollowupPriority, db: DB, actor: Actor):
    from app.services.commercial_followup_priority import save
    return save(db, actor, oid, cmd)
