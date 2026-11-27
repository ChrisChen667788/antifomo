from datetime import date, time
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, model_validator

from app.schemas.commercial_business import EvidenceRef
from app.schemas.commercial_workspace import StrictModel


Text = Annotated[str, Field(min_length=1, max_length=2000)]
Key = Annotated[str, Field(min_length=1, max_length=120)]


class Contract(StrictModel):
    idempotency_key: Key
    expected_revision: int = Field(ge=0)
    contract_ref: Text
    sla_minutes: int = Field(ge=1, le=525600)
    calendar: Literal["24x7", "custom"]
    weekdays: list[int] = Field(default_factory=lambda: list(range(5)), max_length=7)
    opens: time = time(9)
    closes: time = time(18)
    holidays: list[date] = Field(default_factory=list, max_length=1000)
    work_dates: list[date] = Field(default_factory=list, max_length=1000)
    pause_while_waiting: bool = True

    @model_validator(mode="after")
    def calendar_rules(self):
        if not self.contract_ref.strip():
            raise ValueError("Contract reference is required")
        if self.opens.tzinfo or self.closes.tzinfo or self.opens >= self.closes:
            raise ValueError("Supply a local opening and a later closing time")
        if any(d < 0 or d > 6 for d in self.weekdays) or len(set(self.weekdays)) != len(self.weekdays):
            raise ValueError("Weekdays must be unique values in 0..6")
        if (
            set(self.holidays) & set(self.work_dates)
            or len(set(self.holidays)) != len(self.holidays)
            or len(set(self.work_dates)) != len(self.work_dates)
        ):
            raise ValueError("Exception dates must be unique and cannot overlap")
        if self.calendar == "custom" and not (self.weekdays or self.work_dates):
            raise ValueError("The contract must contain working days")
        if self.calendar == "24x7" and (self.holidays or self.work_dates):
            raise ValueError("Use a custom calendar for date exceptions")
        return self


class ContractPin(StrictModel):
    id: UUID
    revision: int = Field(ge=1)


class CreateCase(StrictModel):
    contract: ContractPin | None = None
    idempotency_key: Key
    title: str = Field(min_length=1, max_length=240)
    impact: Text
    owner_id: UUID
    delivery_id: UUID
    delivery_revision: int = Field(ge=1)
    purpose: Literal["service", "internal"]
    item_id: UUID
    contract_ref: Text | None = None
    sla_minutes: int | None = Field(default=None, ge=1, le=525600)
    calendar: Literal["24x7", "weekday_9_18"] = "24x7"
    pause_while_waiting: bool = True

    @model_validator(mode="after")
    def contract_for_clock(self):
        if self.sla_minutes and not self.contract_ref:
            raise ValueError("Contract reference required for an SLA")
        return self


class Write(StrictModel):
    idempotency_key: Key
    expected_revision: int = Field(ge=1)


class CaseEvent(Write):
    action: Literal["assign", "respond", "note", "wait", "resume", "resolve", "verify", "reopen"]
    note: Text
    owner_id: UUID | None = None

    @model_validator(mode="after")
    def assignment(self):
        if (self.action == "assign") != bool(self.owner_id):
            raise ValueError("Assign requires a new owner")
        return self


class CaseReview(Write):
    action: Literal["draft", "submit", "approve", "return"]
    review_id: UUID | None = None
    cause: Text | None = None
    measure: Text | None = None
    verification: Text | None = None
    remaining: Text | None = None
    conditions: Text | None = None
    reviewer_id: UUID | None = None
    scope: Literal["private", "team"] = "private"
    reason: Text | None = None
    evidence: EvidenceRef | None = None

    @model_validator(mode="after")
    def ready_for_review(self):
        if self.action in ("return", "approve") and not (self.review_id and self.reason):
            raise ValueError("Choose a review and record the decision")
        if self.action == "submit" and (
            self.scope != "team"
            or not all(
                (
                    self.cause,
                    self.measure,
                    self.verification,
                    self.remaining,
                    self.conditions,
                    self.reviewer_id,
                )
            )
        ):
            raise ValueError("Submit requires team scope, a reviewer and all five review fields")
        return self


class Expansion(Write):
    action: Literal["suggest", "accept", "return"]
    candidate_id: UUID | None = None
    review_id: UUID | None = None
    kind: Literal["renewal", "expansion"] = "expansion"
    owner_id: UUID | None = None
    department: Text | None = None
    value: Text | None = None
    counterevidence: Text | None = None
    next_step: Text | None = None
    evidence: EvidenceRef | None = None
    contract_end: date | None = None
    decision_reason: Text | None = None

    @model_validator(mode="after")
    def validate_fields(self):
        if self.action == "suggest" and not all(
            (
                self.owner_id,
                self.department,
                self.value,
                self.counterevidence,
                self.next_step,
                self.evidence or self.review_id,
            )
        ):
            raise ValueError(
                "A candidate needs evidence, a sales owner, value, counterevidence and a next step"
            )
        if self.action in ("return", "accept") and not (self.candidate_id and self.decision_reason):
            raise ValueError("Record a decision for a specific candidate")
        return self


class CrmImport(Write):
    external_id: Key
    external_revision: Key
    remote_status: Text
    remote_impact: Text


class CrmSync(Write):
    action: Literal["propose", "approve", "send", "reconcile", "cancel"]
    note: Text
    field: Literal["case_status"] = "case_status"
