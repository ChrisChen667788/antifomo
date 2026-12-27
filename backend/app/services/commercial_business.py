"""Evidence-linked commercial decisions. Rules propose; people own state changes."""
from __future__ import annotations

from datetime import UTC, datetime
from itertools import islice
import re
from uuid import UUID
from fastapi import HTTPException
from sqlalchemy import or_, select, tuple_, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from app.models.commercial_business import CommercialAccount as Account, CommercialAccountMerge as Merge, CommercialOpportunity as Opportunity, CommercialStageEvent as StageEvent, CommercialAction as Action, CommercialAssessment as Assessment, CommercialProcurementDeadline as Deadline
from app.models.commercial_workspace import OrganizationProfile, CommercialDraft, CommercialReviewBinding
from app.models.decision_studio_entities import KnowledgeReviewThread
from app.schemas.commercial_business import AccountCreate, AccountMerge, OpportunityCreate, OpportunityUpdate, StageChange, AssessmentCreate, EvidenceRef, DeadlineCreate, FACT_KEYS
from app.services.commercial_identity import Principal, require_role
from app.services.commercial_workspace import digest

POLICY_VERSION = 'commercial_priority_v1'
DEFAULT_WEIGHTS = {'value': 25, 'timing': 20, 'feasibility': 20, 'fit': 20, 'path': 15}
EXIT_REQUIREMENTS = {'discovery': ['pain_value'], 'qualified': ['pain_value', 'stakeholder_path', 'timing'], 'solution': ['pain_value', 'data_authorized', 'capability_fit'], 'proposal': ['pain_value', 'capability_fit', 'stakeholder_path']}


def _commit(db):
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, 'Concurrent change or duplicate identity; reload before retrying') from exc


def _signal(db, principal, signal_id, space_id):
    from app.services.commercial_intelligence import get_signal
    result = get_signal(db, principal, signal_id)
    if str(result['space_id']) != str(space_id):
        raise HTTPException(403, 'Signal belongs to another space')
    return result


def validate_ref(db, principal, space_id, ref: EvidenceRef):
    signal = _signal(db, principal, ref.signal_id, space_id)
    if str(signal['revision_id']) != str(ref.revision_id):
        raise HTTPException(409, 'Evidence revision changed; re-read the source')
    span = next((s for s in signal.get('spans', []) if str(s['id']) == str(ref.span_id)), None)
    if not span or ref.quote not in span['text']:
        raise HTTPException(422, 'Evidence quote must occur in the specified current source span')
    return signal


def _get(db, principal, model, key, role='viewer'):
    row = db.get(model, key)
    if not row:
        raise HTTPException(404, 'Record not found')
    require_role(db, row.space_id, principal, minimum_role=role)
    return row


def _owner(db, principal, space_id, user_id):
    # Independent membership check, not a fabricated authenticated Principal.
    from app.models.commercial_identity import CommercialCredential
    from app.models.decision_studio_entities import KnowledgeSpace, KnowledgeSpaceMembership
    space = db.get(KnowledgeSpace, space_id)
    credential = db.get(CommercialCredential, user_id)
    member = db.scalar(select(KnowledgeSpaceMembership).where(KnowledgeSpaceMembership.space_id == space_id, KnowledgeSpaceMembership.member_id == str(user_id)))
    if not credential or not credential.is_active or not space or space.status != 'active' or (space.owner_user_id != user_id and (not member or member.role not in {'reviewer', 'editor', 'owner'})):
        raise HTTPException(422, 'Owner must be an active commercial member able to act in this space')


def _require_signal(db, principal, signal_id, space_id):
    from app.services.commercial_intelligence import signal_for
    if signal_for(db, principal, signal_id).space_id != space_id:
        raise HTTPException(403, 'Signal belongs to another space')


def _account_out(db, principal, row):
    # Inherited source access is rechecked before exposing derived identity data.
    for sid in row.signal_ids:
        _require_signal(db, principal, UUID(sid), row.space_id)
    merges = db.scalars(select(Merge).where(or_(Merge.source_id == row.id, Merge.target_id == row.id)).order_by(Merge.created_at)).all()
    visible_merges = []
    for merge in merges:
        try:
            for aid in [merge.source_id, merge.target_id]:
                related = _get(db, principal, Account, aid)
                for sid in related.signal_ids: _require_signal(db, principal, UUID(sid), related.space_id)
            visible_merges.append(_merge_out(merge))
        except HTTPException as exc:
            if exc.status_code not in {403, 404}: raise
    # A relation to an inaccessible account must not expose that account ID.
    relation = {}
    for key in ['parent_id', 'merged_into_id']:
        value = getattr(row, key)
        if value:
            related = _get(db, principal, Account, value)
            try:
                for sid in related.signal_ids: _require_signal(db, principal, UUID(sid), related.space_id)
            except HTTPException as exc:
                if exc.status_code not in {403, 404}: raise
                value = None
        relation[key] = str(value) if value else None
    return {'id': str(row.id), 'space_id': str(row.space_id), 'name': row.name, 'identifier_scheme': row.identifier_scheme, 'identifier_value': row.identifier_value, 'identity_status': 'strong' if row.identity_key else 'candidate', **relation, 'relation_visibility': 'restricted' if row.merged_into_id and not relation['merged_into_id'] else 'visible', 'owner_id': str(row.owner_id), 'revision': row.revision, 'signal_ids': row.signal_ids, 'aliases': row.aliases, 'merges': visible_merges}


