from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field

from app.schemas.commercial_r7_radar import Reason, RevisionWrite


class MarkSeen(RevisionWrite):
    view_revision: int = Field(ge=1)
    snapshot: str = Field(pattern=r"^[a-f0-9]{64}$")
    action: Literal["baseline", "acknowledge"]


class AssignImpact(RevisionWrite):
    impact_key: str = Field(pattern=r"^[a-f0-9]{64}$")
    bid_id: UUID
    bid_revision: int = Field(ge=1)
    owner_id: UUID
    due_on: date
    title: Reason


class Supplement(RevisionWrite):
    claim_index: Annotated[int, Field(ge=0, le=29)]
    signal_id: UUID
    revision_id: UUID
    span_id: UUID
