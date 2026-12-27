from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy.orm import Session

from app.api import commercial_advisory as reviews
from app.db.session import get_db
from app.models.commercial_playbook import ActionAssignment
from app.schemas.commercial_r7_sales import CoachingDebrief, Objection, ReviseObjection, RevisionCommand
from app.services import commercial_r7_sales as sales, commercial_verification as checks
from app.schemas.commercial_pursuit import Action as PursuitCommand
from app.services import commercial_pursuit as pursuit
from app.services import commercial_playbook as plans
from app.services import commercial_work_record as records
from app.services.commercial_business import _opportunity
from app.services.commercial_identity import Principal, current_principal, require_role

router = APIRouter(prefix="/api/commercial/opportunities/{oid}/sales-development", tags=["commercial-sales"])
DB = Annotated[Session, Depends(get_db)]
Actor = Annotated[Principal, Depends(current_principal)]
duty_router = APIRouter(tags=["commercial-sales"])


@duty_router.get("/api/commercial/spaces/{sid}/pursuit-requests")
def sales_duty(sid: UUID, db: DB, actor: Actor, response: Response, page: int = Query(1, ge=1)):
    response.headers["Cache-Control"] = "private, no-store"
    return pursuit.inbox(db, actor, sid, page=page)


@router.get("/objections")
def objections(oid: UUID, db: DB, actor: Actor):
    opp = _opportunity(db, actor, oid)
    return {
        "items": [
            sales.objection_view(db, actor, opp, row)
            for row in records.documents(db, actor, opp.space_id, sales.OBJECTION, oid)
        ]
    }


@router.post("/objections")
def create_objection(oid: UUID, cmd: Objection, db: DB, actor: Actor):
    return sales.save_objection(db, actor, _opportunity(db, actor, oid, "reviewer"), cmd)


@router.post("/objections/{rid}")
def update_objection(oid: UUID, rid: UUID, cmd: ReviseObjection, db: DB, actor: Actor):
    return sales.save_objection(db, actor, _opportunity(db, actor, oid, "reviewer"), cmd, rid)


@router.post("/coaching/{rid}/debrief")
def debrief(oid: UUID, rid: UUID, cmd: CoachingDebrief, db: DB, actor: Actor):
    opp = _opportunity(db, actor, oid, "reviewer")
    sales.require_open_space(db, opp.space_id)
    plans.locked_opp(db, actor, oid)
    record, version = records.lookup(db, actor, opp.space_id, "role_practice", rid, oid)
    reviews.readable_practice(db, actor, opp, records.output(record, version))
    if version.data["trainee_id"] != str(actor.user_id):
        require_role(db, opp.space_id, actor, "editor")

    def apply(_id, old):
        if not any(gap["key"] == cmd.gap_key for gap in old["gaps"]):
            raise HTTPException(422, "Select an unanswered question from this rehearsal")
        previous = old.get("debriefs", [])
        if any(entry["gap_key"] == cmd.gap_key for entry in previous):
            raise HTTPException(409, "This discovery gap already has an assigned action")
        task = plans.add_assignment(
            db,
            actor,
            oid,
            origin_key=f"coaching:{rid}:{cmd.gap_key}",
            title=cmd.next_action,
            owner_id=cmd.owner_id,
            due_at=cmd.due_at,
        )
        note = cmd.model_dump(mode="json", exclude={"idempotency_key", "expected_revision"})
        return {
            **old,
            "debriefs": [*previous, {**note, "actor_id": str(actor.user_id), "assignment_id": str(task.id)}],
        }

    item = records.write(
        db,
        actor,
        space_id=opp.space_id,
        opportunity_id=oid,
        kind=record.kind,
        object_key=record.object_key,
        command=cmd,
        expected=cmd.expected_revision,
        create_data=apply,
    )
    return reviews.readable_practice(db, actor, opp, item)


@router.post("/reviews/{rid}/acknowledge")
def acknowledge(oid: UUID, rid: UUID, cmd: RevisionCommand, db: DB, actor: Actor):
    opp = _opportunity(db, actor, oid, "reviewer")
    sales.require_open_space(db, opp.space_id)
    plans.locked_opp(db, actor, oid)
    record = reviews.review_for(db, actor, opp, rid)

    def apply(_id, old):
        decision = old.get("decision") or {}
        if not decision.get("assignment_id"):
            raise HTTPException(409, "There is no outstanding action to accept")
        assignment = db.get(ActionAssignment, UUID(decision["assignment_id"]), populate_existing=True)
        if not assignment or assignment.opportunity_id != oid or assignment.status != "open":
            raise HTTPException(409, "Action is no longer open")
        if assignment.owner_id != actor.user_id:
            raise HTTPException(403, "The current action owner must acknowledge the decision")
        if decision.get("acknowledged_by") == str(actor.user_id):
            raise HTTPException(409, "The action is already acknowledged")
        return {
            **old,
            "decision": {
                **decision,
                "acknowledged_by": str(actor.user_id),
                "acknowledged_assignment_revision": assignment.revision,
            },
        }

    row = records.write(
        db,
        actor,
        space_id=opp.space_id,
        opportunity_id=oid,
        kind=record.kind,
        object_key=record.object_key,
        command=cmd,
        expected=cmd.expected_revision,
        create_data=apply,
    )
    return reviews.readable(db, actor, opp, row)


@router.get("/verifications")
def verifications(oid: UUID, db: DB, actor: Actor, response: Response):
    response.headers["Cache-Control"] = "private, no-store"
    opp = _opportunity(db, actor, oid, "reviewer")
    return {"items":[checks.view(db, actor, opp, item) for item in
        records.documents(db, actor, opp.space_id, checks.KIND, oid)]}


@router.post("/verifications")
def verify_capability(oid: UUID, cmd: checks.Verification, db: DB, actor: Actor, response: Response):
    response.headers["Cache-Control"] = "private, no-store"
    return checks.save(db, actor, _opportunity(db, actor, oid, "reviewer"), cmd)


@router.get("/pursuit")
def discovery(oid: UUID, db: DB, actor: Actor, response: Response):
    response.headers["Cache-Control"] = "private, no-store"
    return pursuit.read(db, actor, oid)


@router.post("/pursuit")
def update_discovery(oid: UUID, cmd: PursuitCommand, db: DB, actor: Actor, response: Response):
    response.headers["Cache-Control"] = "private, no-store"
    return pursuit.save(db, actor, oid, cmd)
