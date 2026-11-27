"""Human verification of source-bound fields inside a policy criterion or a bid requirement."""

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import Field, model_validator
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas.commercial_workspace import StrictModel
from app.services import commercial_field_checks as checks
from app.services.commercial_identity import Principal, current_principal

router = APIRouter(
    prefix="/api/commercial/opportunities/{oid}/field-checks", tags=["commercial-field-checks"]
)
DB = Annotated[Session, Depends(get_db)]
Actor = Annotated[Principal, Depends(current_principal)]
Target = Literal["bid", "policy"]
FieldName = Literal["subject", "action", "time", "amount", "unit"]
Clause = Annotated[str, Field(min_length=1, max_length=64)]


class VerifyField(StrictModel):
    expected_revision: int = Field(ge=0)
    idempotency_key: str = Field(min_length=1, max_length=120)
    basis_token: str = Field(min_length=64, max_length=64)
    status: Literal["confirmed", "needs_evidence"]
    value: str = Field(default="", max_length=1000)
    note: str = Field(default="", max_length=1000)
    segment_id: str | None = Field(default=None, max_length=80)
    start: int | None = Field(default=None, ge=0)
    quote: str = Field(default="", max_length=2000)

    @model_validator(mode="after")
    def complete(self):
        if self.status == "confirmed":
            if self.start is None or not self.segment_id or not self.value.strip() or not self.quote.strip():
                raise ValueError("Select a source quotation and field value")
        elif not self.note.strip() or self.value or self.quote or self.start is not None or self.segment_id:
            raise ValueError("For missing evidence, describe the gap and leave the confirmed value empty")
        return self


from app.schemas.commercial_business import EvidenceRef


class PolicyReplacement(StrictModel):
    expected_revision: int = Field(ge=0)
    prior_revision_id: UUID
    idempotency_key: str = Field(min_length=1, max_length=120)
    evidence: EvidenceRef
    reason: str = Field(min_length=1, max_length=500, pattern=r"\S")
    withdrawn: bool = False


@router.get("/policy-source/{rid}")
def policy_source(oid: UUID, rid: UUID, db: DB, actor: Actor):
    return checks.policy_source(db, actor, oid, rid)


@router.post("/policy-source/{rid}")
def replace(oid: UUID, rid: UUID, cmd: PolicyReplacement, db: DB, actor: Actor):
    return checks.link_policy(db, actor, oid, rid, cmd)


@router.get("/summary")
def summary(oid: UUID, db: DB, actor: Actor):
    return checks.summary(db, actor, oid)


@router.get("/{kind}/{rid}/{clause}")
def details(oid: UUID, kind: Target, rid: UUID, clause: Clause, db: DB, actor: Actor):
    return checks.get(db, actor, oid, kind, rid, clause)


@router.get("/{kind}/{rid}/{clause}/segments")
def segments(
    oid: UUID,
    kind: Target,
    rid: UUID,
    clause: Clause,
    db: DB,
    actor: Actor,
    search: Annotated[str, Query(max_length=160)] = "",
    offset: Annotated[int, Query(ge=0)] = 0,
):
    return checks.segments(db, actor, oid, kind, rid, clause, search, offset)


@router.post("/{kind}/{rid}/{clause}/{field}")
def update(
    oid: UUID,
    kind: Target,
    rid: UUID,
    clause: Clause,
    field: FieldName,
    cmd: VerifyField,
    db: DB,
    actor: Actor,
):
    return checks.update(db, actor, oid, kind, rid, clause, field, cmd)
