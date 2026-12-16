"""Inputs for an opportunity's acceptance lots and their evidence trail."""

from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, Field, StringConstraints, model_validator

from app.schemas.commercial_r7_service import Command, FrozenItem
from app.schemas.commercial_r9_delivery import TicketPin

Text = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=800)
]
Label = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=140)
]
Hash = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
Count = Annotated[int, Field(ge=1, le=1_000_000, strict=True)]
Amount = Annotated[float, Field(ge=0, le=1e15, allow_inf_nan=False)]


class Lot(Command):
    scope: FrozenItem
    title: Label
    boundary: Text


class Dependency(Command):
    action: Literal["dependency"]
    requirement: Text
    owner_id: UUID


class VerifyDependency(Command):
    action: Literal["verify_dependency"]
    dependency_id: UUID
    proof: Text


class ReassignDependency(Command):
    action: Literal["reassign_dependency"]
    dependency_id: UUID
    owner_id: UUID
    reason: Text


class Conditions(Command):
    sample_ids: list[Label] = Field(min_length=1, max_length=10000)
    environment: Text
    script_version: Label

    @model_validator(mode="after")
    def unique_ids(self):
        if len(set(self.sample_ids)) != len(self.sample_ids):
            raise ValueError("同一批次的样本编号须唯一")
        return self


class Protocol(Conditions):
    route: Literal["process", "data", "ai"]
    poc_id: UUID | None = None
    poc_revision: int | None = Field(None, ge=1)
    sample_name: Text
    baseline_minutes: float = Field(gt=0, le=1e6, allow_inf_nan=False)

    action: Literal["protocol"]
    population: Text
    sample_size: Count
    minimum_percent: Annotated[int, Field(ge=1, le=100, strict=True)]


class Sample(Conditions):
    action: Literal["sample", "retest", "verify_sample"]
    workflow_minutes: float = Field(gt=0, le=1e6, allow_inf_nan=False)
    tested: Count
    passed: Annotated[int, Field(ge=0, le=1_000_000, strict=True)]
    proof: Text

    @model_validator(mode="after")
    def valid_count(self):
        if self.passed > self.tested:
            raise ValueError("合格数不能超过检查数")
        return self


class AssignVerifier(Command):
    action: Literal["assign_verifier"]
    verifier_id: UUID
    reason: Text


class Correct(Command):
    action: Literal["correct"]
    cause: Text
    fix: Text


class Seal(Command):
    action: Literal["seal"]


class Withdraw(Command):
    action: Literal["withdraw"]
    reason: Text


class Receipt(Command):
    attachment_id: UUID
    packet_digest: Hash
    action: Literal["receipt"]
    contact: Label
    received_on: date
    decision: Literal["accepted", "returned"]
    locator: Text
    file_hash: Hash
    note: Text


class VerifyReceipt(Command):
    packet_digest: Hash
    action: Literal["verify_receipt"]
    file_hash: Hash
    finding: Text


class Drill(Command):
    action: Literal["drill"]
    rollback_steps: Text
    result: Literal["ready", "failed"]
    proof: Text


class Transfer(Command):
    action: Literal["takeover"]
    runbook: Text


class Watch(Command):
    action: Literal["watch"]
    ticket: TicketPin
    target_minutes: Annotated[int, Field(ge=1, le=525600, strict=True)]


class Reply(Command):
    action: Literal["reply"]
    ticket_id: UUID
    responded_at: AwareDatetime
    proof: Text


class Outcome(Command):
    action: Literal["outcome"]
    metric: Label
    unit: Label
    before: Amount
    after: Amount
    direction: Literal["lower", "higher"]
    baseline_on: date
    observed_on: date
    proof: Text

    @model_validator(mode="after")
    def precision(self):
        if 0 < self.before < 1e-12 or 0 < self.after < 1e-12:
            raise ValueError("观测单位精度不足，请换算成较小单位")
        return self


class ReviewOutcome(Command):
    action: Literal["review_outcome"]
    decision: Literal["confirm", "return"]
    finding: Text


class Lesson(Command):
    action: Literal["lesson"]
    question: Text
    rubric: Text


class Answer(Command):
    action: Literal["answer"]
    answer: Text


class Coach(Command):
    action: Literal["coach"]
    learner_id: UUID
    decision: Literal["mastered", "retry"]
    feedback: Text


Operation = Annotated[
    Dependency
    | ReassignDependency
    | VerifyDependency
    | Protocol
    | Sample
    | AssignVerifier
    | Correct
    | Seal
    | Withdraw
    | Receipt
    | VerifyReceipt
    | Drill
    | Transfer
    | Watch
    | Reply
    | Outcome
    | ReviewOutcome
    | Lesson
    | Answer
    | Coach,
    Field(discriminator="action"),
]
