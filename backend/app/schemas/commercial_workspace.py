from __future__ import annotations

from typing import Literal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, model_validator


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class DomainProfile(StrictModel):
    key: str = Field(min_length=1, max_length=80, pattern=r"^[a-z0-9_-]+$")
    name: str = Field(min_length=1, max_length=120)
    keywords: list[str] = Field(default_factory=list, max_length=50)
    negative_examples: list[str] = Field(default_factory=list, max_length=30)
    routes: list[str] = Field(default_factory=lambda: ["existing_system", "rules", "bi", "rag", "agent"], max_length=20)


class ProfilePayload(StrictModel):
    name: str = Field(min_length=1, max_length=120)
    domains: list[DomainProfile] = Field(min_length=1, max_length=10)
    industries: list[str] = Field(default_factory=list, max_length=30)
    regions: list[str] = Field(default_factory=list, max_length=30)
    capability_scope: list[str] = Field(default_factory=list, max_length=50)
    hardware_policy: Literal["research", "partner", "in_scope", "out_of_scope"] = "research"
    priority_weights: dict[str, int] = Field(default_factory=lambda: {"value": 25, "timing": 20, "feasibility": 20, "fit": 20, "path": 15})
    data_mode: Literal["synthetic", "authorized"] = "synthetic"
    memory_policy: dict[str, bool] = Field(default_factory=lambda: {"memmy_enabled": False, "memos_enabled": False, "team_promotion_enabled": False})

    @model_validator(mode="after")
    def validate_profile(self):
        if set(self.memory_policy) != {"memmy_enabled", "memos_enabled", "team_promotion_enabled"}:
            raise ValueError("Memory policy accepts only named provider switches; credentials belong in server configuration")
        if set(self.priority_weights) != {"value", "timing", "feasibility", "fit", "path"} or sum(self.priority_weights.values()) != 100 or min(self.priority_weights.values()) < 0:
            raise ValueError("Priority weights must have five dimensions and sum to 100")
        keys = [d.key for d in self.domains]
        if len(keys) != len(set(keys)):
            raise ValueError("Domain keys must be unique")
        return self


class ProfileUpdate(StrictModel):
    space_id: UUID
    expected_revision: int = Field(ge=0)
    idempotency_key: str = Field(min_length=1, max_length=120)
    profile: ProfilePayload


class DraftCreate(StrictModel):
    space_id: UUID
    title: str = Field(min_length=1, max_length=240)
    kind: Literal["discovery_brief", "strategy", "capability", "experience", "report"] = "report"
    content: dict
    idempotency_key: str = Field(min_length=1, max_length=120)


class DraftUpdate(StrictModel):
    expected_revision: int = Field(ge=1)
    content: dict


class ReviewCreate(StrictModel):
    draft_id: UUID
    expected_revision: int = Field(ge=1)
    purpose: Literal["internal", "customer_facing", "experience_promotion"] = "internal"
    comment: str = Field(default="", max_length=2000)


class ReviewDecision(StrictModel):
    expected_revision: int = Field(ge=1)
    expected_digest: str = Field(pattern=r"^[a-f0-9]{64}$")
    decision: Literal["approved", "changes_requested", "rejected"]
    reason: str = Field(min_length=1, max_length=2000)
