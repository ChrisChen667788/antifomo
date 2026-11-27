from datetime import datetime
from typing import Literal
from uuid import UUID
from pydantic import Field, field_validator
from app.schemas.commercial_workspace import StrictModel


class PlaybookPreview(StrictModel):
    migration_item_id: UUID


class PlaybookSave(PlaybookPreview):
    expected_revision: int = Field(ge=0)
    idempotency_key: str = Field(min_length=1, max_length=120)


class Due(StrictModel):
    due_at: datetime | None = None

    @field_validator("due_at")
    @classmethod
    def timezone_required(cls, value):
        if value and value.tzinfo is None:
            raise ValueError("Due date requires timezone")
        return value


class AssignmentCreate(Due):
    playbook_id: UUID
    action_type: str = Field(min_length=1, max_length=50)
    title: str | None = Field(default=None, min_length=1, max_length=400)
    owner_id: UUID | None = None
    in_focus: bool = False
    idempotency_key: str = Field(min_length=1, max_length=120)


class AssignmentUpdate(Due):
    expected_revision: int = Field(ge=1)
    idempotency_key: str = Field(min_length=1, max_length=120)
    action: Literal["edit", "claim", "return", "complete", "reopen"]
    title: str | None = Field(default=None, min_length=1, max_length=400)
    owner_id: UUID | None = None
    in_focus: bool | None = None
    reason: str = Field(default="", max_length=1000)