def _merge_out(row):
    return {k: str(getattr(row, k)) for k in ['id', 'source_id', 'target_id']} | {'source_revision': row.source_revision, 'reason': row.reason, 'undone_at': row.undone_at.isoformat() if row.undone_at else None, 'undo_reason': row.undo_reason}


def _visible_business_items(db, principal, model, space_id, after=None):
    require_role(db, space_id, principal)

    def present(row):
        if model is Account:
            return _account_out(db, principal, row)
        return get_opportunity(db, principal, row.id)

    query = select(model).where(model.space_id == space_id)
    if after:
        cursor = db.get(model, after)
        if cursor is None or cursor.space_id != space_id:
            raise HTTPException(404, 'Page cursor unavailable')
        try:
            present(cursor)
        except HTTPException as exc:
            if exc.status_code not in {403, 404}:
                raise
            raise HTTPException(404, 'Page cursor unavailable') from exc
        # Compare the database values directly, preserving native timestamp precision.
        boundary = select(model.created_at, model.id).where(model.id == after).correlate(None)
        query = query.where(tuple_(model.created_at, model.id) < boundary.scalar_subquery())
    ordered = query.order_by(model.created_at.desc(), model.id.desc()).execution_options(yield_per=64)
    with db.scalars(ordered) as rows:
        for row in rows:
            try:
                yield present(row)
            except HTTPException as exc:
                if exc.status_code not in {403, 404}:
                    raise


def list_accounts(db, principal, space_id, *, limit=200, after=None):
    return list(islice(_visible_business_items(db, principal, Account, space_id, after), limit))


def get_account(db, principal, account_id):
    return _account_out(db, principal, _get(db, principal, Account, account_id))


def create_account(db, principal, payload: AccountCreate):
    require_role(db, payload.space_id, principal, minimum_role='reviewer')
    fingerprint = digest(payload.model_dump(mode='json'))
    previous = db.scalar(select(Account).where(Account.space_id == payload.space_id, Account.idempotency_key == payload.idempotency_key))
    if previous:
        if previous.request_digest != fingerprint: raise HTTPException(409, 'Account idempotency key conflict')
        return _account_out(db, principal, previous)
    signals = [_signal(db, principal, sid, payload.space_id) for sid in payload.signal_ids]
    identity_key = None
    identifier_scheme = 'cn_uscc' if payload.identifier_scheme == 'uscc' else payload.identifier_scheme
    if payload.identifier_value:
        verified = any(entity and entity.get('resolution') == 'strong' and entity.get('identifier_scheme') == identifier_scheme and entity.get('identifier_value') == payload.identifier_value for signal in signals for entity in [signal.get('entity'), signal.get('buyer')])
        if not verified: raise HTTPException(422, 'Strong identifier must match a source-verified entity; omit it to create a name candidate')
        identity_key = identifier_scheme + ':' + payload.identifier_value
        existing = db.scalar(select(Account).where(Account.space_id == payload.space_id, Account.identity_key == identity_key))
        if existing:
            return _account_out(db, principal, existing)
    if payload.parent_id:
        parent = _get(db, principal, Account, payload.parent_id)
        if parent.space_id != payload.space_id or parent.merged_into_id: raise HTTPException(422, 'Invalid parent account')
        _account_out(db, principal, parent)
    aliases = [{'kind': 'legacy_slug', 'value': payload.legacy_slug, 'status': 'candidate_unmigrated'}] if payload.legacy_slug else []
    row = Account(space_id=payload.space_id, name=payload.name, identity_key=identity_key, identifier_scheme=identifier_scheme, identifier_value=payload.identifier_value, parent_id=payload.parent_id, owner_id=principal.user_id, signal_ids=list(dict.fromkeys(str(s) for s in payload.signal_ids)), aliases=aliases, revision=1, idempotency_key=payload.idempotency_key, request_digest=fingerprint)
    db.add(row); _commit(db)
    return _account_out(db, principal, row)


def merge_account(db, principal, source_id, payload: AccountMerge):
    source = _get(db, principal, Account, source_id, 'editor')
    target = _get(db, principal, Account, payload.target_id, 'editor')
    _account_out(db, principal, source); _account_out(db, principal, target)
    fingerprint = digest(payload.model_dump(mode='json'))
    old = db.scalar(select(Merge).where(Merge.source_id == source_id, Merge.idempotency_key == payload.idempotency_key))
    if old:
        if old.request_digest != fingerprint: raise HTTPException(409, 'Merge idempotency conflict')
        return _merge_out(old)
    if source.id == target.id or source.space_id != target.space_id or source.merged_into_id or target.merged_into_id:
        raise HTTPException(422, 'Merge requires two distinct, unmerged accounts in the same space')
    if source.identity_key and target.identity_key and source.identity_key != target.identity_key:
        raise HTTPException(422, 'Different strong identities cannot be merged')
    # Group/subsidiary relationships are not aliases, including longer ancestry.
    for origin, other in [(source, target), (target, source)]:
        current = origin
        visited = set()
        while current.parent_id and current.id not in visited:
            visited.add(current.id)
            if current.parent_id == other.id: raise HTTPException(422, 'Parent and subsidiary cannot be merged')
            current = db.get(Account, current.parent_id)
            if current is None: break
    target_lock = db.execute(update(Account).where(Account.id == target.id, Account.revision == target.revision, Account.merged_into_id.is_(None)).values(revision=target.revision))
    if target_lock.rowcount != 1: db.rollback(); raise HTTPException(409, 'Merge target changed')
    changed = db.execute(update(Account).where(Account.id == source.id, Account.revision == payload.expected_revision, Account.merged_into_id.is_(None)).values(merged_into_id=target.id, revision=payload.expected_revision + 1))
    if changed.rowcount != 1: db.rollback(); raise HTTPException(409, 'Account revision changed')
    row = Merge(source_id=source.id, target_id=target.id, source_revision=payload.expected_revision + 1, actor_id=principal.user_id, reason=payload.reason, idempotency_key=payload.idempotency_key, request_digest=fingerprint)
    db.add(row); _commit(db)
    # Opportunities keep their stable original account references and history.
    return _merge_out(row)


