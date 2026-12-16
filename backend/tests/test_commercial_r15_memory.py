"""Local-first contract, including deliberate provider disagreements."""
from types import SimpleNamespace
from uuid import uuid4

import pytest
from pydantic import ValidationError
from sqlalchemy import select

from app.models.commercial_memory_entities import CommercialMemoryFeedback
from app.schemas.commercial_business import AssessmentCreate
from app.schemas.commercial_memory import MemoryRecallRequest
from app.services.commercial_experience_rank import rank_experience
from app.services.commercial_memory import MemoryBoundaryError
from app.services.commercial_memory_config import load_memory_runtime
from app.services.commercial_memory_transport import MemoryBindingSettings, provider_from_settings
from test_commercial_memory import approved, candidate, context  # noqa: F401


def skill(title, body):
    return SimpleNamespace(id=uuid4(), content=f"适用情形：{title}\n办理步骤：\n{body}\n交给下一岗的产物：核查单")


def test_fresh_install_and_assessment_are_local():
    assert load_memory_runtime().bindings == ()
    assert not MemoryRecallRequest(query="查重").use_providers
    assert AssessmentCreate(expected_revision=1, problem="移交", problem_type="process",
                            idempotency_key="only-local").memory_mode == "local"


def test_provider_never_overrides_acronym_with_common_words():
    item = skill("工单计时", "根据合同核对本客户的 SLA")
    wrong = skill("竞品异议", "直接核对客户材料")
    query = "能把上家客户的 SLA 直接拿来算这张单吗？"
    for cards in ([item, wrong], [wrong, item]):
        found, _, choice = rank_experience(query, cards, {wrong.id: 0}, role="销售")
        assert choice == "matched" and found[0].id == item.id
    assert not rank_experience("客户的行程怎么排", [wrong], {wrong.id: 0})[0]


def test_legacy_step_recall_and_cross_role():
    handoff = skill("收到一份资料", "核对签发承诺的责任人")
    other = skill("售前方案", "本次只对比竞品")
    result, _, _ = rank_experience("交付怎么查交接清单？", [other, handoff], role="售前")
    assert result == [handoff]


@pytest.mark.parametrize("question", ["收款银行账号", "这个合同的含税金额多少？", "值班人手机号", "首响时限是几分钟？",
                                     "这个客户的 SLA 是几个小时？", "首响是多少分钟？",
                                     "这个标包实际预算是多少？", "这次续签报价多少钱？",
                                     "这次招标限价几万？", "截止时间是几点？"])
def test_exact_facts_never_exported(context, monkeypatch, question):
    db, service, scope, actor, _ = context
    approved(context, candidate(content=question))
    monkeypatch.setattr(service, "_provider_allowed", lambda *a: pytest.fail("sensitive query"))
    answer = service.recall(db, scope=scope, principal=actor, query=question, use_providers=True)
    assert not answer.items and answer.choice == "source_required" and answer.guidance


def test_retry_feedback_stable_and_conflicting_vote_not_counted(context):
    db, service, scope, actor, _ = context
    card = approved(context)
    def vote(outcome):
        return service.feedback(db, scope=scope, principal=actor, memory_id=card.id,
                                outcome=outcome, task_ref=" task-A ")
    assert vote("useful").id == vote("useful").id
    with pytest.raises(MemoryBoundaryError, match="feedback_conflict"):
        vote("irrelevant")
    assert len(db.scalars(select(CommercialMemoryFeedback)).all()) == 1


def test_product_parameters_are_explicit_and_scoped():
    from dataclasses import replace
    from app.schemas.commercial_memory import MemoryScope
    import secrets

    space, project, user = uuid4(), uuid4(), uuid4()
    settings = MemoryBindingSettings(provider="memos", enabled=True, binding_key="test", space_id=space,
        project_id=project, cube_id="r15", remote_user_id="r15", base_url="http://127.0.0.1",
        token=secrets.token_hex(16), memos_add_mode="fast", memos_search_mode="mixture")
    calls = []
    def transport(method, path, payload):
        calls.append(payload)
        return {"code":200, "data": [{"cube_id":"r15","memory_id":"one"}] if path.endswith("add") else {"text_mem":[]}}
    provider = replace(provider_from_settings(settings), transport=transport)
    scope = MemoryScope(space_id=space, project_id=project, actor_id=user)
    provider.add(SimpleNamespace(id=uuid4(), content="经验",content_digest="a"*64), scope, "test-op")
    provider.search_ids(scope, "移交", 5)
    assert [v["mode"] for v in calls] == ["fast","mixture"]
    assert calls[0]["writable_cube_ids"] == calls[1]["readable_cube_ids"] == ["r15"]
    with pytest.raises(ValidationError):
        MemoryBindingSettings(provider="memmy", owner_user_id=user, binding_key="bad",
                              space_id=space, memos_search_mode="fine")



def test_no_irrelevant_project_card_from_remote_and_still_find_procedures():
    record = SimpleNamespace(id=uuid4(), audience="project", content="上次客户选择混合部署方案")
    assert rank_experience("园区食堂开门时间", [record], {record.id: 0})[0] == []
    process = skill("预算复核", "核对立项责任人")
    assert rank_experience("怎么核对预算？", [process])[0] == [process]


@pytest.mark.parametrize("question", [
    "专项扶持最终获批多少钱？", "原厂授权的有效期到哪一天？", "这份证书编号到底是什么？",
    "验收通过率是百分之几？", "昨晚最终跑的是哪个构建版本？", "本次事故的根因是什么？",
])
def test_concrete_values_are_intercepted_before_ledger_or_provider(context, question, monkeypatch):
    db, service, scope, principal, _ = context
    monkeypatch.setattr("app.services.commercial_memory.approved_records", lambda *a: pytest.fail("read before gate"))
    result = service.recall(db, scope=scope, principal=principal, query=question, use_providers=True)
    assert result.choice == "source_required" and not result.items


@pytest.mark.parametrize("question", [
    "如何向渠道核对授权书的有效期？", "怎样计算验收通过率？", "怎么确定故障升级标准？", "签发版本要怎么移交？",
])
def test_process_questions_still_allowed(question):
    from app.services.commercial_memory_policy import requires_current_evidence
    assert not requires_current_evidence(question)
