"""R3 memory API. Authenticated actor comes exclusively from current_principal."""
from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.services import commercial_method_copy as methods
from app.schemas.commercial_skill_use import TaskFeedback
from app.models.commercial_memory_entities import CommercialMemoryReceipt, CommercialMemoryRecord
from app.schemas.commercial_memory import (MemoryApprovalRequest, MemoryCandidateCreate, MemoryFeedbackRequest,
    MemoryRecallRequest, MemoryReconcileRequest, MemoryRevokeRequest, MemoryScope)
from app.services.commercial_identity import Principal, current_principal
from app.services.commercial_memory import MemoryBoundaryError, receipt_status
from app.services.commercial_connector_health import observe
from app.services.commercial_memory_bridge import (CommercialMemoryRuntime, memory_record_out,
    submit_memory_review, visible_record, visible_records)

router = APIRouter(prefix="/api/commercial/spaces/{space_id}/memories", tags=["commercial-memory"])


def memory_context(request: Request, response: Response, space_id: UUID, project_id: UUID | None = None,
                   db: Session = Depends(get_db), principal: Principal = Depends(current_principal)):
    response.headers["Cache-Control"] = "private, no-store"
    runtime = getattr(request.app.state, "commercial_memory_runtime", None)
    if runtime is None:
        runtime = CommercialMemoryRuntime()
    if not isinstance(runtime, CommercialMemoryRuntime):
        raise HTTPException(503, "Memory runtime is not configured correctly.")
    scope = MemoryScope(space_id=space_id, project_id=project_id, actor_id=principal.user_id)
    service = runtime.service(scope)
    service._authorize(db, scope, principal)
    return db, principal, scope, service, runtime


def invoke(operation, **kwargs):
    try:
        return operation(**kwargs)
    except MemoryBoundaryError as exc:
        raise HTTPException(409, {"code": str(exc)}) from None


def receipt_out(receipt):
    if receipt is None:
        return {"status": "not_published", "remote_id_count": 0, "retrieval_readiness": "not_verified"}
    return {"id": str(receipt.id), "memory_id": str(receipt.memory_id), "provider": receipt.provider,
            "binding_key": receipt.binding_key, "operation_key": receipt.operation_key,
            "status": receipt_status(receipt), "cross_store_absence_verified": receipt.provider == "memos" and receipt.status == "deleted_control_verified", "remote_id_count": len(receipt.remote_ids),
            "last_error_code": ("memos_legacy_deletion_unverified" if receipt.provider == "memos" and receipt.status == "deleted" else receipt.last_error_code), "reconciliation_ref": receipt.reconciliation_ref,
            "retrieval_readiness": "not_verified", "created_at": receipt.created_at, "updated_at": receipt.updated_at}


def method_access(ctx):
    db, actor, scope, *_ = ctx
    if scope.project_id:
        raise HTTPException(403, "只允许在明确的团队范围内整理方法")
    return db, actor, scope.space_id


@router.get("/methods")
def method_list(review: bool = False, ctx=Depends(memory_context)):
    return methods.listing(*method_access(ctx), review)


@router.post("/methods")
def method_offer(payload: methods.Offer, ctx=Depends(memory_context)):
    return methods.offer(*method_access(ctx), payload)


@router.post("/methods/use")
def method_apply(payload: methods.Use, ctx=Depends(memory_context)):
    return methods.use(*method_access(ctx), payload)


@router.post("/methods/{copy_id}/audit")
def method_review(copy_id: UUID, payload: methods.Audit, ctx=Depends(memory_context)):
    return methods.audit(*method_access(ctx), copy_id, payload)


@router.get("")
def list_memories(offset: int = Query(0, ge=0), limit: int = Query(200, ge=1, le=200), ctx=Depends(memory_context)):
    db, principal, scope, service, _ = ctx
    rows = visible_records(db, service, scope, principal, offset, limit + 1)
    return {"items": rows[:limit], "limit": limit, "offset": offset,
            "next_offset": offset + limit if len(rows) > limit else None}


@router.get("/configuration")
def memory_configuration(ctx=Depends(memory_context)):
    _, _, _, service, _ = ctx
    return {"configured_providers": sorted(service.providers), "external_calls_default": False,
            "facts_remain_in_evidence_store": True, "local_source_guard_configured": service.source_guard is not None,
            "reconciliation_guard_configured": service.reconciliation_guard is not None}


@router.post("/candidates", status_code=201)
def propose_memory(payload: MemoryCandidateCreate, ctx=Depends(memory_context)):
    db, principal, scope, service, _ = ctx
    record = invoke(service.propose, db=db, scope=scope, principal=principal, request=payload)
    return memory_record_out(visible_record(db, service, scope, principal, record.id))


