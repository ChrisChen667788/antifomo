from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.services import commercial_work_record as records
from app.services.commercial_connector import (
    ConnectorPermit,
    ProjectCommand,
    Provider,
    change_project,
    project_report,
    save,
)
from app.services.commercial_identity import Principal, current_principal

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


@router.get("/diagnostics")
def diagnostics(
    request: Request,
    response: Response,
    space_id: UUID,
    provider: Provider,
    project_id: UUID | None = None,
    db: Session = Depends(get_db),
    actor: Principal = Depends(current_principal),
):
    from app.services.commercial_connector_health import report

    response.headers["Cache-Control"] = "private, no-store"
    data = report(db, actor, space_id, provider, project_id)
    if project_id:
        data["control"] = project_report(
            db,
            actor,
            space_id,
            provider,
            project_id,
            getattr(request.app.state, "commercial_memory_runtime", None),
        )
    return data


@router.post("/{provider}/project-control")
def manage(
    space_id: UUID,
    provider: Provider,
    payload: ProjectCommand,
    request: Request,
    db: Session = Depends(get_db),
    actor: Principal = Depends(current_principal),
):
    return change_project(
        db,
        actor,
        space_id,
        provider,
        payload,
        getattr(request.app.state, "commercial_memory_runtime", None),
    )
