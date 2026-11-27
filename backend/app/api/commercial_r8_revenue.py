from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Query

from app.api.commercial_delivery import Actor, DB
from app.schemas.commercial_r8_revenue import (
    Agenda,
    Correction,
    Debrief,
    Handoff,
    Progress,
    Renewal,
    Review,
)
from app.services import commercial_r8_revenue as team

router = APIRouter(
    prefix="/api/commercial/opportunities/{oid}/team-work",
    tags=["commercial-team-work"],
)


@router.get("/{domain}")
def records(
    oid: UUID,
    domain: Literal["agenda", "handoff", "renewal"],
    db: DB,
    actor: Actor,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=50)] = 25,
    choice_offset: Annotated[int, Query(ge=0)] = 0,
):
    return team.listing(db, actor, oid, domain, offset, limit, choice_offset)


@router.post("/agenda")
def agenda(oid: UUID, cmd: Agenda, db: DB, actor: Actor):
    return team.create(db, actor, oid, "agenda", cmd)


@router.post("/agenda/{rid}")
def debrief(oid: UUID, rid: UUID, cmd: Debrief, db: DB, actor: Actor):
    return team.update(db, actor, oid, "agenda", rid, cmd)


@router.post("/handoff")
def manifest(oid: UUID, cmd: Handoff, db: DB, actor: Actor):
    return team.create(db, actor, oid, "handoff", cmd)


@router.post("/handoff/{rid}")
def review(oid: UUID, rid: UUID, cmd: Review | Correction, db: DB, actor: Actor):
    return team.update(db, actor, oid, "handoff", rid, cmd)


@router.post("/renewal")
def readiness(oid: UUID, cmd: Renewal, db: DB, actor: Actor):
    return team.create(db, actor, oid, "renewal", cmd)


@router.post("/renewal/{rid}")
def progress(oid: UUID, rid: UUID, cmd: Progress, db: DB, actor: Actor):
    return team.update(db, actor, oid, "renewal", rid, cmd)
