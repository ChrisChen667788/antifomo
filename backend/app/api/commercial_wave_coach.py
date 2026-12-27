"""Project-scoped local practice, redaction review and matched trials."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.commercial_bidroom import BidRoute
from app.api.commercial_channels import private
from app.db.session import get_db
from app.services.commercial_identity import Principal, current_principal

router = APIRouter(
    prefix="/api/commercial/opportunities/{oid}/review-lab",
    tags=["commercial-coach"],
    route_class=BidRoute,
    dependencies=[Depends(private)],
)
DB = Annotated[Session, Depends(get_db)]
User = Annotated[Principal, Depends(current_principal)]


@router.get("/coach")
def initial(oid: UUID, db: DB, actor: User):
    return execute(oid, db, actor, {})


@router.post("/coach")
def execute(oid: UUID, db: DB, actor: User, payload: dict):
    from app.services.commercial_wave_coach import review

    try:
        return review(db, actor, oid, payload)
    except HTTPException as exc:
        code = {
            403: "coach_forbidden",
            404: "coach_unavailable",
            409: "coach_expired",
            410: "coach_expired",
        }.get(exc.status_code, "coach_invalid")
        raise HTTPException(exc.status_code, {"code": code}) from None
    except (
        ValueError,
        KeyError,
        TypeError,
        OverflowError,
        IndexError,
        PermissionError,
    ):
        raise HTTPException(422, {"code": "coach_invalid"}) from None
