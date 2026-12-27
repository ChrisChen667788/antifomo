"""Organization changes apply to one workspace or a specific opportunity."""

from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, Field

from app.schemas.commercial_workspace import StrictModel

Job = Literal[
    "sales",
    "sa",
    "product",
    "delivery",
    "service",
    "legal",
    "finance",
    "partner",
    "manager",
]


class Change(StrictModel):
    expected_revision: int = Field(ge=0, strict=True)
    idempotency_key: str = Field(min_length=1, max_length=120, pattern=r"\S")


class Unit(Change):
    action: Literal["unit"]
    unit_id: UUID | None = None
    name: str = Field(min_length=1, max_length=80)
    parent_id: UUID | None = None


class Transfer(Change):
    action: Literal["move"]
    user_id: UUID
    unit_id: UUID | None = None


class RemoveUnit(Change):
    action: Literal["delete_unit"]
    unit_id: UUID


class Grant(Change):
    action: Literal["grant", "revoke", "deny"]
    role: Job
    user_id: UUID


class Delegate(Change):
    action: Literal["delegate"]
    role: Job
    user_id: UUID
    from_id: UUID
    start: AwareDatetime
    end: AwareDatetime


Token = Annotated[str, Field(min_length=1, max_length=48)]


class Away(StrictModel):
    start: AwareDatetime
    end: AwareDatetime


class Shift(Change):
    action: Literal["shift"]
    user_id: UUID
    timezone: str = Field(min_length=1, max_length=64)
    days: list[Annotated[int, Field(ge=1, le=7, strict=True)]] = Field(
        min_length=1, max_length=7
    )
    opens: str = Field(pattern=r"^(?:[01][0-9]|2[0-3]):[0-5][0-9]$")
    closes: str = Field(pattern=r"^(?:[01][0-9]|2[0-3]):[0-5][0-9]$")
    skills: list[Token] = Field(default_factory=list, max_length=30)
    languages: list[Token] = Field(default_factory=list, max_length=12)
    max_load: int = Field(ge=1, le=80, strict=True)
    away: list[Away] = Field(default_factory=list, max_length=24)


class Escalation(Change):
    action: Literal["escalation"]
    user_id: UUID | None = None
    wait_minutes: int = Field(ge=1, le=1440, strict=True)


OrgCommand = Annotated[
    Unit | Transfer | RemoveUnit | Grant | Delegate | Shift | Escalation,
    Field(discriminator="action"),
]


class Scope(Change):
    action: Literal["scope"]
    role: Job
    members_only: bool = Field(strict=True)


StaffCommand = Annotated[Grant | Delegate | Scope, Field(discriminator="action")]
