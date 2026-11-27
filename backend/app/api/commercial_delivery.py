from typing import Annotated
from uuid import UUID
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session
from app.db.session import get_db
from app.schemas.commercial_delivery import (
    Project,
    Handoff,
    Review,
    Change,
    TestRecord,
    Receipt,
    Signature,
    Freeze,
    Purpose,
)
from app.services import commercial_delivery as service
from app.services.commercial_business import _opportunity
from app.services.commercial_identity import Principal, current_principal

router = APIRouter(prefix="/api/commercial/opportunities/{oid}/delivery-projects", tags=["commercial-delivery"])
DB = Annotated[Session, Depends(get_db)]
Actor = Annotated[Principal, Depends(current_principal)]


@router.get("")
def projects(oid: UUID, db: DB, actor: Actor):
    return service.projects(db, actor, oid)


@router.post("")
def create(oid: UUID, payload: Project, db: DB, actor: Actor):
    return service.create(db, actor, oid, payload)


@router.post("/{did}/handoffs")
def handoff(oid: UUID, did: UUID, payload: Handoff, db: DB, actor: Actor):
    return service.add_item(db, actor, oid, did, payload)


@router.post("/{did}/handoffs/{iid}/resubmit")
def resubmit(oid: UUID, did: UUID, iid: UUID, payload: Handoff, db: DB, actor: Actor):
    return service.add_item(db, actor, oid, did, payload, iid)


@router.post("/{did}/handoffs/{iid}/review")
def receive(oid: UUID, did: UUID, iid: UUID, payload: Review, db: DB, actor: Actor):
    return service.receive(db, actor, oid, did, iid, payload)


@router.post("/{did}/changes")
def change(oid: UUID, did: UUID, payload: Change, db: DB, actor: Actor):
    return service.change_request(db, actor, oid, did, payload)


@router.post("/{did}/changes/{cid}/review")
def decide_change(oid: UUID, did: UUID, cid: UUID, payload: Review, db: DB, actor: Actor):
    return service.decide_change(db, actor, oid, did, cid, payload)


@router.post("/{did}/acceptance/{iid}/tests")
def measure(oid: UUID, did: UUID, iid: UUID, payload: TestRecord, db: DB, actor: Actor):
    return service.test_item(db, actor, oid, did, iid, payload)


@router.get("/{did}/signers")
def signers(oid: UUID, did: UUID, db: DB, actor: Actor):
    opp = _opportunity(db, actor, oid)
    service.lookup(db, actor, opp, did)
    return {"items": [{"signer_id": s} for s in service.signer_ids(opp)]}


@router.get("/{did}/acceptance/{iid}/challenge")
def challenge(oid: UUID, did: UUID, iid: UUID, signer_id: str, db: DB, actor: Actor):
    opp = _opportunity(db, actor, oid)
    _, v = service.lookup(db, actor, opp, did)
    return service.challenge(db, actor, opp, did, v.data, iid, signer_id)


@router.post("/{did}/acceptance/{iid}/confirm")
def confirm(oid: UUID, did: UUID, iid: UUID, payload: Signature, db: DB, actor: Actor):
    return service.verify_signature(db, actor, oid, did, iid, payload)


@router.post("/{did}/acceptance/{iid}/receipts")
def receipt(oid: UUID, did: UUID, iid: UUID, payload: Receipt, db: DB, actor: Actor):
    return service.receipt(db, actor, oid, did, iid, payload)


@router.post("/{did}/acceptance/{iid}/receipts/{rid}/review")
def verify_receipt(oid: UUID, did: UUID, iid: UUID, rid: UUID, payload: Review, db: DB, actor: Actor):
    return service.verify_receipt(db, actor, oid, did, iid, rid, payload)


@router.post("/{did}/freeze")
def freeze(oid: UUID, did: UUID, payload: Freeze, db: DB, actor: Actor):
    return service.freeze(db, actor, oid, did, payload)


@router.get("/{did}/snapshots/{revision}")
def snapshot(oid: UUID, did: UUID, revision: int, purpose: Purpose, db: DB, actor: Actor):
    return service.frozen_delivery(db, actor, oid, did, revision, purpose)


@router.get("/{did}/revisions")
def revisions(oid: UUID, did: UUID, db: DB, actor: Actor):
    opp = _opportunity(db, actor, oid)
    current, _ = service.lookup(db, actor, opp, did)
    return {
        "items": [
            {
                "revision": v,
                "data": service.readable(db, actor, opp, service.lookup(db, actor, opp, did, v)[1].data),
            }
            for v in range(current.revision, 0, -1)
        ]
    }
