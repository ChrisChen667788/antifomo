from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, model_validator

from app.schemas.commercial_workspace import StrictModel

Reason = Annotated[str, Field(min_length=1, max_length=400, pattern=r"\S")]


class RevisionWrite(StrictModel):
    expected_revision: int = Field(ge=0)
    idempotency_key: str = Field(min_length=1, max_length=120)


class CoveragePeriod(RevisionWrite):
    source_id: UUID
    start: date
    end: date
    manifest_ref: Reason
    expected_urls: list[Annotated[str, Field(min_length=1, max_length=2048)]] = Field(
        max_length=200
    )

    @model_validator(mode="after")
    def valid_period(self):
        if self.start > self.end or (self.end - self.start).days > 365:
            raise ValueError("核查周期应在一年以内，结束日期不能早于开始日期")
        return self


class PolicyAction(RevisionWrite):
    check_id: UUID
    owner_id: UUID
    next_step: Reason
    disposition: Literal["investigate", "pursue", "archive"]


class BidDecision(RevisionWrite):
    bid_id: UUID
    bid_revision: int = Field(ge=1)
    outcome: Literal["recommend", "hold", "decline"]
    reason: Reason
    owner_id: UUID
    failed_row_ids: list[UUID] = Field(default_factory=list, max_length=300)
