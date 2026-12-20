"""Commands for one opportunity's discovery and technical engagement board."""

from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, Field, StringConstraints

from app.schemas.commercial_workspace import StrictModel

Short = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=2, max_length=160)
]
Note = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=4, max_length=600)
]
Role = Literal["decision", "user", "procurement", "technical"]


class Command(StrictModel):
    expected_revision: int = Field(ge=0, strict=True)
    signal_revision: UUID
    idempotency_key: str = Field(min_length=1, max_length=120, pattern=r"\S")


class Cited(Command):
    meeting_id: UUID
    quote: Note


class Fact(Cited):
    action: Literal["fact"]
    topic: Literal["pain", "metric", "process", "timing", "constraint"]


class Relationship(Cited):
    action: Literal["link"]
    alias: Short
    role: Role
    via: Short | None = None


class Unlink(Command):
    action: Literal["unlink"]
    link_id: int = Field(ge=1)
    reason: Short


class Route(Command):
    action: Literal["route"]
    option: Literal["incumbent", "build", "vendor"]
    hypothesis: Note
    counterexample: Note
    topic: Literal["pain", "metric", "process", "timing", "constraint"]


class Finding(Cited):
    action: Literal["finding"]
    outcome: Literal["supports", "rejects", "unclear"]
    interpretation: Note


class Appointment(Command):
    start: AwareDatetime
    minutes: int = Field(ge=15, le=240, strict=True)
    deliverable: Note


class Request(Appointment):
    action: Literal["request"]
    assignee: UUID


class Pool(Appointment):
    action: Literal["pool"]


class Offer(Appointment):
    action: Literal["offer"]
    assignee: UUID | None = None
    skill: str = Field(default="", max_length=48)
    language: str = Field(default="", max_length=48)


class Dispatch(Command):
    action: Literal["dispatch"]
    assignee: UUID
    reason: Short


class Reply(Command):
    action: Literal["accept", "return", "withdraw", "release"]
    reason: Short


class Feedback(Cited):
    action: Literal["feedback"]
    objection_id: UUID
    objection_revision: int = Field(ge=1)
    reaction: Literal["accepted", "challenged", "unresolved"]
    next_check: Note


class Joint(Command):
    action: Literal["launch"]
    sales_action: Short
    sa_action: Short
    due_at: AwareDatetime
    use_feedback: bool


class Revisit(Cited):
    action: Literal["revisit"]
    result: Literal["advance", "change", "hold"]
    rationale: Note


Action = Annotated[
    Fact
    | Relationship
    | Unlink
    | Route
    | Finding
    | Request
    | Pool
    | Reply
    | Offer
    | Dispatch
    | Feedback
    | Joint
    | Revisit,
    Field(discriminator="action"),
]
