"""Actual API + source lineage + authenticated roles, three synthetic cases.

This is a software integration gate, not a sales person's acceptance signature.
"""
from uuid import UUID
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from app.db.base import Base
from app.db.session import get_db
from app.main import app
from app.core.config import get_settings
from app.services.commercial_identity import bootstrap_identity
from app.services.commercial_memory_bridge import CommercialMemoryRuntime
from app.services.commercial_intelligence import source_guard, source_subject_allowed


@pytest.fixture
def api(monkeypatch):
    monkeypatch.setattr(get_settings(), 'commercial_team_mode', True)
    engine = create_engine('sqlite://', poolclass=StaticPool, connect_args={'check_same_thread': False})
    Base.metadata.create_all(engine)
    password = 'example-only-password-214!'
    with Session(engine) as db:
        owner, space = bootstrap_identity(db, username='owner214', password=password, name='Synthetic owner', persona='product', space_name='Synthetic commercial')
        sales, _ = bootstrap_identity(db, username='sales214', password=password, name='Synthetic sales', persona='sales', space_id=space.id, role='reviewer')
        outsider, _ = bootstrap_identity(db, username='outsider214', password=password, name='Other space', space_name='Other')
        ids = {'space': str(space.id), 'sales': str(sales.id), 'owner': str(owner.id)}
    def session():
        with Session(engine) as db: yield db
    app.dependency_overrides[get_db] = session
    runtime = CommercialMemoryRuntime(source_guard=source_guard, source_subject_allowed=source_subject_allowed)
    monkeypatch.setattr(app.state, 'commercial_memory_runtime', runtime, raising=False)
    monkeypatch.setattr(app.state, 'commercial_assessment_memory_recall', runtime.assessment_memory_recall, raising=False)
    with TestClient(app) as client:
        auth = {}
        for name in ['owner', 'sales', 'outsider']:
            response = client.post('/api/commercial/auth/login', json={'username': name + '214', 'password': password})
            assert response.status_code == 200, response.text
            auth[name] = {'Authorization': 'Bearer ' + response.json()['access_token']}
        yield client, auth, ids
    app.dependency_overrides.clear(); engine.dispose()


def request(client, auth, method, path, data=None, expected=200):
    result = client.request(method, path, headers=auth, json=data)
    assert result.status_code == expected, f'{method} {path}: {result.status_code} {result.text}'
    assert result.headers.get('cache-control') == 'no-store'
    return result.json() if result.content else None


