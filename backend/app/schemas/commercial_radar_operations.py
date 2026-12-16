from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, field_validator, model_validator

from app.schemas.commercial_intelligence import Strict

Term = Annotated[str, Field(min_length=1, max_length=100)]


class Interest(Strict):
    name: str = Field(min_length=1, max_length=120)
    source_ids: list[UUID] = Field(min_length=1, max_length=64)
    industries: list[Term] = Field(default_factory=list, max_length=24)
    regions: list[Term] = Field(default_factory=list, max_length=24)
    capabilities: list[Term] = Field(default_factory=list, max_length=24)
    qualifications: list[Term] = Field(default_factory=list, max_length=24)
    enabled: bool = True
    idempotency_key: str = Field(min_length=1, max_length=120)

    @field_validator(
        "source_ids", "industries", "regions", "capabilities", "qualifications"
    )
    @classmethod
    def unique(cls, values):
        return list(dict.fromkeys(values))

    @model_validator(mode="after")
    def criteria_present(self):
        if not any(
            (self.industries, self.regions, self.capabilities, self.qualifications)
        ):
            raise ValueError("Select at least one interest or qualification.")
        return self


class InterestEdit(Interest):
    expected_revision: int = Field(ge=1)


class RefreshInterest(Strict):
    expected_revision: int = Field(ge=1)
    idempotency_key: str = Field(min_length=1, max_length=120)


class IntentDecision(Strict):
    intent_revision: UUID
    notice_revision: UUID | None = None
    lot_id: Term | None = None
    decision: Literal["track", "untrack", "confirm", "withdraw"]
    expected_revision: int = Field(ge=0)
    idempotency_key: str = Field(min_length=1, max_length=120)
