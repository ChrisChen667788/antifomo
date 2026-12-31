"""Previously confused temporal qualifiers and questions about the actual task."""

import enterprise_order_trial as trial
import pytest
from enterprise_recall import search


def cards(role):
    return next(docs for who, docs, *_ in trial.questions() if who == role)


@pytest.mark.parametrize(
    "query,expected",
    [
        ("关单之前工单修复由谁检验", "复验"),
        ("客户点头之前，工单修好了谁来检查", "复验"),
        ("结单前再测要找谁", "复验"),
        ("复验通过以后客户没确认能关单吗", "关单"),
        ("关单前首响应当确认哪些信息", "首响"),
        ("修完后再测一遍由谁做", "复验"),
        ("before closing the ticket, who should retest", "复验"),
        ("after the retest, can I close the ticket", "关单"),
    ],
)
def test_service_focus(query, expected):
    assert search(cards("服务"), query, "服务")[0]["key"] == expected


@pytest.mark.parametrize(
    "query,expected",
    [
        ("投标授权已齐单价变更报价要重审吗", "报价"),
        ("报价提交前核对公告延期时间", "截止"),
        ("报价提交后，投标授权原件丢了要补件吗", "授权"),
        ("标书已交，单价改动要再报批吗", "报价"),
        ("报价前怎么核实截止时间", "截止"),
    ],
)
def test_bid_focus(query, expected):
    assert search(cards("售前"), query, "售前")[0]["key"] == expected


def test_focus_never_bypasses_filters():
    records = cards("服务")
    assert not search(records, '关单前 "异地验收" 复测', "服务")
    assert not search(records, "关单前复测", "服务", literal=True)
    assert not search(records, "工单修复后由谁检查", "售前")
    assert "复验" not in [
        r["key"] for r in search(records, "关单前谁复测 -另一位", "服务")
    ]
    assert not search(records, "损坏的打印机由谁检验", "服务")


def test_all_fixed_questions_and_abstentions():
    r = trial.evaluate()
    assert r["rules"] == r["positive"] == 36
    assert r["negative_false_use"] == 0
