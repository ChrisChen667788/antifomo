from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Query

from app.api.commercial_delivery import Actor, DB
from app.schemas import commercial_r9_delivery as cmd
from app.services import commercial_r9_delivery as control

router = APIRouter(
    prefix="/api/commercial/opportunities/{oid}/delivery-control",
    tags=["commercial-delivery-control"],
)


@router.get("/{kind}")
def list_records(
    oid: UUID,
    kind: Literal["scope-change", "risk", "recurrence"],
    db: DB,
    actor: Actor,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=50)] = 25,
    choice_offset: Annotated[int, Query(ge=0)] = 0,
):
    return control.listing(db, actor, oid, kind, offset, limit, choice_offset)


@router.post("/scope-change")
def change(oid: UUID, body: cmd.ScopeChange, db: DB, actor: Actor):
    return control.create(db, actor, oid, "scope-change", body)


@router.post("/scope-change/{rid}")
def review_change(
    oid: UUID, rid: UUID, body: cmd.ScopeDecision | cmd.ScopeAmend, db: DB, actor: Actor
):
    return control.update(db, actor, oid, "scope-change", rid, body)


@router.post("/risk")
def risk(oid: UUID, body: cmd.Risk, db: DB, actor: Actor):
    return control.create(db, actor, oid, "risk", body)


@router.post("/risk/{rid}")
def handle_risk(
    oid: UUID, rid: UUID, body: cmd.RiskEvidence | cmd.RiskReview, db: DB, actor: Actor
):
    return control.update(db, actor, oid, "risk", rid, body)


@router.post("/recurrence")
def retrospective(oid: UUID, body: cmd.Recurrence, db: DB, actor: Actor):
    return control.create(db, actor, oid, "recurrence", body)


@router.post("/recurrence/{rid}")
def observe(
    oid: UUID,
    rid: UUID,
    body: cmd.Observation | cmd.ObservationResult,
    db: DB,
    actor: Actor,
):
    return control.update(db, actor, oid, "recurrence", rid, body)
