"""Team pursuit notebook. Each command has its own business input contract."""

from typing import Annotated, Literal
from uuid import UUID
from fastapi import APIRouter
from pydantic import AwareDatetime, Field, model_validator

from app.api.commercial_r8_radar import DB, Actor
from app.schemas.commercial_workspace import StrictModel
from app.schemas.commercial_business import EvidenceRef
from app.services import commercial_r11_pursuit as service

router = APIRouter(
    prefix="/api/commercial/opportunities/{oid}/pursuit", tags=["commercial-pursuit"]
)
Text = Annotated[str, Field(min_length=1, max_length=1000)]
Label = Annotated[str, Field(min_length=1, max_length=160)]
Score = Annotated[int, Field(ge=1, le=5)]
Pct = Annotated[int, Field(ge=0, le=100)]


class Command(StrictModel):
    expected_revision: int = Field(ge=0)
    idempotency_key: str = Field(min_length=1, max_length=120)


class Pinned(Command):
    evidence: EvidenceRef


class Hypothesis(Pinned):
    action: Literal["hypothesis"]
    claim: Text
    falsifier: Text


class Verify(Pinned):
    action: Literal["verify"]
    target: UUID
    result: Literal["supported", "refuted", "inconclusive"]
    finding: Text


class Question(Command):
    action: Literal["question"]
    target: UUID
    stakeholder: Label
    question: Text


class Answer(Command):
    action: Literal["answer"]
    target: UUID
    respondent: Label
    answer: Text
    evidence: EvidenceRef | None = None


class Alternative(Pinned):
    action: Literal["alternative"]
    criterion: Label
    option: Label
    type: Literal["ours", "rival", "status_quo"]
    assessment: Text
    rating: Score


class Tradeoff(Command):
    action: Literal["tradeoff"]
    preferred: UUID
    other: UUID
    reason: Text


class Rebuttal(Pinned):
    action: Literal["rebuttal"]
    objection: Text
    response: Text
    limit: Text


class Review(Command):
    action: Literal["review_rebuttal"]
    target: UUID
    result: Literal["approved", "revise"]
    reason: Text


class Gate(Pinned):
    action: Literal["gate"]
    requirement: Literal["eligibility", "capacity", "commercial"]
    result: Literal["pass", "unknown", "fail"]
    reason: Text


class Decide(Command):
    action: Literal["decide"]
    result: Literal["go", "no_go", "hold"]
    reason: Text


class Schedule(Pinned):
    action: Literal["schedule"]
    deadline: AwareDatetime
    qualification_owner: UUID
    review_owner: UUID
    submission_owner: UUID
    qualification_hours: int = Field(ge=1, le=720)
    review_hours: int = Field(ge=1, le=720)
    submission_hours: int = Field(ge=1, le=720)


class Step(Command):
    action: Literal["finish_step"]
    step: Literal["qualification", "review", "submission"]
    note: Text


class Gap(Pinned):
    action: Literal["gap"]
    issue: Text
    impact: Score
    due_at: AwareDatetime
    owner_id: UUID


class ReassignGap(Command):
    action: Literal["reassign_gap"]
    target: UUID
    owner_id: UUID
    reason: Text


class Resolve(Pinned):
    action: Literal["resolve"]
    target: UUID
    resolution: Text


class Exchange(Pinned):
    action: Literal["exchange"]
    concession: Text
    requested_return: Text
    cost: int = Field(ge=0, le=10**12)
    floor: int = Field(ge=0, le=10**12)


class Offer(Command):
    action: Literal["assess_exchange"]
    target: UUID
    offered_return: int = Field(ge=0, le=10**12)
    note: Text


class Forecast(Pinned):
    action: Literal["forecast"]
    low: Pct
    estimate: Pct
    high: Pct
    driver: Text

    @model_validator(mode="after")
    def ordered(self):
        if not self.low <= self.estimate <= self.high:
            raise ValueError("赢面估计应在上下界之间")
        return self


class Retrospect(Pinned):
    action: Literal["retrospect"]
    lesson: Text
    next_test: Text


Action = Annotated[
    Hypothesis
    | Verify
    | Question
    | Answer
    | Alternative
    | Tradeoff
    | Rebuttal
    | Review
    | Gate
    | Decide
    | Schedule
    | Step
    | Gap
    | Resolve
    | ReassignGap
    | Exchange
    | Offer
    | Forecast
    | Retrospect,
    Field(discriminator="action"),
]


@router.get("")
def read(oid: UUID, db: DB, actor: Actor):
    return service.read(db, actor, oid)


@router.post("")
def act(oid: UUID, command: Action, db: DB, actor: Actor):
    return service.act(db, actor, oid, command)
