from datetime import datetime
from typing import Literal
from uuid import UUID
from pydantic import AwareDatetime, Field, model_validator
from app.schemas.commercial_business import EvidenceRef
from app.schemas.commercial_workspace import StrictModel

DateKind = Literal["question", "submission", "registration", "opening"]
Purpose = Literal["internal", "bid_response"]


class NewBid(StrictModel):
    package_key: str = Field(min_length=1, max_length=120)
    title: str = Field(min_length=1, max_length=240)
    idempotency_key: str = Field(min_length=1, max_length=120)


class Amendment(StrictModel):
    expected_revision: int = Field(ge=1)
    idempotency_key: str = Field(min_length=1, max_length=120)


class NewRequirement(Amendment):
    label: str = Field(min_length=1, max_length=300)
    category: Literal["hard_gate", "scoring", "document"]
    quote: str = Field(min_length=1, max_length=2500)
    evidence: EvidenceRef | None = None
    attachment_id: UUID | None = None
    page_no: int | None = Field(default=None, ge=1)
    owner_id: UUID | None = None
    reviewer_id: UUID | None = None
    deadline_kind: Literal["question", "submission", "registration", "opening", "none"] = "none"
    gap: str = Field(default="", max_length=1500)

    @model_validator(mode="after")
    def basis(self):
        if bool(self.evidence) == bool(self.attachment_id):
            raise ValueError("Provide one source span or one attachment version")
        return self


class Respond(Amendment):
    action: Literal["edit", "submit", "approve", "return"]
    response: str | None = Field(default=None, max_length=12000)
    gap: str | None = Field(default=None, max_length=2000)
    owner_id: UUID | None = None
    reviewer_id: UUID | None = None
    entry_id: UUID | None = None
    entry_revision: int | None = Field(default=None, ge=1)
    proof_evidence: EvidenceRef | None = None
    reason: str = Field(default="", max_length=2000)

    @model_validator(mode="after")
    def citation(self):
        if bool(self.entry_id) != bool(self.entry_revision):
            raise ValueError("Pin both knowledge ID and version")
        return self


class Correction(Amendment):
    kind: Literal["question", "submission", "registration", "opening", "termination", "requirements"]
    evidence: EvidenceRef
    affected_row_ids: list[UUID] = Field(default_factory=list, max_length=300)
    raw_text: str = Field(min_length=1, max_length=2000)
    at: AwareDatetime | None = None
    reason: str = Field(default="", max_length=1000)


class Freeze(Amendment):
    purpose: Purpose
    decision: Literal["freeze", "defer", "partner"]
    reason: str = Field(min_length=1, max_length=2000)
