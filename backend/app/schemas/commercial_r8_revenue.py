from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, StringConstraints

from app.schemas.commercial_r7_service import Command, FrozenItem

Line = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=400)
]


class Agenda(Command):
    plan_id: UUID
    role: Literal["sales", "sa"]
    cards: list[Line] = Field(min_length=1, max_length=6)


class Debrief(Command):
    topic: Line
    disposition: Literal["confirmed", "investigate"]
    note: Line
    owner_id: UUID
    due_on: date


class Handoff(Command):
    scope: FrozenItem
    materials: list[Line] = Field(min_length=1, max_length=12)
    conditions: list[Line] = Field(max_length=12)


class Review(Command):
    decision: Literal["accept", "return"]
    note: Line


class Correction(Command):
    decision: Literal["resubmit"]
    materials: list[Line] = Field(min_length=1, max_length=12)
    conditions: list[Line] = Field(max_length=12)
    note: Line


class Renewal(Command):
    case_id: UUID
    case_revision: int = Field(ge=1)
    sales_owner_id: UUID
    service_owner_id: UUID
    due_on: date


class Progress(Command):
    role: Literal["sales", "service"]
    state: Literal["working", "done"]
    result: Line
