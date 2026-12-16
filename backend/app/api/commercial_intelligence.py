from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.db.session import get_db
from app.models.commercial_intelligence import IntelligenceWatchlist
from app.schemas.commercial_intelligence import SourceCreate, SourceUpdate, FetchRequest, ManualImport, WatchlistCreate, WatchlistUpdate, SignalFeedbackCreate
from app.services.commercial_identity import Principal, current_principal, require_role
from app.services import commercial_intelligence as service
from app.services.commercial_runtime import RuntimeFailure
from app.services.task_envelope_service import TaskEnvelopeError
router=APIRouter(tags=['intelligence'])

def wrap(call):
    try: return call()
    except (RuntimeFailure,TaskEnvelopeError) as exc: raise HTTPException(exc.status_code,detail={'code':exc.code}) from None

@router.get('/api/intelligence/sources')
def sources(space_id: UUID, db: Session = Depends(get_db), principal: Principal = Depends(current_principal),
            limit: int = Query(default=100, ge=1, le=100), after: UUID | None = None):
    return service.list_sources(db, principal, space_id, limit=limit, after=after)
@router.post('/api/intelligence/sources',status_code=201)
def create_source(payload:SourceCreate,db:Session=Depends(get_db),principal:Principal=Depends(current_principal)):
    return service.create_source(db,principal,payload)
@router.patch('/api/intelligence/sources/{source_id}')
def update_source(source_id:UUID,payload:SourceUpdate,db:Session=Depends(get_db),principal:Principal=Depends(current_principal)):
    return service.update_source(db,principal,source_id,payload)
@router.get('/api/intelligence/sources/{source_id}/health')
def health(source_id:UUID,db:Session=Depends(get_db),principal:Principal=Depends(current_principal)):
    return service.source_health(db,principal,source_id)
@router.post('/api/intelligence/sources/{source_id}/fetch',status_code=202)
def fetch(source_id:UUID,payload:FetchRequest,db:Session=Depends(get_db),principal:Principal=Depends(current_principal)):
    return wrap(lambda:service.queue_fetch(db,principal,source_id,payload))
@router.post('/api/intelligence/sources/{source_id}/imports')
def import_body(source_id:UUID,payload:ManualImport,db:Session=Depends(get_db),principal:Principal=Depends(current_principal)):
    return service.manual_import(db,principal,source_id,payload)
@router.get('/api/intelligence/signals')
def signals(space_id:UUID,kind:str|None=None,source_id:UUID|None=None,db:Session=Depends(get_db),principal:Principal=Depends(current_principal)):
    return service.list_signals(db,principal,space_id,kind,source_id)
@router.get('/api/intelligence/signals/{signal_id}')
def signal(signal_id:UUID,db:Session=Depends(get_db),principal:Principal=Depends(current_principal)):
    return service.get_signal(db,principal,signal_id)
@router.get('/api/intelligence/signals/{signal_id}/revisions')
def revisions(signal_id:UUID,db:Session=Depends(get_db),principal:Principal=Depends(current_principal)):
    return service.signal_revisions(db,principal,signal_id)
@router.post('/api/intelligence/signals/{signal_id}/feedback')
def feedback(signal_id:UUID,payload:SignalFeedbackCreate,db:Session=Depends(get_db),principal:Principal=Depends(current_principal)):
    return service.feedback(db,principal,signal_id,payload)
