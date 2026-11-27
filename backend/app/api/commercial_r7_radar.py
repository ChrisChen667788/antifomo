from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas.commercial_r7_radar import BidDecision, CoveragePeriod, PolicyAction
from app.services import commercial_r7_radar as service
from app.services.commercial_identity import Principal, current_principal

router = APIRouter(prefix="/api/commercial", tags=["commercial-source-and-bid-review"])
DB = Annotated[Session, Depends(get_db)]
Actor = Annotated[Principal, Depends(current_principal)]


@router.get("/spaces/{sid}/coverage-periods")
def periods(sid: UUID, db: DB, actor: Actor):
    return service.coverage(db, actor, sid)


@router.post("/spaces/{sid}/coverage-periods")
def save_period(sid: UUID, payload: CoveragePeriod, db: DB, actor: Actor):
    return service.save_period(db, actor, sid, payload)


@router.get("/opportunities/{oid}/policy-opportunity-actions")
def policy_actions(oid: UUID, db: DB, actor: Actor):
    return service.policy_options(db, actor, oid)


@router.post("/opportunities/{oid}/policy-opportunity-actions")
def save_policy_action(oid: UUID, payload: PolicyAction, db: DB, actor: Actor):
    return service.save_policy(db, actor, oid, payload)


@router.get("/opportunities/{oid}/bid-qualification-decisions")
def bid_decisions(oid: UUID, db: DB, actor: Actor):
    return service.bid_options(db, actor, oid)


@router.post("/opportunities/{oid}/bid-qualification-decisions")
def save_bid_decision(oid: UUID, payload: BidDecision, db: DB, actor: Actor):
    return service.save_bid(db, actor, oid, payload)
