"""Space owners coordinate blocked assignments at their weekly operating review."""

from datetime import date, datetime, time, timedelta
from typing import Annotated
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import Field
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from app.api.commercial_business import assignees
from app.db.session import get_db
from app.models.commercial_business import CommercialOpportunity
from app.models.commercial_identity import CommercialCredential
from app.models.commercial_playbook import ActionAssignment, AssignmentEvent
from app.schemas.commercial_workspace import StrictModel
from app.services import commercial_business as business, commercial_weekly_plan as planning
from app.services import commercial_playbook as playbook, commercial_weekly_agenda as meeting
from app.services.commercial_identity import (
    Principal,
    current_principal,
    require_role,
    utc,
)
from app.services.commercial_r7_sales import require_open_space
from app.services.commercial_runtime import digest

router = APIRouter(
    prefix="/api/commercial/spaces/{sid}/portfolio/weekly",
    tags=["commercial-portfolio"],
)
DB = Annotated[Session, Depends(get_db)]
Actor = Annotated[Principal, Depends(current_principal)]
ZONE = ZoneInfo("Asia/Shanghai")
EVENT = "weekly_coordination"


class Coordinate(StrictModel):
    expected_revision: int = Field(ge=1)
    idempotency_key: str = Field(min_length=1, max_length=120, pattern=r"\S")
    assignee_id: UUID
    follow_up_on: date
    reason: str = Field(min_length=1, max_length=1000, pattern=r"\S")


def blocker(row, day):
    if row.status == "completed":
        return None
    if row.status == "returned":
        return "returned"
    if row.owner_id is None:
        return "unassigned"
    if row.due_at and utc(row.due_at).astimezone(ZONE).date() < day:
        return "overdue"
    return None


@router.get("")
def weekly(
    sid: UUID,
    db: DB,
    actor: Actor,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    plan: bool = False,
    include_all: bool = False,
    export: bool = False,
    focus: meeting.Focus = 'all',
    brief_digest: Annotated[str | None, Query(pattern=r'^[a-f0-9]{64}$')] = None,
):
    require_role(db, sid, actor, "owner")
    day = datetime.now(ZONE).date()
    if (focus != "all" or brief_digest) and (not plan or export):
        raise HTTPException(422, "请通过周会计划查看专题，完整对账须清除筛选")
    if plan:
        data = planning.board(db, actor, sid, day, offset, limit, include_all, blocker, focus,
                              summary=bool(export or brief_digest))
        register = data.pop("register")
        agenda_rows = data.pop("agenda_rows")
        if brief_digest:
            return meeting.brief(agenda_rows, data["agenda"], day, brief_digest)
        if export:
            return {"day":day,"totals":data["totals"],"register":register,
                    "attention": sum(bool(item["issue"]) for item in register)}
        return {**data, "assignees": assignees(sid, db, actor)}
    midnight = utc(datetime.combine(day, time.min, ZONE))
    start = utc(datetime.combine(day - timedelta(days=6), time.min, ZONE))
    decisions = (
        select(
            AssignmentEvent.assignment_id,
            AssignmentEvent.reason,
            AssignmentEvent.created_at,
            func.row_number()
            .over(
                partition_by=AssignmentEvent.assignment_id,
                order_by=AssignmentEvent.revision.desc(),
            )
            .label("position"),
        )
        .join(
            CommercialOpportunity,
            AssignmentEvent.opportunity_id == CommercialOpportunity.id,
        )
        .where(
            CommercialOpportunity.space_id == sid,
            AssignmentEvent.action == EVENT,
            AssignmentEvent.created_at >= start,
        )
        .subquery()
    )
    query = (
        select(
            ActionAssignment,
            CommercialOpportunity.title,
            decisions.c.reason,
            decisions.c.created_at,
        )
        .join(
            CommercialOpportunity,
            CommercialOpportunity.id == ActionAssignment.opportunity_id,
        )
        .outerjoin(
            decisions,
            and_(
                decisions.c.assignment_id == ActionAssignment.id,
                decisions.c.position == 1,
            ),
        )
        .where(
            CommercialOpportunity.space_id == sid,
            or_(
                decisions.c.assignment_id.is_not(None),
                and_(
                    ActionAssignment.status != "completed",
                    or_(
                        ActionAssignment.status == "returned",
                        ActionAssignment.owner_id.is_(None),
                        ActionAssignment.due_at < midnight,
                    ),
                ),
            ),
        )
    )
    items = []
    for row, title, reason, decided_at in db.execute(query):
        issue = blocker(row, day)
        if not issue and not decided_at:
            continue
        try:
            playbook.authorized(db, actor, row)
        except HTTPException as exc:
            if exc.status_code in (403, 404, 410):
                continue
            raise
        items.append(
            {
                **playbook.assignment_out(row),
                "project": title,
                "blocker": issue,
                "decision": reason,
                "decided_at": utc(decided_at) if decided_at else None,
            }
        )
    order = {"overdue": 0, "returned": 1, "unassigned": 2, None: 3}
    items.sort(
        key=lambda entry: (
            order[entry["blocker"]],
            entry["due_at"] or "9999",
            entry["id"],
        )
    )
    return {
        "day": day,
        "total": len(items),
        "items": items[offset : offset + limit],
        "assignees": assignees(sid, db, actor),
    }


