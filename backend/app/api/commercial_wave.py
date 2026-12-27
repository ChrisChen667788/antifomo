"""Project review workspace. Business checks are applied again per request."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.commercial_bidroom import BidRoute
from app.api.commercial_channels import private
from app.db.session import get_db
from app.services import commercial_wave_evidence as evidence
from app.services import commercial_wave_sales as sales
from app.services.commercial_identity import Principal, current_principal

router = APIRouter(
    prefix="/api/commercial/opportunities/{oid}/review-lab",
    tags=["commercial-review"],
    route_class=BidRoute,
    dependencies=[Depends(private)],
)
DB = Annotated[Session, Depends(get_db)]
Actor = Annotated[Principal, Depends(current_principal)]


@router.get("/followup")
def read(oid: UUID, db: DB, actor: Actor):
    return sales.review(db, actor, oid)


@router.post("/followup")
def update(oid: UUID, cmd: sales.Command, db: DB, actor: Actor):
    return sales.review(db, actor, oid, cmd)


@router.get("/evidence")
def lots(oid: UUID, db: DB, actor: Actor):
    return evidence.review(db, actor, oid)


@router.post("/evidence")
def source(oid: UUID, cmd: evidence.Command, db: DB, actor: Actor):
    return evidence.review(db, actor, oid, cmd)
