"""Frozen, source-scoped role evaluations and independent reviewer scores."""

from datetime import UTC, datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, model_validator
from app.schemas.commercial_workspace import StrictModel

Text = Annotated[str, Field(min_length=1, max_length=1200)]
Role = Literal["sales", "presales", "delivery", "service"]
Method = Literal["source_order", "ranked", "grounded_draft", "field_checked"]


class Request(StrictModel):
    idempotency_key: str = Field(min_length=1, max_length=120)


class Revision(Request):
    expected_revision: int = Field(ge=1)


class QualityPolicy(Request):
    expected_revision: int = Field(ge=0)
    release: str = Field(min_length=1, max_length=64)
    max_p95_seconds: float = Field(gt=0, le=604800, allow_inf_nan=False)
    min_citation_fraction: float = Field(ge=0, le=1, allow_inf_nan=False)
    max_cost_minor: int = Field(ge=0)
    candidate_enabled: bool = True
    paused_candidate: Literal["ranked", "grounded_draft", "field_checked"] | None = None
    reason: Text


class Sample(Request):
    opportunity_id: UUID
    role: Role
    question: Text
    evidence_quote: str = Field(default="", max_length=1000)
    answerable: bool
    baseline_tool: Text
    authorization_ref: Text
    provenance: Literal["synthetic", "internal_trial", "customer_trial"] = "synthetic"
    difficulty: Literal["routine", "complex", "insufficient"]

    @model_validator(mode="after")
    def reference(self):
        if self.answerable != bool(self.evidence_quote.strip()):
            raise ValueError("Supply a source excerpt for an answerable question only")
        return self


class Observation(Revision):
    workflow: Literal["baseline", "assisted"]
    started_at: datetime
    ended_at: datetime
    outcome: Literal["completed", "failed", "abandoned", "excluded"]
    revisions: int = Field(ge=0, le=10000)
    reason: str = Field(default="", max_length=1000)
    business_error: Literal[
        "none", "privacy", "hard_qualification", "deadline", "expired", "missed_reminder", "other"
    ] = "none"
    model_cost_minor: int | None = Field(default=None, ge=0)
    human_cost_minor: int | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def valid_measure(self):
        if any(d.tzinfo is None or d.utcoffset() is None for d in [self.started_at, self.ended_at]):
            raise ValueError("Time-zone offsets are required")
        if not self.started_at <= self.ended_at <= datetime.now(UTC):
            raise ValueError("Supply an observed interval ending in the past")
        if self.outcome != "completed" and not self.reason:
            raise ValueError("An unsuccessful or excluded observation requires a reason")
        return self


class Replay(Revision):
    reference_limit: int = Field(default=2, ge=1, le=5)
    candidate: Literal["ranked", "grounded_draft", "field_checked"] = "ranked"
    baseline: Literal["source_order", "ranked"] = "source_order"

    @model_validator(mode="after")
    def distinct_methods(self):
        if self.candidate == self.baseline:
            raise ValueError("Choose two different methods")
        return self


class Review(Revision):
    replay_id: str = Field(min_length=1, max_length=64)
    preferred: Literal["A", "B", "tie", "neither"]
    reason: Text
