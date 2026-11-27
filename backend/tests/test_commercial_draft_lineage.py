"""Structured draft evidence inherits live source ACL and revision validity."""
from uuid import UUID,uuid4
import pytest
from fastapi import FastAPI,HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import select
from test_commercial_intelligence import ctx,source,import_doc,GOLD
from app.services import commercial_workspace as workspace
from app.services import commercial_intelligence as intelligence
from app.schemas.commercial_workspace import DraftCreate,DraftUpdate,ReviewCreate,ReviewDecision
from app.schemas.commercial_intelligence import SourceUpdate
from app.models.commercial_workspace import CommercialReviewBinding,CommercialDraftRevision
from app.api.commercial_workspace import router
from app.db.session import get_db
from app.services.commercial_identity import current_principal


def evidence(signal):
    span=signal['spans'][0]
    return {'signal_id':signal['id'],'revision_id':signal['revision_id'],'span_id':span['id'],'quote':span['text']}

def draft(ctx,refs):
    with ctx['factory']() as db:
        return workspace.create_draft(db,ctx['owner'],DraftCreate(space_id=ctx['space'],title='Synthetic diagnosis',content={'nested':{'findings':[{'evidence':ref} for ref in refs]}},idempotency_key='diagnosis'))

def approved(ctx,document):
    with ctx['factory']() as db:
        review=workspace.create_review(db,ctx['owner'],ReviewCreate(draft_id=UUID(document['id']),expected_revision=document['revision']))
        return workspace.decide_review(db,ctx['owner'],UUID(review['id']),ReviewDecision(expected_revision=document['revision'],expected_digest=document['content_digest'],decision='approved',reason='Synthetic review'))

def test_deleted_body_refs_keep_acl_and_revoke_draft_and_review_lists(ctx):
    first=source(ctx);second=source(ctx,idempotency_key='second')
    a=import_doc(ctx,first)['signals'][0];b=import_doc(ctx,second)['signals'][0]
    document=draft(ctx,[evidence(a),evidence(b)])
    assert len(document['content']['_source_refs'])==2
    with ctx['factory']() as db:
        edited=workspace.update_draft(db,ctx['owner'],UUID(document['id']),DraftUpdate(expected_revision=1,content={'summary':'Source quotes deliberately deleted'}))
        assert len(edited['content']['_source_refs'])==2
    review=approved(ctx,edited)
    with ctx['factory']() as db:
        intelligence.update_source(db,ctx['owner'],UUID(second['id']),SourceUpdate(**second['config'],expected_revision=1,access_revoked=True))
        with pytest.raises(HTTPException) as exc:workspace.draft_for_actor(db,ctx['owner'],UUID(document['id']))
        assert exc.value.status_code==403
        binding=db.get(CommercialReviewBinding,UUID(review['id']))
        with pytest.raises(HTTPException):workspace.review_out(db,binding,ctx['owner'])
        assert workspace.review_out(db,binding)['effective'] is False
    app=FastAPI();app.include_router(router)
    def db_override():
        with ctx['factory']() as db:yield db
    app.dependency_overrides[get_db]=db_override;app.dependency_overrides[current_principal]=lambda:ctx['owner']
    with TestClient(app) as client:
        assert client.get('/api/commercial/drafts',params={'space_id':str(ctx['space'])}).json()==[]
        assert client.get('/api/reviews',params={'space_id':str(ctx['space'])}).json()==[]
        assert client.get('/api/commercial/drafts/'+document['id']).status_code==403


