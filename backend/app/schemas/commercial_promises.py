"""Explicit, single-purpose commands. No client-chosen identities, approval or clock fields."""

from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, Field, StringConstraints

from app.schemas.commercial_service_cases import ContractPin
from app.schemas.commercial_workspace import StrictModel

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=600)]
Department = Literal["legal", "finance", "delivery"]


class Command(StrictModel):
    idempotency_key: str = Field(min_length=1, max_length=120, pattern=r"\S")
    expected_revision: int = Field(strict=True, ge=0)
    signal_revision: UUID


class Terms(StrictModel):
    span_id: UUID
    quote: Text
    quote_ref: Text
    currency: Literal["CNY", "SGD", "GBP", "EUR", "USD"]
    amount: str = Field(pattern=r"^(?:[1-9][0-9]{0,11}(?:\.[0-9]{1,2})?|0\.(?:[1-9][0-9]?|0[1-9]))$")
    payment: Text
    clause: Text
    schedule: Text
    objective: Text
    exclusions: Text
    acceptance: Text
    customer_tasks: Text
    risk: Text
    scope: Text
    expiry: AwareDatetime
    contract: ContractPin | None = None


class Submit(Command):
    action: Literal["submit"]
    terms: Terms


class Review(Command):
    action: Literal["review"]
    department: Department
    decision: Literal["approve", "return"]
    note: Text


class Decision(Command):
    action: Literal["issue", "withdraw"]
    note: Text


class Transfer(Command):
    action: Literal[
        "offer",
        "recall",
        "receive",
        "sign",
        "pay",
        "respond",
        "accept_shift",
        "return_shift",
        "cancel_shift",
        "resolve",
        "verify",
        "reopen",
        "wait",
        "resume",
    ]
    note: Text


class Return(Command):
    action: Literal["reject"]
    field: Literal["objective", "exclusions", "acceptance", "customer_tasks", "risk", "schedule"]
    note: Text


class Open(Command):
    action: Literal["open"]
    note: Text
    contract: ContractPin


class Shift(Command):
    action: Literal["shift"]
    owner_id: UUID
    note: Text


Action = Annotated[
    Submit | Review | Decision | Transfer | Return | Open | Shift, Field(discriminator="action")
]


class ClauseCheck(StrictModel):
    expected_revision: int = Field(strict=True, ge=1)
    signal_revision: UUID
    mode: Literal["rules", "local"]
