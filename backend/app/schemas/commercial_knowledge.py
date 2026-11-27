from datetime import datetime
from typing import Literal
from uuid import UUID
from pydantic import Field, field_validator, model_validator
from app.schemas.commercial_workspace import StrictModel
from app.schemas.commercial_business import EvidenceRef


class MigratedReference(StrictModel):
    migration_item_id: UUID


class KnowledgeCommand(StrictModel):
    space_id: UUID
    opportunity_id: UUID | None = None
    expected_revision: int = Field(ge=0)
    idempotency_key: str = Field(min_length=1, max_length=120)


class KnowledgeEdit(KnowledgeCommand):
    title: str = Field(min_length=1, max_length=240)
    body: str = Field(min_length=1, max_length=15000)
    scenario: str = Field(min_length=1, max_length=1000)
    product_version: str = Field(min_length=1, max_length=160)
    usage_scope: Literal["space", "project", "owner"]
    expires_at: datetime
    effective_at: datetime | None = None
    owner_id: UUID | None = None
    sources: list[MigratedReference | EvidenceRef] = Field(min_length=0, max_length=30)
    subject_name: str = Field(default="", max_length=200)
    subject_type: Literal["own", "competitor", "partner"] | None = None
    claim_type: Literal["unknown", "public_fact", "tested", "candidate", "customer_confirmed"] | None = None
    evidence_type: Literal["source_statement", "case", "credential", "measurement", "customer_confirmation"] = (
        "source_statement"
    )
    limitations: str = Field(default="", max_length=2000)
    verification_step: str = Field(default="", max_length=2000)
    partner_responsibility: str = Field(default="", max_length=1000)

    @field_validator("effective_at", "expires_at")
    @classmethod
    def zoned(cls, value):
        if value is not None and value.tzinfo is None:
            raise ValueError("Timestamps require a timezone")
        return value

    @model_validator(mode="after")
    def range_and_scope(self):
        if self.usage_scope == "project" and not self.opportunity_id:
            raise ValueError("Project scope requires an opportunity")
        if self.effective_at and self.effective_at >= self.expires_at:
            raise ValueError("Expiry must follow effective date")
        return self


class KnowledgeReview(KnowledgeCommand):
    decision: Literal["approve", "reject", "revoke"]
    reason: str = Field(min_length=1, max_length=2000)