def test_source_revision_stales_review_history_readable_and_new_pin_replaces_old(ctx):
    src=source(ctx);signal=import_doc(ctx,src)['signals'][0]
    document=draft(ctx,[evidence(signal)]);review=approved(ctx,document)
    changed=import_doc(ctx,src,idempotency_key='new-source-revision',body=GOLD[15]['body'].replace('100万元','200万元'))['signals'][0]
    with ctx['factory']() as db:
        assert workspace.draft_for_actor(db,ctx['owner'],UUID(document['id'])).content['_source_refs'][0]['revision_id']==signal['revision_id']
        binding=db.get(CommercialReviewBinding,UUID(review['id']))
        out=workspace.review_out(db,binding,ctx['owner'])
        assert out['status']=='stale' and out['source_current'] is False and out['effective'] is False
        with pytest.raises(HTTPException) as exc:workspace.create_review(db,ctx['owner'],ReviewCreate(draft_id=UUID(document['id']),expected_revision=1))
        assert exc.value.status_code==409
        new=workspace.update_draft(db,ctx['owner'],UUID(document['id']),DraftUpdate(expected_revision=1,content={'new':evidence(changed)}))
        assert len(new['content']['_source_refs'])==1 and new['content']['_source_refs'][0]['revision_id']==changed['revision_id']
        assert workspace.review_out(db,binding,ctx['owner'])['effective'] is False
        original=db.scalar(select(CommercialDraftRevision).where(CommercialDraftRevision.draft_id==UUID(document['id']),CommercialDraftRevision.revision==1))
        assert original.content['_source_refs'][0]['revision_id']==signal['revision_id']
    assert approved(ctx,new)['effective'] is True


def test_private_source_draft_does_not_expand_to_space_members(ctx):
    src=source(ctx,audience='owner');signal=import_doc(ctx,src)['signals'][0]
    document=draft(ctx,[evidence(signal)])
    with ctx['factory']() as db:
        with pytest.raises(HTTPException):workspace.draft_for_actor(db,ctx['editor'],UUID(document['id']))
        with pytest.raises(HTTPException):workspace.create_draft(db,ctx['editor'],DraftCreate(space_id=ctx['space'],title='copy',content={'ref':evidence(signal)},idempotency_key='copy'))


def test_reserved_lineage_and_forged_or_old_quote_cannot_be_used(ctx):
    src=source(ctx);signal=import_doc(ctx,src)['signals'][0];ref=evidence(signal)
    with ctx['factory']() as db:
        for content in [{'_source_refs':[ref]}, {'ref':{**ref,'quote':'invented claim'}}, {'ref':{**ref,'span_id':str(uuid4())}}]:
            with pytest.raises(HTTPException):workspace.create_draft(db,ctx['owner'],DraftCreate(space_id=ctx['space'],title='reject',content=content,idempotency_key=str(uuid4())))
    document=draft(ctx,[ref])
    with ctx['factory']() as db:
        with pytest.raises(HTTPException) as exc:workspace.update_draft(db,ctx['owner'],UUID(document['id']),DraftUpdate(expected_revision=1,content={'_source_refs':[]}))
        assert exc.value.status_code==422
        # Echoing server fields is accepted and does not discard dependencies.
        edited=workspace.update_draft(db,ctx['owner'],UUID(document['id']),DraftUpdate(expected_revision=1,content=document['content']))
        assert edited['content']['_source_refs']==document['content']['_source_refs']


def test_new_reference_does_not_remove_other_signal_lineage(ctx):
    a_source=source(ctx);b_source=source(ctx,idempotency_key='other')
    a=import_doc(ctx,a_source)['signals'][0];b=import_doc(ctx,b_source)['signals'][0]
    document=draft(ctx,[evidence(a),evidence(b)])
    a2=import_doc(ctx,a_source,idempotency_key='a-v2',body=GOLD[15]['body']+'\n发布日期：2026-10-30')['signals'][0]
    with ctx['factory']() as db:
        edited=workspace.update_draft(db,ctx['owner'],UUID(document['id']),DraftUpdate(expected_revision=1,content={'ref':evidence(a2)}))
        pins={r['signal_id']:r['revision_id'] for r in edited['content']['_source_refs']}
        assert pins=={a['id']:a2['revision_id'],b['id']:b['revision_id']}


def test_manual_prose_is_unchanged_and_manifest_flag_cannot_bypass_role(ctx):
    with ctx['factory']() as db:
        manual=workspace.create_draft(db,ctx['owner'],DraftCreate(space_id=ctx['space'],title='Manual',content={'text':'Manually authored statement'},idempotency_key='manual'))
        assert manual['content']=={'text':'Manually authored statement'}
        with pytest.raises(HTTPException):workspace.create_draft(db,ctx['editor'],DraftCreate(space_id=ctx['space'],title='Not manifest',kind='report',content={},idempotency_key='fake'),memory_manifest=True)