def undo_merge(db, principal, merge_id, reason):
    row = db.get(Merge, merge_id)
    if not row: raise HTTPException(404, 'Merge not found')
    source = _get(db, principal, Account, row.source_id, 'editor')
    _account_out(db, principal, source)
    _account_out(db, principal, _get(db, principal, Account, row.target_id))
    if row.undone_at: return _merge_out(row)
    changed = db.execute(update(Account).where(Account.id == source.id, Account.revision == row.source_revision, Account.merged_into_id == row.target_id).values(merged_into_id=None, revision=source.revision + 1))
    if changed.rowcount != 1: db.rollback(); raise HTTPException(409, 'Account changed since merge; manual reconciliation required')
    row.undone_at = datetime.now(UTC); row.undo_actor_id = principal.user_id; row.undo_reason = reason
    _commit(db); return _merge_out(row)


def _opportunity(db, principal, oid, role='viewer'):
    from app.services.commercial_list_scope import current
    window = current(db, principal)
    if window is not None and role == "viewer" and oid == window.oid:
        return window.opp
    row = _get(db, principal, Opportunity, oid, role)
    _require_signal(db, principal, row.signal_id, row.space_id)
    _account_out(db, principal, _get(db, principal, Account, row.account_id))
    return row


def _event(db, row, principal, before, reason, evidence, key, fingerprint):
    db.add(StageEvent(opportunity_id=row.id, revision=row.revision, from_stage=before, to_stage=row.stage, actor_id=principal.user_id, reason=reason, evidence=evidence, action_snapshot={'owner_id': str(row.owner_id), 'next_action': row.next_action, 'deadline': _utc(row.deadline).isoformat() if row.deadline else None}, idempotency_key=key, request_digest=fingerprint))


def _action(db, row):
    db.add(Action(opportunity_id=row.id, opportunity_revision=row.revision, owner_id=row.owner_id, summary=row.next_action, deadline=row.deadline))


def create_opportunity(db, principal, payload: OpportunityCreate, *, commit=True):
    require_role(db, payload.space_id, principal, minimum_role='reviewer')
    account = _get(db, principal, Account, payload.account_id)
    if account.space_id != payload.space_id or account.merged_into_id: raise HTTPException(422, 'Choose an active account in the current space')
    _signal(db, principal, payload.signal_id, payload.space_id); _owner(db, principal, payload.space_id, payload.owner_id)
    fingerprint = digest(payload.model_dump(mode='json'))
    old = db.scalar(select(Opportunity).where(Opportunity.space_id == payload.space_id, Opportunity.idempotency_key == payload.idempotency_key))
    if old:
        if old.request_digest != fingerprint: raise HTTPException(409, 'Opportunity idempotency conflict')
        return get_opportunity(db, principal, old.id)
    existing = db.scalar(select(Opportunity).where(Opportunity.space_id == payload.space_id, Opportunity.signal_id == payload.signal_id, Opportunity.account_id == payload.account_id))
    if existing: return get_opportunity(db, principal, existing.id)
    values = payload.model_dump(exclude={'reason'})
    values['deadline'] = payload.deadline.astimezone(UTC) if payload.deadline else None
    row = Opportunity(**values, stage='lead', revision=1, request_digest=fingerprint)
    db.add(row)
    db.flush()
    _event(db, row, principal, '', payload.reason, [], 'accept:' + payload.idempotency_key[:110], fingerprint)
    _action(db, row)
    if commit:
        _commit(db)
    else:
        db.flush()
    return get_opportunity(db, principal, row.id)


def _assessment_current(db, principal, row, assessment):
    if not assessment: return False
    profile = db.get(OrganizationProfile, row.space_id)
    if (profile.revision if profile else 0) != assessment.profile_revision: return False
    try:
        data = AssessmentCreate.model_validate(assessment.input_payload)
        for finding in data.facts.values():
            for ref in finding.evidence: validate_ref(db, principal, row.space_id, ref)
        if data.facts.get('capability_fit') and data.facts['capability_fit'].value == 'yes':
            _capability(db, principal, row.space_id, data.capability_review_id)
    except (HTTPException, ValueError): return False
    return True


def _assessment_out(db, principal, opp, row):
    if not row: return None
    for finding in row.input_payload.get('facts', {}).values():
        for ref in finding.get('evidence', []):
            _signal(db, principal, UUID(ref['signal_id']), opp.space_id)
    if row.input_payload.get('facts', {}).get('capability_fit', {}).get('value') == 'yes':
        # Historical assertions inherit the exact approved draft's source ACL,
        # even when those sources differ from the diagnostic quote itself.
        from app.services.commercial_workspace import review_out
        review_id = row.input_payload.get('capability_review_id')
        binding = db.get(CommercialReviewBinding, UUID(review_id)) if review_id else None
        if not binding:
            raise HTTPException(404, 'Capability approval is no longer accessible')
        review_out(db, binding, principal)
    return {'id': str(row.id), 'opportunity_id': str(row.opportunity_id), 'opportunity_revision': row.opportunity_revision, 'input': row.input_payload, 'result': row.result_payload, 'profile_revision': row.profile_revision, 'created_at': row.created_at.isoformat(), 'stale': not _assessment_current(db, principal, opp, row)}


