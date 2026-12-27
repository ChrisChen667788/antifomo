"""Bounded commands for the project-local long tender reader."""

from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    AwareDatetime,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

from app.schemas.commercial_bidroom import (
    CommandBase,
    FileName,
    Fingerprint,
    Label,
    Note,
)
from app.schemas.commercial_workspace import StrictModel

Page = Annotated[int, Field(strict=True, ge=1, le=3000)]
PartIndex = Annotated[int, Field(strict=True, ge=1, le=24)]
Code = Annotated[
    str, StringConstraints(min_length=1, max_length=80, pattern=r"^[^\x00-\x1f]+$")
]


class Interval(StrictModel):
    start: Page
    end: Page

    @model_validator(mode="after")
    def ordered(self):
        if self.end < self.start:
            raise ValueError("Inverted interval")
        return self


class Part(Interval):
    name: FileName
    digest: Fingerprint


class Register(CommandBase):
    action: Literal["register"]
    lot: Code
    title: Label
    replaces: UUID | None = None
    total: Page
    parts: list[Part] = Field(min_length=1, max_length=24)
    bidder: Code
    product: Code
    issuer: Code
    delegated: bool = Field(strict=True)
    deadline: AwareDatetime
    opening: AwareDatetime
    performance: AwareDatetime

    @model_validator(mode="after")
    def timeline(self):
        if not self.deadline <= self.opening <= self.performance:
            raise ValueError("Invalid dates")
        return self


class Target(CommandBase):
    volume: UUID


class Parse(Target):
    action: Literal["parse"]
    recheck: Literal["current", "prior"] | None = None
    part: PartIndex
    digest: Fingerprint
    content: str = Field(min_length=4, max_length=6_990_508, exclude=True, repr=False)


class Assign(Target, Interval):
    action: Literal["assign"]
    owner: UUID
    arbitration: Note | None = None


class Position(Target):
    action: Literal["position"]
    position_revision: int = Field(strict=True, ge=0)
    ref: Fingerprint | None = None
    offset: int = Field(default=0, strict=True, ge=0, le=1200)


class Map(Target):
    action: Literal["map"]
    before: list[Fingerprint] = Field(max_length=12)
    after: list[Fingerprint] = Field(max_length=12)
    decision: Literal["link", "unmatched", "added", "removed"]
    reason: Note
    carry: bool = Field(default=False, strict=True)


class Line(Target):
    ref: Fingerprint


class Scope(Line):
    action: Literal["scope"]
    decision: Literal["include", "exclude", "shared"]
    reason: Note
    source: Code


class Metric(StrictModel):
    name: Code
    environment: Code
    hardware: Code
    precision: Code
    load: Code
    unit: Code
    mode: Literal["peak", "sustained"]
    value: Annotated[str, StringConstraints(pattern=r"^\d{1,12}(\.\d{1,8})?$")]
    compare: Literal["ge", "le"]


class Evidence(CommandBase):
    action: Literal["evidence"]
    replaces: UUID | None = None
    serial: Code
    kind: Code
    digest: Fingerprint
    location: Code
    issuer: Code
    bidder: Code
    product: Code
    lots: list[Code] = Field(min_length=1, max_length=12)
    delegate: bool = Field(strict=True)
    start: date
    end: date
    exclusive: Code | None = None
    metric: Metric | None = None

    @model_validator(mode="after")
    def dates(self):
        if self.start > self.end:
            raise ValueError("Invalid period")
        return self


class Revoke(CommandBase):
    action: Literal["revoke"]
    proof: UUID
    reason: Note


class Rule(StrictModel):
    """A named leaf or k of n children, with k omitted for all."""

    kind: Code | None = None
    take: int | None = Field(default=None, ge=1, le=8, strict=True)
    children: list["Rule"] = Field(default_factory=list, max_length=8)

    @model_validator(mode="after")
    def shape(self):
        if bool(self.kind) == bool(self.children) or (
            self.take and self.take > len(self.children)
        ):
            raise ValueError("Invalid proof tree")
        return self


class Respond(Line):
    action: Literal["respond"]
    note: Note
    rule: Rule | None = None
    proofs: list[UUID] = Field(default_factory=list, max_length=12)
    metric: Metric | None = None

    @field_validator("rule", mode="before")
    @classmethod
    def budget(cls, raw):
        queue = [(raw, 1)]
        count = 0
        while queue:
            item, depth = queue.pop()
            if not isinstance(item, dict):
                continue
            count += 1
            children = item.get("children", [])
            if (
                depth > 4
                or count > 24
                or not isinstance(children, list)
                or len(children) > 8
            ):
                raise ValueError("Proof tree needs manual review")
            queue.extend((child, depth + 1) for child in children)
        return raw

    @model_validator(mode="after")
    def paired(self):
        if self.rule is None and (self.proofs or self.metric):
            raise ValueError("A proof rule is required")
        return self


class Review(Line):
    action: Literal["review"]
    approve: bool = Field(strict=True)
    reason: Note


class LotGrant(StrictModel):
    user_id: UUID
    lots: list[Code] = Field(min_length=1, max_length=24)
    expires: AwareDatetime


class LotAccess(CommandBase):
    action: Literal["lot_access"]
    grants: list[LotGrant] = Field(max_length=128)
    reason: Note


class Freeze(Target):
    action: Literal["freeze"]
    checksum: Fingerprint


VolumeCommand = Annotated[
    Register
    | Parse
    | Assign
    | Position
    | Map
    | Scope
    | Evidence
    | Revoke
    | Respond
    | Review
    | LotAccess
    | Freeze,
    Field(discriminator="action"),
]
