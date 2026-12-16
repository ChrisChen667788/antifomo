from datetime import date
from decimal import Decimal
from app.schemas.commercial_business import EvidenceRef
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
    manifest_complete: bool = True
    # Same order as expected_urls. Unknown labels never count as a procurement notice.
    categories: list[Literal["policy", "intention", "invitation", "unknown"]] = Field(
        default_factory=list, max_length=200
    )
    expected_urls: list[Annotated[str, Field(min_length=1, max_length=2048)]] = Field(max_length=200)

    @model_validator(mode="after")
    def valid_period(self):
        if self.categories and len(self.categories) != len(self.expected_urls):
            raise ValueError("公告分类和网址必须逐行对应")
        if self.start > self.end or (self.end - self.start).days > 365:
            raise ValueError("核查周期应在一年以内，结束日期不能早于开始日期")
        return self


class PolicyAmount(StrictModel):
    kind: Literal["support", "intent", "budget", "forecast", "won"]
    value: Decimal = Field(ge=0, max_digits=18, decimal_places=2)
    currency: Literal["CNY"] = "CNY"
    source: EvidenceRef


class PolicyAction(RevisionWrite):
    check_id: UUID
    owner_id: UUID
    next_step: Reason
    disposition: Literal["investigate", "pursue", "archive"]
    step: Literal["review", "assign", "accept", "complete", "supplement", "abandon"] = "review"
    check_revision: int | None = Field(None, ge=1)
    action_kind: Literal["qualification", "procurement"] | None = None
    due_on: date | None = None
    intent_ref: EvidenceRef | None = None
    reply: EvidenceRef | None = None
    budget_counter: EvidenceRef | None = None
    amounts: list[PolicyAmount] = Field(default_factory=list, max_length=5)

    @model_validator(mode="after")
    def validate_action(self):
        if len({row.kind for row in self.amounts}) != len(self.amounts):
            raise ValueError("同一口径只能登记一次")
        if self.step != "assign" and (self.due_on or self.action_kind):
            raise ValueError("回访日、行动类型仅在派发时指定")
        if self.step in {"review", "accept", "abandon"} and (
            self.intent_ref or self.reply or self.amounts or self.budget_counter
        ):
            raise ValueError("当前操作不能同时改写回访依据")
        if self.step != "review" and self.disposition != (
            "archive" if self.step == "abandon" else "investigate"
        ):
            raise ValueError("行动与研判不符")
        return self


class BidDecision(RevisionWrite):
    bid_id: UUID
    bid_revision: int = Field(ge=1)
    outcome: Literal["recommend", "hold", "decline"]
    reason: Reason
    owner_id: UUID
    failed_row_ids: list[UUID] = Field(default_factory=list, max_length=300)
