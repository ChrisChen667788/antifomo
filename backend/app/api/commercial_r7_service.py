from uuid import UUID

from fastapi import APIRouter

from app.api.commercial_delivery import DB, Actor
from app.schemas.commercial_r7_service import (
    CustomerReply,
    Followup,
    Measurement,
    Metric,
    RenewalClose,
    RenewalExpansion,
    Verification,
    VisitPlan,
)
from app.services import commercial_r7_service as service
from app.services import commercial_service_cases as cases, commercial_renewal_results as renewal

router = APIRouter(prefix="/api/commercial/opportunities/{oid}/fulfillment", tags=["commercial-fulfillment"])


@router.get("")
def dashboard(oid: UUID, db: DB, actor: Actor):
    return service.dashboard(db, actor, oid)


@router.post("/metrics")
def open_metric(oid: UUID, cmd: Metric, db: DB, actor: Actor):
    return service.metric_write(db, actor, oid, cmd)


@router.get("/metrics/{mid}/history")
def metric_history(oid: UUID, mid: UUID, db: DB, actor: Actor):
    return service.metric_history(db, actor, oid, mid)


@router.post("/metrics/{mid}/measurements")
def measure(oid: UUID, mid: UUID, cmd: Measurement, db: DB, actor: Actor):
    return service.metric_write(db, actor, oid, cmd, mid)


@router.post("/metrics/{mid}/verification")
def verify(oid: UUID, mid: UUID, cmd: Verification, db: DB, actor: Actor):
    return service.metric_write(db, actor, oid, cmd, mid)


@router.post("/cases/{cid}/followups")
def followup(oid: UUID, cid: UUID, cmd: VisitPlan | Followup, db: DB, actor: Actor):
    return service.case_action(db, actor, oid, cid, cmd)


@router.post("/cases/{cid}/replies")
def reply(oid: UUID, cid: UUID, cmd: CustomerReply, db: DB, actor: Actor):
    return service.case_action(db, actor, oid, cid, cmd)


@router.post("/cases/{cid}/outcomes")
def close(oid: UUID, cid: UUID, cmd: RenewalClose, db: DB, actor: Actor):
    return service.case_action(db, actor, oid, cid, cmd)


@router.post("/cases/{cid}/expansions")
def handle_candidate(oid: UUID, cid: UUID, cmd: RenewalExpansion, db: DB, actor: Actor):
    service.writable(db, actor, oid)
    if cmd.action == "suggest":
        row = cases.get(db, actor, oid, cid)
        cases.item_for(row["data"].get("r7_replies", []), cmd.reply_id)
    return cases.submit_candidate(db, actor, oid, cid, cmd)


@router.get("/renewals")
def renewal_board(oid: UUID, db: DB, actor: Actor):
    return renewal.board(db, actor, oid)


@router.post("/renewals/{hid}")
def renewal_action(oid: UUID, hid: UUID, cmd: renewal.Command, db: DB, actor: Actor):
    return renewal.act(db, actor, oid, hid, cmd)
