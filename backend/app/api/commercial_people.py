"""Workspace directory and project-specific responsibilities."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response
from pydantic import AwareDatetime
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas.commercial_people import OrgCommand, StaffCommand
from app.services.commercial_identity import Principal, current_principal


def private(response: Response):
    response.headers["Cache-Control"] = "private, no-store"


router = APIRouter(tags=["commercial-people"], dependencies=[Depends(private)])
DB = Annotated[Session, Depends(get_db)]
Actor = Annotated[Principal, Depends(current_principal)]


@router.get("/api/commercial/spaces/{sid}/people")
def directory(sid: UUID, db: DB, actor: Actor):
    from app.services import commercial_people as people

    return people.read(db, actor, sid)


@router.post("/api/commercial/spaces/{sid}/people")
def edit_directory(sid: UUID, cmd: OrgCommand, db: DB, actor: Actor):
    from app.services import commercial_people as people

    return people.save(db, actor, cmd, sid=sid)


@router.get("/api/commercial/opportunities/{oid}/staffing")
def project(oid: UUID, db: DB, actor: Actor):
    from app.services import commercial_people as people

    return people.project_read(db, actor, oid)


@router.post("/api/commercial/opportunities/{oid}/staffing")
def edit_project(oid: UUID, cmd: StaffCommand, db: DB, actor: Actor):
    from app.services import commercial_people as people

    return people.save(db, actor, cmd, oid=oid)


@router.get("/api/commercial/opportunities/{oid}/staffing/matches")
def matches(
    oid: UUID,
    db: DB,
    actor: Actor,
    start: AwareDatetime | None = None,
    minutes: int = Query(60, ge=15, le=240),
    skill: str = Query("", max_length=48),
    language: str = Query("", max_length=48),
):
    from app.services import commercial_people_schedule as schedule

    return schedule.overview(db, actor, oid, start, minutes, skill, language)
