from typing import Literal
from uuid import UUID
from pydantic import AwareDatetime, Field, model_validator
from app.schemas.commercial_workspace import StrictModel
from app.schemas.commercial_business import EvidenceRef
from app.schemas.commercial_bid import Amendment

Purpose = Literal["internal", "customer", "service"]


class Project(StrictModel):
    title: str = Field(min_length=1, max_length=240)
    delivery_owner_id: UUID
    idempotency_key: str = Field(min_length=1, max_length=120)


class AnswerPin(StrictModel):
    entry_id: UUID
    entry_revision: int = Field(ge=1)


class BidPin(StrictModel):
    bid_id: UUID
    bid_revision: int = Field(ge=1)
    row_id: UUID


class Handoff(Amendment):
    title: str = Field(min_length=1, max_length=240)
    deliverable: str = Field(min_length=1, max_length=4000)
    owner_id: UUID
    prerequisites: str = Field(default="", max_length=3000)
    exclusions: str = Field(default="", max_length=3000)
    acceptance_criteria: str = Field(min_length=1, max_length=3000)
    source: AnswerPin | BidPin
    source_quote: str = Field(default="", max_length=2000)
    audience: Literal["internal", "customer"] = "internal"
    milestone: str = Field(default="", max_length=240)
    due_at: AwareDatetime | None = None


class Review(Amendment):
    decision: Literal["accept", "approve", "return"]
    reason: str = Field(min_length=1, max_length=2000)


class Change(Amendment):
    item_id: UUID
    field: Literal["deliverable", "prerequisites", "exclusions", "acceptance_criteria", "milestone"]
    new_value: str = Field(min_length=1, max_length=4000)
    impact: str = Field(min_length=1, max_length=2000)


class FieldMetric(StrictModel):
    poc_id: UUID
    revision: int = Field(ge=1)
    metric_index: int = Field(ge=0)
    observed_value: float = Field(allow_inf_nan=False)
    comparison: Literal["at_least", "at_most", "equal"]


class TestRecord(Amendment):
    poc_metric: FieldMetric | None = None
    environment: str = Field(min_length=1, max_length=2000)
    observed: str | None = Field(default=None, min_length=1, max_length=3000)
    outcome: Literal["pass", "fail"]
    evidence: EvidenceRef

    @model_validator(mode="after")
    def require_observation(self):
        if self.poc_metric is None and not self.observed:
            raise ValueError("Record the observed result or link a measured POC value")
        return self


class Receipt(Amendment):
    signer_name: str = Field(min_length=1, max_length=160)
    channel: Literal["signed_document", "customer_email"]
    attachment_id: UUID
    quote: str = Field(min_length=1, max_length=3000)
    confirmed_at: AwareDatetime


class Signature(Amendment):
    signer_id: str = Field(min_length=1, max_length=100, pattern=r"^[A-Za-z0-9._@-]+$")
    signature: str = Field(min_length=1, max_length=16000)


class Freeze(Amendment):
    purpose: Purpose
    reason: str = Field(min_length=1, max_length=2000)
