from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4
import json
from pathlib import Path

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, delete, select
from sqlalchemy.orm import Session
from app.db.base import Base
from app.models.entities import User
from app.models.commercial_identity import CommercialCredential
from app.models.decision_studio_entities import KnowledgeSpace, KnowledgeSpaceMembership
from app.models.commercial_business import CommercialAssessment, CommercialStageEvent
from app.schemas.commercial_business import AccountCreate, AccountMerge, OpportunityCreate, OpportunityUpdate, AssessmentCreate, StageChange, DeadlineCreate, EvidenceRef
from app.services.commercial_identity import Principal, require_role
from app.services import commercial_business as service


@pytest.fixture
def ctx(tmp_path, monkeypatch):
    engine = create_engine(f'sqlite:///{tmp_path / "business.sqlite"}')
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        users = [User(id=uuid4(), name=n) for n in ['owner', 'sales', 'viewer', 'outsider']]
        db.add_all(users); db.flush()
        db.add_all([CommercialCredential(user_id=u.id, username=u.name, password_hash='synthetic-unused', persona='sales') for u in users])
        space = KnowledgeSpace(id=uuid4(), owner_user_id=users[0].id, name='Synthetic')
        db.add(space); db.flush()
        db.add_all([KnowledgeSpaceMembership(space_id=space.id, member_id=str(users[1].id), role='reviewer'), KnowledgeSpaceMembership(space_id=space.id, member_id=str(users[2].id), role='viewer')]); db.commit()
        actors = [Principal(user_id=u.id) for u in users]
        signals = {}; revoked = set()
        def signal(kind='company', notice_kind='unknown', project_key=None, body='业务痛点明确，数据已获授权，具备代表样本。'):
            sid, revision, span = uuid4(), uuid4(), uuid4()
            signals[sid] = {'id': str(sid), 'space_id': str(space.id), 'revision_id': str(revision), 'kind': kind, 'notice_kind': notice_kind, 'title': 'Synthetic', 'spans': [{'id': str(span), 'text': body}], 'entity': {'resolution': 'candidate'}, 'buyer': {'resolution': 'candidate'}, 'project': {'project_key': project_key, 'package_key': project_key + ':package1' if project_key else None}, 'facts': {}, 'unknowns': []}
            return EvidenceRef(signal_id=sid, revision_id=revision, span_id=span, quote=body)
        def get_signal(db, principal, sid, space_id):
            require_role(db, space_id, principal)
            if sid in revoked: raise HTTPException(403, 'Source access revoked')
            if sid not in signals: raise HTTPException(404, 'Unknown scoped signal')
            if str(space_id) != signals[sid]['space_id']: raise HTTPException(403, 'Cross space')
            return signals[sid]
        monkeypatch.setattr(service, '_signal', get_signal)
        monkeypatch.setattr(service, '_require_signal', get_signal)
        yield db, space.id, actors, signal, signals, revoked
    engine.dispose()


def opportunity(ctx, ref=None, key='one'):
    db, space, (owner, sales, *_), signal, *_ = ctx
    ref = ref or signal()
    account = service.create_account(db, sales, AccountCreate(space_id=space, name='同名候选客户', signal_ids=[ref.signal_id], idempotency_key='account-' + key))
    request = OpportunityCreate(space_id=space, account_id=account['id'], signal_id=ref.signal_id, title='合成需求', owner_id=sales.user_id, next_action='访谈业务负责人', reason='接受线索进行业务验证', idempotency_key='opp-' + key)
    return service.create_opportunity(db, sales, request), ref, request


def assessment(opp, ref, **changes):
    values = {'expected_revision': opp['revision'], 'idempotency_key': 'assessment-1', 'problem': '检索制度耗时较高', 'problem_type': 'knowledge', 'facts': {key: {'value': 'yes', 'evidence': [ref.model_dump()]} for key in ['pain_value', 'data_ready', 'data_authorized']}}
    values.update(changes)
    return AssessmentCreate(**values)


def test_account_same_name_stays_distinct_merge_undo_preserves_opportunity(ctx):
    db, space, (owner, sales, *_), signal, *_ = ctx
    opp, ref, _ = opportunity(ctx)
    other = service.create_account(db, sales, AccountCreate(space_id=space, name='同名候选客户', idempotency_key='different'))
    assert opp['account_id'] != other['id']
    merged = service.merge_account(db, owner, UUID(opp['account_id']), AccountMerge(target_id=other['id'], expected_revision=1, reason='人工核对为同一客户的别名', idempotency_key='merge'))
    assert service.get_opportunity(db, sales, UUID(opp['id']))['account_id'] == opp['account_id']
    assert service.undo_merge(db, owner, UUID(merged['id']), '补证后撤销')['undone_at']
    assert service.get_account(db, sales, UUID(opp['account_id']))['merged_into_id'] is None
    child = service.create_account(db, sales, AccountCreate(space_id=space, name='子公司', parent_id=other['id'], idempotency_key='child'))
    with pytest.raises(HTTPException) as exc:
        service.merge_account(db, owner, UUID(child['id']), AccountMerge(target_id=other['id'], expected_revision=1, reason='错误的集团归并', idempotency_key='bad-merge'))
    assert exc.value.status_code == 422


