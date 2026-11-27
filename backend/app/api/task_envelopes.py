from __future__ import annotations

import hashlib
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.session import get_db
from app.schemas.task_envelopes import (
    TaskApprovalCreateRequest, TaskCancelRequest, TaskEnvelopeCreateOut,
    TaskEnvelopeCreateRequest, TaskEnvelopeOut, TaskReconcileRequest,
)
from app.services.commercial_identity import Principal, principal_from_request, require_role
from app.services.task_envelope_service import (
    TaskEnvelopeError, approve_envelope, cancel_envelope, create_envelope,
    get_envelope, reconcile_envelope, serialize_envelope,
)
from app.services.user_context import ensure_demo_user

router = APIRouter(prefix="/api/task-envelopes", tags=["task-envelopes"])
TEAM_PROPOSAL_SCOPES = frozenset({"task:read", "artifact:read", "artifact:write", "research:read", "knowledge:read"})


def _raise_api_error(error: TaskEnvelopeError) -> None:
    raise HTTPException(status_code=error.status_code, detail={"code": error.code, "message": str(error)}) from error


def _principal(request: Request, db: Session = Depends(get_db)) -> Principal:
    if get_settings().commercial_team_mode or request.headers.get("authorization"):
        return principal_from_request(request, db)
    if request.headers.get("x-anti-fomo-actor-id"):
        raise HTTPException(401, "Actor headers are not authentication.")
    user = ensure_demo_user(db)
    db.commit()
    return Principal(user_id=user.id, persona="legacy")


def _space_id(payload: dict) -> UUID:
    try:
        return UUID(str(payload["space_id"]))
    except (KeyError, ValueError, TypeError) as error:
        raise HTTPException(422, "A valid request_payload.space_id is required for trusted task proposals.") from error


def _proposal_policy(db: Session, principal: Principal, payload: TaskEnvelopeCreateRequest) -> TaskEnvelopeCreateRequest:
    if principal.session_id is None:
        return payload
    space_id = _space_id(payload.request_payload)
    require_role(db, space_id, principal, "viewer" if payload.mode == "ask" and "artifact:write" not in payload.required_scopes else "editor")
    if payload.mode == "agent" or not set(payload.required_scopes) <= TEAM_PROPOSAL_SCOPES:
        raise HTTPException(403, "Only read/research/internal-draft proposals are enabled; execution and external effects remain disabled.")
    trusted_payload = dict(payload.request_payload)
    trusted_payload.update(space_id=str(space_id), actor_id=str(principal.user_id), user_id=str(principal.user_id))
    # The legacy table has a globally unique key. Scope trusted proposals without exposing other users' keys.
    scoped_key = "team:" + hashlib.sha256(f"{principal.user_id}:{space_id}:{payload.idempotency_key}".encode()).hexdigest()
    return payload.model_copy(update={"request_payload": trusted_payload, "idempotency_key": scoped_key})


def _authorized_envelope(db: Session, principal: Principal, task_id: UUID, role: str = "viewer"):
    envelope = get_envelope(db, user_id=principal.user_id, task_id=task_id)
    if principal.session_id is not None:
        snapshot = envelope.request_payload or {}
        require_role(db, _space_id(snapshot.get("request_payload", {})), principal, role)
        if envelope.mode == "agent" or not set(envelope.required_scope_payload or []) <= TEAM_PROPOSAL_SCOPES:
            raise HTTPException(403, "This proposal is outside the migrated team policy.")
    return envelope


@router.post("", response_model=TaskEnvelopeCreateOut, status_code=status.HTTP_201_CREATED)
def create_task_envelope(payload: TaskEnvelopeCreateRequest, db: Session = Depends(get_db), principal: Principal = Depends(_principal)) -> TaskEnvelopeCreateOut:
    payload = _proposal_policy(db, principal, payload)
    try:
        result = create_envelope(db, user_id=principal.user_id, request=payload, actor=str(principal.user_id))
    except TaskEnvelopeError as error:
        _raise_api_error(error)
    return TaskEnvelopeCreateOut.model_validate(result)


@router.get("/{task_id}", response_model=TaskEnvelopeOut)
def read_task_envelope(task_id: UUID, db: Session = Depends(get_db), principal: Principal = Depends(_principal)) -> TaskEnvelopeOut:
    try:
        envelope = _authorized_envelope(db, principal, task_id)
        result = serialize_envelope(db, envelope)
    except TaskEnvelopeError as error:
        _raise_api_error(error)
    return TaskEnvelopeOut.model_validate(result)


@router.post("/{task_id}/approve", response_model=TaskEnvelopeOut)
def approve_task_envelope(task_id: UUID, payload: TaskApprovalCreateRequest, db: Session = Depends(get_db), principal: Principal = Depends(_principal)) -> TaskEnvelopeOut:
    try:
        _authorized_envelope(db, principal, task_id, "reviewer")
        if principal.session_id is not None:
            if not set(payload.scope) <= TEAM_PROPOSAL_SCOPES:
                raise HTTPException(403, "External/unknown scopes cannot be approved.")
            payload = payload.model_copy(update={"approver": str(principal.user_id)})
        result = approve_envelope(db, user_id=principal.user_id, task_id=task_id, request=payload)
    except TaskEnvelopeError as error:
        _raise_api_error(error)
    return TaskEnvelopeOut.model_validate(result)


@router.post("/{task_id}/cancel", response_model=TaskEnvelopeOut)
def cancel_task_envelope(task_id: UUID, payload: TaskCancelRequest, db: Session = Depends(get_db), principal: Principal = Depends(_principal)) -> TaskEnvelopeOut:
    try:
        _authorized_envelope(db, principal, task_id, "reviewer")
        if principal.session_id is not None:
            payload = payload.model_copy(update={"actor": str(principal.user_id)})
        result = cancel_envelope(db, user_id=principal.user_id, task_id=task_id, request=payload)
    except TaskEnvelopeError as error:
        _raise_api_error(error)
    return TaskEnvelopeOut.model_validate(result)


@router.post("/{task_id}/reconcile", response_model=TaskEnvelopeOut)
def reconcile_task_envelope(task_id: UUID, payload: TaskReconcileRequest, db: Session = Depends(get_db), principal: Principal = Depends(_principal)) -> TaskEnvelopeOut:
    try:
        _authorized_envelope(db, principal, task_id, "reviewer")
        if principal.session_id is not None:
            if payload.resolution_state == "succeeded":
                raise HTTPException(403, "No team executor is enabled; success cannot be asserted by reconciliation.")
            payload = payload.model_copy(update={"actor": str(principal.user_id)})
        result = reconcile_envelope(db, user_id=principal.user_id, task_id=task_id, request=payload)
    except TaskEnvelopeError as error:
        _raise_api_error(error)
    return TaskEnvelopeOut.model_validate(result)
