"""Bounded, resumable collection campaigns for registered procurement sources."""

from typing import Literal
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks
from pydantic import Field
from sqlalchemy.orm import sessionmaker

from app.api.commercial_intelligence import wrap
from app.api.commercial_r8_radar import DB, Actor
from app.schemas.commercial_workspace import StrictModel
from app.services import commercial_r12_radar as radar

router = APIRouter(
    prefix="/api/commercial/spaces/{sid}/radar-cycles", tags=["bounded-radar"]
)


class Create(StrictModel):
    track_id: UUID
    max_rounds: int = Field(ge=1, le=20)
    duration_hours: int = Field(ge=1, le=168)
    sample_size: int = Field(default=8, ge=2, le=24)
    idempotency_key: str = Field(min_length=1, max_length=100)


class Advance(StrictModel):
    expected_revision: int = Field(ge=1)
    idempotency_key: str = Field(min_length=1, max_length=100)


class Action(Advance):
    action: Literal["pause", "resume", "sample", "vote"]
    sample_key: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    verdict: Literal["relevant", "irrelevant", "uncertain"] | None = None


@router.get("")
def index(sid: UUID, db: DB, actor: Actor):
    return radar.index(db, actor, sid)


@router.post("", status_code=201)
def create(sid: UUID, cmd: Create, db: DB, actor: Actor):
    return radar.start(db, actor, sid, cmd)


@router.get("/{cid}")
def detail(sid: UUID, cid: UUID, db: DB, actor: Actor):
    return radar.detail(db, actor, sid, cid)


@router.post("/{cid}/actions")
def action(sid: UUID, cid: UUID, cmd: Action, db: DB, actor: Actor):
    return radar.action(db, actor, sid, cid, cmd)


@router.post("/{cid}/advance")
def advance(
    sid: UUID, cid: UUID, cmd: Advance, db: DB, actor: Actor, tasks: BackgroundTasks
):
    job_id = wrap(lambda: radar.advance(db, actor, sid, cid, cmd))
    if job_id:
        tasks.add_task(
            radar.execute_round,
            sessionmaker(bind=db.get_bind()),
            actor,
            sid,
            cid,
            job_id,
        )
    return radar.detail(db, actor, sid, cid)
