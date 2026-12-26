"""Commands for the project-local tender response matrix."""

from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    AwareDatetime,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

from app.schemas.commercial_channels import Fingerprint
from app.schemas.commercial_workspace import StrictModel
from app.services.commercial_channels_uk import clock as parse_time

Note = Annotated[str, StringConstraints(min_length=3, max_length=650, pattern=r"[^\s]")]
Label = Annotated[
    str, StringConstraints(min_length=1, max_length=100, pattern=r"^[^\r\n\x00]+$")
]


class CommandBase(StrictModel):
    expected_revision: int = Field(ge=0, strict=True)
    idempotency_key: str = Field(min_length=1, max_length=120, pattern=r"\S")
    basis: Fingerprint

    @field_validator("deadline", "due", "valid_to", mode="before", check_fields=False)
    @classmethod
    def instant(cls, raw):
        if raw is not None and not parse_time(raw):
            raise ValueError("ISO timestamps need an explicit UTC offset")
        return raw


class Probe(CommandBase):
    action: Literal["probe"]


FileName = Annotated[str, StringConstraints(min_length=1, max_length=180)]


class Original(StrictModel):
    model_config = ConfigDict(str_strip_whitespace=False)
    filename: FileName
    # The verified coverage checksum binds the bytes. Do not serialize them into
    # the command fingerprint, database records, diagnostics, or responses.
    content: str = Field(min_length=1, max_length=7_200_000, repr=False, exclude=True)


Originals = Annotated[list[Original], Field(min_length=1, max_length=10)]
RequiredFiles = Annotated[list[FileName], Field(min_length=1, max_length=30)]


class DocumentPreview(StrictModel):
    model_config = ConfigDict(str_strip_whitespace=False)
    expected_revision: int = Field(ge=0, strict=True)
    basis: Fingerprint
    documents: Originals
    expected_files: RequiredFiles


class ImportText(CommandBase):
    model_config = ConfigDict(str_strip_whitespace=False)
    action: Literal["edition"]
    official_reference: str | None = Field(default=None, min_length=1, max_length=192)

    @field_validator("lot", "title", "confirmation")
    @classmethod
    def trim(cls, value):
        if value != value.strip():
            raise ValueError("Unexpected whitespace")
        return value

    lot: str = Field(max_length=70, pattern=r"^[^\r\n\x00]*$")
    deadline: AwareDatetime | None = None
    confirmation: Note
    title: Label
    page: int | None = Field(default=None, ge=1, le=99999, strict=True)
    text: str | None = Field(default=None, min_length=3, max_length=30000)
    documents: Originals | None = Field(default=None, exclude_if=lambda x: x is None)
    expected_files: RequiredFiles | None = Field(default=None, exclude_if=lambda x: x is None)
    preview_checksum: Fingerprint | None = Field(default=None, exclude_if=lambda x: x is None)
    replace: UUID | None = None
    span: UUID | None = None

    @model_validator(mode="after")
    def original_or_excerpt(self):
        if self.documents is not None:
            if not self.expected_files or not self.preview_checksum or self.span or self.page or self.text:
                raise ValueError("Originals require their manifest and preview only")
        elif self.expected_files or self.preview_checksum or not self.text or not self.page:
            raise ValueError("Excerpt requires text and initial page")
        return self


class Edition(CommandBase):
    edition: UUID


class Row(Edition):
    line: int = Field(gt=0, strict=True)


class Assign(Row):
    action: Literal["assign"]
    owner: UUID
    correction_reason: str | None = Field(default=None, min_length=1, max_length=500, pattern=r"\S")
    same_hint: bool = Field(default=False, strict=True)
    category: Literal["required", "scored", "information"]
    due: AwareDatetime


class Reply(Row):
    action: Literal["reply"]
    response: Note
    reference: Label
    quote: Note
    valid_to: AwareDatetime
    variance: bool = Field(strict=True)
    proof_refs: dict[str, Annotated[str, StringConstraints(min_length=1, max_length=240, pattern=r"\S")]] = Field(default_factory=dict, max_length=10)


class Ask(Row):
    action: Literal["ask"]
    question: Note


class Resolve(Row):
    action: Literal["resolve"]
    answer: Note
    source: Label


class Assess(Row):
    action: Literal["review", "exception", "second_review"]
    allow: bool = Field(strict=True)
    reason: Note


class Decision(Edition):
    action: Literal["decide"]
    proceed: bool = Field(strict=True)
    reason: Note


class Verify(Edition):
    action: Literal["verify"]
    checksum: Fingerprint


Command = Annotated[
    Probe | ImportText | Assign | Reply | Ask | Resolve | Assess | Decision | Verify,
    Field(discriminator="action"),
]
