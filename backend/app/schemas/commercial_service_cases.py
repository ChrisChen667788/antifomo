from datetime import date, time
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, Field, model_validator

from app.schemas.commercial_skill_use import Pin
from app.schemas.commercial_business import EvidenceRef
from app.schemas.commercial_workspace import StrictModel


Text = Annotated[str, Field(min_length=1, max_length=2000)]
Key = Annotated[str, Field(min_length=1, max_length=120)]


class Contract(StrictModel):
    pause_rule: Literal["approval", "contract"] = "approval"
    effective_at: AwareDatetime | None = None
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


class ShiftReadback(StrictModel):
    contract: ContractPin
    lot: ContractPin
    delivery_revision: int = Field(ge=1)
    window_attachment_id: UUID
    window_start: AwareDatetime
    window_end: AwareDatetime
    rollback_allowed: bool = Field(strict=True)
    contact: Key
    escalation: Key
    waiting_for: Key
    first_inspection: AwareDatetime
    observe_until: AwareDatetime
    next_visit_at: AwareDatetime

    @model_validator(mode="after")
    def order(self):
        if self.window_start >= self.window_end or self.first_inspection > self.observe_until:
            raise ValueError("请核对维护窗口和观察期")
        if not all(s.strip() for s in (self.contact, self.escalation, self.waiting_for)):
            raise ValueError("请补齐联系人、升级路径与等待对象")
        return self


class PauseWindow(StrictModel):
    approval_id: UUID
    approved_at: AwareDatetime
    until: AwareDatetime

    @model_validator(mode="after")
    def interval(self):
        if self.until <= self.approved_at:
            raise ValueError("暂停截止应晚于起点")
        if any(d.second or d.microsecond for d in (self.approved_at, self.until)):
            raise ValueError("请精确到分钟核对窗口")
        return self


class ClockWarning(StrictModel):
    clock_kind: Literal["response", "processing"]
    threshold_minutes: int = Field(ge=1, le=525600)


class CaseEvent(Write):
    wait_target: Literal["customer", "internal"] | None = None
    pause_window: PauseWindow | None = None
    warning: ClockWarning | None = None
    readback: ShiftReadback | None = None
    proof_owner_id: UUID | None = None
    contract_pin: ContractPin | None = None
    skill_ref: Pin | None = None
    action: Literal["assign", "respond", "note", "wait", "resume", "resolve", "verify", "reopen",
                    "accept_shift", "return_shift", "link_contract", "approve_pause", "clock_warning", "amend_terms"]
    note: Text
    owner_id: UUID | None = None

    @model_validator(mode="after")
    def assignment(self):
        if self.wait_target and self.action != "wait":
            raise ValueError("仅等待事件可登记等待对象")
        if (self.action in ("link_contract", "amend_terms")) != bool(self.contract_pin):
            raise ValueError("请核对合同引用")
        for event, value in (("accept_shift", self.readback), ("return_shift", self.proof_owner_id),
                             ("clock_warning", self.warning), ("approve_pause", self.pause_window)):
            if (self.action == event) != bool(value):
                raise ValueError("请按本次交接动作提供资料")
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
    entry_seconds:int|None=Field(default=None,ge=0,le=86400,strict=True)
    effort_seconds:int|None=Field(default=None,ge=0,le=86400,strict=True)
    correction_seconds:int|None=Field(default=None,ge=0,le=86400,strict=True)
    action: Literal["propose", "approve", "send", "reconcile", "cancel"]
    note: Text
    field: Literal["case_status"] = "case_status"


class Coordination(Write):
    action: Literal["request", "confirm", "return", "withdraw"]
    note: Annotated[str, Field(min_length=1, max_length=600)]
    receiver_id: UUID | None = None
    due_at: AwareDatetime | None = None
    request_revision: int | None = Field(default=None, ge=2)
    focus: Literal["triage", "contract", "retest", "visit"] | None = None

    @model_validator(mode="after")
    def check_context(self):
        fields = (self.receiver_id, self.due_at, self.focus)
        if not self.note.strip():
            raise ValueError("请写明协办事项或处理意见")
        if self.action == "request":
            if self.request_revision is not None or None in fields:
                raise ValueError("请指定协办人、核对事项和回复期限")
        elif self.request_revision is None or any(v is not None for v in fields):
            raise ValueError("请核对原请求版本，回复时不能更换协办人或期限")
        return self
