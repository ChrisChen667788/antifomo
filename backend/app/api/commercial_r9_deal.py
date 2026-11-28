"""Authenticated project pages for stakeholder coverage, tender scoring and POC decisions."""

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import AwareDatetime, Field
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas.commercial_business import EvidenceRef
from app.schemas.commercial_workspace import StrictModel
from app.services import commercial_r9_deal as deal
from app.services import commercial_work_record as records
from app.services.commercial_business import _opportunity
from app.services.commercial_identity import Principal, current_principal
from app.services.commercial_playbook import locked_opp
from app.services.commercial_r7_sales import require_open_space

router = APIRouter(
    prefix="/api/commercial/opportunities/{opportunity_id}/deal-review",
    tags=["commercial-deal-review"],
)
DB = Annotated[Session, Depends(get_db)]
Actor = Annotated[Principal, Depends(current_principal)]
Domain = Literal["stakeholders", "scoring", "readiness"]
Role = Literal["decision", "user", "procurement", "technical"]
Text = Annotated[str, Field(min_length=1, max_length=1200)]
KEYS = {"stakeholders": deal.STAKE, "scoring": deal.SCORE, "readiness": deal.GATE}


class Command(StrictModel):
    expected_revision: int = Field(ge=0)
    idempotency_key: str = Field(min_length=1, max_length=120)


class Stake(Command):
    action: Literal["stakeholder"]
    name: str = Field(min_length=1, max_length=150)
    role: Role
    certainty: Literal["confirmed", "hypothesis"]
    basis: Text
    evidence: EvidenceRef | None = None


class Follow(Command):
    action: Literal["followup"]
    role: Role
    owner_id: UUID
    due_at: AwareDatetime
    next_step: str = Field(min_length=1, max_length=300)


class Rule(Command):
    action: Literal["rule"]
    row_id: UUID | None = None
    bid_id: UUID
    label: str = Field(min_length=1, max_length=250)
    points: float = Field(gt=0, le=100, multiple_of=0.01, allow_inf_nan=False)
    evidence: EvidenceRef


class Response(Command):
    action: Literal["response"]
    row_id: UUID
    response: Text
    estimate: float = Field(ge=0, le=100, multiple_of=0.01, allow_inf_nan=False)


class Weight(StrictModel):
    metric_index: int = Field(ge=0)
    weight: int = Field(ge=1, le=100)
    required: bool


class Assessment(Command):
    action: Literal["assess"]
    poc_id: UUID
    poc_revision: int = Field(ge=1)
    threshold: int = Field(ge=1, le=100)
    weights: list[Weight] = Field(min_length=1, max_length=40)


class Signature(Command):
    action: Literal["sign"]
    decision: Literal["go", "remediate"]
    reason: Text


Body = Annotated[
    Stake | Follow | Rule | Response | Assessment | Signature,
    Field(discriminator="action"),
]


@router.get("/{domain}")
def get(opportunity_id: UUID, domain: Domain, db: DB, actor: Actor):
    return deal.view(db, actor, _opportunity(db, actor, opportunity_id), domain)


def save(db, actor, oid, domain, rid, cmd):
    allowed = {
        "stakeholders": (Stake, Follow),
        "scoring": (Rule, Response),
        "readiness": (Assessment, Signature),
    }
    if not isinstance(cmd, allowed[domain]):
        raise HTTPException(422, "当前工作区不支持该操作")
    if (rid is None) != (cmd.expected_revision == 0):
        raise HTTPException(422, "更新须引用指定记录及其版本")
    if (
        rid
        and isinstance(cmd, (Follow, Assessment))
        or not rid
        and isinstance(cmd, (Response, Signature))
    ):
        raise HTTPException(422, "操作与记录不符")
    role = "editor" if isinstance(cmd, Signature) else "reviewer"
    opp = _opportunity(db, actor, oid, role)
    require_open_space(db, opp.space_id)
    opp = locked_opp(db, actor, oid)
    kind = deal.FOLLOW if isinstance(cmd, Follow) else KEYS[domain]
    key = records.new_object_key(oid, actor, cmd.idempotency_key)
    if rid:
        record, state = records.lookup(db, actor, opp.space_id, kind, rid, oid)
        key = record.object_key
        deal.pin_checks(db, actor, opp, kind, state.data)
    elif isinstance(cmd, Rule):
        key = "package:" + str(cmd.bid_id)

    def change(record_id, previous):
        if previous and (
            kind == deal.GATE
            or kind == deal.SCORE
            and not (isinstance(cmd, Rule) and cmd.row_id)
        ):
            deal.pin_checks(db, actor, opp, kind, previous, current=True)
        if isinstance(cmd, Stake):
            return deal.stake(db, actor, opp, cmd)
        if isinstance(cmd, Follow):
            return deal.followup(db, actor, opp, record_id, cmd)
        if isinstance(cmd, Rule):
            return deal.add_rule(db, actor, opp, previous, cmd)
        if isinstance(cmd, Response):
            return deal.respond(previous, cmd)
        if isinstance(cmd, Assessment):
            return deal.evaluate(db, actor, opp, cmd)
        return deal.sign(actor, previous, cmd)

    saved = records.write(
        db,
        actor,
        space_id=opp.space_id,
        opportunity_id=oid,
        kind=kind,
        object_key=key,
        command=cmd,
        expected=cmd.expected_revision,
        create_data=change,
        role=role,
    )
    fresh = deal.pin_checks(db, actor, opp, kind, saved["data"])
    if kind == deal.SCORE:
        saved = {**saved, "data": deal.score_summary(saved["data"])}
    return {**saved, "fresh": fresh}


@router.post("/{domain}")
def create(opportunity_id: UUID, domain: Domain, cmd: Body, db: DB, actor: Actor):
    return save(db, actor, opportunity_id, domain, None, cmd)


@router.post("/{domain}/{record_id}")
def update(
    opportunity_id: UUID,
    domain: Domain,
    record_id: UUID,
    cmd: Body,
    db: DB,
    actor: Actor,
):
    return save(db, actor, opportunity_id, domain, record_id, cmd)
