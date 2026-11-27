from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from app.db.session import get_db
from app.services.commercial_identity import Principal, current_principal
from app.services.commercial_connector import ConnectorPermit, Provider, save
from app.services import commercial_work_record as records

router = APIRouter(prefix="/api/commercial/spaces/{space_id}/connectors", tags=["commercial-memory"])


@router.get("")
def listing(space_id: UUID, db: Session = Depends(get_db), actor: Principal = Depends(current_principal)):
    return {"items": records.documents(db, actor, space_id, "memory_connector")}


@router.put("/{provider}")
def configure(
    space_id: UUID,
    provider: Provider,
    payload: ConnectorPermit,
    db: Session = Depends(get_db),
    actor: Principal = Depends(current_principal),
):
    return save(db, actor, space_id, provider, payload)


@router.get("/{record_id}/revisions/{version}")
def revision(
    space_id: UUID,
    record_id: UUID,
    version: int,
    db: Session = Depends(get_db),
    actor: Principal = Depends(current_principal),
):
    row, rev = records.lookup(db, actor, space_id, "memory_connector", record_id, version=version)
    return records.output(row, rev)