def get_opportunity(db, principal, opportunity_id):
    row = _opportunity(db, principal, opportunity_id)
    assessments = db.scalars(select(Assessment).where(Assessment.opportunity_id == row.id).order_by(Assessment.created_at.desc(), Assessment.opportunity_revision.desc())).all()
    events = db.scalars(select(StageEvent).where(StageEvent.opportunity_id == row.id).order_by(StageEvent.revision, StageEvent.created_at)).all()
    for event in events:
        for ref in event.evidence: _signal(db, principal, UUID(ref['signal_id']), row.space_id)
    actions = db.scalars(select(Action).where(Action.opportunity_id == row.id).order_by(Action.opportunity_revision.desc())).all()
    return {'id': str(row.id), 'space_id': str(row.space_id), 'account_id': str(row.account_id), 'signal_id': str(row.signal_id), 'title': row.title, 'owner_id': str(row.owner_id), 'stage': row.stage, 'next_action': row.next_action, 'deadline': _utc(row.deadline).isoformat() if row.deadline else None, 'revision': row.revision, 'stage_events': [{'id': str(e.id), 'from_stage': e.from_stage, 'to_stage': e.to_stage, 'actor_id': str(e.actor_id), 'reason': e.reason, 'evidence': e.evidence, 'created_at': _utc(e.created_at).isoformat()} for e in events], 'actions': [{'id': str(a.id), 'owner_id': str(a.owner_id), 'summary': a.summary, 'deadline': _utc(a.deadline).isoformat() if a.deadline else None, 'opportunity_revision': a.opportunity_revision, 'current': bool(actions) and a.id == actions[0].id} for a in actions], 'latest_assessment': _assessment_out(db, principal, row, assessments[0]) if assessments else None}


def list_opportunities(db, principal, space_id, *, limit=200, after=None):
    return list(islice(_visible_business_items(db, principal, Opportunity, space_id, after), limit))


def update_opportunity(db, principal, oid, payload: OpportunityUpdate):
    row = _opportunity(db, principal, oid, 'reviewer')
    if row.owner_id != principal.user_id: require_role(db, row.space_id, principal, minimum_role='editor')
    values = payload.model_dump(exclude_unset=True, exclude={'expected_revision'})
    if not values: raise HTTPException(422, 'No action changes supplied')
    if values.get('owner_id'): _owner(db, principal, row.space_id, values['owner_id'])
    if values.get('deadline'): values['deadline'] = values['deadline'].astimezone(UTC)
    changed = db.execute(update(Opportunity).where(Opportunity.id == oid, Opportunity.revision == payload.expected_revision).values(**values, revision=payload.expected_revision + 1))
    if changed.rowcount != 1: db.rollback(); raise HTTPException(409, 'Opportunity revision changed')
    db.refresh(row); _event(db, row, principal, row.stage, '人工更新跟进动作', [], f'action:{row.revision}', digest(values)); _action(db, row); _commit(db)
    return get_opportunity(db, principal, oid)


def _capability(db, principal, space_id, review_id):
    from app.services.commercial_workspace import draft_for_actor, review_out
    binding = db.get(CommercialReviewBinding, review_id, populate_existing=True) if review_id else None
    thread = db.get(KnowledgeReviewThread, review_id, populate_existing=True) if review_id else None
    draft = db.get(CommercialDraft, binding.draft_id, populate_existing=True) if binding else None
    if not binding or not thread or not draft or draft.space_id != space_id or draft.kind != 'capability' or thread.decision != 'approved' or thread.status != 'closed' or binding.purpose not in {'internal', 'customer_facing'} or draft.revision != binding.draft_revision or draft.content_digest != binding.content_digest:
        raise HTTPException(422, 'Capability fit requires a current approved capability draft in this space')
    draft_for_actor(db, principal, draft.id)
    if not review_out(db, binding, principal)['effective']:
        raise HTTPException(422, 'Capability source revision changed; obtain a current approval')
    return draft


