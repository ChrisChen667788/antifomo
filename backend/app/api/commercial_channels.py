"""Commercial regional operations. Reads use authenticated project scope only."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas.commercial_channels import Command, Process
from app.services.commercial_identity import Principal, current_principal


def private(response: Response):
    response.headers["Cache-Control"] = "private, no-store"


router = APIRouter(
    prefix="/api/commercial/opportunities/{oid}/channels",
    tags=["commercial-channels"],
    dependencies=[Depends(private)],
)
DB = Annotated[Session, Depends(get_db)]
Actor = Annotated[Principal, Depends(current_principal)]


@router.get("")
def channels(oid: UUID, db: DB, actor: Actor):
    from app.services.commercial_channels import read

    return read(db, actor, oid)


@router.get("/uk/{ocid}")
def fts_preview(oid: UUID, ocid: Process, db: DB, actor: Actor):
    from app.services.commercial_channels import preview

    return preview(db, actor, oid, ocid)


@router.post("")
def channel_command(oid: UUID, cmd: Command, db: DB, actor: Actor):
    from app.services.commercial_channels import write

    return write(db, actor, oid, cmd)
