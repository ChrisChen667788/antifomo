"""Manually paired workflow measurements for a customer success plan."""

from datetime import date
from typing import Annotated, Literal
from uuid import UUID
from pydantic import Field, StringConstraints, model_validator

from app.schemas.commercial_r7_service import Command
from app.schemas.commercial_workspace import StrictModel

Note = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=600)]
Minutes = Annotated[int, Field(ge=0, le=14400, strict=True)]


class Pair(StrictModel):
    key: Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[a-zA-Z0-9_-]{1,24}$")]
    before: Minutes
    after: Minutes
    rework: Minutes
    quality: Literal["met", "failed"]


class Sample(StrictModel):
    baseline: date
    observed: date
    process: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=90)]
    reference: Note
    definition: Note
    same_scope: Literal[True]
    hourly_fen: int = Field(strict=True, gt=0, le=10000000)
    cost_fen: int = Field(strict=True, ge=0, le=10000000000)
    volume: int = Field(strict=True, ge=1, le=1000000)
    pairs: list[Pair] = Field(min_length=2, max_length=60)

    @model_validator(mode="after")
    def coherent(self):
        if self.baseline >= self.observed or len({p.key.lower() for p in self.pairs}) != len(self.pairs):
            raise ValueError("请选择先后两期，并用不重复的匿名编号逐项配对")
        if any(p.before == 0 for p in self.pairs) or self.volume < len(self.pairs):
            raise ValueError("基准用时必须大于零，场景处理量不得少于样本量")
        return self


class Preview(StrictModel):
    expected_revision: int = Field(strict=True, ge=1)
    sample: Sample


class Submit(Command):
    action: Literal["impact_submit"]
    sample: Sample
    fingerprint: str = Field(pattern=r"^[a-f0-9]{64}$")


class Decide(Command):
    action: Literal["impact_confirm", "impact_return", "impact_withdraw"]
    trial_revision: int = Field(strict=True, ge=1)
    reason: Note


class Improve(Command):
    action: Literal["impact_improve"]
    trial_revision: int = Field(strict=True, ge=1)
    owner_id: UUID
    due_on: date
    measure: Note
