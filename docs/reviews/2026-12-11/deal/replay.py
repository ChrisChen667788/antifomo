"""Replay one synthetic opportunity through the normal application endpoints.
Run from the repository root with the backend environment as documented in README.md.
"""
from contextlib import closing
from datetime import date, datetime, timedelta
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import create_engine

OUT = Path(__file__).resolve().parent
REPO = OUT.parents[3]
sys.path[:0] = [str(REPO / 'backend'), str(REPO / 'backend/tests')]
from test_r5_commercial_journey import team
from test_commercial_r12_bid import build_workflow, signed
from test_commercial_r7_radar import capture, ref
from test_commercial_r8_revenue import signed_service_roles
from test_commercial_r12_success import journey


def test_single_deal(team, tmp_path):
    request, ids = team
    def call(actor, method, path, body=None, code=200):
        res = request(actor, method, path, body)
        assert res.status_code == code, (path, res.status_code, res.text)
        return res.json()
    work = build_workflow((request, ids))
    opp = work['op']['id']
    root = '/api/commercial/opportunities/' + opp
    sales_questions = call('admin','GET',root+'/meeting-guide?role=sales')['questions']
    sa_questions = call('editor','GET',root+'/meeting-guide?role=sa')['questions']
    visit = call('admin','POST',root+'/meetings',{
        'idempotency_key':'visit','role':'sales','customer_facts':'演练：信息部门确认需要权限审计。',
        'next_action':'售前核对审计报告的口径','owner_id':ids['editor']})
    assert call('editor','GET',root+'/meetings')['items'][0]['id']==visit['id']

    _, receipt = signed(work)
    file = request('editor','GET',work['url']+'/download?receipt_id='+receipt['id'])
    assert file.is_success and sha256(file.content).hexdigest()==receipt['sha256']
    (OUT/'signed-response.md').write_bytes(file.content)

    customer_event = capture(request,work['src'],'合成首访纪要','visit',
        '演练：审计调阅耗时较长，信息部牵头，本月评审，已授权使用演练数据。')
    contract = capture(request,work['src'],'合成结果通知','award','演练：采购人选定审计服务并同意进入交付。')
    buyer_ref = ref(customer_event,'信息部')
    proof = ref(work['proof'],'已实测')
    draft=call('editor','POST','/api/commercial/drafts',{'space_id':ids['space'],'title':'演练审计能力',
        'kind':'capability','content':{'evidence':proof},'idempotency_key':'cap'},201)
    review=call('admin','POST','/api/reviews',{'draft_id':draft['id'],'expected_revision':1},201)
    call('admin','POST',f"/api/reviews/{review['id']}/decision",{'expected_revision':1,
        'expected_digest':draft['content_digest'],'decision':'approved','reason':'已核对独立演练测评'})
    facts={key:{'value':'yes','evidence':[buyer_ref]} for key in
           ('pain_value','data_authorized','stakeholder_path','timing')}
    facts['capability_fit']={'value':'yes','evidence':[proof]}
    stages=[]
    for stage in ('discovery','qualified','solution','proposal','won'):
        deal=call('editor','GET',root)
        if stage!='won':
            call('editor','POST',root+'/assessments',{'expected_revision':deal['revision'],
                'idempotency_key':'assess-'+stage,'problem':'权限审计调阅耗时','problem_type':'process',
                'facts':facts,'capability_review_id':review['id']},201)
            deal=call('editor','GET',root)
        ev=ref(contract,'选定') if stage=='won' else buyer_ref
        status=call('editor','POST',root+'/stage',{'expected_revision':deal['revision'],'stage':stage,
            'reason':'演练材料已核对','exit_evidence':[ev],'idempotency_key':'enter-'+stage})
        assert status['id']==opp
        stages.append(status['stage'])

    delivery=call('admin','POST',root+'/delivery-projects',{'delivery_owner_id':ids['admin'],
        'title':'演练审计交付','idempotency_key':'delivery'})
    initial_items=len(delivery['data']['items'])
    knowledge=call('admin','POST','/api/commercial/knowledge-entries',{'space_id':ids['space'],
        'usage_scope':'space','title':'审计交付清单','body':'提供审计报告及样本回放。',
        'scenario':'交付验收','product_version':'演练1','owner_id':ids['admin'],'sources':[proof],
        'expires_at':(date.today()+timedelta(days=10)).isoformat()+'T12:00:00Z','idempotency_key':'knowledge',
        'expected_revision':0})
    reviewed=call('editor','POST',f"/api/commercial/knowledge-entries/{knowledge['id']}/review",
        {'space_id':ids['space'],'decision':'approve','reason':'已复核演练证明','expected_revision':1,'idempotency_key':'review'})
    delivery_url=root+'/delivery-projects/'+delivery['id']
    delivery=call('editor','POST',delivery_url+'/handoffs',{'title':'审计报告','deliverable':'报告与回放样本',
        'owner_id':ids['admin'],'prerequisites':'演练审计数据','exclusions':'真实客户数据',
        'acceptance_criteria':'按追踪标识回放一份样本','source':{'entry_id':knowledge['id'],'entry_revision':reviewed['revision']},
        'audience':'internal','expected_revision':delivery['revision'],'idempotency_key':'item'})
    item=delivery['data']['items'][0]
    accepted=call('admin','POST',delivery_url+f"/handoffs/{item['id']}/review",{
        'decision':'accept','reason':'同意按样本验收','expected_revision':delivery['revision'],'idempotency_key':'accept'})
    frozen=call('admin','POST',delivery_url+'/freeze',{'purpose':'service','reason':'进入演练值守',
        'expected_revision':accepted['revision'],'idempotency_key':'freeze'})
    case={'title':'演练上线回访','impact':'核对采用与可用性','owner_id':ids['editor'],
          'delivery_id':frozen['id'],'delivery_revision':frozen['revision'],'purpose':'service','item_id':item['id']}
    engine=create_engine(f"sqlite:///{tmp_path/'r5.sqlite'}")
    try:
        with closing(signed_service_roles((call,ids,root+'/service-cases',case,work['notice']),engine)) as gen:
            actors=next(gen)
            final=journey(actors)
            saved=actors[0]('service','GET',root+'/success-plans')['items'][0]
            assert saved['id']==final['id'] and final['stage']=='completed'
    finally:
        engine.dispose()

    summary={'checked_at':datetime.now(ZoneInfo('Asia/Shanghai')).isoformat(timespec='seconds'),
        'source':'639e1c3','dataset':'one synthetic opportunity, migrated temporary SQLite, no external submission',
        'source_to_renewal_same_opportunity_id':opp,'visit_read_back_by_second_account':visit['id'],
        'role_questions':{'sales':len(sales_questions),'presales':len(sa_questions),'distinct':sales_questions!=sa_questions},
        'signed_markdown_bytes':len(file.content),'signed_markdown_sha256':receipt['sha256'],
        'stage_readbacks':stages,'delivery_id':frozen['id'],'delivery_items_before_explicit_handoff':initial_items,
        'delivery_items_after_explicit_handoff':len(frozen['data']['items']),'delivery_frozen_revision':frozen['revision'],
        'service_handoff':final,'internal_choice':saved['data']['decision']['choice'],
        'real_customers':0,'human_participants':0,'measured_labour_cost':None}
    (OUT/'receipt.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2)+'\n')

if __name__=='__main__':
    from tempfile import TemporaryDirectory
    with TemporaryDirectory(prefix='af-review-') as tmp:
        os.environ.update(DATABASE_URL='sqlite:///'+tmp+'/import.sqlite',WECHAT_AGENT_AUTO_START='false',
            COMMERCIAL_TEAM_MODE='true',RESEARCH_JOB_WORKER_ENABLED='false',PENDING_ITEM_RECOVERY_ENABLED='false',
            LANGCHAIN_TRACING_V2='false',LANGSMITH_TRACING='false',LLM_PROVIDER='mock',STRATEGY_LLM_PROVIDER='mock')
        raise SystemExit(pytest.main(['-q',str(Path(__file__).resolve()),'--basetemp',tmp+'/test']))
