"""Strict, internal-only commands. No arbitrary URLs, customer text or attachments."""

from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, Field, StringConstraints, field_validator

from app.schemas.commercial_workspace import StrictModel

Code = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=2,
        max_length=64,
        pattern=r"^[a-zA-Z0-9][a-zA-Z0-9._-]+$",
    ),
]
Process = Annotated[
    str, StringConstraints(pattern=r"^ocds-[a-z0-9]{6}-[a-zA-Z0-9-]{1,65}$")
]
Fingerprint = Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{64}$")]


class Base(StrictModel):
    expected_revision: int = Field(ge=0, strict=True)
    idempotency_key: str = Field(min_length=1, max_length=120, pattern=r"\S")
    signal_revision: UUID


class Region(Base):
    action: Literal["region"]
    market: Literal["GB", "SG"]


class Link(Base):
    action: Literal["link"]
    ocid: Process
    fingerprint: Fingerprint


class Invite(Base):
    action: Literal["invite"]
    network: Literal["aws", "microsoft", "direct"]
    partner: Code
    reference: Code
    permission: Literal["internal", "status_only"]
    expires: AwareDatetime
    lot: str | None = Field(default=None, max_length=40, pattern=r"^[A-Za-z0-9 ._-]*$")

    @field_validator("expires", mode="before")
    @classmethod
    def timestamp(cls, value):
        from app.services.commercial_channels_uk import clock

        if not clock(value):
            raise ValueError("Explicit UTC offset required")
        return value


class Transition(Base):
    action: Literal["take", "withdraw", "decline", "eligible", "recheck"]
    referral: UUID


class Attest(Base):
    action: Literal["attest"]
    referral: UUID
    contracting: Literal["partner", "ours"]
    approval: Code


Command = Annotated[
    Region | Link | Invite | Transition | Attest, Field(discriminator="action")
]
