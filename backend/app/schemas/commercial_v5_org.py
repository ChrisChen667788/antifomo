"""Strict local organization rehearsal commands. Session identity is never client supplied."""

from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, Field, StrictBool

from app.schemas.commercial_workspace import StrictModel

Name = Annotated[str, Field(min_length=1, max_length=96)]
Version = Annotated[int, Field(ge=0, strict=True)]


class Init(StrictModel):
    kind: Literal["init"]
    name: Name


class Snapshot(StrictModel):
    kind: Literal["backup", "backfill", "rollback", "resume"]


class Member(StrictModel):
    external: Name
    account: UUID
    display: Name
    unit: Name
    role: Literal["staff", "reviewer", "partner", "manager"]
    enabled: StrictBool = True


class Directory(StrictModel):
    kind: Literal["directory"]
    source: Name
    watermark: Version
    complete: StrictBool
    members: list[Member] = Field(min_length=1, max_length=200)


class Confirm(StrictModel):
    kind: Literal["confirm"]
    proposal: UUID


class Move(StrictModel):
    kind: Literal["move"]
    member: UUID
    unit: Name
    starts: AwareDatetime
    ends: AwareDatetime


class Verify(StrictModel):
    kind: Literal["verify"]
    member: UUID
    natural: Name
    evidence: Name


class Project(StrictModel):
    kind: Literal["project"]
    project: UUID


class Duty(StrictModel):
    kind: Literal["duty"]
    project: UUID
    duty: Literal["opportunity", "on_call", "delivery", "approval"]
    owner: UUID


class Handover(StrictModel):
    kind: Literal["handover"]
    duty: UUID
    candidate: UUID
    until: AwareDatetime


class Receive(StrictModel):
    kind: Literal["receive"]
    duty: UUID


class Emergency(StrictModel):
    kind: Literal["emergency"]
    project: UUID
    grantee: UUID
    field: Literal["handover_note", "delivery_note"]
    until: AwareDatetime


class Decision(StrictModel):
    kind: Literal["approve", "revoke"]
    request: UUID


class Use(StrictModel):
    kind: Literal["use"]
    project: UUID
    request: UUID
    field: Literal["handover_note", "delivery_note"]
    note: Name


class Check(StrictModel):
    kind: Literal["audit"]
    until: AwareDatetime


class Attest(StrictModel):
    kind: Literal["attest"]
    audit: UUID
    members: list[UUID] = Field(min_length=1, max_length=200)


class LocalShift(StrictModel):
    kind: Literal["shift"]
    member: UUID
    zone: Name
    starts: Name
    ends: Name
    start_offset: int | None = None
    end_offset: int | None = None


class Leave(StrictModel):
    kind: Literal["leave"]
    shift: UUID
    day: date


class Loan(StrictModel):
    kind: Literal["loan"]
    shift: UUID
    borrower: UUID
    starts: AwareDatetime
    ends: AwareDatetime


class Borrow(StrictModel):
    kind: Literal["book"]
    loan: UUID
    lender: UUID


class Agreement(StrictModel):
    kind: Literal["agreement"]
    partner: Name
    name: Name
    region: Name
    product: Name
    until: AwareDatetime


class Invite(StrictModel):
    kind: Literal["invite"]
    agreement: UUID
    project: UUID
    member: UUID
    lot: Name
    process: Name
    region: Name
    product: Name
    actions: list[Literal["read", "claim", "supply", "price", "report"]] = Field(
        min_length=1, max_length=5
    )
    until: AwareDatetime


class Access(StrictModel):
    kind: Literal["withdraw", "claim"]
    invite: UUID


class Award(StrictModel):
    kind: Literal["award"]
    invite: UUID
    explanation: Name


class Party(StrictModel):
    agreement: UUID
    duty: Literal["lead", "sign", "implement", "service"]
    certificate_until: AwareDatetime
    parent: UUID | None = None


class Consortium(StrictModel):
    kind: Literal["consortium"]
    invite: UUID
    through: AwareDatetime
    parties: list[Party] = Field(min_length=1, max_length=40)


class Request(StrictModel):
    kind: Literal["request"]
    invite: UUID
    span: UUID
    clause: Name
    template: Name
    source_revision: UUID


