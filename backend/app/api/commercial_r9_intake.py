from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query

from app.api.commercial_r8_radar import Actor, DB
from app.schemas.commercial_r9_intake import AssignImpact, MarkSeen, Supplement
from app.services import commercial_r9_intake as svc

router = APIRouter(prefix="/api/commercial", tags=["commercial-intake"])
view_path = "/spaces/{sid}/signal-search-views/{view_id}/changes"
opp_path = "/opportunities/{oid}"


@router.get(view_path)
def changes(sid: UUID, view_id: UUID, db: DB, actor: Actor):
    return svc.changes(db, actor, sid, view_id)


@router.post(view_path)
def mark_seen(sid: UUID, view_id: UUID, payload: MarkSeen, db: DB, actor: Actor):
    return svc.mark_seen(db, actor, sid, view_id, payload)


@router.get(opp_path + "/change-impacts/packages")
def packages(oid: UUID, db: DB, actor: Actor):
    return svc.package_summary(db, actor, oid)


@router.post(opp_path + "/change-impacts/assign")
def assign(oid: UUID, payload: AssignImpact, db: DB, actor: Actor):
    return svc.assign(db, actor, oid, payload)


@router.post(opp_path + "/research-brief/supplement")
def supplement(oid: UUID, payload: Supplement, db: DB, actor: Actor):
    return svc.supplement(db, actor, oid, payload)


@router.get(opp_path + "/research-brief/compare")
def compare(
    oid: UUID,
    db: DB,
    actor: Actor,
    from_revision: Annotated[int, Query(ge=1)],
    to_revision: Annotated[int, Query(ge=1)],
):
    return svc.compare(db, actor, oid, from_revision, to_revision)
