from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas.commercial_promises import Action
from app.services.commercial_identity import Principal, current_principal

router = APIRouter(prefix="/api/commercial/opportunities/{oid}", tags=["commercial-promises"])
DB = Annotated[Session, Depends(get_db)]
Actor = Annotated[Principal, Depends(current_principal)]


@router.get("/promises")
def current(oid: UUID, db: DB, actor: Actor, response: Response):
    from app.services.commercial_promises import read

    response.headers["Cache-Control"] = "private, no-store"
    return read(db, actor, oid)


@router.post("/promises")
def apply(oid: UUID, cmd: Action, db: DB, actor: Actor, response: Response):
    from app.services.commercial_promises import save

    response.headers["Cache-Control"] = "private, no-store"
    return save(db, actor, oid, cmd)
