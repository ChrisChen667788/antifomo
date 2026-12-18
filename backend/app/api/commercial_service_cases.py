from uuid import UUID

from fastapi import APIRouter, Request, Query
from typing import Literal
from app.services import commercial_service_queue as case_queue

from app.api.commercial_service_pack import DB, Actor
from app.schemas.commercial_service_cases import (
    CreateCase,
    Contract,
    Coordination,
    CaseEvent,
    CaseReview,
    Expansion,
    CrmImport,
    CrmSync,
)
from app.services import commercial_service_cases as service
from app.services.commercial_business import _opportunity
from app.services import commercial_service_sync as sync

router = APIRouter(prefix="/api/commercial", tags=["commercial-service-cases"])
base = "/opportunities/{oid}/service-cases"


@router.get("/spaces/{space_id}/service-cases")
def queue(
    space_id: UUID,
    db: DB,
    actor: Actor,
    request: Request,
    limit: int | None = Query(None, ge=1, le=100),
    cursor: str | None = Query(None, max_length=300),
    view: Literal[
        "all", "team", "mine", "overdue", "contract_overdue", "closed", "sales",
        "response_due", "first_hour", "visit_due", "coordination", "escalate", "redo",
    ] = "all",
):
    return {
        **case_queue.page(db, actor, space_id, limit=limit, cursor=cursor, filter_by=view),
        "crm_write_enabled": sync.eligible(getattr(request.app.state, "service_crm_adapter", None), space_id,
            getattr(request.app.state,"crm_read_adapter",None)),
    }


@router.get(base)
def listing(oid: UUID, db: DB, actor: Actor, request: Request):
    opp = _opportunity(db, actor, oid)
    return {
        "items": service.cases(db, actor, opp.space_id, oid),
        "crm_write_enabled": sync.eligible(
            getattr(request.app.state, "service_crm_adapter", None), opp.space_id,
            getattr(request.app.state,"crm_read_adapter",None)
        ),
    }


@router.get("/opportunities/{oid}/service-contracts")
def contracts(oid: UUID, db: DB, actor: Actor):
    return {"items": service.contracts(db, actor, oid)}


@router.post("/opportunities/{oid}/service-contracts")
def save_contract(oid: UUID, cmd: Contract, db: DB, actor: Actor):
    return service.save_contract(db, actor, oid, cmd)


@router.post(base)
def create(oid: UUID, cmd: CreateCase, db: DB, actor: Actor):
    return service.create(db, actor, oid, cmd)


@router.get(base + "/{cid}")
def get(oid: UUID, cid: UUID, db: DB, actor: Actor, trace_revision: int | None = None):
    if trace_revision is not None:
        from app.services.commercial_commitment_trace import read

        return read(db, actor, oid, cid, trace_revision)
    return service.get(db, actor, oid, cid)


@router.get(base + "/{cid}/event-result/{request_id}")
def event_result(oid: UUID, cid: UUID, request_id: UUID, db: DB, actor: Actor):
    return service.event_result(db, actor, oid, cid, request_id)


@router.post(base + "/{cid}/events")
def event(oid: UUID, cid: UUID, cmd: CaseEvent, db: DB, actor: Actor):
    return service.write(db, actor, oid, cid, cmd, service.event)


@router.post(base + "/{cid}/coordination")
def coordinate(oid: UUID, cid: UUID, cmd: Coordination, db: DB, actor: Actor):
    service.write(db, actor, oid, cid, cmd, service.coordination.apply)
    # A network retry may replay an older successful write. Read the current case.
    return service.get(db, actor, oid, cid)


@router.post(base + "/{cid}/reviews")
def review(oid: UUID, cid: UUID, cmd: CaseReview, db: DB, actor: Actor):
    return service.write(db, actor, oid, cid, cmd, service.review)


@router.post(base + "/{cid}/expansions")
def expansion(oid: UUID, cid: UUID, cmd: Expansion, db: DB, actor: Actor):
    return service.submit_candidate(db, actor, oid, cid, cmd)


@router.post(base + "/{cid}/crm")
def crm(
    oid: UUID,
    cid: UUID,
    cmd: CrmImport | CrmSync,
    db: DB,
    actor: Actor,
    request: Request,
):
    if isinstance(cmd, CrmSync):
        return sync.sync(
            db,
            actor,
            oid,
            cid,
            cmd,
            getattr(request.app.state, "service_crm_adapter", None),
            getattr(request.app.state,"crm_read_adapter",None),
        )
    return service.write(db, actor, oid, cid, cmd, service.crm_import)