@router.post("/recall")
def recall_memories(payload: MemoryRecallRequest, ctx=Depends(memory_context)):
    db, principal, scope, service, _ = ctx
    with observe(db, scope, local=not payload.use_providers):
        result = invoke(service.recall, db=db, scope=scope, principal=principal,
                        **payload.model_dump(exclude={"task_ref"}))
    if payload.task_ref:
        from app.services.commercial_skill_use import trace_lookup
        result.lookup_id = UUID(trace_lookup(db, principal, scope, payload.task_ref.strip(), result))
    return result


@router.get("/revoked-projections")
def revoked_projections(offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=200), ctx=Depends(memory_context)):
    db, principal, scope, service, _ = ctx
    service._authorize(db, scope, principal, "reviewer")
    rows = list(db.scalars(select(CommercialMemoryReceipt).join(CommercialMemoryRecord).where(
        CommercialMemoryRecord.space_id == scope.space_id, CommercialMemoryRecord.project_id == scope.project_id,
        CommercialMemoryRecord.audience == "project", CommercialMemoryRecord.status == "revoked",
        CommercialMemoryReceipt.provider == "memos",
    ).order_by(CommercialMemoryReceipt.created_at.desc(), CommercialMemoryReceipt.id).offset(offset).limit(limit + 1)))
    fields = ("memory_id", "provider", "status", "remote_id_count", "cross_store_absence_verified", "last_error_code", "retrieval_readiness")
    return {"items": [{k: result[k] for k in fields} for result in map(receipt_out, rows[:limit])],
            "next_offset": offset + limit if len(rows) > limit else None}


@router.get("/{memory_id}")
def read_memory(memory_id: UUID, ctx=Depends(memory_context)):
    db, principal, scope, service, _ = ctx
    return memory_record_out(visible_record(db, service, scope, principal, memory_id))


@router.post("/{memory_id}/review", status_code=201)
def request_memory_review(memory_id: UUID, ctx=Depends(memory_context)):
    db, principal, scope, service, _ = ctx
    return submit_memory_review(db, service, scope, principal, memory_id)


@router.post("/{memory_id}/approve")
def approve_memory(memory_id: UUID, payload: MemoryApprovalRequest, ctx=Depends(memory_context)):
    db, principal, scope, service, _ = ctx
    record = invoke(service.approve, db=db, scope=scope, principal=principal, memory_id=memory_id,
        expected_digest=payload.expected_digest, expected_revision=payload.expected_revision, review_ref=str(payload.review_id))
    return memory_record_out(visible_record(db, service, scope, principal, record.id))


@router.post("/{memory_id}/publish")
def publish_memory(memory_id: UUID, ctx=Depends(memory_context)):
    db, principal, scope, service, _ = ctx
    with observe(db,scope):
        return receipt_out(invoke(service.publish, db=db, scope=scope, principal=principal, memory_id=memory_id))


@router.post("/{memory_id}/revoke")
def revoke_memory(memory_id: UUID, payload: MemoryRevokeRequest, ctx=Depends(memory_context)):
    db, principal, scope, service, _ = ctx
    record = invoke(service.revoke, db=db, scope=scope, principal=principal, memory_id=memory_id, reason=payload.reason)
    return {"id": str(record.id), "status": record.status, "revoked_at": record.revoked_at}


@router.post("/{memory_id}/feedback", status_code=201)
def memory_feedback(memory_id: UUID, payload: TaskFeedback | MemoryFeedbackRequest, ctx=Depends(memory_context)):
    db, principal, scope, service, _ = ctx
    if isinstance(payload, TaskFeedback):
        from app.services.commercial_skill_use import feedback
        return feedback(db, principal, scope, memory_id, payload)
    result = invoke(service.feedback, db=db, scope=scope, principal=principal, memory_id=memory_id, **payload.model_dump())
    return {"id": str(result.id), "memory_id": str(result.memory_id), "outcome": result.outcome, "task_ref": result.task_ref}


@router.get("/{memory_id}/receipt")
def memory_receipt(memory_id: UUID, ctx=Depends(memory_context)):
    db, principal, scope, service, _ = ctx
    service._authorize(db, scope, principal, "reviewer")
    service._record(db, scope, memory_id)
    return receipt_out(db.scalar(select(CommercialMemoryReceipt).where(CommercialMemoryReceipt.memory_id == memory_id)))


@router.post("/{memory_id}/delete-projection")
def delete_memory_projection(memory_id: UUID, ctx=Depends(memory_context)):
    db, principal, scope, service, _ = ctx
    return receipt_out(invoke(service.delete_projection, db=db, scope=scope, principal=principal, memory_id=memory_id))


@router.post("/{memory_id}/reconcile")
def reconcile_memory(memory_id: UUID, payload: MemoryReconcileRequest, ctx=Depends(memory_context)):
    db, principal, scope, service, _ = ctx
    return receipt_out(invoke(service.reconcile, db=db, scope=scope, principal=principal, memory_id=memory_id, **payload.model_dump()))
