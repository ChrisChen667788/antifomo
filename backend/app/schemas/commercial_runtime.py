from __future__ import annotations

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


class RuntimeSchema(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class CommercialStageSpec(RuntimeSchema):
    key: str = Field(min_length=1, max_length=100, pattern=r"^[a-z][a-z0-9_]*$")
    version: str = Field(min_length=1, max_length=40)


class CommercialRunCreate(RuntimeSchema):
    space_id: UUID
    workflow_key: str = Field(min_length=1, max_length=100, pattern=r"^[a-z][a-z0-9_.-]*$")
    stages: list[CommercialStageSpec] = Field(min_length=1, max_length=32)
    input_payload: dict = Field(default_factory=dict)
    idempotency_key: str = Field(min_length=1, max_length=120)
    budget_minor_units: int = Field(default=0, ge=0, le=100_000_000)
    max_tool_calls: int = Field(default=20, ge=0, le=1000)
    max_runtime_seconds: int = Field(default=600, ge=1, le=86400)
    task_envelope_id: UUID | None = None

    @model_validator(mode="after")
    def unique_stages(self):
        keys = [stage.key for stage in self.stages]
        if len(set(keys)) != len(keys):
            raise ValueError("Stage keys must be unique.")
        return self


class CommercialRunCancel(RuntimeSchema):
    reason: str = Field(min_length=1, max_length=1000)


class CommercialToolReconcile(RuntimeSchema):
    tool_call_id: UUID
    resolution: Literal["succeeded", "failed"]
    output_payload: dict = Field(default_factory=dict)
    actual_cost: int = Field(ge=0)
    evidence_ref: str = Field(min_length=1, max_length=500)
    note: str = Field(min_length=1, max_length=1000)
