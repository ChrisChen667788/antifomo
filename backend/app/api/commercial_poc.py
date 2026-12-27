"""Reproducible route comparison; measured values are distinct from acceptance targets."""

from typing import Annotated, Literal
from decimal import Decimal
import re
from unicodedata import normalize
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field, ValidationError, model_validator
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.services import commercial_poc_start as starting
from app.schemas.commercial_business import EvidenceRef
from app.schemas.commercial_workspace import StrictModel
from app.services import commercial_work_record as records
from app.services.commercial_business import _opportunity, _owner
from app.services.commercial_identity import Principal, current_principal
from app.services.commercial_knowledge import authorize_sources

router = APIRouter(prefix="/api/commercial/opportunities/{oid}/pocs", tags=["commercial-delivery-poc"])
DB = Annotated[Session, Depends(get_db)]
Actor = Annotated[Principal, Depends(current_principal)]
Text = Annotated[str, Field(min_length=1, max_length=1500, pattern=r"\S")]
Number = Annotated[float, Field(allow_inf_nan=False)]


class Route(StrictModel):
    route: Literal["process", "data", "ai"]
    decision: Literal["selected", "deferred", "excluded"]
    reason: Text


class Measurement(StrictModel):
    metric: Text
    threshold: Number
    comparison: Literal["at_least", "at_most", "equal"] | None = None
    unit: str = Field(min_length=1, max_length=100)
    observed: Number | None = None
    evidence: EvidenceRef | None = None

    @model_validator(mode="after")
    def observed_requires_evidence(self):
        if self.observed is not None and not self.evidence:
            raise ValueError("A measured value must reference a test record")
        if self.observed is not None:
            excerpt = normalize("NFKC", self.evidence.quote)
            number = r"(?<![\d.])([+-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:[eE][+-]?\d+)?)"
            unit = normalize("NFKC", self.unit.strip())
            if not unit:
                raise ValueError("A measurement requires a unit")
            alternatives = {
                "ms": ("ms", "毫秒"),
                "毫秒": ("ms", "毫秒"),
                "s": ("s", "秒"),
                "秒": ("s", "秒"),
                "%": ("%",),
                "百分比": ("%",),
            }.get(unit, (unit,))
            unit_text = "(?:" + "|".join(re.escape(u) for u in alternatives) + r")(?![a-zA-Z0-9/])"
            # Accept inline values and common unit-labelled columns such as 响应时长(ms)：89.5.
            inline = re.findall(number + r"\s*" + unit_text, excerpt)
            labelled = re.findall(r"[（(]\s*" + unit_text + r"\s*[)）]\s*[:=]\s*" + number, excerpt)
            if not any(Decimal(n.replace(",", "")) == Decimal(str(self.observed)) for n in inline + labelled):
                raise ValueError(
                    "The observed value and its unit must occur together in the cited test record"
                )
        return self


class Proposal(StrictModel):
    idempotency_key: str = Field(min_length=1, max_length=120)
    title: Text
    sample: Text
    environment: Text
    data_scale: Text
    interfaces: Text
    compute: Text
    network: Text
    acceptance: Text
    rollback: Text
    owner_id: UUID
    scope: Literal["internal", "customer"]
    routes: list[Route] = Field(min_length=3, max_length=3)
    measurements: list[Measurement] = Field(min_length=1, max_length=40)

    @model_validator(mode="after")
    def compare_routes(self):
        if {r.route for r in self.routes} != {"process", "data", "ai"}:
            raise ValueError("Compare process, data and AI using the same sample")
        return self


class Review(StrictModel):
    expected_revision: int = Field(ge=1)
    idempotency_key: str = Field(min_length=1, max_length=120)
    reason: Text


class ObservedValue(StrictModel):
    expected_revision: int = Field(ge=1)
    idempotency_key: str = Field(min_length=1, max_length=120)
    metric_index: int = Field(ge=0)
    observed: Number
    evidence: EvidenceRef


def check_sources(db, actor, opp, data, *, historical):
    refs = [m["evidence"] for m in data["measurements"] if m.get("evidence")]
    return authorize_sources(db, actor, opp.space_id, refs, allow_historical=historical)


def pinned_poc(db, actor, opp, poc_id, revision, purpose):
    _, state = records.lookup(db, actor, opp.space_id, "poc", poc_id, opp.id, revision)
    if state.data["status"] != "approved" or (purpose == "customer" and state.data["scope"] != "customer"):
        raise HTTPException(403, "POC revision has no approval for this audience")
    if state.data["scope"] == "customer":
        starting.require_start(db, actor, opp, poc_id, state.data.get("start_poc_revision", 0))
    check_sources(db, actor, opp, state.data, historical=True)
    return state.data


