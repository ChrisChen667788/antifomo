from uuid import UUID
from fastapi import APIRouter, Depends, Request, Response, HTTPException, Query
from sqlalchemy import select, tuple_
from sqlalchemy.orm import Session
from app.db.session import get_db
from app.models.commercial_workspace import CommercialDraft, CommercialReviewBinding, OrganizationProfileRevision
from app.models.decision_studio_entities import KnowledgeReviewThread
from app.schemas.commercial_workspace import DraftCreate, DraftUpdate, ProfileUpdate, ReviewCreate, ReviewDecision
from app.services.commercial_identity import Principal, current_principal, require_role
from app.services import commercial_workspace as service

router = APIRouter(tags=["commercial-workspace"])


@router.get("/api/organization/profile")
def get_profile(space_id: UUID, db: Session = Depends(get_db), principal: Principal = Depends(current_principal)):
    return service.read_profile(db, principal, space_id)


@router.put("/api/organization/profile")
def put_profile(payload: ProfileUpdate, db: Session = Depends(get_db), principal: Principal = Depends(current_principal)):
    return service.put_profile(db, principal, payload)


@router.get("/api/organization/profile/revisions")
def profile_revisions(space_id: UUID, db: Session = Depends(get_db), principal: Principal = Depends(current_principal)):
    require_role(db, space_id, principal)
    rows = db.scalars(select(OrganizationProfileRevision).where(OrganizationProfileRevision.space_id == space_id).order_by(OrganizationProfileRevision.revision.desc()).limit(100)).all()
    return [{"revision": r.revision, "profile": r.payload, "actor_id": str(r.actor_id), "created_at": r.created_at} for r in rows]


def visible_page(db, query, order_model, present, limit, after):
    # Permission is evaluated from the current draft and pinned review sources.
    # The cursor must itself remain visible in the requested space.
    if after is not None:
        cursor = db.scalar(query.where(order_model.id == after))
        if cursor is None:
            raise HTTPException(404, "Page cursor unavailable")
        try:
            present(cursor)
        except HTTPException as exc:
            if exc.status_code not in {403, 404}:
                raise
            raise HTTPException(404, "Page cursor unavailable") from exc
        boundary = select(order_model.created_at, order_model.id).where(order_model.id == after).correlate(None)
        query = query.where(tuple_(order_model.created_at, order_model.id) < boundary.scalar_subquery())
    ordered = query.order_by(order_model.created_at.desc(), order_model.id.desc()).execution_options(yield_per=64)
    visible = []
    with db.scalars(ordered) as rows:
        for row in rows:
            try:
                visible.append(present(row))
            except HTTPException as exc:
                if exc.status_code not in {403, 404}:
                    raise
            if len(visible) == limit:
                break
    return visible


@router.get("/api/commercial/drafts")
def drafts(space_id: UUID, db: Session = Depends(get_db), principal: Principal = Depends(current_principal),
           limit: int = Query(default=100, ge=1, le=100), after: UUID | None = None):
    require_role(db, space_id, principal)
    query = select(CommercialDraft).where(CommercialDraft.space_id == space_id)
    return visible_page(db, query, CommercialDraft,
                        lambda row: service.draft_out(service.draft_for_actor(db, principal, row.id)), limit, after)


@router.post("/api/commercial/drafts", status_code=201)
def new_draft(payload: DraftCreate, db: Session = Depends(get_db), principal: Principal = Depends(current_principal)):
    return service.create_draft(db, principal, payload)


@router.get("/api/commercial/drafts/{draft_id}")
def draft(draft_id: UUID, db: Session = Depends(get_db), principal: Principal = Depends(current_principal)):
    return service.draft_out(service.draft_for_actor(db, principal, draft_id))


@router.put("/api/commercial/drafts/{draft_id}")
def save_draft(draft_id: UUID, payload: DraftUpdate, db: Session = Depends(get_db), principal: Principal = Depends(current_principal)):
    return service.update_draft(db, principal, draft_id, payload)


@router.get("/api/reviews")
def reviews(space_id: UUID, db: Session = Depends(get_db), principal: Principal = Depends(current_principal),
            limit: int = Query(default=100, ge=1, le=100), after: UUID | None = None):
    require_role(db, space_id, principal)
    query = select(CommercialReviewBinding).join(
        KnowledgeReviewThread, KnowledgeReviewThread.id == CommercialReviewBinding.review_id
    ).where(KnowledgeReviewThread.space_id == space_id)
    return visible_page(db, query, KnowledgeReviewThread,
                        lambda row: service.review_out(db, row, principal), limit, after)


@router.post("/api/reviews", status_code=201)
def new_review(payload: ReviewCreate, db: Session = Depends(get_db), principal: Principal = Depends(current_principal)):
    return service.create_review(db, principal, payload)


@router.get("/api/reviews/{review_id}/experience")
def review_experience(review_id: UUID, request: Request, response: Response, db: Session = Depends(get_db),
                      principal: Principal = Depends(current_principal)):
    from app.services.commercial_memory_bridge import review_experience as read_experience

    response.headers["Cache-Control"] = "private, no-store"
    runtime = getattr(request.app.state, "commercial_memory_runtime", None)
    return read_experience(db, principal, review_id, getattr(runtime, "source_guard", None))


@router.post("/api/reviews/{review_id}/decision")
def review_decision(review_id: UUID, payload: ReviewDecision, request: Request, db: Session = Depends(get_db), principal: Principal = Depends(current_principal)):
    runtime = getattr(request.app.state, 'commercial_memory_runtime', None)
    return service.decide_review(db, principal, review_id, payload, memory_source_guard=getattr(runtime, 'source_guard', None))
