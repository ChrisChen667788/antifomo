"""Input pins identify approved revisions. Attribution comes from the business write."""
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Pin(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    memory_id: UUID
    card_revision: int = Field(ge=1)
    content_digest: str = Field(pattern="^[a-f0-9]{64}$")


class VisitAgenda(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    basis: str = Field(pattern=r"^[a-f0-9]{64}$")
    lot_id: str | None = Field(default=None, min_length=1, max_length=120)
    cards: list[str] = Field(min_length=1, max_length=6)

    @model_validator(mode="after")
    def distinct(self):
        if len(set(self.cards)) != len(self.cards):
            raise ValueError("联访议题不能重复")
        return self


class JointVisit(BaseModel):
    agenda: VisitAgenda | None = Field(default=None, exclude_if=lambda value: value is None)
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    decision: str = Field(min_length=1, max_length=500)
    unknown: str = Field(min_length=1, max_length=500)
    verifier_id: UUID
    rejected: str = Field(default="", max_length=1000)
    input: str = Field(default="", max_length=500)
    bottleneck: Literal["input", "approval", "capacity", "local_only", "other"] = "other"
    receiver: str = Field(default="", max_length=240)
    constraint: str = Field(default="", max_length=500)
    partner_id: UUID | None = None
    partner_action: str = Field(default="", max_length=400)

    @model_validator(mode="after")
    def pair(self):
        if bool(self.partner_id) != bool(self.partner_action):
            raise ValueError("联访分工需要同时指定另一位负责人和行动")
        return self


class TaskFeedback(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    event_id: UUID
    prev_event_id: UUID | None = None
    task_ref: str = Field(min_length=1, max_length=120)
    card_revision: int = Field(ge=1)
    content_digest: str = Field(pattern="^[a-f0-9]{64}$")
    outcome: Literal["useful", "irrelevant", "outdated", "contradicted"]
    reason: Literal["verified", "handover", "mismatch", "missing_proof", "unhelpful", "corrected", "abandoned"]
    reference_id: UUID | None = None
    handover_to: Literal["sales", "sa", "product", "delivery", "service", "manager"] | None = None
    stop_reason: Literal["permission", "condition", "evidence"] | None = None

    @model_validator(mode="after")
    def stop(self):
        if self.reason == "handover":
            if not self.handover_to or not self.stop_reason or self.outcome == "useful":
                raise ValueError("转交需注明停止条件、接手岗位与拒用评价")
        elif self.handover_to or self.stop_reason:
            raise ValueError("非转交评价不填写接手岗位")
        return self


class Disposition(BaseModel):
    model_config = ConfigDict(extra="forbid")
    event_id: UUID
    prev_event_id: UUID
    action: Literal["review", "remove", "replace", "verify"]
    expected_revision: int = Field(ge=1)
    skill_ref: Pin | None = None

    @model_validator(mode="after")
    def replace(self):
        if bool(self.skill_ref) != (self.action == "replace"):
            raise ValueError("替换需要新卡的版本")
        return self
