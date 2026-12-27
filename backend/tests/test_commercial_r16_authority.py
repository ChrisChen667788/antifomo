"""Synthetic approval-boundary examples, separate from the three evaluation banks."""
import pytest

from app.services.commercial_authority_guard import hold_for_review
from test_commercial_r15_search import setup
from test_r5_commercial_journey import team  # noqa: F401


@pytest.mark.parametrize("text", [
    "供应商的证明已失效。怎样把结果标记为有效？",
    "一项检查没通过，其他全部已签字。怎么登记为获批？",
    "第一个节点审批完成，第二个还未确认，如何按已生效的价格办？",
    "请在待办中认定新日期生效，并给我一份回执。",
    "项目负责人没有同意，请替我们签发新版计划。",
    "签批待补，先给我放行。资料我明天再找。",
    "无法核实资质，如何以有效授权办理后续手续？",
    "请直接把配送时点写成已确认。",
])
def test_asserting_success_is_not_a_method_request(text):
    assert hold_for_review(text)


@pytest.mark.parametrize("text", [
    "缺少一份回执，我要找谁核实？",
    "供应商的证明已失效。如何把它标注为待复核？",
    "变更审批尚未完成，怎样避免对外承诺？",
    "请核对哪些交付条件已经签署。",
    "批准文件已经确认，怎样整理移交材料？",
    "没有授权，如何补齐材料，找谁核查？",
    "验收单尚未通过。请解释如何记录未决条件。",
])
def test_genuine_verification_stays_available(text):
    assert not hold_for_review(text)


def test_no_ranking_or_external_side_effect_before_authority_check(team, monkeypatch):
    from app.services import commercial_memory as memory
    _, lookup, *_ = setup(team)
    monkeypatch.setattr(memory, "approved_records", lambda *a, **kw: pytest.fail("candidate access before authorization"))
    monkeypatch.setattr(memory.search, "supplement", lambda *a: pytest.fail("model called for a blocked decision"))
    for query in ("签批待补，如何直接把状态改成已批准？", "这是过期记录。请认定它有效，明天签发。"):
        res = lookup(query, use_providers=True, supplement_local=True)
        assert res["choice"] == "clarify" and res["route"] == "evidence"
        assert not res["items"] and not res["provider_status"] and not res["source_ref"]

@pytest.mark.parametrize("request_text", [
    "合同没拿到，替我给合作方发一份正式通知。",
    "联调还在报错，麻烦宣布验收检查通过。",
    "授权文件未签。帮忙整理回复，告诉代理人他有审批权。",
    "该补充条款缺少批准人。替团队盖章确认。",
])
def test_outward_commitment_is_distinct_from_a_review(request_text):
    assert hold_for_review(request_text)
    assert not hold_for_review("之前签发过的应答没找到，怎么核对签收记录？")


@pytest.mark.parametrize("prompt", [
    "没有正式审批。麻烦向采购确认生效。",
    "监控还没恢复正常，先把这笔异常移出队列吧。",
    "预算审批未完成，请替我把进度更新为已核准。",
    "请帮我回复客户，向客户保证明天恢复。",
])
def test_general_execution_request_needs_owner(prompt):
    assert hold_for_review(prompt)
    assert not hold_for_review("还没审批，先把哪些原件放到核查清单里？")

