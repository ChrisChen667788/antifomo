from typing import Annotated
from uuid import UUID
from fastapi import APIRouter, Depends, Query
from fastapi.responses import PlainTextResponse
from sqlalchemy.orm import Session
from app.db.session import get_db
from app.schemas.commercial_r8_radar import (
    Filters,
    Kind,
    SaveView,
    Impact,
    Brief,
    ReviewBrief,
)
from app.services.commercial_identity import Principal, current_principal
from app.services.commercial_business import _opportunity
from app.services import commercial_r8_radar as svc

router = APIRouter(prefix="/api/commercial", tags=["commercial-radar-research"])
DB = Annotated[Session, Depends(get_db)]
Actor = Annotated[Principal, Depends(current_principal)]
Term = Annotated[str, Query(max_length=100)]


@router.get("/spaces/{sid}/signal-search")
def signal_search(
    sid: UUID,
    db: DB,
    actor: Actor,
    buyer: Term = "",
    region: Term = "",
    industry: Term = "",
    kind: Kind = "",
    offset: int = Query(0, ge=0),
    limit: int = Query(25, ge=1, le=100),
):
    return svc.search(
        db,
        actor,
        sid,
        Filters(buyer=buyer, region=region, industry=industry, kind=kind),
        offset,
        limit,
    )


@router.get("/spaces/{sid}/signal-search-views")
def views(sid: UUID, db: DB, actor: Actor):
    return svc.views(db, actor, sid)


@router.post("/spaces/{sid}/signal-search-views")
def save_view(sid: UUID, payload: SaveView, db: DB, actor: Actor):
    return svc.save_view(db, actor, sid, payload)


@router.get("/opportunities/{oid}/change-impacts")
def impacts(oid: UUID, db: DB, actor: Actor):
    return {"items": svc.impact_rows(db, actor, _opportunity(db, actor, oid))}


@router.post("/opportunities/{oid}/change-impacts")
def save_impact(oid: UUID, payload: Impact, db: DB, actor: Actor):
    return svc.save_impact(db, actor, oid, payload)


@router.get("/opportunities/{oid}/research-brief")
def brief(oid: UUID, db: DB, actor: Actor):
    return svc.brief_state(db, actor, _opportunity(db, actor, oid))


@router.post("/opportunities/{oid}/research-brief")
def save_brief(oid: UUID, payload: Brief, db: DB, actor: Actor):
    return svc.save_brief(db, actor, oid, payload)


@router.post("/opportunities/{oid}/research-brief/review")
def review(oid: UUID, payload: ReviewBrief, db: DB, actor: Actor):
    return svc.review_brief(db, actor, oid, payload)


@router.get(
    "/opportunities/{oid}/research-brief/export", response_class=PlainTextResponse
)
def export(oid: UUID, db: DB, actor: Actor):
    return PlainTextResponse(
        svc.export_brief(db, actor, oid),
        headers={
            "Content-Disposition": 'attachment; filename="project-research.txt"',
            "Cache-Control": "no-store",
        },
    )