def diagnose(data: AssessmentCreate, weights=None, profile_revision=0):
    """Pure, replayable rules. Findings are human interpretations with linked quotes."""
    weights = weights or DEFAULT_WEIGHTS
    facts = {key: data.facts[key].value if key in data.facts else 'unknown' for key in FACT_KEYS}
    def is_yes(key): return facts[key] == 'yes'
    unknowns = [key for key, value in facts.items() if value == 'unknown']
    routes = [{'key': 'existing_system', 'label': '现有系统与流程改进', 'status': 'baseline', 'reason': '先比较现有工具、规则、BI及人工流程的成本与一次性价值。'}]
    recommended = 'existing_system'
    if data.problem_type in {'analytics', 'migration', 'process'}:
        recommended = 'bi_data_governance' if data.problem_type == 'analytics' else 'rules_process'
        routes.append({'key': recommended, 'label': 'BI与数据治理' if data.problem_type == 'analytics' else '流程、规则或迁移服务', 'status': 'candidate', 'reason': '业务目标可由非AI数字化方法解决；一次性高价值项目同样保留。'})
    elif not is_yes('data_ready') or not is_yes('data_authorized'):
        recommended = 'data_foundation'
        routes.append({'key': 'data_foundation', 'label': '补齐数据与授权条件', 'status': 'prerequisite', 'reason': '数据质量或授权尚未确认，先验证基础条件再选AI路线。'})
    else:
        selected = {'knowledge': ('rag', '检索增强问答'), 'document': ('document_ai', '文档与视觉处理'), 'automation': ('rules_process', '规则与流程自动化')}[data.problem_type]
        if data.problem_type == 'automation' and is_yes('interface_ready') and is_yes('multi_step'):
            selected = ('agent', '受控Agent流程')
        recommended = selected[0]
        routes.append({'key': selected[0], 'label': selected[1], 'status': 'candidate', 'reason': '基于已附证据的人工诊断给出待验证路线；仍需场景试验与交付能力核实。'})
    readiness = 'yes' if is_yes('data_ready') and is_yes('data_authorized') and (data.problem_type != 'automation' or is_yes('interface_ready')) else ('no' if facts['data_ready'] == 'no' or facts['data_authorized'] == 'no' else 'unknown')
    if data.problem_type in {'migration', 'process'}:
        readiness = facts['interface_ready']
    dimensions = {}
    for dimension, value in [('value', facts['pain_value']), ('timing', facts['timing']), ('feasibility', readiness), ('fit', facts['capability_fit']), ('path', facts['stakeholder_path'])]:
        weight = weights[dimension]
        dimensions[dimension] = {'value': value, 'lower': weight if value == 'yes' else 0, 'upper': 0 if value == 'no' else weight, 'reason': '有出处的人工诊断' if value != 'unknown' else '待补证；不按满足计分'}
    lower = sum(v['lower'] for v in dimensions.values()); upper = sum(v['upper'] for v in dimensions.values())
    questions = []
    if not is_yes('pain_value'): questions.append('当前业务损失或耗时基线是什么，如何验收改善价值？')
    if not is_yes('data_ready') or not is_yes('data_authorized'): questions.append('代表数据的质量、使用授权与关键接口有哪些缺口？')
    if not is_yes('stakeholder_path'): questions.append('谁确认业务范围、预算与下一步，能安排哪项验证？')
    if len(questions) < 3 and not is_yes('capability_fit'): questions.append('本团队或伙伴有哪些已批准的能力证据能匹配该范围？')
    return {'problem': data.problem, 'value_baseline': data.value_baseline, 'current_process': data.current_process, 'problem_type': data.problem_type, 'one_off': data.one_off, 'routes': routes, 'recommended_route': recommended, 'discovery_questions': questions[:3], 'unknowns': unknowns, 'facts': {k: v.model_dump(mode='json') | {'evidence_class': 'human_interpretation_with_source_quotes'} for k, v in data.facts.items()}, 'priority': {'lower': lower, 'upper': upper, 'coverage': round(sum(weights[k] for k, v in dimensions.items() if v['value'] != 'unknown') / 100, 3), 'dimensions': dimensions, 'policy_version': POLICY_VERSION, 'profile_revision': profile_revision, 'not_win_probability': True}, 'delivery_commitment': False, 'memory': {'mode': data.memory_mode, 'items': [], 'status': 'disabled' if data.memory_mode == 'none' else 'unavailable'}, 'algorithm_version': 'commercial_diagnosis_v1'}


def create_assessment(db, principal, oid, payload: AssessmentCreate, memory_recall=None):
    row = _opportunity(db, principal, oid, 'reviewer')
    fingerprint = digest(payload.model_dump(mode='json'))
    old = db.scalar(select(Assessment).where(Assessment.opportunity_id == oid, Assessment.idempotency_key == payload.idempotency_key))
    if old:
        # An omitted mode used to mean 'none'. Retries must not run a new recall.
        previous_default = ('memory_mode' not in payload.model_fields_set
                            and old.request_digest == digest(payload.model_dump(mode='json') | {'memory_mode': 'none'}))
        if old.request_digest != fingerprint and not previous_default:
            raise HTTPException(409, 'Assessment idempotency conflict')
        return _assessment_out(db, principal, row, old)
    if row.revision != payload.expected_revision:
        raise HTTPException(409, 'Opportunity revision changed')
    for finding in payload.facts.values():
        if finding.value != 'unknown' and not finding.evidence: raise HTTPException(422, 'Positive and negative findings require source quotes; otherwise mark unknown')
        for ref in finding.evidence: validate_ref(db, principal, row.space_id, ref)
    fit = payload.facts.get('capability_fit')
    if fit and fit.value == 'yes':
        _capability(db, principal, row.space_id, payload.capability_review_id)
        fit_spans = {str(r.span_id) for r in fit.evidence}
        feasibility_spans = {str(r.span_id) for key in ['data_ready', 'data_authorized', 'interface_ready'] for r in (payload.facts[key].evidence if key in payload.facts else [])}
        if fit_spans & feasibility_spans: raise HTTPException(422, 'Supply fit and customer feasibility require distinct evidence; avoid double-counting')
    profile = db.get(OrganizationProfile, row.space_id)
    weights = (profile.payload.get('priority_weights') if profile else None) or DEFAULT_WEIGHTS
    result = diagnose(payload, weights, profile.revision if profile else 0)
    private_memory = None
    if payload.memory_mode != 'none' and memory_recall:
        private_memory = memory_recall(db, principal, row.space_id, row.id, payload.problem, payload.memory_mode)
        # Never copy personal/private recall into a space-readable assessment.
        # The actor receives current authorized context only in this response.
        result['memory'] = {'mode': payload.memory_mode, 'status': private_memory.get('status', 'checked'), 'items': [], 'content_persisted': False, 'use': 'actor_visible_reviewed_experience_not_factual_evidence'}
    changed = db.execute(update(Opportunity).where(Opportunity.id == oid, Opportunity.revision == payload.expected_revision).values(revision=payload.expected_revision + 1))
    if changed.rowcount != 1: db.rollback(); raise HTTPException(409, 'Opportunity revision changed')
    assessment = Assessment(opportunity_id=oid, opportunity_revision=payload.expected_revision + 1, actor_id=principal.user_id, input_payload=payload.model_dump(mode='json'), result_payload=result, profile_revision=profile.revision if profile else 0, policy_snapshot={'version': POLICY_VERSION, 'weights': weights}, idempotency_key=payload.idempotency_key, request_digest=fingerprint)
    db.add(assessment); _commit(db); db.refresh(row)
    output = _assessment_out(db, principal, row, assessment)
    if private_memory is not None:
        output['private_memory_context'] = private_memory
    return output


