from uuid import UUID

from fastapi import APIRouter

from app.api.commercial_delivery import DB, Actor
from app.schemas.commercial_r11_delivery import Lot, Operation
from app.services import commercial_r11_delivery as ledger

router = APIRouter(
    prefix="/api/commercial/opportunities/{oid}/acceptance-ledger",
    tags=["commercial-acceptance-ledger"],
)


@router.get("")
def board(oid: UUID, db: DB, actor: Actor):
    return ledger.board(db, actor, oid)


@router.post("")
def create(oid: UUID, body: Lot, db: DB, actor: Actor):
    return ledger.create(db, actor, oid, body)


@router.post("/{rid}")
def record_operation(oid: UUID, rid: UUID, body: Operation, db: DB, actor: Actor):
    return ledger.update(db, actor, oid, rid, body)


@router.get("/{rid}")
def revisions(oid: UUID, rid: UUID, db: DB, actor: Actor):
    return ledger.history(db, actor, oid, rid)