class Supply(StrictModel):
    kind: Literal["supply"]
    request: UUID
    text: Annotated[str, Field(min_length=1, max_length=3000)]


class Review(StrictModel):
    kind: Literal["review"]
    request: UUID
    approved: StrictBool
    internal_note: Name


class Correction(StrictModel):
    kind: Literal["correct"]
    invite: UUID
    until: AwareDatetime
    zone: Name
    cancelled: StrictBool = False


class Rate(StrictModel):
    kind: Literal["rate"]
    invite: UUID
    tier: Name
    currency: Literal["GBP", "SGD", "CNY", "USD"]
    low: Version
    high: Version
    floor: Version
    until: AwareDatetime


class Dispatch(StrictModel):
    kind: Literal["dispatch"]
    invite: UUID
    batch: Name
    recipient: UUID
    prior: UUID | None = None
    replacement_for: UUID | None = None


class Delivery(StrictModel):
    kind: Literal["report", "accept"]
    batch: UUID


class Package(StrictModel):
    kind: Literal["package"]
    invite: UUID
    until: AwareDatetime
    columns: list[Literal["lot", "currency", "low", "high", "until"]] = Field(
        min_length=1, max_length=5
    )


class PackageEvent(StrictModel):
    kind: Literal["sign", "deliver"]
    package: UUID


class Exit(StrictModel):
    kind: Literal["retire"]
    agreement: UUID


Column = Literal["stage", "amount", "currency", "deadline", "status"]


class Instance(StrictModel):
    kind: Literal["instance"]
    name: Name
    purpose: Name
    object_type: Literal["deal", "ticket"]
    columns: list[Column] = Field(min_length=1, max_length=5)
    zone: Name
    shadow_of: UUID | None = None


class Map(StrictModel):
    case_id: UUID | None = None
    kind: Literal["map"]
    instance: UUID
    project: UUID
    external: Name
    until: AwareDatetime


class Fields(StrictModel):
    stage: Literal["lead", "discovery", "qualified", "solution", "proposal"] | None = (
        None
    )
    amount: (
        Annotated[str, Field(pattern=r"^(0|[1-9][0-9]{0,12})([.][0-9]{1,2})?$")] | None
    ) = None
    currency: Literal["CNY", "SGD", "USD", "GBP"] | None = None
    deadline: AwareDatetime | None = None
    status: Literal["open", "waiting", "solved", "closed"] | None = None


class Draft(StrictModel):
    kind: Literal["draft"]
    mapping: UUID
    values: Fields
    reason: Name


class Event(StrictModel):
    simulate_timeout: StrictBool = False
    kind: Literal["authorise", "dispatch_event", "retry"]
    event: UUID


class Inbound(StrictModel):
    kind: Literal["receive_event"]
    mapping: UUID
    external_event: Name
    sequence: Annotated[int, Field(gt=0, strict=True)]
    values: Fields


class Resolve(StrictModel):
    kind: Literal["resolve"]
    mapping: UUID
    field: Column
    choice: Literal["local", "remote", "hold"]
    basis: Name


class Control(StrictModel):
    kind: Literal["control"]
    instance: UUID
    paused: StrictBool
    interval: Annotated[int, Field(ge=0, le=3600, strict=True)]
    maximum: Annotated[int, Field(ge=1, le=12, strict=True)]


class Switch(StrictModel):
    kind: Literal["switch"]
    instance: UUID
    target: UUID


Change = Annotated[
    Init
    | Snapshot
    | Directory
    | Confirm
    | Move
    | Verify
    | Project
    | Duty
    | Handover
    | Receive
    | Emergency
    | Decision
    | Use
    | Check
    | Attest
    | LocalShift
    | Leave
    | Loan
    | Borrow
    | Agreement
    | Invite
    | Access
    | Award
    | Consortium
    | Request
    | Supply
    | Review
    | Correction
    | Rate
    | Dispatch
    | Delivery
    | Package
    | PackageEvent
    | Exit
    | Instance
    | Map
    | Draft
    | Event
    | Inbound
    | Resolve
    | Control
    | Switch,
    Field(discriminator="kind"),
]


class Command(StrictModel):
    organization: UUID
    authority_revision: Version
    expected_revision: Version
    idempotency_key: Name
    change: Change
