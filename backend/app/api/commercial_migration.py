from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas.commercial_migration import ApplyRequest, GrantRequest, PreviewRequest, SourceKind
from app.services import commercial_migration as service
from app.services.commercial_identity import Principal, current_principal

router = APIRouter(prefix="/api/commercial/migrations", tags=["commercial-migrations"])
Database = Annotated[Session, Depends(get_db)]
Actor = Annotated[Principal, Depends(current_principal)]
Offset = Annotated[int, Query(ge=0)]
Limit = Annotated[int, Query(ge=1, le=100)]


@router.get("/candidates")
def candidates(space_id: UUID, db: Database, actor: Actor, offset: Offset = 0, limit: Limit = 50):
    return service.candidates(db, actor, space_id, offset, limit)


@router.get("/originals/{kind}/{source_id}")
def original(kind: SourceKind, source_id: UUID, space_id: UUID, db: Database, actor: Actor):
    return service.read_original(db, actor, space_id, kind, source_id)


@router.post("/grants")
def grant(payload: GrantRequest, db: Database, actor: Actor):
    return service.authorize(db, actor, payload)


@router.delete("/grants/{grant_id}")
def revoke(grant_id: UUID, space_id: UUID, db: Database, actor: Actor):
    return service.revoke(db, actor, space_id, grant_id)


@router.post("/preview")
def preview(payload: PreviewRequest, db: Database, actor: Actor):
    return service.preview(db, actor, payload)


@router.post("/apply")
def apply(payload: ApplyRequest, db: Database, actor: Actor):
    return service.apply(db, actor, payload)


@router.get("/batches")
def batches(space_id: UUID, db: Database, actor: Actor, offset: Offset = 0, limit: Limit = 50):
    return service.batches(db, actor, space_id, offset, limit)


@router.get("/batches/{batch_id}")
def batch(batch_id: UUID, db: Database, actor: Actor):
    return service.batch(db, actor, batch_id)


@router.post("/batches/{batch_id}/withdraw")
def withdraw(batch_id: UUID, db: Database, actor: Actor):
    return service.withdraw(db, actor, batch_id)


@router.get("/items/{item_id}")
def item(item_id: UUID, db: Database, actor: Actor):
    return service.read_item(db, actor, item_id)
