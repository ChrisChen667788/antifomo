from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, Field, FiniteFloat, model_validator

from app.schemas.commercial_business import EvidenceRef
from app.schemas.commercial_service_cases import Expansion
from app.schemas.commercial_workspace import StrictModel

Text = Annotated[str, Field(min_length=1, max_length=1600)]
Short = Annotated[str, Field(min_length=1, max_length=120)]


class Command(StrictModel):
    expected_revision: int = Field(ge=0)
    idempotency_key: Short


class FrozenItem(StrictModel):
    delivery_id: UUID
    revision: int = Field(ge=1)
    purpose: Literal["internal", "service"]
    item_id: UUID


class Metric(Command):
    scope: FrozenItem
    metric: Short
    comparison: Literal["at_least", "at_most", "equal"]
    target: FiniteFloat
    unit: Short


class Measurement(Command):
    observed: FiniteFloat
    environment: Text
    measured_at: AwareDatetime
    evidence: EvidenceRef


class Verification(Command):
    decision: Literal["confirm", "retest"]
    reason: Text


class Followup(Command):
    reason: Text
    action: Text
    due_on: date


class VisitPlan(Followup):
    plan: Literal["schedule", "reschedule"]


class CustomerReply(Command):
    conversation: Text
    feedback: Text


class RenewalClose(Command):
    candidate_id: UUID
    reply_id: UUID
    outcome: Literal["won", "lost"]
    reason: Text


class RenewalExpansion(Expansion):
    reply_id: UUID | None = None

    @model_validator(mode="after")
    def require_customer_reply(self):
        if self.action == "suggest" and not self.reply_id:
            raise ValueError("Link a customer follow-up from this service case")
        return self
