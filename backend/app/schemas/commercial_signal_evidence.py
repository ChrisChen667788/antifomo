from typing import Literal
from uuid import UUID
from pydantic import Field
from app.schemas.commercial_intelligence import Strict


class AttachmentImport(Strict):
    revision_id: UUID
    url: str = Field(min_length=1, max_length=2000)
    filename: str = Field(min_length=1, max_length=250)
    content_base64: str = Field(min_length=4, max_length=6990508)
    page_no: int | None = Field(default=None, ge=1, le=10000)
    reader_ids: list[UUID] = Field(default_factory=list, max_length=40)
    changed_fields: list[str] = Field(default_factory=list, max_length=30)
    expected_version: int = Field(ge=0)


class AttachmentCapture(Strict):
    revision_id: UUID
    url: str = Field(min_length=1, max_length=2000)
    page_no: int | None = Field(default=None, ge=1, le=200)
    expected_version: int = Field(ge=0)


class DuplicateChoice(Strict):
    other_signal_id: UUID
    decision: Literal["merged", "separate"]
    reason: str = Field(min_length=1, max_length=1000)
    expected_version: int = Field(ge=0)
