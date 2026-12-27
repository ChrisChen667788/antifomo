from uuid import UUID
from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session
from app.db.session import get_db
from app.schemas.commercial_business import AccountCreate, AccountMerge, Reason, OpportunityCreate, OpportunityUpdate, StageChange, AssessmentCreate, DeadlineCreate
from app.services.commercial_identity import Principal, current_principal, require_role
from app.services import commercial_business as service

router = APIRouter(prefix='/api/commercial', tags=['commercial-business'])


@router.get('/spaces/{space_id}/assignees')
def assignees(space_id: UUID, db: Session = Depends(get_db), principal: Principal = Depends(current_principal)):
    from sqlalchemy import select
    from app.models.commercial_identity import CommercialCredential
    from app.models.decision_studio_entities import KnowledgeSpaceMembership
    from app.models.entities import User
    space = require_role(db, space_id, principal, minimum_role='reviewer')
    roles = {str(space.owner_user_id): 'owner'}
    for member in db.scalars(select(KnowledgeSpaceMembership).where(KnowledgeSpaceMembership.space_id == space_id)):
        if member.role in {'reviewer', 'editor', 'owner'}: roles[member.member_id] = member.role
    result = []
    valid_ids = []
    for key in roles:
        try: valid_ids.append(UUID(key))
        except ValueError: continue
    for user, credential in db.execute(select(User, CommercialCredential).join(CommercialCredential, CommercialCredential.user_id == User.id).where(CommercialCredential.is_active.is_(True), User.id.in_(valid_ids))):
        if str(user.id) in roles: result.append({'user_id': str(user.id), 'name': user.name, 'role': roles[str(user.id)], 'persona': credential.persona})
    return result


@router.get('/accounts')
def accounts(space_id: UUID, db: Session = Depends(get_db), principal: Principal = Depends(current_principal),
             limit: int = Query(default=200, ge=1, le=200), after: UUID | None = None):
    return service.list_accounts(db, principal, space_id, limit=limit, after=after)


@router.post('/accounts', status_code=201)
def create_account(payload: AccountCreate, db: Session = Depends(get_db), principal: Principal = Depends(current_principal)):
    return service.create_account(db, principal, payload)


@router.get('/accounts/{account_id}')
def account(account_id: UUID, db: Session = Depends(get_db), principal: Principal = Depends(current_principal)):
    return service.get_account(db, principal, account_id)


@router.post('/accounts/{account_id}/merge')
def merge(account_id: UUID, payload: AccountMerge, db: Session = Depends(get_db), principal: Principal = Depends(current_principal)):
    return service.merge_account(db, principal, account_id, payload)


@router.post('/account-merges/{merge_id}/undo')
def undo_merge(merge_id: UUID, payload: Reason, db: Session = Depends(get_db), principal: Principal = Depends(current_principal)):
    return service.undo_merge(db, principal, merge_id, payload.reason)


@router.get('/opportunities')
def opportunities(space_id: UUID, db: Session = Depends(get_db), principal: Principal = Depends(current_principal),
             limit: int = Query(default=200, ge=1, le=200), after: UUID | None = None):
    return service.list_opportunities(db, principal, space_id, limit=limit, after=after)


@router.post('/opportunities', status_code=201)
def create_opportunity(payload: OpportunityCreate, db: Session = Depends(get_db), principal: Principal = Depends(current_principal)):
    return service.create_opportunity(db, principal, payload)


@router.get('/opportunities/{opportunity_id}')
def opportunity(opportunity_id: UUID, db: Session = Depends(get_db), principal: Principal = Depends(current_principal)):
    return service.get_opportunity(db, principal, opportunity_id)


@router.patch('/opportunities/{opportunity_id}')
def update_opportunity(opportunity_id: UUID, payload: OpportunityUpdate, db: Session = Depends(get_db), principal: Principal = Depends(current_principal)):
    return service.update_opportunity(db, principal, opportunity_id, payload)


@router.post('/opportunities/{opportunity_id}/stage')
def stage(opportunity_id: UUID, payload: StageChange, db: Session = Depends(get_db), principal: Principal = Depends(current_principal)):
    return service.change_stage(db, principal, opportunity_id, payload)


@router.get('/opportunities/{opportunity_id}/assessments')
def assessments(opportunity_id: UUID, db: Session = Depends(get_db), principal: Principal = Depends(current_principal)):
    return service.list_assessments(db, principal, opportunity_id)


@router.post('/opportunities/{opportunity_id}/assessments', status_code=201)
def assess(opportunity_id: UUID, payload: AssessmentCreate, request: Request, db: Session = Depends(get_db), principal: Principal = Depends(current_principal)):
    # Never retain a method bound to a previous (possibly disabled) connector.
    runtime = getattr(request.app.state, 'commercial_memory_runtime', None)
    callback = getattr(runtime, 'assessment_memory_recall', None)
    return service.create_assessment(db, principal, opportunity_id, payload, memory_recall=callback)


@router.post('/opportunities/{opportunity_id}/assessments/{assessment_id}/replay')
def replay(opportunity_id: UUID, assessment_id: UUID, db: Session = Depends(get_db), principal: Principal = Depends(current_principal)):
    return service.replay_assessment(db, principal, opportunity_id, assessment_id)


@router.get('/opportunities/{opportunity_id}/procurement')
def procurement(opportunity_id: UUID, db: Session = Depends(get_db), principal: Principal = Depends(current_principal)):
    return service.procurement(db, principal, opportunity_id)


@router.post('/opportunities/{opportunity_id}/procurement/deadlines', status_code=201)
def deadline(opportunity_id: UUID, payload: DeadlineCreate, db: Session = Depends(get_db), principal: Principal = Depends(current_principal)):
    return service.create_deadline(db, principal, opportunity_id, payload)


@router.get('/today')
def today(space_id: UUID, db: Session = Depends(get_db), principal: Principal = Depends(current_principal)):
    return service.today(db, principal, space_id)


from app.services import commercial_crm_match


@router.post('/opportunities/{opportunity_id}/crm-match/query')
def crm_candidates(opportunity_id: UUID,request: Request,db:Session=Depends(get_db),principal:Principal=Depends(current_principal)):
    return commercial_crm_match.query(db,principal,opportunity_id,getattr(request.app.state,"crm_read_adapter",None))


@router.post('/opportunities/{opportunity_id}/crm-match/decision')
def crm_decision(opportunity_id:UUID,payload:commercial_crm_match.Decision,request: Request,db:Session=Depends(get_db),principal:Principal=Depends(current_principal)):
    return commercial_crm_match.decide(db,principal,opportunity_id,payload,getattr(request.app.state,"crm_read_adapter",None))
