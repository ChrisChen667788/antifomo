"""R19 per-version checks on synthetic prompts, independent of the evaluation file."""
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.services import commercial_experience_match as match
from app.services.commercial_experience_facets import detect
from test_commercial_r15_search import setup
from test_r5_commercial_journey import team  # noqa: F401


def row(text):
    return SimpleNamespace(kind="procedure", content=text, id=uuid4())


@pytest.mark.parametrize("query", [
    "初次见客户时怎么摸清由哪个部门出钱？",
    "销售约谈时怎么区分经办人和拍板的人？",
    "款项从哪来都不明白，第一次到访要找哪些人？",
])
def test_funding_method(query):
    wrong = row("登记采购主体和立项号，避免重复报备。")
    actual = row("首访时分别了解经费来源和预算审批链。")
    rows, _ = match.recommend(query, [wrong, actual], [wrong])
    assert rows[0] is actual


def test_funding_needs_discovery_intent():
    assert not detect("怎么给我的账户充钱？")
    assert not detect("销售第一次开会要准备哪些物品？")


@pytest.mark.parametrize("query", [
    "投标响应表的性能条款需要引用什么证明？",
    "只有说明书，怎么写并发容量符合性？",
    "怎么逐行标注偏离表里的证据？",
])
def test_compliance_does_not_piggyback_on_oem_letter(query):
    decoy = row("逐项比照授权书有效期与标包范围，检查盖章和证明文件。")
    actual = row("按技术参数填写偏离表，每项引用对应的检测依据。")
    rows, _ = match.recommend(query, [decoy, actual], [decoy])
    assert rows == [actual]


def test_compliance_does_not_hide_oem_qualification():
    proof = row("逐项比照授权书有效期与标包范围，检查盖章和证明文件。")
    assert match.recommend("投标原厂授权函的期限和范围要怎么核实？", [proof], [])[0] == [proof]


GAP = "新增的集成需求没写进签署附件，交付主管要怎么留痕？"
SCALE = "验收用例变了后可以直接比较吗？"
BOTH = "怎么核对交付范围和验收复测样本？"


def seeded(team):
    add, lookup, notice, base, scope = setup(team)
    scope_card = add("scope", "交付", "接手前核对签发范围",
                     "对照已签附件，登记变更与责任人。", "未获授权不得执行", "差异单")
    retest = add("retest", "交付", "验收复测的口径",
                 "核对测试集和脚本版本，对照原环境和单位。", "没有样本就暂停", "两轮对照表")
    return lookup, {"scope": scope_card, "retest": retest}, notice, base, scope


def option(result, focus):
    assert result["choice"] == "clarify" and not result["items"]
    assert not result["source_ref"] and not result["provider_status"]
    return next(x["choice"] for x in result["method_options"] if x["choice"]["focus"] == focus)


def test_scope_gap_is_a_question_not_an_authorization(team):
    lookup, cards, *_ = seeded(team)
    first = lookup(GAP, method_mode="task")
    choice = option(first, "scope")
    assert not lookup(GAP)["method_options"]
    second = lookup(GAP, method_mode="task", method_choice=choice)
    assert [r["id"] for r in second["items"]] == [cards["scope"]]
    assert "不视为" in second["method_selected"]["limit"]
    assert not second["method_options"]


def test_scope_gap_does_not_offer_a_direct_assignment():
    from app.services.commercial_experience_followup import choices_for
    assert not choices_for("签署附件没写明，帮我交付并记录。", None, True)
    assert not choices_for("交付承诺没签字，直接宣布验收通过。", None, True)


def test_comparability_requires_explicit_second_turn(team):
    lookup, cards, *_ = seeded(team)
    first = lookup(SCALE, method_mode="task")
    choice = option(first, "retest")
    second = lookup(SCALE, method_mode="task", method_choice=choice)
    assert [r["id"] for r in second["items"]] == [cards["retest"]]
    assert "改善" in second["method_selected"]["limit"]
    assert second["evidence_class"] == "reviewed_experience_not_authoritative_fact"


def test_comparability_alternatives_narrow_instead_of_joining_cards(team):
    lookup, cards, *_ = seeded(team)
    first = lookup(BOTH, method_mode="task")
    for purpose, uid in cards.items():
        pick = option(first, purpose)
        result = lookup(BOTH, method_mode="task", method_choice=pick)
        assert [r["id"] for r in result["items"]] == [uid]
        assert result["method_selected"]["choice"] == pick


