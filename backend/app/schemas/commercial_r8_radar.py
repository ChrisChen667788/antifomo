from typing import Annotated, Literal
from uuid import UUID
from pydantic import Field, model_validator
from app.schemas.commercial_workspace import StrictModel
from app.schemas.commercial_r7_radar import RevisionWrite, Reason

Term = Annotated[str, Field(max_length=100)]
Kind = Literal["", "procurement", "policy", "industry", "company"]


class Filters(StrictModel):
    kind: Kind = ""
    buyer: Term = ""
    region: Term = ""
    industry: Term = ""


class SaveView(RevisionWrite):
    name: Annotated[str, Field(min_length=1, max_length=60, pattern=r"\S")]
    filters: Filters


class Impact(RevisionWrite):
    impact_key: str = Field(min_length=64, max_length=64)
    bid_revision: int = Field(ge=1)
    disposition: Literal["pending", "adjusted", "unaffected"]
    next_step: Reason


class Claim(StrictModel):
    claim_id: UUID | None = None
    statement: Reason
    signal_id: UUID | None = None
    revision_id: UUID | None = None
    span_id: UUID | None = None

    @model_validator(mode="after")
    def complete_pin(self):
        if sum(
            value is not None
            for value in (self.signal_id, self.revision_id, self.span_id)
        ) not in (0, 3):
            raise ValueError("引用必须同时指定公告、修订与段落")
        return self


class Brief(RevisionWrite):
    title: Reason
    claims: list[Claim] = Field(min_length=1, max_length=30)


class ReviewBrief(RevisionWrite):
    decision: Literal["approved", "returned"]
    reason: Reason
