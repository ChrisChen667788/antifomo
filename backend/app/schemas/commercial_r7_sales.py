from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, Field, model_validator

from app.schemas.commercial_workspace import StrictModel


Text = Annotated[str, Field(min_length=1, max_length=1800, pattern=r"\S")]


class SalesCommand(StrictModel):
    idempotency_key: str = Field(min_length=1, max_length=120, pattern=r"\S")


class RevisionCommand(SalesCommand):
    expected_revision: int = Field(ge=1)


class CoachingDebrief(RevisionCommand):
    gap_key: str = Field(min_length=1, max_length=60)
    reflection: Text
    next_action: str = Field(min_length=1, max_length=400, pattern=r"\S")
    owner_id: UUID
    due_at: AwareDatetime


class BidFocus(StrictModel):
    bid_id: UUID
    target: UUID
    stamp: str = Field(pattern=r"^[a-f0-9]{64}$")
    role: Literal["sales", "sa", "delivery"]


class Objection(SalesCommand):
    bid_focus: BidFocus | None = None
    objection: Text
    unresolved: Text
    entry_id: UUID | None = None
    entry_revision: int | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def complete_reference(self):
        if (self.entry_id is None) != (self.entry_revision is None):
            raise ValueError("Select a complete knowledge revision")
        if self.bid_focus and not self.entry_id:
            raise ValueError("验收子项需要关联竞品依据")
        return self


class ReviseObjection(Objection):
    expected_revision: int = Field(ge=1)
