from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.services import commercial_fulfilment as service
from app.services import commercial_portfolio as portfolio
from app.services.commercial_identity import Principal, current_principal

router = APIRouter(
    prefix="/api/commercial/opportunities/{oid}", tags=["commercial-fulfilment"]
)
DB = Annotated[Session, Depends(get_db)]
Actor = Annotated[Principal, Depends(current_principal)]


@router.get("/fulfilment")
def inspect(oid: UUID, db: DB, actor: Actor, response: Response):
    response.headers["Cache-Control"] = "private, no-store"
    return service.read(db, actor, oid)


@router.post("/fulfilment")
def decide(oid: UUID, cmd: service.Input, db: DB, actor: Actor, response: Response):
    response.headers["Cache-Control"] = "private, no-store"
    return service.write(db, actor, oid, cmd)


@router.get("/fulfilment/portfolio")
def portfolio_read(oid: UUID, db: DB, actor: Actor, response: Response):
    response.headers["Cache-Control"] = "private, no-store"
    return portfolio.run(db, actor, oid)


@router.post("/fulfilment/portfolio")
def portfolio_write(
    oid: UUID, cmd: portfolio.Edit, db: DB, actor: Actor, response: Response
):
    response.headers["Cache-Control"] = "private, no-store"
    return portfolio.run(db, actor, oid, cmd)
