"""Commands for authorised internal document review."""

from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, Field

from app.schemas.commercial_bidroom import CommandBase, FileName, Fingerprint, Note


class Attachment(CommandBase):
    volume: UUID
    digest: Fingerprint
    name: FileName
    content: str = Field(min_length=4, max_length=6_990_508, repr=False, exclude=True)


class Index(Attachment):
    action: Literal["index"]
    replaces: UUID | None = None


class Mount(Attachment):
    action: Literal["page", "ocr"]
    document: UUID
    page: int = Field(ge=1, le=200, strict=True)


class Reference(CommandBase):
    ref: Fingerprint


class Correction(Reference):
    action: Literal["correct"]
    value: str = Field(min_length=1, max_length=1200)
    reason: Note


class Approval(Reference):
    action: Literal["verify"]
    proposal: UUID
    source_check: Fingerprint | None = None
    checked_facts: str = Field(default="", max_length=4800, repr=False)
    reason: Note


class Link(Reference):
    action: Literal["link", "supersede", "unlink", "join", "split"]
    target: Fingerprint
    reason: Note
    published: AwareDatetime | None = None


class Check(Reference):
    action: Literal["quote"]
    start: int = Field(ge=0, le=1200, strict=True)
    end: int = Field(gt=0, le=1200, strict=True)
    value: str = Field(min_length=1, max_length=1200)
    budget: int = Field(default=800, strict=True, ge=16, le=4000)


class Search(CommandBase):
    action: Literal["search", "case"]
    query: str = Field(min_length=1, max_length=240)
    domain: str = Field(default="", max_length=48)
    volume: UUID | None = None
    expand: bool = Field(default=False, strict=True)
    hybrid: bool = Field(default=False, strict=True)
    rerank: bool = Field(default=False, strict=True)
    filters: bool = Field(default=True, strict=True)
    historical: AwareDatetime | None = None
    expected: Fingerprint | None = None


class DictionaryEntry(CommandBase):
    action: Literal["alias"]
    domain: str = Field(min_length=1, max_length=48)
    term: str = Field(min_length=2, max_length=60)
    translation: str = Field(min_length=2, max_length=80)
    reason: Note


class DictionaryReview(CommandBase):
    action: Literal["approve_alias", "retire_alias"]
    entry: UUID


class SearchTools(CommandBase):
    action: Literal["build", "activate", "rollback", "purge", "evaluate"]


class Locate(CommandBase):
    action: Literal["locate"]
    refs: list[Fingerprint] = Field(min_length=1, max_length=500)


InspectionCommand = Annotated[
    Index
    | Mount
    | Correction
    | Approval
    | Link
    | Check
    | Locate
    | Search
    | DictionaryEntry
    | DictionaryReview
    | SearchTools,
    Field(discriminator="action"),
]