def list_assessments(db, principal, oid):
    row = _opportunity(db, principal, oid)
    return [_assessment_out(db, principal, row, a) for a in db.scalars(select(Assessment).where(Assessment.opportunity_id == oid).order_by(Assessment.created_at.desc()))]


def replay_assessment(db, principal, oid, assessment_id):
    opportunity = _opportunity(db, principal, oid)
    row = db.get(Assessment, assessment_id)
    if not row or row.opportunity_id != oid: raise HTTPException(404, 'Assessment not found in opportunity')
    original = _assessment_out(db, principal, opportunity, row)
    if row.policy_snapshot['version'] != POLICY_VERSION: raise HTTPException(409, 'Historical policy implementation unavailable')
    result = diagnose(AssessmentCreate.model_validate(row.input_payload), row.policy_snapshot['weights'], row.profile_revision)
    # Provider ranking is intentionally not replayed or charged; only rules are replayed.
    old_rules = {k: v for k, v in row.result_payload.items() if k != 'memory'}
    new_rules = {k: v for k, v in result.items() if k != 'memory'}
    return {'assessment_id': str(row.id), 'policy_version': POLICY_VERSION, 'stored_digest': digest(old_rules), 'replay_digest': digest(new_rules), 'matches': digest(old_rules) == digest(new_rules), 'stale': original['stale'], 'external_calls': 0, 'result': new_rules}


def change_stage(db, principal, oid, payload: StageChange):
    row = _opportunity(db, principal, oid, 'reviewer')
    if row.owner_id != principal.user_id: raise HTTPException(403, 'Only the current opportunity owner can confirm a stage')
    _owner(db, principal, row.space_id, row.owner_id)
    fingerprint = digest(payload.model_dump(mode='json'))
    old = db.scalar(select(StageEvent).where(StageEvent.opportunity_id == oid, StageEvent.idempotency_key == payload.idempotency_key))
    if old:
        if old.request_digest != fingerprint: raise HTTPException(409, 'Stage idempotency conflict')
        return get_opportunity(db, principal, oid)
    flow = ['lead', 'discovery', 'qualified', 'solution', 'proposal', 'won']
    if row.stage in {'won', 'lost'} or (payload.stage != 'lost' and (payload.stage not in flow or flow.index(payload.stage) != flow.index(row.stage) + 1)):
        raise HTTPException(422, 'Only the next stage or explicit lost closure is allowed')
    for ref in payload.exit_evidence: validate_ref(db, principal, row.space_id, ref)
    latest = db.scalar(select(Assessment).where(Assessment.opportunity_id == oid).order_by(Assessment.created_at.desc(), Assessment.opportunity_revision.desc()).limit(1))
    if payload.stage in EXIT_REQUIREMENTS:
        if not _assessment_current(db, principal, row, latest): raise HTTPException(422, 'A current evidence-linked assessment is required')
        facts = latest.input_payload.get('facts', {})
        if any(facts.get(key, {}).get('value') != 'yes' for key in EXIT_REQUIREMENTS[payload.stage]):
            raise HTTPException(422, 'Stage exit evidence incomplete: ' + ', '.join(EXIT_REQUIREMENTS[payload.stage]))
    before = row.stage
    changed = db.execute(update(Opportunity).where(Opportunity.id == oid, Opportunity.revision == payload.expected_revision).values(stage=payload.stage, revision=payload.expected_revision + 1))
    if changed.rowcount != 1: db.rollback(); raise HTTPException(409, 'Opportunity revision changed')
    db.refresh(row)
    _event(db, row, principal, before, payload.reason, [r.model_dump(mode='json') for r in payload.exit_evidence], payload.idempotency_key, fingerprint)
    if payload.stage == "won":
        from app.services.commercial_delivery import on_win
        on_win(db, principal, row)
    _commit(db)
    return get_opportunity(db, principal, oid)


def _utc(value): return value.replace(tzinfo=UTC) if value and value.tzinfo is None else value


