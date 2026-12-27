from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, StringConstraints, model_validator

from app.schemas.commercial_r7_service import Command, FrozenItem

from app.schemas.commercial_workspace import StrictModel

Line = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1200)
]


class ScopeChange(Command):
    scope: FrozenItem
    field: Literal["deliverable", "prerequisites", "exclusions", "acceptance_criteria"]
    proposed: Line
    impact: Line


class ScopeDecision(Command):
    action: Literal["approve", "return"]
    boundary: Line


class ScopeAmend(Command):
    action: Literal["resubmit"]
    proposed: Line
    impact: Line


class Risk(Command):
    title: Line
    owner_id: UUID
    probability: int = Field(ge=1, le=5, strict=True)
    impact: int = Field(ge=1, le=5, strict=True)
    mitigation: Line
    due_on: date


class RiskEvidence(Command):
    action: Literal["submit"]
    scope: FrozenItem
    result: Line


class RiskReview(Command):
    action: Literal["close", "return"]
    finding: Line


class TicketPin(StrictModel):
    id: UUID
    revision: int = Field(ge=1)


class Recurrence(Command):
    cases: list[TicketPin] = Field(min_length=2, max_length=12)
    title: Line
    cause: Line
    corrective_action: Line
    unknowns: Line

    @model_validator(mode="after")
    def distinct_tickets(self):
        if len({pin.id for pin in self.cases}) != len(self.cases):
            raise ValueError("Choose distinct service cases")
        return self


class Observation(Command):
    action: Literal["observe"]
    start_on: date
    end_on: date
    criterion: Line

    @model_validator(mode="after")
    def ordered_dates(self):
        if self.end_on < self.start_on:
            raise ValueError("End date precedes start date")
        return self


class ObservationResult(Command):
    action: Literal["verified", "recurred"]
    observed_on: date
    finding: Line
    case: TicketPin | None = None

    @model_validator(mode="after")
    def require_event(self):
        if (self.action == "recurred") != (self.case is not None):
            raise ValueError("Select a case when recording a recurrence")
        return self
