"""Metamorphic and safety checks. No access to the sealed prompts."""

import json
from itertools import permutations

import pytest
from enterprise_business_events import project_events
from enterprise_finder import search
from enterprise_reconciliation import compare

STEPS = {
    "发货": ("shipped", 31),
    "送达": ("delivered", 29),
    "签收": ("signed", 25),
    "验收通过": ("accepted", 20),
}


@pytest.mark.parametrize("sequence", list(permutations(STEPS)))
def test_distinct_observations_do_not_depend_on_sentence_order(sequence):
    facts = "，".join(f"{s}{STEPS[s][1]}台" for s in sequence)
    for name, (stage, amount) in STEPS.items():
        text = f"订单要求交付31台。{facts}。仅按{name}的数量看，对得上吗？"
        answer = compare(text)
        assert (answer.stage, answer.target, answer.actual) == (stage, 31, amount)
        assert answer.status == ("equal" if amount == 31 else "different")


@pytest.mark.parametrize(
    "first,asked", [(a, b) for a in STEPS for b in STEPS if a != b]
)
def test_matching_figure_at_a_different_checkpoint_is_not_proof(first, asked):
    query = f"订单要求交付21台，{first}21台。{asked}数量与合同是否一致？"
    result = search({"_generation": 20}, query, "交付")
    assert result["comparison"]["status"] == "ambiguous"
    assert result["guidance"]["question"]
    assert "stable" not in result["routes"]
    assert "21台" not in json.dumps(result, ensure_ascii=False)


@pytest.mark.parametrize(
    "text,expected,actual",
    [
        (
            "合同应收10万元，申请减免2万元，财务已明确否决，已收8万元，收齐了吗？",
            100000,
            80000,
        ),
        (
            "合同应收10万元，申请减免2万元，财务已批准，已收8万元，收齐了吗？",
            80000,
            80000,
        ),
        ("订单要交10件，已签收10件，验收还没开始。签收数量够吗？", 10, 10),
        ("订单要交10件，签收10件，另2件还在路上，签收量和合同一样吗？", 10, 10),
        (
            "订单要求验收通过100台，验收100台，其中3台不合格。通过验收数量是否达标？",
            100,
            97,
        ),
        ("计划维保15次，预约15次，已完成12次。齐了吗？", 15, 12),
        ("本周要回访20次，实际完成20次，下一周接着做3次，本周相符吗？", 20, 20),
        (
            "A项目应收25万元，已收15万元。B项目收了10万元。A项目收齐了吗？",
            250000,
            150000,
        ),
        ("合同要求发货10台，已发10台，客户退回2台。发货量相符吗？", 10, 10),
        ("盘点有60台，期初结存40台，入库30台，领走9台。库存对得上吗？", 60, 61),
        ("应收2.5万元，分两期各到账12000元，尚差多少？", 25000, 24000),
    ],
)
def test_net_position(text, expected, actual):
    answer = compare(text)
    assert (answer.target, answer.actual) == (expected, actual), answer


@pytest.mark.parametrize(
    "text",
    [
        "合同应收10万元，申请减免2万元，尚未获批，已收8万元，收齐了吗？",
        "合同应收10万元，客户希望减免2万元，已收8万元，收齐了吗？",
        "合同要交10台电脑，客户签收10台打印机。交货数量一致吗？",
        "A项目约定交付10台，B项目签收10台，对得上吗？",
        "应收50元，银行已到账60元，客户称退款10元但还未核实。收齐了吗？",
        "订单要求签收10件，已送达10件。达标吗？",
        "合同约定交货10台。发出10台，签收9台。交付数量够吗？",
        "订单要交10件，发了10件，其中2件未送达。送达数量够吗？",
        "计划巡检6次，实做6次。主管刚提出要增加2次，审批中。符合新计划吗？",
    ],
)
def test_incomplete_or_incompatible_evidence_cannot_generate_a_conclusion(text):
    answer = compare(text)
    assert answer and answer.issue and answer.status == "ambiguous"
    assert answer.summary()["clarify"]
    assert not (answer.actual or answer.target)


def test_provenance_is_local_and_report_query_not_evidence():
    query = "甲项目订单应交11台，已签收10台。签收和订单一致吗？"
    projection = project_events(query)
    assert [(e.part, e.subject, e.side) for e in projection.events] == [
        (1, "甲项目", "baseline"),
        (2, "甲项目", "evidence"),
    ]
    public = search({"_generation": 20}, query, "销售")
    assert "甲项目" not in json.dumps(public, ensure_ascii=False)
    assert "签收" in public["comparison"]["basis"]
    assert not project_events("报表的示例是订单10台签收10台，签收字段是什么意思？")
