from typing import Annotated
from uuid import UUID
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session
from app.db.session import get_db
from app.schemas.commercial_playbook import AssignmentCreate, AssignmentUpdate, PlaybookPreview, PlaybookSave
from app.services import commercial_playbook as service
from app.services.commercial_identity import Principal, current_principal

router = APIRouter(prefix="/api/commercial", tags=["commercial-playbooks"])
Database = Annotated[Session, Depends(get_db)]
Actor = Annotated[Principal, Depends(current_principal)]


@router.get("/opportunities/{oid}/playbooks")
def plans(
    oid: UUID,
    db: Database,
    actor: Actor,
    summary: bool = False,
    after: str | None = Query(None, max_length=160),
    limit: int = Query(25, ge=1, le=25),
    revision: int | None = Query(None, ge=1),
):
    return service.list_plans(db, actor, oid, summary=summary, after=after, limit=limit, revision=revision)


@router.post("/opportunities/{oid}/playbooks/preview")
def preview(oid: UUID, payload: PlaybookPreview, db: Database, actor: Actor):
    return service.preview(db, actor, oid, payload)


@router.post("/opportunities/{oid}/playbooks")
def save(oid: UUID, payload: PlaybookSave, db: Database, actor: Actor):
    return service.save(db, actor, oid, payload)


@router.get("/opportunities/{oid}/playbooks/{revision}/compare")
def compare(oid: UUID, revision: int, base_revision: Annotated[int, Query(ge=1)], db: Database, actor: Actor):
    return service.compare(db, actor, oid, revision, base_revision)


@router.get("/opportunities/{oid}/assignments")
def assignments(oid: UUID, db: Database, actor: Actor):
    return service.assignments(db, actor, oid=oid)


@router.post("/opportunities/{oid}/assignments")
def create_assignment(oid: UUID, payload: AssignmentCreate, db: Database, actor: Actor):
    return service.assign_card(db, actor, oid, payload)


@router.patch("/assignments/{assignment_id}")
def change(assignment_id: UUID, payload: AssignmentUpdate, db: Database, actor: Actor):
    return service.update_assignment(db, actor, assignment_id, payload)


@router.get("/focus")
def focus(space_id: UUID, db: Database, actor: Actor):
    return service.assignments(db, actor, space_id=space_id, focus_only=True)