def test_source_revision_change_blocks_pending_approval_and_cross_space_copy(ctx):
    from app.models.decision_studio_entities import KnowledgeSpace
    src=source(ctx);signal=import_doc(ctx,src)['signals'][0]
    document=draft(ctx,[evidence(signal)])
    with ctx['factory']() as db:
        review=workspace.create_review(db,ctx['owner'],ReviewCreate(draft_id=UUID(document['id']),expected_revision=1))
        other=KnowledgeSpace(id=uuid4(),owner_user_id=ctx['owner'].user_id,name='Other owned space',status='active');db.add(other);db.commit()
        with pytest.raises(HTTPException) as exc:workspace.create_draft(db,ctx['owner'],DraftCreate(space_id=other.id,title='Cross space',content={'ref':evidence(signal)},idempotency_key='cross-space'))
        assert exc.value.status_code==403
    import_doc(ctx,src,idempotency_key='source-v2',body=GOLD[15]['body']+'\n发布日期：2026-11-01')
    with ctx['factory']() as db:
        with pytest.raises(HTTPException) as exc:workspace.decide_review(db,ctx['owner'],UUID(review['id']),ReviewDecision(expected_revision=1,expected_digest=document['content_digest'],decision='approved',reason='Cannot approve stale evidence'))
        assert exc.value.status_code==409
        assert workspace.review_out(db,db.get(CommercialReviewBinding,UUID(review['id'])),ctx['owner'])['decision']=='pending'


def test_capability_approval_inherits_source_revision_and_access(ctx):
    from app.services import commercial_business as business
    from app.schemas.commercial_business import AccountCreate, OpportunityCreate, AssessmentCreate
    from app.models.commercial_business import CommercialAssessment
    src=source(ctx);signal=import_doc(ctx,src)['signals'][0]
    fit_source=source(ctx,idempotency_key='fit-source')
    fit=import_doc(ctx,fit_source)['signals'][0]
    with ctx['factory']() as db:
        capability=workspace.create_draft(db,ctx['owner'],DraftCreate(space_id=ctx['space'],title='Approved capability',kind='capability',content={'evidence':evidence(signal)},idempotency_key='capability'))
    review=approved(ctx,capability)
    with ctx['factory']() as db:
        assert business._capability(db,ctx['owner'],ctx['space'],UUID(review['id'])).id==UUID(capability['id'])
        account=business.create_account(db,ctx['owner'],AccountCreate(space_id=ctx['space'],name='Synthetic',signal_ids=[UUID(fit['id'])],idempotency_key='account'))
        opportunity=business.create_opportunity(db,ctx['owner'],OpportunityCreate(space_id=ctx['space'],account_id=UUID(account['id']),signal_id=UUID(fit['id']),title='Synthetic',owner_id=ctx['owner'].user_id,next_action='Review',reason='Synthetic',idempotency_key='opportunity'))
        assessment=business.create_assessment(db,ctx['owner'],UUID(opportunity['id']),AssessmentCreate(expected_revision=1,idempotency_key='assessment',problem='Capability review',problem_type='knowledge',facts={'capability_fit':{'value':'yes','evidence':[evidence(fit)]}},capability_review_id=UUID(review['id'])))
        assert assessment['stale'] is False
    import_doc(ctx,src,idempotency_key='new-capability-source',body=GOLD[15]['body']+'\n发布日期：2026-11-02')
    with ctx['factory']() as db:
        with pytest.raises(HTTPException) as exc:business._capability(db,ctx['owner'],ctx['space'],UUID(review['id']))
        assert exc.value.status_code==422
        assert business.get_opportunity(db,ctx['owner'],UUID(opportunity['id']))['latest_assessment']['stale'] is True
        intelligence.update_source(db,ctx['owner'],UUID(src['id']),SourceUpdate(**src['config'],expected_revision=1,access_revoked=True))
        with pytest.raises(HTTPException) as exc:business.get_opportunity(db,ctx['owner'],UUID(opportunity['id']))
        assert exc.value.status_code==403
        assert business.list_opportunities(db,ctx['owner'],ctx['space'])==[]
