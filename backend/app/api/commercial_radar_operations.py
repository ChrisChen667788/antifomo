from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas.commercial_radar_operations import (
    Interest,
    InterestEdit,
    RefreshInterest,
    IntentDecision,
)
from app.services import commercial_radar_operations as service
from app.services.commercial_identity import Principal, current_principal

router = APIRouter(
    prefix="/api/commercial/spaces/{sid}/radar-operations", tags=["commercial-radar"]
)


@router.get("")
def dashboard(
    sid: UUID,
    db: Session = Depends(get_db),
    principal: Principal = Depends(current_principal),
):
    return service.dashboard(db, principal, sid)


@router.post("/subscriptions", status_code=201)
def subscribe(
    sid: UUID,
    payload: Interest,
    db: Session = Depends(get_db),
    principal: Principal = Depends(current_principal),
):
    return service.set_interest(db, principal, sid, payload)


@router.patch("/subscriptions/{subscription_id}")
def edit(
    sid: UUID,
    subscription_id: UUID,
    payload: InterestEdit,
    db: Session = Depends(get_db),
    principal: Principal = Depends(current_principal),
):
    return service.set_interest(db, principal, sid, payload, subscription_id)


@router.post("/subscriptions/{subscription_id}/refresh")
def refresh(
    sid: UUID,
    subscription_id: UUID,
    payload: RefreshInterest,
    db: Session = Depends(get_db),
    principal: Principal = Depends(current_principal),
):
    return service.refresh(db, principal, sid, subscription_id, payload)


@router.get("/intent-links")
def intent_links(
    sid: UUID, db: Session = Depends(get_db), principal: Principal = Depends(current_principal),
):
    from app.services.commercial_intent_links import snapshot

    return snapshot(db, principal, sid)


@router.post("/intent-links")
def decide_link(
    sid: UUID, payload: IntentDecision,
    db: Session = Depends(get_db), principal: Principal = Depends(current_principal),
):
    from app.services.commercial_intent_links import decide

    return decide(db, principal, sid, payload)
