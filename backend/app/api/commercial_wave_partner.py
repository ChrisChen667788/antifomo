"""Explicit partner access, scoped to an authenticated project."""

from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field

from app.api.commercial_bidroom import DB, Actor, BidRoute, private


class Command(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    action: str = Field(min_length=1, max_length=28)
    revision: int = Field(ge=0)
    idempotency_key: str = Field(
        min_length=1, max_length=64, pattern=r"^[a-zA-Z0-9_-]+$"
    )
    params: dict = Field(default_factory=dict, max_length=20)


router = APIRouter(
    prefix="/api/commercial/opportunities/{oid}/review-lab",
    route_class=BidRoute,
    dependencies=[Depends(private)],
    tags=["commercial-partner"],
)


@router.get("/partner")
def read_partner(oid: UUID, db: DB, actor: Actor):
    from app.services.commercial_wave_partner import read

    return read(db, actor, oid)


@router.post("/partner")
def update_partner(oid: UUID, cmd: Command, db: DB, actor: Actor):
    from app.services.commercial_wave_partner import update

    return update(db, actor, oid, cmd)
