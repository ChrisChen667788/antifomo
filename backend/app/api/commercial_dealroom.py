from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.services import commercial_dealroom as service
from app.services.commercial_identity import Principal, current_principal

router = APIRouter(
    prefix="/api/commercial/opportunities/{oid}", tags=["commercial-dealroom"]
)
DB = Annotated[Session, Depends(get_db)]
Actor = Annotated[Principal, Depends(current_principal)]


@router.get("/dealroom")
def dealroom(
    oid: UUID, db: DB, actor: Actor, response: Response, excluded: str | None = None
):
    response.headers["Cache-Control"] = "private, no-store"
    return service.read(db, actor, oid, excluded)


@router.post("/dealroom")
def update(oid: UUID, cmd: service.Command, db: DB, actor: Actor, response: Response):
    response.headers["Cache-Control"] = "private, no-store"
    return service.write(db, actor, oid, cmd)
