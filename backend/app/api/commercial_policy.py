"""Project-specific policy checks cite the source and keep an applicant's budget independent."""

from datetime import date
import re
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field, model_validator
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas.commercial_workspace import StrictModel
from app.services import commercial_work_record as records
from app.services.commercial_business import _opportunity, _owner, _signal
from app.services.commercial_identity import Principal, current_principal
from app.services.commercial_playbook import add_assignment
from app.services.commercial_knowledge import authorize_sources

router = APIRouter(prefix="/api/commercial/opportunities/{oid}/policy-checks", tags=["commercial-policy"])
DB = Annotated[Session, Depends(get_db)]
Actor = Annotated[Principal, Depends(current_principal)]
Dim = Literal["region", "subject", "industry", "window", "materials"]
Text = Annotated[str, Field(min_length=1, max_length=800, pattern=r"\S")]
LABELS = {
    "region": "地域",
    "subject": "申报主体",
    "industry": "行业",
    "window": "申报窗口",
    "materials": "申报材料",
}


class Criterion(StrictModel):
    dimension: Dim
    state: Literal["met", "failed", "unknown"]
    reason: Text
    quote: str | None = Field(default=None, min_length=1, max_length=2000)
    span_id: UUID | None = None
    owner_id: UUID | None = None


class PolicyCheck(StrictModel):
    idempotency_key: str = Field(min_length=1, max_length=120)
    signal_id: UUID
    revision_id: UUID
    subject: Text
    region: Text
    industry: Text
    as_of: date
    criteria: list[Criterion] = Field(min_length=5, max_length=5)
    window_start: date | None = None
    window_end: date | None = None

    @model_validator(mode="after")
    def complete(self):
        if {c.dimension for c in self.criteria} != set(LABELS):
            raise ValueError("Include one check per policy dimension")
        if self.window_start and self.window_end and self.window_start > self.window_end:
            raise ValueError("Invalid policy window")
        for c in self.criteria:
            if bool(c.quote) != bool(c.span_id) or (c.state != "unknown" and not c.span_id):
                raise ValueError("A supported finding requires an exact source span and quote")
        return self


def date_in_text(d, text):
    dates = re.findall(r"(?<!\d)(\d{4})[-./年](\d{1,2})[-./月](\d{1,2})(?!\d)日?", text)
    return any(tuple(map(int, parts)) == (d.year, d.month, d.day) for parts in dates)


def validate(db, actor, opp, command):
    signal = _signal(db, actor, command.signal_id, opp.space_id)
    if signal["kind"] != "policy":
        raise HTTPException(422, "Select a policy source")
    if signal["revision_id"] != str(command.revision_id):
        raise HTTPException(409, "Policy source changed. Review the new version.")
    fragments = {s["id"]: s["text"] for s in signal["spans"]}
    for c in command.criteria:
        if c.owner_id:
            _owner(db, actor, opp.space_id, c.owner_id)
        if c.span_id and (str(c.span_id) not in fragments or c.quote not in fragments[str(c.span_id)]):
            raise HTTPException(422, "Quote is missing from the selected source span")
        if c.dimension != "window":
            continue
        if any(d and not date_in_text(d, c.quote or "") for d in (command.window_start, command.window_end)):
            raise HTTPException(422, "The application dates must occur in the cited source")
        outside = (command.window_start and command.as_of < command.window_start) or (
            command.window_end and command.as_of > command.window_end
        )
        if c.state == "met" and (outside or not (command.window_start and command.window_end)):
            raise HTTPException(422, "Unverified or closed application window")
    return signal


@router.post("")
def save(oid: UUID, payload: PolicyCheck, db: DB, actor: Actor):
    opp = _opportunity(db, actor, oid, "reviewer")
    signal = validate(db, actor, opp, payload)

    def create(record_id, _old):
        data = payload.model_dump(mode="json", exclude={"idempotency_key"})
        for condition in data["criteria"]:
            if condition["state"] == "unknown" and condition["owner_id"]:
                dim = condition["dimension"]
                assignment = add_assignment(
                    db,
                    actor,
                    oid,
                    origin_key=f"policy:{record_id}:{dim}",
                    title=f"核实政策条件 · {LABELS[dim]}",
                    owner_id=UUID(condition["owner_id"]),
                )
                condition["assignment_id"] = str(assignment.id)
        states = {c.state for c in payload.criteria}
        data["outcome"] = (
            "not_applicable"
            if "failed" in states
            else "needs_verification"
            if "unknown" in states
            else "ready_for_review"
        )
        data["policy_title"] = signal["title"]
        return data

    return records.write(
        db,
        actor,
        space_id=opp.space_id,
        opportunity_id=oid,
        kind="policy_check",
        object_key=records.new_object_key(oid, actor, payload.idempotency_key),
        command=payload,
        expected=0,
        create_data=create,
    )


@router.get("")
def listing(oid: UUID, db: DB, actor: Actor):
    opp = _opportunity(db, actor, oid)
    visible = []
    for item in records.documents(db, actor, opp.space_id, "policy_check", oid):
        data = item["data"]
        try:
            current = _signal(db, actor, UUID(data["signal_id"]), opp.space_id)
            refs = [
                {
                    **{k: data[k] for k in ("signal_id", "revision_id")},
                    "span_id": c["span_id"],
                    "quote": c["quote"],
                }
                for c in data["criteria"]
                if c["span_id"]
            ]
            authorize_sources(db, actor, opp.space_id, refs, allow_historical=True)
            from app.services.commercial_field_checks import _policy_source
            replacement = _policy_source(db, actor, opp, UUID(item["id"]))
        except HTTPException as exc:
            if exc.status_code in (403, 404):
                continue
            raise
        visible.append({**item, "needs_source_review": (bool(replacement) or current["revision_id"] != data["revision_id"])})
    return {"items": visible}