def test_three_case_lineage_diagnosis_action_review_and_revocation(api):
    client, auth, ids = api
    space = ids['space']; owner = auth['owner']; sales = auth['sales']
    profile = {'space_id': space, 'expected_revision': 0, 'idempotency_key': 'profile', 'profile': {'name': '合成商业化团队', 'domains': [{'key': 'digital', 'name': 'AI与数字化转型'}]}}
    request(client, owner, 'PUT', '/api/organization/profile', profile)
    source = request(client, owner, 'POST', '/api/intelligence/sources', {'space_id': space, 'idempotency_key': 'source', 'name': '合成授权材料', 'entry_url': 'https://fixture.example/start', 'approved_domains': ['fixture.example'], 'authorization_ref': 'synthetic-owned-fixture', 'kind': 'company', 'status': 'active'}, 201)
    cases = [('knowledge', 'rag', {'pain_value': 'yes', 'data_ready': 'yes', 'data_authorized': 'yes'}), ('migration', 'rules_process', {'pain_value': 'yes', 'interface_ready': 'yes'}), ('analytics', 'bi_data_governance', {'pain_value': 'yes', 'data_ready': 'no', 'capability_fit': 'unknown'})]
    opportunities = []
    for index, (kind, route, facts) in enumerate(cases, 1):
        body = f'采购人：合成客户{index}\n业务问题：{kind}场景需改善当前业务流程，价值基线须访谈确认。\n' + '\n'.join(f'诊断声明 {key}：{value}（合成样本，由销售人工解释）。' for key, value in facts.items())
        imported = request(client, owner, 'POST', f'/api/intelligence/sources/{source["id"]}/imports', {'idempotency_key': f'import-{index}', 'url': f'https://fixture.example/case-{index}', 'title': f'合成案例{index}', 'body': body, 'authorization_ref': 'synthetic'}, 200)
        signal = imported['signals'][0]
        assert signal['verification_status'] == 'authorized_manual_source_unverified'
        account = request(client, sales, 'POST', '/api/commercial/accounts', {'space_id': space, 'name': f'合成客户{index}', 'signal_ids': [signal['id']], 'idempotency_key': f'account-{index}'}, 201)
        create = {'space_id': space, 'account_id': account['id'], 'signal_id': signal['id'], 'title': f'合成机会{index}', 'owner_id': ids['sales'], 'next_action': '核对业务问题与价值基线', 'reason': '合成验收：明确业务触发，接受发现', 'idempotency_key': f'opp-{index}'}
        opp = request(client, sales, 'POST', '/api/commercial/opportunities', create, 201)
        assert request(client, sales, 'POST', '/api/commercial/opportunities', create, 201)['id'] == opp['id']
        refs = {}
        for key, value in facts.items():
            span = next(s for s in signal['spans'] if f'诊断声明 {key}：' in s['text'])
            refs[key] = {'signal_id': signal['id'], 'revision_id': signal['revision_id'], 'span_id': span['id'], 'quote': span['text']}
        payload = {'expected_revision': opp['revision'], 'idempotency_key': f'diagnosis-{index}', 'problem': f'{kind}业务需要改善，明确现状与价值', 'problem_type': kind, 'one_off': kind == 'migration', 'current_process': '合成的现有系统与人工流程', 'facts': {key: {'value': value, 'evidence': [refs[key]] if value != 'unknown' else []} for key, value in facts.items()}, 'memory_mode': 'both'}
        result = request(client, sales, 'POST', f'/api/commercial/opportunities/{opp["id"]}/assessments', payload, 201)
        assert result['result']['recommended_route'] == route
        assert len(result['result']['discovery_questions']) <= 3
        assert result['private_memory_context']['content_persisted'] is False
        assert result['result']['priority']['not_win_probability']
        opp = request(client, sales, 'PATCH', f'/api/commercial/opportunities/{opp["id"]}', {'expected_revision': 2, 'next_action': '负责人访谈确认样本、价值与约束'})
        opp = request(client, sales, 'POST', f'/api/commercial/opportunities/{opp["id"]}/stage', {'expected_revision': 3, 'stage': 'discovery', 'reason': '合成验收：负责人确认开始发现', 'exit_evidence': [refs['pain_value']], 'idempotency_key': 'discovery'})
        assert opp['stage'] == 'discovery' and len(opp['actions']) == 2
        draft = request(client, owner, 'POST', '/api/commercial/drafts', {'space_id': space, 'title': f'合成发现简报{index}', 'kind': 'discovery_brief', 'content': {'business_question': payload['problem'], 'facts': result['result']['facts'], 'hypotheses': result['result']['routes'], 'unknowns': result['result']['unknowns'], 'next_action': opp['next_action']}, 'idempotency_key': f'draft-{index}'}, 201)
        review = request(client, owner, 'POST', '/api/reviews', {'draft_id': draft['id'], 'expected_revision': 1, 'purpose': 'internal'}, 201)
        reviewed = request(client, sales, 'POST', f'/api/reviews/{review["id"]}/decision', {'expected_revision': 1, 'expected_digest': draft['content_digest'], 'decision': 'approved', 'reason': '合成角色操作：内容适用于内部讨论，仍有待补证项'})
        assert reviewed['effective'] and not reviewed['external_action_authorized']
        opportunities.append(opp)
    today = request(client, sales, 'GET', f'/api/commercial/today?space_id={space}')
    assert len(today['evidence_needed']) == 3 and len(today['exploration']) == 2
    assert len(request(client, sales, 'GET', f'/api/commercial/spaces/{space}/assignees')) == 2
    request(client, auth['outsider'], 'GET', f'/api/commercial/opportunities/{opportunities[0]["id"]}', expected=403)
    # Retire source access: all derived opportunities disappear, not just raw URLs.
    update = dict(source['config'])
    update.update(expected_revision=source['revision'], access_revoked=True)
    request(client, owner, 'PATCH', f'/api/intelligence/sources/{source["id"]}', update)
    assert request(client, sales, 'GET', f'/api/commercial/opportunities?space_id={space}') == []
    request(client, sales, 'GET', f'/api/commercial/opportunities/{opportunities[0]["id"]}', expected=403)
    # Team mode continues to reject the old single-user bypass.
    request(client, sales, 'GET', '/api/items', expected=403)
