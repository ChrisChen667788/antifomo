"""Authenticated review of public tenders. All responses are private and uncacheable."""

from uuid import UUID

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from app.api.commercial_bidroom import BidRoute
from app.api.commercial_r8_radar import DB, Actor

router = APIRouter(
    route_class=BidRoute,
    prefix="/api/commercial/spaces/{space_id}/review-lab",
    tags=["commercial-radar"],
)


class Command(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    action: str = Field(min_length=1, max_length=28)
    params: dict = Field(default_factory=dict, max_length=16)

    @model_validator(mode="wrap")
    @classmethod
    def private_errors(cls, value, handler):
        try:
            return handler(value)
        except ValidationError:
            raise HTTPException(422, {"code": "radar_invalid_request"}) from None


@router.post("/radar")
def radar(space_id: UUID, payload: Command, db: DB, actor: Actor, response: Response):
    from app.services.commercial_wave_radar import execute

    response.headers["Cache-Control"] = "private, no-store"
    return execute(db, actor, space_id, payload.action, payload.params)