def test_accept_is_idempotent_source_revocation_and_actor_roles(ctx):
    db, space, (owner, sales, viewer, outsider), signal, signals, revoked = ctx
    opp, ref, request = opportunity(ctx)
    assert service.create_opportunity(db, sales, request)['id'] == opp['id']
    assert service.create_opportunity(db, sales, request.model_copy(update={'idempotency_key': 'another', 'title': '不会覆盖标题'}))['title'] == opp['title']
    for actor in [viewer, outsider]:
        with pytest.raises(HTTPException): service.create_opportunity(db, actor, request)
    revoked.add(ref.signal_id)
    assert service.list_opportunities(db, sales, space) == []
    with pytest.raises(HTTPException): service.get_opportunity(db, sales, UUID(opp['id']))


def test_assessment_requires_quotes_does_not_replace_human_actions_and_is_stale_on_revision(ctx):
    db, _, (_, sales, *_), _, signals, _ = ctx
    opp, ref, _ = opportunity(ctx)
    result = service.create_assessment(db, sales, UUID(opp['id']), assessment(opp, ref))
    assert result['result']['recommended_route'] == 'rag'
    replay = service.replay_assessment(db, sales, UUID(opp['id']), UUID(result['id']))
    assert replay['matches'] and replay['external_calls'] == 0
    current = service.get_opportunity(db, sales, UUID(opp['id']))
    assert current['next_action'] == opp['next_action'] and current['owner_id'] == opp['owner_id']
    with pytest.raises(HTTPException) as exc:
        service.update_opportunity(db, sales, UUID(opp['id']), OpportunityUpdate(expected_revision=1, next_action='stale'))
    assert exc.value.status_code == 409
    signals[ref.signal_id]['revision_id'] = str(uuid4())
    assert service.get_opportunity(db, sales, UUID(opp['id']))['latest_assessment']['stale'] is True
    assert service.today(db, sales, UUID(opp['space_id']))['evidence_needed'][0]['priority']['lower'] == 0


def test_cross_source_revocation_hides_derived_history_and_memory_is_not_persisted(ctx):
    db, _, (_, sales, *_), signal, _, revoked = ctx
    opp, _, _ = opportunity(ctx)
    private_ref = signal(body='授权的个人工作背景')
    payload = assessment(opp, private_ref, memory_mode='both')
    result = service.create_assessment(db, sales, UUID(opp['id']), payload, memory_recall=lambda *args: {'status': 'checked', 'items': [{'content': 'PRIVATE_MEMMY_CONTEXT'}]})
    assert result['private_memory_context']['items'][0]['content'] == 'PRIVATE_MEMMY_CONTEXT'
    stored = db.scalar(select(CommercialAssessment))
    assert 'PRIVATE_MEMMY_CONTEXT' not in json.dumps(stored.result_payload)
    revoked.add(private_ref.signal_id)
    with pytest.raises(HTTPException): service.get_opportunity(db, sales, UUID(opp['id']))


def test_owner_stage_cas_and_exit_requirements(ctx):
    db, _, (owner, sales, viewer, _), *_ = ctx
    opp, ref, _ = opportunity(ctx)
    oid = UUID(opp['id'])
    service.create_assessment(db, sales, oid, assessment(opp, ref))
    change = StageChange(expected_revision=2, stage='discovery', reason='负责人确认开展发现', exit_evidence=[ref], idempotency_key='stage-1')
    with pytest.raises(HTTPException): service.change_stage(db, owner, oid, change)
    assert service.change_stage(db, sales, oid, change)['stage'] == 'discovery'
    assert service.change_stage(db, sales, oid, change)['revision'] == 3
    with pytest.raises(HTTPException): service.change_stage(db, sales, oid, change.model_copy(update={'stage': 'qualified', 'expected_revision': 3, 'idempotency_key': 'stage-2'}))
    events = db.scalars(select(CommercialStageEvent)).all()
    assert len(events) == 2 and events[0].from_stage == ''


def test_supported_findings_cannot_be_asserted_without_source_or_capability_review(ctx):
    db, _, (_, sales, *_), *_ = ctx
    opp, ref, _ = opportunity(ctx)
    with pytest.raises(HTTPException) as exc:
        service.create_assessment(db, sales, UUID(opp['id']), assessment(opp, ref, facts={'pain_value': {'value': 'yes'}}))
    assert exc.value.status_code == 422
    with pytest.raises(HTTPException):
        service.create_assessment(db, sales, UUID(opp['id']), assessment(opp, ref, facts={'capability_fit': {'value': 'yes', 'evidence': [ref]}}))


