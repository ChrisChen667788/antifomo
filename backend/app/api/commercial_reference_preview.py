"""An explicit admin rehearsal. No client-provided evidence is accepted."""

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import Field
from sqlalchemy.orm import Session

from app.api.commercial_channels import private
from app.db.session import get_db
from app.schemas.commercial_workspace import StrictModel
from app.services import commercial_reference_ledger as register
from app.services.commercial_identity import Principal, current_principal
from app.services.commercial_lot_access import Grant, excerpts, manage

router = APIRouter(
    prefix="/api/commercial/opportunities/{oid}",
    tags=["commercial-reference-preview"],
    dependencies=[Depends(private)],
)
DB = Annotated[Session, Depends(get_db)]
Actor = Annotated[Principal, Depends(current_principal)]


class Batch(StrictModel):
    expected_revision: int = Field(strict=True, ge=0)
    plan_id: str = Field(pattern="^[a-f0-9]{64}$")


@router.get("/reference-preview")
def read(oid: UUID, db: DB, actor: Actor):
    from app.services.commercial_reference_preview import preview

    return preview(db, actor, oid)


@router.post("/reference-preview")
def stage(oid: UUID, cmd: Batch, db: DB, actor: Actor):
    from app.services.commercial_reference_preview import preview

    return preview(db, actor, oid, cmd)


class Selection(Batch):
    source: Literal["bid", "notice", "formal"]
    references: list[Annotated[str, Field(pattern="^[a-f0-9]{64}$")]] = Field(
        min_length=1, max_length=80
    )


@router.get("/reference-inventory")
def inspect_sources(
    oid: UUID, source: Literal["notice", "formal"], db: DB, actor: Actor
):
    from app.services.commercial_reference_inventory import inventory

    return inventory(db, actor, oid, source)


@router.post("/reference-inventory")
def stage_sources(
    oid: UUID, source: Literal["notice", "formal"], cmd: Batch, db: DB, actor: Actor
):
    from app.services.commercial_reference_inventory import inventory

    return inventory(db, actor, oid, source, cmd)


@router.post("/reference-verify")
def check_references(oid: UUID, cmd: Selection, db: DB, actor: Actor):
    from app.services.commercial_reference_inventory import verify

    return verify(db, actor, oid, cmd)


class Switch(StrictModel):
    action: Literal["freeze", "activate", "rollback"]
    expected_revision: int = Field(strict=True, ge=0)
    idempotency_key: str = Field(min_length=1, max_length=120)


@router.get("/reference-control")
def status(oid: UUID, db: DB, actor: Actor):
    from app.services.commercial_reference_control import status

    return status(db, actor, oid)


@router.post("/reference-control")
def switch(oid: UUID, cmd: Switch, db: DB, actor: Actor):
    from app.services.commercial_reference_control import switch

    return switch(db, actor, oid, cmd)


@router.get("/reference-ledger")
def ledger(oid: UUID, db: DB, actor: Actor):
    return register.read(db, actor, oid)


@router.post("/reference-ledger")
def update_ledger(oid: UUID, cmd: register.Edit, db: DB, actor: Actor):
    return register.read(db, actor, oid, cmd=cmd)


@router.post("/reference-read")
def open_location(oid: UUID, cmd: register.Read, db: DB, actor: Actor):
    return register.read(db, actor, oid, reader=cmd)


@router.post("/reference-lot")
def share_rows(oid: UUID, cmd: Grant, db: DB, actor: Actor):
    return manage(db, actor, oid, cmd)


@router.get("/reference-lot")
def shared_rows(oid: UUID, lot: str, db: DB, actor: Actor):
    return excerpts(db, actor, oid, lot)


history_router = APIRouter(
    prefix="/api/commercial/spaces/{sid}",
    tags=["commercial-reference-preview"],
    dependencies=[Depends(private)],
)


class HistoryBatch(StrictModel):
    plan_id: register.Hash
    idempotency_key: str = Field(min_length=1, max_length=120)


@history_router.get("/reference-history")
def history_plan(sid: UUID, db: DB, actor: Actor):
    from app.services.commercial_space_history import advance

    return advance(db, actor, sid)


@history_router.post("/reference-history")
def history_step(sid: UUID, cmd: HistoryBatch, db: DB, actor: Actor):
    from app.services.commercial_space_history import advance

    return advance(db, actor, sid, cmd)
