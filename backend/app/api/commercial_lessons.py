from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session
from app.db.session import get_db
from app.services import commercial_lessons as service
from app.services.commercial_identity import Principal, current_principal

router = APIRouter(prefix="/api/commercial/opportunities/{oid}", tags=["commercial-lessons"])
DB = Annotated[Session, Depends(get_db)]
Actor = Annotated[Principal, Depends(current_principal)]


@router.get("/lessons")
def lessons(oid: UUID, db: DB, actor: Actor, response: Response):
    response.headers["Cache-Control"] = "private, no-store"
    return service.read(db, actor, oid)


@router.post("/lessons")
def update(oid: UUID, cmd: service.Command, db: DB, actor: Actor, response: Response):
    response.headers["Cache-Control"] = "private, no-store"
    return service.write(db, actor, oid, cmd)
