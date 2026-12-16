"""Source operations and trial publication for a registered team subscription."""

from datetime import UTC, datetime
from typing import Annotated, Literal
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

    synonym_groups: list[Term] | None = Field(default=None, max_length=12, exclude_if=lambda v: v is None)
    subject_exclusions: list[Term] | None = Field(default=None, max_length=24, exclude_if=lambda v: v is None)
    implementation_exclusions: list[Term] | None = Field(default=None, max_length=24, exclude_if=lambda v: v is None)
    buyer_exclusions: list[Term] | None = Field(default=None, max_length=24, exclude_if=lambda v: v is None)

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


class FreezeTrial(StrictModel):
    action: Literal["freeze"]
    manifest_id: UUID
    manifest_revision: int = Field(ge=1)
    track_revision: int = Field(ge=1)
    rules: Rules
    idempotency_key: str = Field(min_length=1, max_length=120)


class TrialAction(StrictModel):
    action: Literal["vote", "resolve", "sign", "publish", "discard", "rollback"]
    trial_id: UUID
    expected_revision: int = Field(ge=1)
    idempotency_key: str = Field(min_length=1, max_length=120)
    sample_key: str | None = Field(default=None, max_length=64)
    contact: Literal["yes", "no", "uncertain"] | None = None
    fit: Literal["yes", "no", "uncertain"] | None = None
    minutes: int | None = Field(default=None, ge=1, le=1440)
    verdict: Literal["valid", "invalid"] | None = None
    token: str | None = Field(default=None, max_length=100)


@router.get("/tracks/{tid}/trials")
def list_trials(sid: UUID, tid: UUID, db: DB, actor: Actor):
    from app.services.commercial_rule_trial import index

    return index(db, actor, sid, tid)


@router.post("/tracks/{tid}/trials")
def handle_trial(sid: UUID, tid: UUID, cmd: FreezeTrial | TrialAction, db: DB, actor: Actor):
    from app.services.commercial_rule_trial import command

    return command(db, actor, sid, tid, cmd)