@router.get("")
def listing(oid: UUID, db: DB, actor: Actor):
    opp = _opportunity(db, actor, oid)
    items = []
    for item in records.documents(db, actor, opp.space_id, "poc", oid):
        try:
            fresh = check_sources(db, actor, opp, item["data"], historical=True)
        except HTTPException as exc:
            if exc.status_code in (403, 404):
                continue
            raise
        items.append({**item, "source_changed": not fresh})
    return {"items": items}


@router.post("")
def save(oid: UUID, payload: Proposal, db: DB, actor: Actor):
    opp = _opportunity(db, actor, oid, "reviewer")
    _owner(db, actor, opp.space_id, payload.owner_id)
    if payload.scope == "customer" and any(m.observed is not None for m in payload.measurements):
        raise HTTPException(409, "客户验证需先启动再填实测值")
    data = payload.model_dump(mode="json", exclude={"idempotency_key"})
    check_sources(db, actor, opp, data, historical=False)
    return records.write(
        db,
        actor,
        space_id=opp.space_id,
        opportunity_id=oid,
        kind="poc",
        object_key=records.new_object_key(oid, actor, payload.idempotency_key),
        command=payload,
        expected=0,
        create_data=lambda _id, _old: {**data, "author_id": str(actor.user_id), "status": "draft"},
    )


@router.post("/{poc_id}/measurements")
def measure(oid: UUID, poc_id: UUID, payload: ObservedValue, db: DB, actor: Actor):
    opp = _opportunity(db, actor, oid, "reviewer")
    record, current = records.lookup(db, actor, opp.space_id, "poc", poc_id, oid)
    if str(actor.user_id) not in (current.data["owner_id"], current.data["author_id"]):
        raise HTTPException(403, "Only the POC owner or author may record measurements")
    check_sources(db, actor, opp, current.data, historical=True)

    version = current.data.get("start_poc_revision", payload.expected_revision)
    if current.data["scope"] == "customer":
        start = starting.require_start(db, actor, opp, poc_id, version)

    def record_observation(_id, previous):
        measurements = list(previous["measurements"])
        if payload.metric_index >= len(measurements):
            raise HTTPException(422, "Choose a metric from this POC revision")
        try:
            value = Measurement.model_validate(
                {
                    **measurements[payload.metric_index],
                    "observed": payload.observed,
                    "evidence": payload.evidence,
                }
            )
        except ValidationError as exc:
            raise HTTPException(422, "Cite the measured value and its unit in the test record") from exc
        measurements[payload.metric_index] = value.model_dump(mode="json")
        revised = {
            **previous,
            "measurements": measurements,
            "author_id": str(actor.user_id),
            "status": "draft",
        }
        if previous["scope"] == "customer":
            revised.update(start_id=start["id"], start_poc_revision=version, start_revision=start["revision"])
        revised.pop("reviewer_id", None)
        revised.pop("review_reason", None)
        check_sources(db, actor, opp, revised, historical=False)
        return revised

    saved = records.write(
        db,
        actor,
        space_id=opp.space_id,
        opportunity_id=oid,
        kind=record.kind,
        object_key=record.object_key,
        command=payload,
        expected=payload.expected_revision,
        create_data=record_observation,
    )
    check_sources(db, actor, opp, saved["data"], historical=True)
    return saved


@router.post("/{poc_id}/review")
def review(oid: UUID, poc_id: UUID, payload: Review, db: DB, actor: Actor):
    opp = _opportunity(db, actor, oid, "editor")
    record, current = records.lookup(db, actor, opp.space_id, "poc", poc_id, oid)
    if current.data["author_id"] == str(actor.user_id):
        raise HTTPException(403, "A different reviewer must approve a POC")
    check_sources(db, actor, opp, current.data, historical=False)

    if current.data["scope"] == "customer":
        starting.require_start(db, actor, opp, poc_id, current.data.get("start_poc_revision", 0))
        if any(m.get("observed") is None for m in current.data["measurements"]):
            raise HTTPException(409, "补齐实测值后再评审结果")

    def approve(_id, previous):
        if previous["status"] != "draft":
            raise HTTPException(409, "This POC already has a review")
        return {
            **previous,
            "status": "approved",
            "reviewer_id": str(actor.user_id),
            "review_reason": payload.reason,
        }

    return records.write(
        db,
        actor,
        space_id=opp.space_id,
        opportunity_id=oid,
        kind=record.kind,
        object_key=record.object_key,
        command=payload,
        expected=payload.expected_revision,
        create_data=approve,
        role="editor",
    )

@router.get("/{poc_id}/start")
def start_info(oid: UUID, poc_id: UUID, db: DB, actor: Actor):
    return {"item": starting.current(db, actor, _opportunity(db, actor, oid), poc_id)}


@router.post("/{poc_id}/start")
def start(oid: UUID, poc_id: UUID, payload: starting.Start, db: DB, actor: Actor):
    return starting.apply(db, actor, _opportunity(db, actor, oid, "reviewer"), poc_id, payload)
