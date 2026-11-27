from typing import Annotated
from uuid import UUID
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session
from app.db.session import get_db
from app.schemas.commercial_knowledge import KnowledgeEdit, KnowledgeReview
from app.services.commercial_identity import Principal, current_principal
from app.services import commercial_knowledge as service

router = APIRouter(prefix="/api/commercial", tags=["commercial-knowledge"])
Database = Annotated[Session, Depends(get_db)]
Actor = Annotated[Principal, Depends(current_principal)]
Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0)]
Terms = Annotated[str, Query(max_length=240)]


@router.get("/knowledge-entries")
def entries(
    space_id: UUID,
    db: Database,
    actor: Actor,
    opportunity_id: UUID | None = None,
    q: Terms = "",
    offset: Offset = 0,
    limit: Limit = 30,
):
    return service.search(
        db, actor, space_id, kind=service.ANSWER, opportunity_id=opportunity_id, q=q, offset=offset, limit=limit
    )


@router.get("/capability-claims")
def claims(
    space_id: UUID,
    db: Database,
    actor: Actor,
    opportunity_id: UUID | None = None,
    q: Terms = "",
    offset: Offset = 0,
    limit: Limit = 30,
):
    return service.search(
        db, actor, space_id, kind=service.CLAIM, opportunity_id=opportunity_id, q=q, offset=offset, limit=limit
    )


@router.get("/knowledge-review-queue")
def queue(
    space_id: UUID,
    db: Database,
    actor: Actor,
    opportunity_id: UUID | None = None,
    q: Terms = "",
    offset: Offset = 0,
    limit: Limit = 30,
):
    return service.search(
        db, actor, space_id, opportunity_id=opportunity_id, q=q, offset=offset, limit=limit, queue=True
    )


@router.post("/knowledge-entries")
def create(payload: KnowledgeEdit, db: Database, actor: Actor):
    return service.edit(db, actor, payload, kind=service.ANSWER)


@router.post("/capability-claims")
def create_claim(payload: KnowledgeEdit, db: Database, actor: Actor):
    return service.edit(db, actor, payload, kind=service.CLAIM)


@router.get("/knowledge-entries/{eid}/revisions")
def history(eid: UUID, space_id: UUID, db: Database, actor: Actor, opportunity_id: UUID | None = None):
    return service.history(db, actor, space_id, eid, opportunity_id)


@router.get("/knowledge-entries/{eid}/revisions/{revision}")
def read(
    eid: UUID,
    revision: int,
    space_id: UUID,
    db: Database,
    actor: Actor,
    opportunity_id: UUID | None = None,
    for_use: bool = False,
):
    return service.pinned(db, actor, space_id, eid, revision, opportunity_id=opportunity_id, for_use=for_use)


@router.post("/knowledge-entries/{eid}/revisions")
def amend(eid: UUID, payload: KnowledgeEdit, db: Database, actor: Actor):
    return service.edit(db, actor, payload, entry_id=eid)


@router.post("/knowledge-entries/{eid}/review")
def review(eid: UUID, payload: KnowledgeReview, db: Database, actor: Actor):
    return service.review(db, actor, eid, payload)
