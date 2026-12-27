"""Internal work queue, decision practice and independent feedback."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.services import commercial_practice as service
from app.services import commercial_worklist as worklist
from app.services.commercial_identity import Principal, current_principal

router = APIRouter(prefix="/api/commercial", tags=["commercial-coaching"])
DB = Annotated[Session, Depends(get_db)]
Actor = Annotated[Principal, Depends(current_principal)]


@router.get("/opportunities/{oid}/practice")
def practice(oid: UUID, db: DB, actor: Actor, response: Response):
    response.headers["Cache-Control"] = "private, no-store"
    return service.read(db, actor, oid)


@router.post("/opportunities/{oid}/practice")
def record(oid: UUID, cmd: service.Command, db: DB, actor: Actor, response: Response):
    response.headers["Cache-Control"] = "private, no-store"
    return service.write(db, actor, oid, cmd)


@router.post("/spaces/{sid}/priorities")
def priorities(
    sid: UUID,
    cmd: service.Selection | worklist.RankedSelection,
    db: DB,
    actor: Actor,
    response: Response,
):
    response.headers["Cache-Control"] = "private, no-store"
    if isinstance(cmd, worklist.RankedSelection):
        return worklist.ranked(db, actor, sid, cmd)
    return service.priorities(db, actor, sid, cmd)
