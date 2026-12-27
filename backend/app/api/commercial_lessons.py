from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.services import commercial_lessons as service
from app.services import commercial_v4_methods as methods
from app.services.commercial_identity import Principal, current_principal

router = APIRouter(
    prefix="/api/commercial/opportunities/{oid}", tags=["commercial-lessons"]
)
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


@router.get("/lessons/methods")
def methods_view(
    oid: UUID,
    db: DB,
    actor: Actor,
    response: Response,
    region: Literal["CN", "GB", "US", "EU", "SG"] = "CN",
    q: str = Query("", max_length=80),
):
    response.headers["Cache-Control"] = "private, no-store"
    return methods.view(db, actor, oid, region, q)


@router.post("/lessons/methods")
def methods_change(
    oid: UUID, cmd: methods.Command, db: DB, actor: Actor, response: Response
):
    response.headers["Cache-Control"] = "private, no-store"
    return methods.change(db, actor, oid, cmd)