@router.post("/{aid}")
def coordinate(sid: UUID, aid: UUID, cmd: Coordinate | planning.Decision, db: DB, actor: Actor):
    if isinstance(cmd, planning.Decision):
        return planning.respond(db, actor, sid, aid, cmd)
    require_role(db, sid, actor, "owner")
    require_open_space(db, sid)
    row = db.scalar(
        select(ActionAssignment)
        .join(CommercialOpportunity)
        .where(ActionAssignment.id == aid, CommercialOpportunity.space_id == sid)
    )
    if row is None:
        raise HTTPException(404, "Assignment not found in this space")
    opp = playbook.locked_opp(db, actor, row.opportunity_id)
    db.refresh(row)
    playbook.authorized(db, actor, row)
    if row.origin_key.startswith("claim-pair:"):
        raise HTTPException(409, "请在岗位协作的标包派工单中办理")
    fingerprint = digest([EVENT, str(aid), cmd.model_dump(mode="json")])
    prior = db.scalar(
        select(AssignmentEvent).where(
            AssignmentEvent.opportunity_id == opp.id,
            AssignmentEvent.actor_id == actor.user_id,
            AssignmentEvent.request_key == cmd.idempotency_key,
        )
    )
    if prior:
        if prior.request_digest != fingerprint:
            raise HTTPException(409, "Assignment idempotency conflict")
        return prior.snapshot
    planning.protect_legacy(db, row)
    day = datetime.now(ZONE).date()
    if row.revision != cmd.expected_revision or not blocker(row, day):
        raise HTTPException(
            409, "The assignment has changed or no longer needs coordination"
        )
    if cmd.follow_up_on < day:
        raise HTTPException(422, "The follow-up cannot be in the past")
    business._owner(db, actor, sid, cmd.assignee_id)
    credential = db.get(CommercialCredential, cmd.assignee_id)
    try:
        playbook.authorized(
            db, Principal(cmd.assignee_id, persona=credential.persona), row, "reviewer"
        )
    except HTTPException as exc:
        if exc.status_code in (403, 404, 410):
            raise HTTPException(
                422, "The assignee needs access to the original work"
            ) from exc
        raise
    row.owner_id, row.status, row.in_focus = cmd.assignee_id, "open", True
    # Explicit UTC is important: SQLite strips timezone offsets on persistence.
    row.due_at = utc(datetime.combine(cmd.follow_up_on, time(18), ZONE))
    row.revision += 1
    playbook.add_event(
        db, actor, row, EVENT, cmd.reason.strip(), cmd.idempotency_key, fingerprint
    )
    business._commit(db)
    return playbook.assignment_out(row)
