"""Offline synthetic gold cases and bounded HTTP fixture contracts, no real sites."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path
import json
from uuid import UUID,uuid4
import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine,event,select,func,update
from sqlalchemy.orm import sessionmaker
from app import models
from app.db.base import Base
from app.db.session import get_db
from app.models.commercial_identity import CommercialCredential
from app.models.entities import User,Item
from app.models.decision_studio_entities import KnowledgeSpace,KnowledgeSpaceMembership
from app.models.commercial_intelligence import SourceRegistration,IntelligenceEntity,IntelligenceSignal,IntelligenceSignalRevision,IntelligenceWatchlist
from app.models.commercial_runtime import CommercialRun,CommercialStageCheckpoint
from app.models.collector_evidence_entities import CollectorDocumentRevision,CollectorSourceSpan
from app.services.commercial_identity import Principal,current_principal
from app.services import commercial_intelligence as service
from app.schemas.commercial_intelligence import SourceCreate,SourceUpdate,ManualImport,FetchRequest,WatchlistCreate,WatchlistUpdate,SignalFeedbackCreate
from app.schemas.commercial_memory import MemoryScope,MemorySourceRef
from app.api.commercial_intelligence import router

GOLD=json.loads((Path(__file__).parent/'fixtures/commercial_intelligence/gold_cases.json').read_text())
@pytest.fixture
def ctx(tmp_path):
    engine=create_engine(f'sqlite:///{tmp_path / "intel.sqlite"}',connect_args={'check_same_thread':False,'timeout':20})
    @event.listens_for(engine,'connect')
    def pragma(conn,_):
        conn.execute('PRAGMA foreign_keys=ON');conn.execute('PRAGMA journal_mode=WAL')
    Base.metadata.create_all(engine);factory=sessionmaker(engine,expire_on_commit=False)
    with factory() as db:
        owner,editor,stranger=[User(id=uuid4(),name=n) for n in ['owner','editor','stranger']];db.add_all([owner,editor,stranger]);db.flush()
        db.add_all([CommercialCredential(user_id=u.id,username=u.name,password_hash='synthetic-only',is_active=True) for u in [owner,editor,stranger]])
        space=KnowledgeSpace(id=uuid4(),owner_user_id=owner.id,name='Synthetic',status='active');db.add(space);db.flush();db.add(KnowledgeSpaceMembership(space_id=space.id,member_id=str(editor.id),role='editor'));db.commit()
        yield {'factory':factory,'space':space.id,'owner':Principal(owner.id),'editor':Principal(editor.id),'stranger':Principal(stranger.id)}
    engine.dispose()

def source(ctx,**kw):
    payload=SourceCreate(space_id=ctx['space'],idempotency_key=kw.pop('idempotency_key','source'),name='Synthetic source',entry_url='https://fixture.example/start',kind=kw.pop('kind','procurement'),approved_domains=['fixture.example'],authorization_ref='synthetic-fixture-license',status='active',**kw)
    with ctx['factory']() as db: return service.create_source(db,ctx['owner'],payload)

def import_doc(ctx,src,case=None,**kw):
    case=case or GOLD[15]
    payload=ManualImport(idempotency_key=kw.pop('idempotency_key',case['id']),url=kw.pop('url','https://fixture.example/'+case['id']),title=case['title'],body=kw.pop('body',case['body']),authorization_ref='synthetic fixture',**kw)
    with ctx['factory']() as db: return service.manual_import(db,ctx['owner'],UUID(src['id']),payload)

@pytest.mark.parametrize('case',GOLD,ids=[c['id'] for c in GOLD])
def test_thirty_synthetic_gold_cases(ctx,case):
    src=source(ctx,kind=case['kind']);row=import_doc(ctx,src,case)['signals'][0]
    assert row['notice_kind']==case['expected_notice']
    assert (row['entity']['resolution'] if row['entity'] else None)==case['expected_resolution']
    for key in ['budget','effective']:
        if f'expected_{key}_status' in case: assert row['facts']['effective_date' if key=='effective' else key]['status']==case[f'expected_{key}_status']
    for field,value in case['expected_facts'].items():
        assert row['facts'][field]['value']==value and row['facts'][field]['status']=='supported'
    for fact in row['facts'].values():
        if fact['status']=='supported':
            assert fact['value'] in case['body'] and fact['span_ids']
            assert all(any(s['id']==sid and fact['value'] in s['text'] for s in row['spans']) for sid in fact['span_ids'])
    with ctx['factory']() as db: assert db.scalar(select(func.count()).select_from(Item))==0

def test_identity_strong_only_no_name_merge_and_concurrent_import(ctx):
    src=source(ctx,kind='company')
    a=import_doc(ctx,src,GOLD[0])['signals'][0];b=import_doc(ctx,src,GOLD[1])['signals'][0]
    assert a['entity']['id']==b['entity']['id']
    a=import_doc(ctx,src,GOLD[10])['signals'][0];b=import_doc(ctx,src,GOLD[11])['signals'][0]
    assert a['entity']['name']==b['entity']['name'] and a['entity']['id']!=b['entity']['id']
    with ThreadPoolExecutor(max_workers=2) as pool: rows=list(pool.map(lambda _:import_doc(ctx,src,GOLD[12]),range(2)))
    assert rows[0]['signals'][0]['revision_id']==rows[1]['signals'][0]['revision_id']

def test_immutable_revision_idempotency_and_memory_lineage(ctx):
    src=source(ctx);a=import_doc(ctx,src)['signals'][0]
    ref=MemorySourceRef(resource_type='evidence',resource_id=a['revision_id'],revision=a['version'],content_digest=a['content_sha256'])
    with ctx['factory']() as db:
        assert service.source_guard(db,ctx['owner'],MemoryScope(space_id=ctx['space'],actor_id=ctx['owner'].user_id),[ref])
        assert not service.source_subject_allowed(db,ctx['space'],None,ctx['stranger'].user_id,[ref])
        assert not service.source_subject_allowed(db,ctx['space'],uuid4(),ctx['owner'].user_id,[ref])
    b=import_doc(ctx,src,idempotency_key='revision-2',body=GOLD[15]['body'].replace('100万元','200万元'))['signals'][0]
    assert a['id']==b['id'] and a['revision_id']!=b['revision_id'] and 'budget' in b['changed_fields']
    replay=import_doc(ctx,src)['signals'][0];assert replay['revision_id']==a['revision_id']
    with ctx['factory']() as db:
        assert service.get_signal(db,ctx['owner'],UUID(a['id']))['revision_id']==b['revision_id']
        assert not service.source_subject_allowed(db,ctx['space'],None,ctx['owner'].user_id,[ref])
        assert service.get_evidence(db,ctx['owner'],UUID(a['revision_id']))['raw_text']==GOLD[15]['body']
    with pytest.raises(HTTPException): import_doc(ctx,src,body='same key changed content')

def html(body,next_url=None):
    return '<html><title>合成采购公告</title><main>'+''.join('<p>'+line+'</p>' for line in body.splitlines())+'</main>'+('<a rel="next" href="'+next_url+'">next</a>' if next_url else '')+'</html>'

def run_source(ctx,src,pages,watch_id=None):
    calls=[]
    with ctx['factory']() as db: run=service.queue_fetch(db,ctx['owner'],UUID(src['id']),FetchRequest(idempotency_key='fetch',watchlist_id=watch_id))
    def transport(url,config,remaining):
        calls.append(url);value=pages[url]
        if isinstance(value,dict): return value
        return {'url':url,'status':200,'body':value,'bytes':len(value.encode()),'mime':'text/html'}
    service.execute_source_run(ctx['factory'],run_id=UUID(run['id']),worker_id='synthetic',transport=transport)
    return run,calls

def test_actual_langgraph_fixture_pagination(ctx):
    src=source(ctx,max_pages=2)
    run,calls=run_source(ctx,src,{'https://fixture.example/start':html(GOLD[15]['body'],'/page2'),'https://fixture.example/page2':html(GOLD[16]['body'])})
    assert len(calls)==2
    with ctx['factory']() as db:
        assert db.get(CommercialRun,UUID(run['id'])).status=='succeeded'
        assert db.scalar(select(func.count()).select_from(IntelligenceSignal))==2
        assert service.source_health(db,ctx['owner'],UUID(src['id']))['last_status']=='success'

@pytest.mark.parametrize('response,code',[
    ({'error':'http_403','status':403},'http_403'),
    ('<html><nav>首页 公告 导航 无正文</nav></html>','body_selector_missing'),
    ('<html><section>changed layout with body hidden</section></html>','body_selector_missing'),
    ('<main><nav>导航 导航 导航 导航 导航</nav></main>','body_missing_or_navigation'),
])
def test_unavailable_or_changed_site_is_not_empty(ctx,response,code):
    src=source(ctx)
    with pytest.raises(service.runtime.RuntimeFailure): run_source(ctx,src,{'https://fixture.example/start':response})
    with ctx['factory']() as db:
        health=service.source_health(db,ctx['owner'],UUID(src['id']))
        assert health['last_status']=='failed' and health['error_code']==code
        assert health['attempts'][0]['captured']==0

def test_empty_valid_feed_and_entry_detail_are_distinct(ctx):
    src=source(ctx,parser_key='rss')
    run_source(ctx,src,{'https://fixture.example/start':'<rss><channel></channel></rss>'})
    with ctx['factory']() as db: assert service.source_health(db,ctx['owner'],UUID(src['id']))['last_status']=='empty'
    second=source(ctx,parser_key='rss',idempotency_key='second')
    _,calls=run_source(ctx,second,{'https://fixture.example/start':'<rss><channel><item><link>https://fixture.example/detail</link></item></channel></rss>','https://fixture.example/detail':html(GOLD[15]['body'])})
    assert len(calls)==2

def test_source_pause_and_watchlist_disable_block_already_queued_fetch(ctx):
    src=source(ctx)
    with ctx['factory']() as db:
        watch=service.create_watchlist(db,ctx['owner'],WatchlistCreate(space_id=ctx['space'],name='Synthetic',source_ids=[UUID(src['id'])],keywords=['合成'],idempotency_key='watch'))
        run=service.queue_fetch(db,ctx['owner'],UUID(src['id']),FetchRequest(idempotency_key='watch-run',watchlist_id=UUID(watch['id'])))
        service.update_watchlist(db,ctx['owner'],UUID(watch['id']),WatchlistUpdate(expected_revision=1,name='Synthetic',source_ids=[UUID(src['id'])],keywords=['合成'],enabled=False))
    with pytest.raises(service.runtime.RuntimeFailure): service.execute_source_run(ctx['factory'],run_id=UUID(run['id']),worker_id='test',transport=lambda *a:pytest.fail('disabled watch executed'))
    with ctx['factory']() as db:
        db.get(SourceRegistration,UUID(src['id'])).next_due_at=service.now()-timedelta(minutes=1);db.commit()
        run=service.queue_fetch(db,ctx['owner'],UUID(src['id']),FetchRequest(idempotency_key='source-run'))
        service.update_source(db,ctx['owner'],UUID(src['id']),SourceUpdate(**{**src['config'],'status':'paused'},expected_revision=1))
    with pytest.raises(service.runtime.RuntimeFailure): service.execute_source_run(ctx['factory'],run_id=UUID(run['id']),worker_id='test',transport=lambda *a:pytest.fail('paused source executed'))

def test_guard_private_source_revocation_and_quote_scope(ctx):
    src=source(ctx,audience='owner');a=import_doc(ctx,src)['signals'][0]
    ref=MemorySourceRef(resource_type='evidence',resource_id=a['revision_id'],revision=1,content_digest=a['content_sha256'])
    with ctx['factory']() as db:
        assert not service.source_subject_allowed(db,ctx['space'],None,ctx['editor'].user_id,[ref])
        with pytest.raises(HTTPException): service.get_signal(db,ctx['editor'],UUID(a['id']))
        service.update_source(db,ctx['owner'],UUID(src['id']),SourceUpdate(**src['config'],expected_revision=1,access_revoked=True))
        assert not service.source_subject_allowed(db,ctx['space'],None,ctx['owner'].user_id,[ref])
        with pytest.raises(HTTPException): service.get_evidence(db,ctx['owner'],UUID(a['revision_id']))

@pytest.mark.parametrize('url',['http://127.0.0.1/x','https://fixture.example.evil.test/x','file:///etc/passwd','https://user:password@fixture.example/x','https://fixture.example:22/x','https://fixture.example/x?api_key=sensitive'])
def test_reject_unapproved_or_credential_url_before_network(url):
    with pytest.raises(HTTPException): service.checked_url(url,['fixture.example'])

def test_source_registry_and_feedback_api(ctx):
    app=FastAPI();app.include_router(router)
    def db_override():
        with ctx['factory']() as db: yield db
    app.dependency_overrides[get_db]=db_override;app.dependency_overrides[current_principal]=lambda:ctx['owner']
    src=source(ctx);signal=import_doc(ctx,src)['signals'][0]
    with TestClient(app) as client:
        assert client.get('/api/intelligence/sources',params={'space_id':str(ctx['space'])}).status_code==200
        assert len(client.get('/api/procurement/cases',params={'space_id':str(ctx['space'])}).json())==1
        assert client.post('/api/intelligence/signals/'+signal['id']+'/feedback',json={'revision_id':signal['revision_id'],'outcome':'needs_evidence','reason':'synthetic source needs review'}).status_code==200
        app.dependency_overrides[current_principal]=lambda:ctx['stranger']
        assert client.get('/api/intelligence/evidence/'+signal['revision_id']).status_code==403

def test_feedback_handoff_validates_target_and_no_external_send(ctx):
    src=source(ctx);signal=import_doc(ctx,src)['signals'][0]
    with ctx['factory']() as db:
        for outcome in ['duplicate','not_relevant','expired','research_only','useful','needs_evidence']:
            row=service.feedback(db,ctx['owner'],UUID(signal['id']),SignalFeedbackCreate(revision_id=UUID(signal['revision_id']),outcome=outcome,reason='synthetic feedback'))
            assert row['outcome']==outcome and row['message_sent'] is False
        with pytest.raises(HTTPException): service.feedback(db,ctx['owner'],UUID(signal['id']),SignalFeedbackCreate(revision_id=UUID(signal['revision_id']),outcome='handoff',reason='no target'))
        with pytest.raises(HTTPException): service.feedback(db,ctx['owner'],UUID(signal['id']),SignalFeedbackCreate(revision_id=UUID(signal['revision_id']),outcome='handoff',target_user_id=ctx['stranger'].user_id,reason='forbidden'))
        row=service.feedback(db,ctx['owner'],UUID(signal['id']),SignalFeedbackCreate(revision_id=UUID(signal['revision_id']),outcome='handoff',target_user_id=ctx['editor'].user_id,reason='internal handoff'))
        assert row['target_user_id']==str(ctx['editor'].user_id) and row['message_sent'] is False

def test_exact_content_cluster_keeps_independent_source_evidence(ctx):
    a=source(ctx);b=source(ctx,idempotency_key='second-source')
    first=import_doc(ctx,a)['signals'][0];second=import_doc(ctx,b)['signals'][0]
    assert first['revision_id']!=second['revision_id'] and first['cluster_key']==second['cluster_key']
    with ctx['factory']() as db:
        grouped=service.list_signals(db,ctx['owner'],ctx['space'])
        assert len(grouped)==1 and len(grouped[0]['duplicate_signal_ids'])==1
        assert service.get_signal(db,ctx['owner'],UUID(first['id']))['source_id']==a['id']

@pytest.mark.parametrize('body,parser_key,error_code',[
    ('<rss><channel><item>', 'rss','source_parse_or_guard_failed'),
    ('<rss><unexpected/></rss>','rss','feed_format_changed'),
    ('<main><a href="/a">'+('导航链接'*20)+'</a></main>','html','body_missing_or_navigation'),
    ('<!DOCTYPE rss [<!ENTITY x SYSTEM "file:///secret">]><rss><channel/></rss>','rss','unsafe_xml'),
])
def test_parser_negative_cases_visible(ctx,body,parser_key,error_code):
    src=source(ctx,parser_key=parser_key)
    with pytest.raises(service.runtime.RuntimeFailure):run_source(ctx,src,{'https://fixture.example/start':body})
    with ctx['factory']() as db: assert service.source_health(db,ctx['owner'],UUID(src['id']))['error_code']==error_code

def test_money_and_deadline_types_are_separate(ctx):
    src=source(ctx)
    body=GOLD[15]['body']+'\n最高限价：人民币90万元\n中标金额：人民币80万元\n合同金额：人民币75万元\n报名截止时间：2026-11-01\n答疑截止时间：2026-11-02\n开标时间：2026-12-01'
    row=import_doc(ctx,src,body=body)['signals'][0]
    assert row['facts']['budget']['value']=='人民币100万元'
    assert row['facts']['ceiling']['value']=='人民币90万元'
    assert row['facts']['award_amount']['value']=='人民币80万元'
    assert row['facts']['contract_amount']['value']=='人民币75万元'
    assert row['facts']['registration_deadline']['value']=='2026-11-01'
    assert '11月30日' in row['facts']['deadline']['value']

def test_safe_http_guard_blocks_dns_and_redirect_before_http_request(monkeypatch):
    called=[]
    def reject(url):
        called.append(url)
        raise service.UnsafePublicUrlError('private rebound peer')
    monkeypatch.setattr(service,'validate_public_http_url',reject)
    result=service.http_read('https://fixture.example/start',{'approved_domains':['fixture.example']},1024)
    assert result['error']=='source_transport_unavailable' and len(called)==1
    redirect=service._AllowedRedirect(['fixture.example'])
    with pytest.raises(HTTPException):redirect.redirect_request(None,None,302,'',{},'https://evil.example/x')

def test_page_and_byte_limits_are_failures_not_silent_partial_success(ctx):
    src=source(ctx,max_pages=1)
    with pytest.raises(service.runtime.RuntimeFailure):run_source(ctx,src,{'https://fixture.example/start':html(GOLD[15]['body'],'/second')})
    with ctx['factory']() as db: assert service.source_health(db,ctx['owner'],UUID(src['id']))['error_code']=='source_page_budget_exceeded'
    second=source(ctx,idempotency_key='byte-source',max_bytes=1024)
    with pytest.raises(service.runtime.RuntimeFailure):run_source(ctx,second,{'https://fixture.example/start':html(GOLD[15]['body']+'字'*1100)})
    with ctx['factory']() as db: assert service.source_health(db,ctx['owner'],UUID(second['id']))['error_code']=='source_byte_budget_exceeded'

def test_per_source_queue_mutual_exclusion_idempotency_and_interval(ctx):
    src=source(ctx)
    with ctx['factory']() as db:
        first=service.queue_fetch(db,ctx['owner'],UUID(src['id']),FetchRequest(idempotency_key='first'))
        assert service.queue_fetch(db,ctx['owner'],UUID(src['id']),FetchRequest(idempotency_key='first'))['id']==first['id']
        with pytest.raises(HTTPException) as exc:service.queue_fetch(db,ctx['owner'],UUID(src['id']),FetchRequest(idempotency_key='busy'))
        assert exc.value.detail['code']=='source_busy'
    def transport(url,config,remaining):
        text=html(GOLD[15]['body']);return {'url':url,'body':text,'bytes':len(text.encode()),'status':200}
    service.execute_source_run(ctx['factory'],run_id=UUID(first['id']),worker_id='worker',transport=transport)
    with ctx['factory']() as db:
        with pytest.raises(HTTPException) as exc:service.queue_fetch(db,ctx['owner'],UUID(src['id']),FetchRequest(idempotency_key='too-soon'))
        assert exc.value.status_code==429

def test_due_queue_drain_continues_after_one_source_fails(ctx):
    a=source(ctx);b=source(ctx,idempotency_key='other')
    with ctx['factory']() as db:
        service.create_watchlist(db,ctx['owner'],WatchlistCreate(space_id=ctx['space'],idempotency_key='due',name='synthetic',source_ids=[UUID(a['id']),UUID(b['id'])]))
        queued=service.queue_due(db,ctx['owner'],ctx['space'])
        assert len(queued['queued'])==2
    count=[]
    def transport(url,config,remaining):
        count.append(url)
        if len(count)==1:return {'error':'http_403','status':403}
        text=html(GOLD[15]['body']);return {'url':url,'body':text,'bytes':len(text.encode()),'status':200}
    results=service.drain_source_queue(ctx['factory'],principal=ctx['owner'],space_id=ctx['space'],transport=transport)
    assert {r['status'] for r in results}=={'failed','succeeded'}

def test_source_worker_resume_does_not_refetch_committed_fetch_stage(ctx,monkeypatch):
    src=source(ctx)
    with ctx['factory']() as db: run=service.queue_fetch(db,ctx['owner'],UUID(src['id']),FetchRequest(idempotency_key='resume'))
    original=service.record_stage
    def death(ctx,data): raise SystemExit(73)
    monkeypatch.setattr(service,'record_stage',death)
    def transport(url,config,remaining):
        text=html(GOLD[15]['body']);return {'url':url,'body':text,'bytes':len(text.encode()),'status':200}
    with pytest.raises(SystemExit):service.execute_source_run(ctx['factory'],run_id=UUID(run['id']),worker_id='lost',transport=transport)
    monkeypatch.setattr(service,'record_stage',original)
    with ctx['factory']() as db:
        db.get(CommercialRun,UUID(run['id'])).lease_expires_at=service.now()-timedelta(seconds=1);db.commit()
    results=service.drain_source_queue(ctx['factory'],principal=ctx['owner'],space_id=ctx['space'],transport=lambda *a:pytest.fail('committed fetch was repeated'))
    assert results[0]['status']=='succeeded'
    with ctx['factory']() as db: assert len(service.list_signals(db,ctx['owner'],ctx['space']))==1

def test_new_config_requires_new_run_and_source_mutation_is_optimistic(ctx):
    src=source(ctx)
    with ctx['factory']() as db:
        updated=service.update_source(db,ctx['owner'],UUID(src['id']),SourceUpdate(**{**src['config'],'name':'New name'},expected_revision=1))
        assert updated['revision']==2
        with pytest.raises(HTTPException) as exc:service.update_source(db,ctx['owner'],UUID(src['id']),SourceUpdate(**src['config'],expected_revision=1))
        assert exc.value.status_code==409

def test_package_key_requires_explicit_package_and_separates_packages(ctx):
    src=source(ctx)
    a=import_doc(ctx,src)['signals'][0]
    b=import_doc(ctx,src,idempotency_key='package-two',url='https://fixture.example/package-two',body=GOLD[15]['body'].replace('包号：1','包号：2'))['signals'][0]
    c=import_doc(ctx,src,idempotency_key='unknown-package',url='https://fixture.example/unknown-package',body=GOLD[15]['body'].replace('包号：1\n',''))['signals'][0]
    assert a['project']['project_key']==b['project']['project_key']==c['project']['project_key']
    assert a['project']['package_key']!=b['project']['package_key'] and c['project']['package_key'] is None

def test_http_transport_is_bounded_uses_peer_validated_handlers_and_no_proxy(monkeypatch):
    from email.message import Message
    headers=Message();headers['Content-Type']='text/html; charset=utf-8'
    built=[];observed=[]
    class Response:
        status=200
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def geturl(self):return 'https://fixture.example/start'
        def read(self,size):observed.append(size);return b'<main>synthetic text</main>'
    Response.headers=headers
    class Opener:
        def open(self,req,timeout):
            assert req.get_header('Accept-encoding')=='identity' and timeout==12
            return Response()
    def build(*handlers):built.extend(handlers);return Opener()
    monkeypatch.setattr(service.request,'build_opener',build)
    monkeypatch.setattr(service,'validate_public_http_url',lambda value:value)
    result=service.http_read('https://fixture.example/start',{'approved_domains':['fixture.example']},1024)
    assert result['status']==200 and observed==[1025]
    assert any(isinstance(h,service.PublicOnlyHTTPHandler) for h in built)
    assert any(isinstance(h,service.PublicOnlyHTTPSHandler) for h in built)
    assert any(isinstance(h,service.request.ProxyHandler) and h.proxies=={} for h in built)

def test_memory_evidence_cannot_be_rebound_to_another_space(ctx):
    src=source(ctx);signal=import_doc(ctx,src)['signals'][0]
    ref=MemorySourceRef(resource_type='evidence',resource_id=signal['revision_id'],revision=1,content_digest=signal['content_sha256'])
    with ctx['factory']() as db:
        other=KnowledgeSpace(id=uuid4(),owner_user_id=ctx['owner'].user_id,name='Different authorized space',status='active');db.add(other);db.commit()
        assert not service.source_subject_allowed(db,other.id,None,ctx['owner'].user_id,[ref])
        assert not service.source_guard(db,ctx['owner'],MemoryScope(space_id=ctx['space'],actor_id=ctx['editor'].user_id),[ref])

def test_source_kind_cannot_relabel_existing_evidence(ctx):
    src=source(ctx);import_doc(ctx,src)
    with ctx['factory']() as db:
        with pytest.raises(HTTPException) as exc:service.update_source(db,ctx['owner'],UUID(src['id']),SourceUpdate(**{**src['config'],'kind':'policy'},expected_revision=1))
        assert exc.value.detail['code']=='source_kind_change_requires_new_registration'


def test_sales_reviewer_can_reject_lead_but_viewer_cannot(ctx):
    src=source(ctx);signal=import_doc(ctx,src)['signals'][0]
    with ctx['factory']() as db:
        member=db.scalar(select(KnowledgeSpaceMembership).where(KnowledgeSpaceMembership.space_id==ctx['space'],KnowledgeSpaceMembership.member_id==str(ctx['editor'].user_id)))
        member.role='reviewer';db.commit()
        payload=SignalFeedbackCreate(revision_id=UUID(signal['revision_id']),outcome='not_relevant',reason='Synthetic sales rejection: outside current scope')
        result=service.feedback(db,ctx['editor'],UUID(signal['id']),payload)
        assert result['outcome']=='not_relevant' and result['message_sent'] is False
        # This limited feedback permission does not grant source configuration access.
        with pytest.raises(HTTPException) as exc:service.update_source(db,ctx['editor'],UUID(src['id']),SourceUpdate(**src['config'],expected_revision=1))
        assert exc.value.status_code==403
        member.role='viewer';db.commit()
        with pytest.raises(HTTPException) as exc:service.feedback(db,ctx['editor'],UUID(signal['id']),payload)
        assert exc.value.status_code==403


def test_evidence_reader_rechecks_path_for_each_pinned_revision(ctx):
    src = source(ctx)
    native = "stable-procurement-record"
    archived = import_doc(ctx, src, native_id=native, url="https://fixture.example/old/doc",
                          body="历史授权材料", idempotency_key="old")["signals"][0]
    latest = import_doc(ctx, src, native_id=native, url="https://fixture.example/new/doc",
                        body="现期授权材料", idempotency_key="new")["signals"][0]
    assert archived["id"] == latest["id"]
    with ctx["factory"]() as db:
        config = dict(src["config"], entry_url="https://fixture.example/new", path_prefixes=["/new"])
        service.update_source(db, ctx["owner"], UUID(src["id"]), SourceUpdate(
            **config, expected_revision=src["revision"]
        ))
        history = service.signal_revisions(db, ctx["editor"], UUID(latest["id"]))
        assert [v["revision_id"] for v in history] == [latest["revision_id"]]
        assert "历史授权材料" not in str(history)
        with pytest.raises(HTTPException) as denied:
            service.get_evidence(db, ctx["editor"], UUID(archived["revision_id"]))
        assert denied.value.status_code == 403
        assert service.get_evidence(db, ctx["editor"], UUID(latest["revision_id"]))["raw_text"] == "现期授权材料"