def test_deadline_timezone_unknown_and_correction_reminders(ctx):
    db, _, (_, sales, *_), signal, signals, _ = ctx
    text = '提交截止时间：2030年11月10日 14:00（北京时间），项目编号 P001。'
    ref = signal(kind='procurement', notice_kind='invitation', project_key='buyer:P001:1', body=text)
    opp, _, _ = opportunity(ctx, ref)
    oid = UUID(opp['id'])
    first = DeadlineCreate(idempotency_key='d1', notice_signal_id=ref.signal_id, raw_text='2030年11月10日 14:00', at='2030-11-10T14:00:00+08:00', evidence=ref)
    result = service.create_deadline(db, sales, oid, first)
    old = result['deadlines'][0]
    assert old['at'] == '2030-11-10T06:00:00+00:00' and old['reminder_active']
    correction = signal(kind='procurement', notice_kind='correction', project_key='buyer:P001:1', body='原提交截止更正为2030年11月12日 15:30。')
    result = service.create_deadline(db, sales, oid, DeadlineCreate(idempotency_key='d2', notice_signal_id=correction.signal_id, raw_text='2030年11月12日 15:30', at='2030-11-12T15:30:00+08:00', evidence=correction, replaces_deadline_id=old['id']))
    assert result['deadlines'][0]['status'] == 'superseded' and not result['deadlines'][0]['reminder_active']
    assert sum(d['reminder_active'] for d in result['deadlines']) == 1
    with pytest.raises(HTTPException): service.create_deadline(db, sales, oid, first.model_copy(update={'idempotency_key': 'wrong-date', 'at': datetime(2030, 11, 11, 14, tzinfo=UTC)}))


def test_terminal_notice_is_never_recommended_for_bid_and_unknown_never_guesses(ctx):
    db, _, (_, sales, *_), signal, *_ = ctx
    ref = signal(kind='procurement', notice_kind='result', body='已发布中标结果；日期另行通知。')
    opp, _, _ = opportunity(ctx, ref)
    result = service.create_deadline(db, sales, UUID(opp['id']), DeadlineCreate(idempotency_key='unknown', notice_signal_id=ref.signal_id, raw_text='日期另行通知', evidence=ref))
    assert result['deadline_status'] == 'ended' and result['bid_recommendation'] == 'do_not_bid'
    assert result['deadlines'][0]['status'] == 'unknown'


def test_revoked_supplementary_deadline_and_merge_notes_are_not_exposed(ctx):
    db, space, (owner, sales, *_), signal, signals, revoked = ctx
    opp, public, _ = opportunity(ctx)
    private = signal(kind='procurement', notice_kind='invitation', body='PRIVATE_DEADLINE_DETAIL 日期待定')
    service.create_deadline(db, sales, UUID(opp['id']), DeadlineCreate(idempotency_key='private-date', notice_signal_id=private.signal_id, raw_text='日期待定', evidence=private))
    target = service.create_account(db, sales, AccountCreate(space_id=space, name='公开主体', idempotency_key='public-target'))
    source = service.create_account(db, owner, AccountCreate(space_id=space, name='受限主体', signal_ids=[private.signal_id], idempotency_key='private-source'))
    service.merge_account(db, owner, UUID(source['id']), AccountMerge(target_id=target['id'], expected_revision=1, reason='PRIVATE_MERGE_DETAIL', idempotency_key='private-merge'))
    revoked.add(private.signal_id)
    assert 'PRIVATE' not in json.dumps(service.procurement(db, sales, UUID(opp['id'])))
    assert 'PRIVATE' not in json.dumps(service.get_account(db, sales, UUID(target['id'])))
    assert service.get_account(db, sales, UUID(target['id']))['merges'] == []


GOLD = json.loads((Path(__file__).parents[2] / 'docs/r3/business-route-golden.synthetic.json').read_text())


@pytest.mark.parametrize('case', GOLD['cases'], ids=lambda c: c['id'])
def test_twenty_frozen_synthetic_route_cases(case):
    data = AssessmentCreate(expected_revision=1, idempotency_key=case['id'], problem=case['problem'], problem_type=case['type'], one_off=case.get('one_off', False), facts={k: {'value': v} for k, v in case['facts'].items()})
    result = service.diagnose(data)
    assert result['recommended_route'] == case['expected_route']
    assert result['priority']['lower'] == case['expected_lower']
    assert len(result['discovery_questions']) <= 3
    assert result['priority']['not_win_probability'] and not result['delivery_commitment']
