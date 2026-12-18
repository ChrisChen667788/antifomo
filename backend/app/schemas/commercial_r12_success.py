"""Customer success plans, operating measures, internal renewal decisions and handovers."""

from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, StringConstraints, model_validator

from app.schemas.commercial_r7_service import Command
from app.schemas.commercial_impact import Submit, Decide, Improve
from app.schemas.commercial_r9_delivery import TicketPin

Text = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1200)
]
Label = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)
]
Lines = Annotated[list[Label], Field(min_length=1, max_length=16)]
Count = Annotated[int, Field(ge=0, le=1_000_000_000, strict=True)]
Percent = Annotated[int, Field(ge=1, le=100, strict=True)]


class Plan(Command):
    ticket: TicketPin
    title: Label
    commitments: Lines


class Check(Command):
    action: Literal["check"]
    item: UUID
    finding: Literal["met", "gap"]
    evidence: Text


class Targets(Command):
    action: Literal["targets"]
    adoption: Percent
    reliability: Percent


class Observe(Command):
    action: Literal["observe"]
    observed_on: date
    active: Count
    eligible: Count
    successful: Count
    requests: Count
    evidence: Text

    @model_validator(mode="after")
    def valid_denominators(self):
        if (
            not self.eligible
            or not self.requests
            or self.active > self.eligible
            or self.successful > self.requests
        ):
            raise ValueError("两个总体都必须大于零，达标数不能超过对应总体")
        return self


class Calendar(Command):
    action: Literal["calendar"]
    expires_on: date
    notice_days: Annotated[int, Field(ge=0, le=730, strict=True)]
    lead_days: Annotated[int, Field(ge=1, le=365, strict=True)]
    reference: Text


class Intervention(Command):
    action: Literal["intervention"]
    issue: Label
    measure: Text
    owner_id: UUID
    due_on: date


class Complete(Command):
    action: Literal["complete"]
    item: UUID
    result: Text
    evidence: Text


class Verify(Command):
    action: Literal["verify"]
    item: UUID
    verdict: Literal["confirm", "return"]
    reason: Text


class Notice(Command):
    action: Literal["notice", "acknowledge"]
    evidence: Text


class Value(Command):
    action: Literal["value"]
    conclusion: Text


class Review(Command):
    action: Literal["review_value", "review_decision", "coach"]
    verdict: Literal["confirm", "return"]
    reason: Text


class Propose(Command):
    action: Literal["propose"]
    choice: Literal["renew", "adjust", "exit"]
    reason: Text


class Handoff(Command):
    action: Literal["handoff"]
    owner_id: UUID
    checklist: Lines
    scenario: Text


class Receive(Command):
    action: Literal["receive"]
    item: UUID
    evidence: Text


class Answer(Command):
    action: Literal["answer"]
    response: Text


class Reassign(Command):
    action: Literal["reassign"]
    item: UUID
    owner_id: UUID
    reason: Text


class DelegateCoach(Command):
    action: Literal["delegate_coach"]
    owner_id: UUID
    reason: Text


Operation = Annotated[
    Check
    | Targets
    | Observe
    | Calendar
    | Intervention
    | Complete
    | Verify
    | Notice
    | Value
    | Review
    | Propose
    | Handoff
    | Receive
    | Answer
    | Reassign
    | DelegateCoach
    | Submit
    | Decide
    | Improve,
    Field(discriminator="action"),
]
