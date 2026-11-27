from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session
from app.db.session import get_db
from app.schemas.commercial_quality import Observation, QualityPolicy, Replay, Review, Sample
from app.services import commercial_quality as quality
from app.services.commercial_identity import Principal, current_principal

router = APIRouter(prefix="/api/commercial/spaces/{sid}/quality", tags=["commercial-quality"])
DB = Annotated[Session, Depends(get_db)]
Actor = Annotated[Principal, Depends(current_principal)]


@router.get("")
def dashboard(sid: UUID, db: DB, actor: Actor, window_days: int = Query(90, ge=1, le=3650)):
    return quality.dashboard(db, actor, sid, window_days)


@router.post("/policy")
def set_policy(sid: UUID, cmd: QualityPolicy, db: DB, actor: Actor):
    return quality.save_policy(db, actor, sid, cmd)


@router.post("/samples")
def add_sample(sid: UUID, cmd: Sample, db: DB, actor: Actor):
    return quality.create_sample(db, actor, sid, cmd)


@router.post("/samples/{cid}/observations")
def add_observation(sid: UUID, cid: UUID, cmd: Observation, db: DB, actor: Actor):
    return quality.observe(db, actor, sid, cid, cmd)


@router.post("/samples/{cid}/replay")
def replay(sid: UUID, cid: UUID, cmd: Replay, db: DB, actor: Actor):
    return quality.replay(db, actor, sid, cid, cmd)


@router.post("/samples/{cid}/reviews")
def add_review(sid: UUID, cid: UUID, cmd: Review, db: DB, actor: Actor):
    return quality.review(db, actor, sid, cid, cmd)