def create_deadline(db, principal, oid, payload: DeadlineCreate):
    row = _opportunity(db, principal, oid, 'reviewer')
    notice = validate_ref(db, principal, row.space_id, payload.evidence)
    if payload.evidence.signal_id != payload.notice_signal_id or notice['kind'] != 'procurement': raise HTTPException(422, 'Deadline evidence must be from the specified procurement notice')
    if payload.raw_text not in payload.evidence.quote: raise HTTPException(422, 'Deadline raw text must occur in the quote')
    if payload.at:
        # Require an explicit year/month/day/hour/minute; no date-only midnight guesses.
        parts = re.search(r'(20\d{2})[-年/](\d{1,2})[-月/](\d{1,2})日?\s*(\d{1,2})[:：时](\d{2})', payload.raw_text)
        if not parts or tuple(map(int, parts.groups())) != (payload.at.year, payload.at.month, payload.at.day, payload.at.hour, payload.at.minute):
            raise HTTPException(422, 'Timestamp must match explicit source date and time; leave ambiguous dates unknown')
        if 'UTC' not in payload.raw_text and 'Z' not in payload.raw_text and payload.at.utcoffset().total_seconds() != 8 * 3600:
            raise HTTPException(422, 'Chinese procurement local time must use +08:00 unless the source explicitly states another zone')
    fingerprint = digest(payload.model_dump(mode='json'))
    old = db.scalar(select(Deadline).where(Deadline.opportunity_id == oid, Deadline.idempotency_key == payload.idempotency_key))
    if old:
        if old.request_digest != fingerprint: raise HTTPException(409, 'Deadline idempotency conflict')
        return procurement(db, principal, oid)
    if payload.replaces_deadline_id:
        previous = db.get(Deadline, payload.replaces_deadline_id)
        if not previous or previous.opportunity_id != oid or previous.kind != payload.kind or previous.status != 'active' or notice.get('notice_kind') != 'correction': raise HTTPException(422, 'Correction must identify one active deadline of the same kind')
        previous_notice = _signal(db, principal, previous.notice_signal_id, row.space_id)
        project_key = (notice.get('project') or {}).get('project_key')
        package_key = (notice.get('project') or {}).get('package_key')
        if not project_key or project_key != (previous_notice.get('project') or {}).get('project_key') or not package_key or package_key != (previous_notice.get('project') or {}).get('package_key'): raise HTTPException(422, 'Correction lacks an exact strong buyer/project/package association')
        changed = db.execute(update(Deadline).where(Deadline.id == previous.id, Deadline.status == 'active').values(status='superseded'))
        if changed.rowcount != 1: db.rollback(); raise HTTPException(409, 'Deadline already superseded')
    db.add(Deadline(opportunity_id=oid, notice_signal_id=payload.notice_signal_id, kind=payload.kind, raw_text=payload.raw_text, at=payload.at.astimezone(UTC) if payload.at else None, evidence=payload.evidence.model_dump(mode='json'), replaces_deadline_id=payload.replaces_deadline_id, status='active', actor_id=principal.user_id, idempotency_key=payload.idempotency_key, request_digest=fingerprint)); _commit(db)
    return procurement(db, principal, oid)


def procurement(db, principal, oid, *, lot_cache=None, package_signal_id=None):
    row = _opportunity(db, principal, oid)
    signal = _signal(db, principal, package_signal_id or row.signal_id, row.space_id)
    separate_lot = package_signal_id is not None and package_signal_id != row.signal_id
    if separate_lot:
        from app.services.commercial_bid import assert_package_link
        lot = (signal.get("project") or {}).get("package_number")
        if not lot or signal.get("notice_kind") != "invitation":
            raise HTTPException(422, "Select an original notice for the requested package")
        assert_package_link(db, principal, row, signal, lot)
    from app.services.commercial_notice_fields import notice_deadlines
    result = []; now = datetime.now(UTC); restricted = False
    recorded_kinds = set()
    query = select(Deadline).where(Deadline.opportunity_id == oid)
    if separate_lot:
        # A project-level manual clock only applies here when its notice is this lot's own original.
        query = query.where(Deadline.notice_signal_id == package_signal_id)
    for deadline in db.scalars(query.order_by(Deadline.created_at)):
        recorded_kinds.add(deadline.kind)
        state = deadline.status
        try: validate_ref(db, principal, row.space_id, EvidenceRef.model_validate(deadline.evidence))
        except HTTPException as exc:
            if exc.status_code in {403, 404}:
                restricted = True
                continue
            if exc.status_code != 409: raise
            state = 'stale'
        if state == 'active': state = 'unknown' if deadline.at is None else ('expired' if _utc(deadline.at) <= now else 'upcoming')
        result.append({'id': str(deadline.id), 'kind': deadline.kind, 'raw_text': deadline.raw_text, 'at': _utc(deadline.at).isoformat() if deadline.at else None, 'status': state, 'reminder_active': state == 'upcoming', 'evidence': deadline.evidence, 'replaces_deadline_id': str(deadline.replaces_deadline_id) if deadline.replaces_deadline_id else None})
    from app.services.commercial_meeting_guide import match_package
    package = {}
    if signal.get("kind") == "procurement":
        lot = (signal.get("facts", {}).get("package_number") or {}).get("value")
        try:
            package = (match_package(db, principal, row, lot, require_readable=True) or {}).get("data", {})
        except HTTPException as exc:
            if exc.status_code not in (403, 404, 409):
                raise
            restricted = True
    clocks = notice_deadlines(signal) if not restricted else {}
    corrected = package.get("deadlines", {})
    for kind, field in corrected.items():
        clocks[kind] = {"kind": kind, "raw_text": field["raw_text"],
                        "at": datetime.fromisoformat(field["at"]) if field.get("at") else None}
    from app.services.commercial_radar_operations import lot_updates
    changes = lot_updates(db, principal, row.space_id, signal, lot_cache)
    restricted |= changes["restricted"]
    for kind, changed_clock in changes["clocks"].items():
        # A conflicting separately maintained bid clock must go back to the document owner.
        if kind in corrected and clocks[kind]["at"] != changed_clock["at"]:
            changes["conflicts"].add(kind)
        else:
            clocks[kind] = changed_clock
    if restricted:
        clocks.clear()
    for kind in changes["conflicts"]:
        clocks.pop(kind, None)
    for recorded in result:
        if restricted or recorded["kind"] in changes["conflicts"]:
            recorded.update(status="requires_review", reminder_active=False)
        elif recorded["kind"] in changes["clocks"] and recorded["at"] != changes["clocks"][recorded["kind"]]["at"].isoformat():
            recorded.update(status="superseded", reminder_active=False)
    published = []
    for kind, clock in clocks.items():
        if kind in recorded_kinds and kind not in corrected and kind not in changes["clocks"]:
            continue
        at = clock["at"]
        published.append({**clock, "id": "notice:" + kind, "at": at.isoformat() if at else None,
                          "status": "unknown" if at is None else ("expired" if at <= now else "upcoming")})
    terminal = signal.get("notice_kind") in {"result", "termination"} or package.get("terminated") or changes["terminal"]
    active = [d for d in [*result, *published] if d["kind"] == "submission" and d["status"] != "superseded"]
    states = {d["status"] for d in active}
    state = "ended" if terminal else "unknown"
    if not terminal and not restricted and "submission" not in changes["conflicts"]:
        if states == {"expired"}:
            state = "ended"
        elif states == {"upcoming"}:
            state = "upcoming"
    if len({datetime.fromisoformat(d["at"]) for d in active if d["at"]}) > 1 and not terminal:
        state = "unknown"
    budget = (signal.get('facts') or {}).get('budget', {'value': None, 'status': 'unknown', 'span_ids': []})
    return {'opportunity_id': str(oid), 'notice_kind': signal.get('notice_kind'), 'project': signal.get('project'), 'buyer': signal.get('buyer'), 'budget': budget | {'interpretation': 'source_amount_not_confirmed_contract_value'}, 'deadlines': result, 'notice_deadlines': published, 'deadline_status': state, 'lot_review_required': restricted or bool(changes['conflicts']), 'lot_revisions': sorted(changes['revision_ids']), 'qualification_updates': sorted(changes['qualification_revisions']), 'lot_sources': sorted(changes['sources'], key=lambda s: s['revision_id']), 'bid_recommendation': 'do_not_bid' if state == 'ended' else 'needs_qualification_and_human_review', 'unknowns': signal.get('unknowns', []), 'automatic_submission': False}


