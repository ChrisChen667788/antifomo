"""Authenticated read-only project bid checks."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.api.commercial_bidroom import BidRoute
from app.api.commercial_channels import private
from app.db.session import get_db
from app.services.commercial_identity import Principal, current_principal

router = APIRouter(
    route_class=BidRoute,
    prefix="/api/commercial/opportunities/{oid}/review-lab",
    tags=["commercial-bid-review"],
    dependencies=[Depends(private)],
)


@router.post("/bid")
def review(
    oid: UUID,
    command: dict,
    db: Annotated[Session, Depends(get_db)],
    actor: Annotated[Principal, Depends(current_principal)],
):
    from app.services.commercial_wave_bid import analyse

    try:
        return analyse(db, actor, oid, command)
    except HTTPException as exc:
        code = {
            403: "bid_review_access",
            404: "bid_review_unavailable",
            409: "bid_review_changed",
        }.get(exc.status_code, "bid_review_invalid")
        raise HTTPException(exc.status_code, {"code": code}) from None
    except (
        ValidationError,
        ValueError,
        TypeError,
        KeyError,
        OverflowError,
        IndexError,
    ):
        raise HTTPException(422, {"code": "bid_review_invalid"}) from None