@router.get('/api/intelligence/evidence/{revision_id}')
def evidence(revision_id: UUID, request: Request, response: Response, memory_id: UUID | None = None, lookup_id: UUID | None = None,
             db: Session = Depends(get_db), principal: Principal = Depends(current_principal)):
    response.headers["Cache-Control"] = "private, no-store"
    result = service.get_evidence(db, principal, revision_id)
    if memory_id is not None:
        from app.models.commercial_memory_entities import CommercialMemoryRecord
        from app.schemas.commercial_memory import MemoryScope
        from app.services.commercial_memory_bridge import CommercialMemoryRuntime, visible_record
        card = db.get(CommercialMemoryRecord, memory_id, populate_existing=True)
        if card is None or str(card.space_id) != result["space_id"]:
            raise HTTPException(404, "Memory source unavailable")
        scope = MemoryScope(space_id=card.space_id, actor_id=principal.user_id, project_id=card.project_id)
        runtime = getattr(request.app.state, "commercial_memory_runtime", None) or CommercialMemoryRuntime()
        record = visible_record(db, runtime.service(scope), scope, principal, memory_id)
        if not any(ref["resource_type"] == "evidence" and ref["resource_id"] == str(revision_id)
                   and ref["content_digest"] == result["content_digest"] for ref in record.source_refs):
            raise HTTPException(404, "Memory source unavailable")
        if lookup_id is not None:
            from app.services.commercial_skill_use import trace_read
            trace_read(db, principal, record, lookup_id)
    return result
@router.get('/api/policies')
def policies(space_id:UUID,db:Session=Depends(get_db),principal:Principal=Depends(current_principal)):
    return service.list_signals(db,principal,space_id,'policy')
@router.get('/api/procurement/cases')
def procurement(space_id:UUID,db:Session=Depends(get_db),principal:Principal=Depends(current_principal)):
    return service.list_signals(db,principal,space_id,'procurement')
@router.get('/api/intelligence/watchlists')
def watchlists(space_id:UUID,db:Session=Depends(get_db),principal:Principal=Depends(current_principal)):
    require_role(db,space_id,principal)
    return [service.watch_out(w) for w in db.scalars(select(IntelligenceWatchlist).where(IntelligenceWatchlist.space_id==space_id)) if all(s in {r['id'] for r in service.list_sources(db,principal,space_id)} for s in w.source_ids)]
@router.post('/api/intelligence/watchlists',status_code=201)
def create_watchlist(payload:WatchlistCreate,db:Session=Depends(get_db),principal:Principal=Depends(current_principal)):
    return service.create_watchlist(db,principal,payload)
@router.patch('/api/intelligence/watchlists/{watch_id}')
def update_watchlist(watch_id:UUID,payload:WatchlistUpdate,db:Session=Depends(get_db),principal:Principal=Depends(current_principal)):
    return service.update_watchlist(db,principal,watch_id,payload)

from app.schemas.commercial_signal_evidence import AttachmentCapture, AttachmentImport, DuplicateChoice
from app.services import commercial_signal_evidence as filing


@router.get("/api/intelligence/signals/{signal_id}/attachments")
def attachments(signal_id: UUID, db: Session = Depends(get_db), principal: Principal = Depends(current_principal)):
    return filing.list_attachments(db, principal, signal_id)


@router.post("/api/intelligence/signals/{signal_id}/attachments")
def save_attachment(signal_id: UUID, payload: AttachmentImport, db: Session = Depends(get_db), principal: Principal = Depends(current_principal)):
    return filing.add_attachment(db, principal, signal_id, payload)


@router.post("/api/intelligence/signals/{signal_id}/attachments/capture")
def capture_attachment(signal_id: UUID, payload: AttachmentCapture, db: Session = Depends(get_db), principal: Principal = Depends(current_principal)):
    from app.services.commercial_attachment_capture import capture
    return capture(db, principal, signal_id, payload)


@router.get("/api/intelligence/attachments/{attachment_id}")
def read_attachment(attachment_id: UUID, db: Session = Depends(get_db), principal: Principal = Depends(current_principal)):
    return filing.attachment(db, principal, attachment_id)


@router.get("/api/intelligence/signals/{signal_id}/duplicates")
def duplicates(signal_id: UUID, db: Session = Depends(get_db), principal: Principal = Depends(current_principal)):
    return filing.duplicates(db, principal, signal_id)


@router.post("/api/intelligence/signals/{signal_id}/duplicates")
def decide_duplicate(signal_id: UUID, payload: DuplicateChoice, db: Session = Depends(get_db), principal: Principal = Depends(current_principal)):
    return filing.decide(db, principal, signal_id, payload)