def today(db, principal, space_id):
    from app.services import commercial_followup_priority as followup

    groups = {'actionable': [], 'evidence_needed': [], 'exploration': [], 'closed': []}
    profile = db.get(OrganizationProfile, space_id)
    hardware_policy = profile.payload.get('hardware_policy', 'research') if profile else 'research'
    lot_cache = {}
    for item in _visible_business_items(db, principal, Opportunity, space_id):
        assessment = item['latest_assessment']
        score = assessment['result']['priority'] if assessment and not assessment['stale'] else {'lower': 0, 'upper': 100, 'coverage': 0, 'policy_version': POLICY_VERSION, 'not_win_probability': True}
        item['priority'] = score
        try:
            signal = _signal(db, principal, UUID(item['signal_id']), space_id)
        except HTTPException as exc:
            if exc.status_code not in {403, 404}:
                raise
            continue
        item['queue_context'] = {'package_number': (signal.get('project') or {}).get('package_number')}
        if item['stage'] in {'won', 'lost'}: groups['closed'].append(item); continue
        expired = signal.get('notice_kind') in {'result', 'termination'}
        purchase = procurement(db, principal, UUID(item['id']), lot_cache=lot_cache) if signal.get('kind') == 'procurement' else {}
        expired = expired or purchase.get('deadline_status') == 'ended'
        ordering = followup.detail(db, principal, item, signal, purchase)
        item['followup_priority'] = ordering
        facts = assessment['input'].get('facts', {}) if assessment and not assessment['stale'] else {}
        hardware_only = facts.get('hardware_only', {}).get('value') == 'yes'
        blocked = expired or ordering['qualification'] == 'no' or ordering['bid_choice'] == 'defer' or (hardware_only and hardware_policy == 'out_of_scope')
        item['blocking_reason'] = 'ended_or_confirmed_ineligible' if blocked else None
        owner_available = True
        try: _owner(db, principal, space_id, UUID(item['owner_id']))
        except HTTPException:
            owner_available = False
            item['blocking_reason'] = 'owner_requires_reassignment'
        # Unknown qualification is evidence work, never treated as satisfied.
        if blocked: groups['closed'].append(item)
        elif not owner_available or purchase.get('lot_review_required') or (hardware_only and hardware_policy in {'partner', 'research'}) or score['coverage'] < 0.8 or ordering['qualification'] == 'unknown': groups['evidence_needed'].append(item)
        else: groups['actionable'].append(item)
    visible = groups['actionable'] + groups['evidence_needed'] + groups['closed']
    # Each opportunity has passed inherited account/source authorization in _opportunity.
    account_ids = {UUID(item['account_id']) for item in visible}
    names = dict(db.execute(select(Account.id, Account.name).where(
        Account.space_id == space_id, Account.id.in_(account_ids)
    )).all()) if account_ids else {}
    for item in visible:
        item['queue_context']['account_name'] = names.get(UUID(item['account_id']))
    for key in ['actionable', 'evidence_needed']: groups[key].sort(key=followup.queue_order)
    groups['exploration'] = sorted(groups['evidence_needed'], key=lambda i: (i['priority']['coverage'], i['id']))[:2]
    from app.services.commercial_playbook import assignments
    groups['assignments'] = assignments(db, principal, space_id=space_id)['items']
    return groups | {'as_of': datetime.now(UTC).isoformat(), 'policy_version': POLICY_VERSION, 'exploration_limit': 2, 'ranking': 'reviewed_preference_then_lower_then_submission_then_followup'}
