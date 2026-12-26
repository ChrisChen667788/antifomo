"""Read the internal bid desk or record a single, attributed operation."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.commercial_channels import private
from app.db.session import get_db
from app.schemas.commercial_bidroom import Command
from app.services.commercial_identity import Principal, current_principal

router = APIRouter(
    prefix="/api/commercial/opportunities/{oid}/bidroom",
    tags=["commercial-bidroom"],
    dependencies=[Depends(private)],
)
DB = Annotated[Session, Depends(get_db)]
Actor = Annotated[Principal, Depends(current_principal)]


@router.get("")
def bidroom(oid: UUID, db: DB, actor: Actor):
    from app.services.commercial_bidroom import read

    return read(db, actor, oid)


@router.post("")
def record_bid(oid: UUID, cmd: Command, db: DB, actor: Actor):
    from app.services.commercial_bidroom import write

    return write(db, actor, oid, cmd)
