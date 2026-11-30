"""Trusted commercial runtime API; execution remains a registered worker operation."""
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models.commercial_runtime import CommercialRun
from app.schemas.commercial_runtime import CommercialRunCancel, CommercialRunCreate, CommercialToolReconcile
from app.services import commercial_runtime as service
from app.services.commercial_identity import Principal, current_principal, require_role
from app.services.task_envelope_service import TaskEnvelopeError

router = APIRouter(prefix="/api/commercial/runs", tags=["commercial-runs"])


def _invoke(call):
    try:
        return call()
    except (service.RuntimeFailure, TaskEnvelopeError) as exc:
        raise HTTPException(exc.status_code, detail={"code": exc.code}) from None


@router.get("")
def list_runs(space_id: UUID, db: Session = Depends(get_db), principal: Principal = Depends(current_principal)):
    require_role(db, space_id, principal)
    rows = db.scalars(select(CommercialRun).where(CommercialRun.space_id == space_id)
                      .order_by(CommercialRun.created_at.desc()).limit(100)).all()
    return [service.serialize_run(db, row) for row in rows]


@router.post("", status_code=201)
def new_run(payload: CommercialRunCreate, db: Session = Depends(get_db), principal: Principal = Depends(current_principal)):
    if payload.workflow_key == "radar.track" or (payload.workflow_key == "intelligence.source" and "track_cursor" in payload.input_payload):
        raise HTTPException(422, detail={"code": "use_track_subscription_endpoint"})
    return _invoke(lambda: service.serialize_run(db, service.create_run(db, principal=principal, request=payload)))


@router.get("/{run_id}")
def run_detail(run_id: UUID, db: Session = Depends(get_db), principal: Principal = Depends(current_principal)):
    return _invoke(lambda: service.serialize_run(db, service.get_run(db, principal=principal, run_id=run_id)))


@router.post("/{run_id}/cancel")
def cancel(run_id: UUID, payload: CommercialRunCancel, db: Session = Depends(get_db), principal: Principal = Depends(current_principal)):
    return _invoke(lambda: service.serialize_run(db, service.cancel_run(db, principal=principal, run_id=run_id, reason=payload.reason)))


@router.post("/{run_id}/reconcile")
def reconcile(run_id: UUID, payload: CommercialToolReconcile, db: Session = Depends(get_db), principal: Principal = Depends(current_principal)):
    return _invoke(lambda: service.serialize_run(db, service.reconcile_tool(db, principal=principal, run_id=run_id, request=payload)))
