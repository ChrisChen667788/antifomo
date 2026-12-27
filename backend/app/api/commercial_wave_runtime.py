"""Project-scoped, read-only local runtime review."""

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
    tags=["commercial-runtime"],
    route_class=BidRoute,
    dependencies=[Depends(private)],
)


@router.post("/runtime")
def runtime_review(
    oid: UUID,
    db: Annotated[Session, Depends(get_db)],
    actor: Annotated[Principal, Depends(current_principal)],
    payload: dict,
):
    from app.services.commercial_wave_runtime import review

    try:
        return review(db, actor, oid, payload)
    except HTTPException as exc:
        message = {
            403: "runtime_review_forbidden",
            404: "runtime_review_unavailable",
            409: "runtime_review_changed",
            410: "runtime_review_changed",
        }
        raise HTTPException(
            exc.status_code,
            {"code": message.get(exc.status_code, "runtime_review_invalid")},
        ) from None
    except (ValueError, KeyError, TypeError, OverflowError, IndexError):
        raise HTTPException(422, {"code": "runtime_review_invalid"}) from None