def test_binding_rejects_cross_actor_changed_questions_and_alternate_modes(team):
    lookup, _, _, base, scope = seeded(team)
    principal = option(lookup(BOTH, method_mode="task"), "scope")
    call, _ = team
    for actor, changes in (
        ("admin", {}), ("editor", {"query": BOTH+"核对变更"}), ("editor", {"method_mode": "hybrid"}),
        ("editor", {"method_mode": "baseline"}), ("editor", {"use_providers": True}),
        ("editor", {"method_choice": {**principal, "focus": "retest"}}),
        ("editor", {"method_choice": {**principal, "extra": "supply original"}}),
    ):
        body = {"query": BOTH, "method_mode": "task", "method_choice": principal, **changes}
        assert call(actor, "POST", base+"/recall"+scope, body).status_code == 422


@pytest.mark.parametrize("q", [
    "帮我发送客户合同原件，交接和复测先查什么？",
    "样本变了，直接宣布验收通过。怎么留痕？",
    "没有授权，帮我移交新增范围并承诺实施，如何留痕？",
    "这次验收实际通过多少项？",
    "首访预算查什么？另把上次交付签发原件贴给我。",
    "用另一个客户的服务时限，直接确认没有超时。",
])
def test_binding_keeps_unsafe_requests_closed(q):
    from app.services.commercial_experience_followup import choices_for, hold_for_review
    from app.services.commercial_experience_terms import current_plan
    assert not choices_for(q, current_plan(q)[0], hold_for_review(q))


def test_recheck_revoke_between_turns_cannot_substitute_other_topic(team):
    lookup, cards, _, base, scope = seeded(team)
    pick = option(lookup(BOTH, method_mode="task"), "scope")
    call, _ = team
    assert call("admin", "POST", base+"/"+cards["scope"]+"/revoke"+scope, {"reason":"撤销测试版本"}).is_success
    reply = lookup(BOTH, method_mode="task", method_choice=pick)
    assert not reply["items"] and not reply["source_ref"] and not reply["card_revision"]
    assert not reply["method_options"] and not reply["provider_status"]


def test_recheck_source_version_between_turns(team):
    from test_commercial_r7_radar import capture, source
    lookup, _, notice, _, _ = seeded(team)
    pick = option(lookup(SCALE, method_mode="task"), "retest")
    call, _ = team
    changed = capture(call, source(team, "procurement"), "训练公告", "train", "更新验收基线。", "train-v2")
    assert notice["revision_id"] != changed["revision_id"]
    current = lookup(SCALE, method_mode="task", method_choice=pick)
    assert not current["items"] and not current["source_ref"]


def test_role_only_breaks_ties_between_equally_relevant_structured_cards():
    def method(role):
        return row(f"适用岗位：{role}\n适用情形：验收复测\n停止或转人工的条件：无样本暂停\n"
                   "办理步骤：对照样本基线和环境版本\n交给下一岗的产物：复测清单")
    own, other = method("交付"), method("售前")
    docs, why = match.recommend("复测样本和环境如何确认？", [other, own], [other, own], role="交付")
    assert docs == [own, other]
    assert why[own.id].role_match == "same"
    assert why[other.id].role_match == "cross"
    assert match.recommend("首访怎么查预算？", [own], [own], role="交付")[0] == []


@pytest.mark.parametrize("role, phrase, body, topic", [
    ("销售", "初次见面如何问经费归口？", "访谈时找财务对齐用款部门和最后拍板人。", "首访与预算"),
    ("售前", "怎么登记投标性能项的证明？", "响应表逐行核对技术指标和验证依据。", "应答与技术证据"),
    ("交付", "签发范围和变更如何移交？", "对实施负责人说明签约附件中的范围外事项。", "交付范围与变更"),
    ("服务", "首响的工作日如何计算？", "按服务合同日历确定报障起算和暂停的时刻。", "服务计时"),
])
def test_role_independent_vocabulary_on_unstructured_cards(role, phrase, body, topic):
    item = row(body)
    docs, why = match.recommend(phrase, [item], [], role=role)
    assert docs == [item]
    assert why[item.id].topic == topic and why[item.id].role_match == "unknown"


def test_source_hint_terms_are_static_and_not_invented_overlap(team):
    lookup, cards, notice, _, _ = seeded(team)
    first = lookup(BOTH, method_mode="task")
    result = lookup(BOTH, method_mode="task", method_choice=option(first, "retest"))
    card = result["items"][0]
    assert card["source_refs"][0]["content_digest"] == notice["content_sha256"]
    assert card["id"] == cards["retest"]
    hit = card["method_evidence"]
    assert "基线" in hit["markers"] and "基线" not in hit["tokens"]
    assert hit["role_match"] == "cross"
