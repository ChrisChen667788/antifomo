from typing import Literal
from uuid import UUID

from pydantic import Field, model_validator

from app.schemas.commercial_workspace import StrictModel


SourceKind = Literal["report", "action_card", "focus_reference"]


class SourceRef(StrictModel):
    source_kind: SourceKind
    source_id: UUID


class GrantRequest(SourceRef):
    space_id: UUID
    purpose: Literal["team_enablement"] = "team_enablement"


class PreviewRequest(StrictModel):
    space_id: UUID
    items: list[SourceRef] = Field(min_length=1, max_length=100)
    purpose: Literal["team_enablement"] = "team_enablement"

    @model_validator(mode="after")
    def distinct_sources(self):
        if len({(ref.source_kind, ref.source_id) for ref in self.items}) != len(self.items):
            raise ValueError("Duplicate source in manifest")
        return self


class ApplyRequest(PreviewRequest):
    snapshot_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    idempotency_key: str = Field(min_length=1, max_length=120)
