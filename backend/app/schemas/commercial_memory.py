"""Small, explicit contracts for approved experience, not factual evidence."""
from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


class MemoryScope(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    space_id: UUID
    actor_id: UUID
    project_id: UUID | None = None

    @property
    def tenant_id(self) -> UUID:
        # R3 uses KnowledgeSpace as the security boundary; there is no client-selected tenant.
        return self.space_id


class MemorySourceRef(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    resource_type: Literal["evidence", "artifact", "review", "experience"]
    resource_id: str = Field(min_length=1, max_length=120)
    revision: int = Field(ge=1)
    content_digest: str = Field(pattern=r"^[0-9a-f]{64}$")


class MemoryCandidateCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    idempotency_key: str = Field(min_length=1, max_length=120, pattern=r"^[A-Za-z0-9:._-]+$")
    audience: Literal["personal", "project"] = "personal"
    destination: Literal["local", "memmy", "memos"] = "local"
    kind: Literal["preference", "working_context", "lesson", "procedure"] = "lesson"
    content: str = Field(min_length=1, max_length=8000)
    source_refs: tuple[MemorySourceRef, ...] = Field(min_length=1, max_length=20)
    expires_at: datetime | None = None

    @model_validator(mode="after")
    def validate_boundary(self):
        if not self.content.strip():
            raise ValueError("Memory content must not be blank.")
        if self.destination == "memmy" and self.audience != "personal":
            raise ValueError("Memmy stores explicitly selected personal experience only.")
        if self.destination == "memos" and self.audience != "project":
            raise ValueError("The MemOS projection stores approved project experience only.")
        if self.expires_at is not None and self.expires_at.tzinfo is None:
            raise ValueError("expires_at must include a timezone.")
        return self


class MethodEvidence(BaseModel):
    topic: str
    section: str
    question: str
    tokens: list[str]
    markers: list[str] = Field(default_factory=list)
    role_match: Literal["same", "cross", "unknown"] = "unknown"


class MethodChoice(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    focus: str = Field(pattern=r"^[a-z]{1,32}$")
    context: str = Field(pattern=r"^[0-9a-f]{64}$")


class MethodOption(BaseModel):
    choice: MethodChoice
    title: str
    limit: str


class MemoryRecallItem(BaseModel):
    method_evidence: MethodEvidence | None = None
    display_ttl_ms: int = Field(ge=0, le=30_000)
    skill_fields: dict[str, str] | None = None
    id: UUID
    content: str
    content_digest: str
    revision: int
    kind: str
    audience: str
    source_refs: list[MemorySourceRef]
    retrieval_mode: Literal["local_lexical", "provider_ranked"]
    # This is rank evidence only. Neither a probability nor factual/business confidence.
    lexical_overlap: float


class ExperienceGuide(BaseModel):
    model_config = ConfigDict(frozen=True)
    scene: Literal["budget", "metric", "demo", "clock"]
    title: str
    question: str
    stop: str
    source: str
    prompt: str


class MemoryRecallResult(BaseModel):
    method_options: list[MethodOption] = Field(default_factory=list)
    method_selected: MethodOption | None = None
    method_mode: Literal["baseline", "task", "hybrid"] = "baseline"
    source_guide: ExperienceGuide | None = None
    lookup_id: UUID | None = None
    route: str = "local"
    reason: str = ""
    clarify_key: str | None = None
    index_watermark: str | None = None
    semantic_status: str | None = None
    source_ref: MemorySourceRef | None = None
    card_revision: int | None = None
    choice: Literal["matched", "clarify", "source_required", "no_match"] = "no_match"
    guidance: str = ""
    items: list[MemoryRecallItem]
    provider_status: dict[str, str] = Field(default_factory=dict)
    evidence_class: str = "reviewed_experience_not_authoritative_fact"


class MemoryRecallRequest(BaseModel):
    method_choice: MethodChoice | None = None
    method_mode: Literal["baseline", "task", "hybrid"] = "baseline"
    model_config = ConfigDict(extra="forbid")
    task_ref: str | None = Field(default=None, min_length=1, max_length=120, pattern=r"\S")
    query: str = Field(min_length=1, max_length=2000)
    limit: int = Field(default=8, ge=1, le=50)
    use_providers: bool = False
    supplement_local: bool = False
    clarify_answer: Literal["submission","acceptance"] | None = None


class MemoryApprovalRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    review_id: UUID
    expected_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    expected_revision: int = Field(ge=1)


class MemoryRevokeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: str = Field(min_length=1, max_length=200)


class MemoryFeedbackRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    outcome: Literal["useful", "irrelevant", "outdated", "contradicted"]
    task_ref: str = Field(min_length=1, max_length=120)


class MemoryReconcileRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reconciliation_ref: str = Field(min_length=1, max_length=120)
    remote_ids: list[str] | None = Field(default=None, max_length=100)
    confirmed_absent: bool = False
