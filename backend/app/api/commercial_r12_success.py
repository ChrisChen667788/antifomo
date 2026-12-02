from uuid import UUID

from fastapi import APIRouter

from app.api.commercial_delivery import DB, Actor
from app.schemas.commercial_r12_success import Operation, Plan
from app.services import commercial_r12_success as success

router = APIRouter(
    prefix="/api/commercial/opportunities/{oid}/success-plans",
    tags=["commercial-customer-success"],
)


@router.get("")
def board(oid: UUID, db: DB, actor: Actor):
    return success.board(db, actor, oid)


@router.post("")
def create(oid: UUID, body: Plan, db: DB, actor: Actor):
    return success.create(db, actor, oid, body)


@router.post("/{rid}")
def operate(oid: UUID, rid: UUID, body: Operation, db: DB, actor: Actor):
    return success.update(db, actor, oid, rid, body)
