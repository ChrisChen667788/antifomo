"""Local organization shadow workspace; strictly authenticated session."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas.commercial_v5_org import Command
from app.services import commercial_v5_org as service
from app.services.commercial_identity import Principal, current_principal

router = APIRouter(
    prefix="/api/commercial/spaces/{space_id}/organizations",
    tags=["commercial-organizations"],
)
DB = Annotated[Session, Depends(get_db)]
Actor = Annotated[Principal, Depends(current_principal)]


@router.get("")
def view(
    space_id: UUID,
    db: DB,
    actor: Actor,
    response: Response,
    organization: UUID | None = None,
    event_id: UUID | None = None,
):
    response.headers["Cache-Control"] = "private, no-store"
    if event_id:
        service.ensure(organization, "organization")
        return service.replay(db, actor, space_id, str(organization), str(event_id))
    return service.read(
        db, actor, space_id, str(organization) if organization else None
    )


@router.post("")
def apply(space_id: UUID, command: Command, db: DB, actor: Actor, response: Response):
    response.headers["Cache-Control"] = "private, no-store"
    return service.write(db, actor, space_id, command)
