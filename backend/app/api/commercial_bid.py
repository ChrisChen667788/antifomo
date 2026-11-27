from typing import Annotated, Literal
from uuid import UUID
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session
from app.db.session import get_db
from app.schemas.commercial_bid import NewBid, NewRequirement, Respond, Correction, Freeze, Purpose
from app.services.commercial_identity import Principal, current_principal
from app.services import commercial_bid as service

router = APIRouter(prefix="/api/commercial/opportunities/{oid}/bids", tags=["commercial-bid-matrix"])
DB = Annotated[Session, Depends(get_db)]
Actor = Annotated[Principal, Depends(current_principal)]


@router.get("")
def bids(oid: UUID, db: DB, actor: Actor):
    return service.list_bids(db, actor, oid)


@router.post("")
def create(oid: UUID, payload: NewBid, db: DB, actor: Actor):
    return service.create(db, actor, oid, payload)


@router.post("/{bid_id}/requirements")
def new_row(oid: UUID, bid_id: UUID, payload: NewRequirement, db: DB, actor: Actor):
    return service.new_row(db, actor, oid, bid_id, payload)


@router.post("/{bid_id}/requirements/{row_id}")
def respond(oid: UUID, bid_id: UUID, row_id: UUID, payload: Respond, db: DB, actor: Actor):
    return service.respond(db, actor, oid, bid_id, row_id, payload)


@router.post("/{bid_id}/corrections")
def correction(oid: UUID, bid_id: UUID, payload: Correction, db: DB, actor: Actor):
    return service.correct(db, actor, oid, bid_id, payload)


@router.post("/{bid_id}/decision")
def decision(oid: UUID, bid_id: UUID, payload: Freeze, db: DB, actor: Actor):
    return service.decide(db, actor, oid, bid_id, payload)


@router.get("/{bid_id}/export")
def export(
    oid: UUID, bid_id: UUID, purpose: Purpose, revision: Annotated[int, Query(ge=1)], db: DB, actor: Actor
):
    return service.frozen(db, actor, oid, bid_id, revision, purpose, for_use=False)


@router.get("/{bid_id}/revisions")
def history(oid: UUID, bid_id: UUID, db: DB, actor: Actor):
    return service.revisions(db, actor, oid, bid_id)


@router.get("/calendar")
def calendar(oid: UUID, db: DB, actor: Actor):
    return service.calendar(db, actor, oid)


@router.get("/{bid_id}/requirements")
def requirements(
    oid: UUID, bid_id: UUID, db: DB, actor: Actor, status: str | None = None, owner_id: UUID | None = None
):
    from app.services.commercial_business import _opportunity
    from app.services.commercial_work_record import output

    opp = _opportunity(db, actor, oid)
    rec, revision = service.record(db, actor, opp, bid_id)
    data = service.safe(db, actor, opp, output(rec, revision))["data"]
    return {
        "package_key": data["package_key"],
        "revision": revision.revision,
        "items": [
            r
            for r in data["rows"]
            if (not status or (r.get("citation_status") or r["status"]) == status)
            and (not owner_id or r.get("owner_id") == str(owner_id))
        ],
    }
