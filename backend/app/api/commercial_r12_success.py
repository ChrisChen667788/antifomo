from datetime import date
from uuid import UUID

from fastapi import APIRouter

from app.api.commercial_delivery import DB, Actor
from app.schemas.commercial_impact import Preview
from app.services import commercial_impact as impact
from app.schemas.commercial_r12_success import Operation, Plan
from app.services import (
    commercial_r12_success as success,
    commercial_success_period as period,
)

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


@router.get("/{rid}/periods")
def periods(
    oid: UUID,
    rid: UUID,
    period_start: date,
    period_end: date,
    db: DB,
    actor: Actor,
    revision: int | None = None,
):
    return period.read(db, actor, oid, rid, period_start, period_end, revision)


@router.post("/{rid}/periods")
def publish(oid: UUID, rid: UUID, body: period.Publish, db: DB, actor: Actor):
    return period.publish(db, actor, oid, rid, body)


@router.post("/{rid}/impact")
def preview_impact(oid: UUID, rid: UUID, body: Preview, db: DB, actor: Actor):
    return impact.examine(db, actor, oid, rid, body.expected_revision, body)


@router.get("/{rid}/impact")
def summarize_impact(oid: UUID, rid: UUID, expected_revision: int, db: DB, actor: Actor):
    return impact.examine(db, actor, oid, rid, expected_revision)
