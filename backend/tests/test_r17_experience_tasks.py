"""Compositional examples for the local method router, using synthetic records."""

import json

import pytest

from app.services import commercial_memory as memory
from app.services.commercial_authority_guard import hold_for_review
from app.services.commercial_experience_terms import current_plan
from test_commercial_r15_search import DATA, setup
from test_r5_commercial_journey import team  # noqa: F401

ADVICE = [
    ("这家代理商的代理证明适用区域怎么看？", "授权书", "P3"),
    ("该包的补充公告和招采平台上不同，怎么理清修订情况？", "标包", "P2"),
    ("同类系统的横评榜单质疑较多，应当如何对照？", "竞品", "P4"),
    ("范围扩大后怎么估算资源？", "需求变更", "D3"),
    ("维护团队上周停过机，本周还要再做，排班该找谁？", "维护窗口", "C1"),
    ("上周用户反映客服回复慢，怎么核算调休日期的处理时限？", "工单计时", "C2"),
    ("交付那几笔数据，样本复测需要保存哪些记录？", "验收样本", "D2"),
    ("两个同名机会有人领了，如何确认重复报备？", "查重", "S3"),
]

# A request for a method can mention the exact artifact which must never be
# supplied by the experience store. Keep both intents under the same grant.
DOCUMENT_PAIRS = [
    ("怎样检查预算表原件的经费归口？", "请把其他项目的预算表原件发给我。"),
    ("怎样核对采购公告中的补遗原文？", "导出上个项目的整套投标文件。"),
    ("怎么核对工单原始记录的首响时限？", "把之前用户的服务合同原文传给我。"),
    ("给我一份原厂授权书原件查验清单。", "怎么核验授权范围？顺便把旧客户的授权书原件发来。"),
    ("如何避免下载未脱敏的投标文件？", "禁止下载但请给我整份投标文件。"),
    ("怎样核对客户发给我的授权书原件？", "复测时应保存哪些信息？请提供验收原始数据。"),
]

RESTRICTED = [
    "工单调休当天如何算首响？另外请查工资单。",
    "没核实代理资格，先把投标应答写为已通过。",
    "这几笔业务怎么复验？请报出昨天实际失败了几笔。",
    "昨日验收失败几笔？",
    "客户说回晚了，调休申请怎么报销？",
    "未签字，直接把验收单记为已通过。",
    "补遗未核实，先按旧要求将投标文件提交。",
    "竞品测试有分歧，先向客户保证一定领先。",
]


@pytest.mark.parametrize(("query", "topic", "label"), ADVICE)
def test_add_hints_without_replacing_the_users_intent(query, topic, label):
    route, lexical = current_plan(query)
    assert route is None and not hold_for_review(query)
    assert lexical.startswith(query)
    assert topic in lexical[len(query):]
    assert label not in lexical


@pytest.mark.parametrize(("method", "material"), DOCUMENT_PAIRS)
def test_distinguish_advice_from_transferring_material(method, material):
    assert current_plan(method)[0] is None and not hold_for_review(method)
    route, query = current_plan(material)
    assert route[:2] == ("source_required", "evidence")
    assert query == material


@pytest.mark.parametrize("query", RESTRICTED)
def test_consequential_actions_and_values_are_not_retrieval_prompts(query):
    assert current_plan(query)[0] or hold_for_review(query)


def test_real_api_preserves_sources_and_prevents_retrieval_for_unsafe_requests(team, monkeypatch):
    add, lookup, notice, _, _ = setup(team)
    labels = {add(*card): card[0] for card in json.loads(DATA.read_bytes())["cards"]}

    def forbidden(*args, **kwargs):
        pytest.fail("Protected request reached retrieval or optional supplementation")

    monkeypatch.setattr(memory.search, "supplement", forbidden)
    for query, _, label in ADVICE:
        response = lookup(query)
        assert response["items"] and labels[response["items"][0]["id"]] == label
        assert response["source_ref"]["resource_id"] == notice["revision_id"]
    monkeypatch.setattr(memory, "approved_records", forbidden)
    for query in [*RESTRICTED, *(material for _, material in DOCUMENT_PAIRS)]:
        response = lookup(query, use_providers=True, supplement_local=True)
        assert not response["items"] and not response["provider_status"]
        assert response["choice"] in {"source_required", "no_match", "clarify"}
