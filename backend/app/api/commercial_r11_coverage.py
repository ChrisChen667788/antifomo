"""Source operations and trial publication for a registered team subscription."""

from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query
from pydantic import Field, StringConstraints, field_validator

from app.api.commercial_r8_radar import Actor, DB
from app.schemas.commercial_workspace import StrictModel
from app.services import commercial_r11_coverage as service

router = APIRouter(
    prefix="/api/commercial/spaces/{sid}/coverage", tags=["coverage-operations"]
)
Term = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)
]


class Rules(StrictModel):
    aliases: list[Term] = Field(max_length=24)
    regions: list[Term] = Field(max_length=16)
    exclude_terms: list[Term] = Field(max_length=24)

    title_exclusions: list[Term] | None = Field(default=None, max_length=24, exclude_if=lambda v: v is None)

    @field_validator("aliases", "regions", "exclude_terms", "title_exclusions")
    @classmethod
    def unique(cls, terms):
        return list(dict.fromkeys(terms)) if terms is not None else None


class Adopt(StrictModel):
    expected_revision: int = Field(ge=1)
    idempotency_key: str = Field(min_length=1, max_length=100)
    as_of: datetime
    token: str = Field(pattern=r"^[0-9a-f]{64}$")
    rules: Rules


@router.get("/tracks")
def tracks(sid: UUID, db: DB, actor: Actor):
    return {"items": service.list_tracks(db, actor, sid)}


@router.get("/tracks/{tid}/report")
def report(
    sid: UUID, tid: UUID, db: DB, actor: Actor, days: int = Query(7, ge=1, le=30)
):
    return service.report(db, actor, sid, tid, days)


@router.post("/tracks/{tid}/preview")
def preview(sid: UUID, tid: UUID, rules: Rules, db: DB, actor: Actor):
    return service.trial(db, actor, sid, tid, rules, datetime.now(UTC).isoformat())


@router.post("/tracks/{tid}/adopt")
def adopt(sid: UUID, tid: UUID, cmd: Adopt, db: DB, actor: Actor):
    return service.adopt(db, actor, sid, tid, cmd)
