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


@pytest.mark.parametrize(
    "text,target,actual",
    [
        ("合同约定每周巡检4次，连续3周累计完成11次。总量和约定相符吗？", 12, 11),
        (
            "甲标段应交40台，甲标段签收32台，乙标段签收8台。甲标段签收总量是否一致？",
            40,
            32,
        ),
        ("合同总价4000元，本期应收一半，已到账2000元。和本期应收一致吗？", 2000, 2000),
        ("订单按每件25元，共20件，另计运费60元。已到账560元，实收是否一致？", 560, 560),
        (
            "两家分店各约了6次检修，分店做完12次，总部另做了2次。分店的服务量一致吗？",
            12,
            12,
        ),
        ("月末总账有60件，东仓实盘40件，西仓实盘20件。合计账实相符吗？", 60, 60),
    ],
)
def test_dimensions_bound_before_adding(text, target, actual):
    answer = compare(text)
    assert answer and (answer.target, answer.actual) == (target, actual), answer


@pytest.mark.parametrize(
    "text",
    [
        "总账结存80台，北仓实点50台，南仓上月实点30台。本月合计账实相符吗？",
        "本批应发80件，东区先发50件，东西区联合发了30件，没留分区明细。东区发货对得上吗？",
        "合同要求验收合格100台，通过验收100台，第二批还有4台签收，验收结果没反馈。验收量相同吗？",
    ],
)
def test_no_blind_addition_of_uncertain_counts(text):
    assert compare(text).status == "ambiguous"


@pytest.mark.parametrize(
    "text,target,actual",
    [
        (
            "周初账存70件，购入的三箱每箱8件已入库，领用20件。期末盘点74件，和库存相符吗？",
            74,
            74,
        ),
        (
            "维修班计划办结70单，白班完成38单，夜班完成34单，其中2单重复。实际去重后和计划一致吗？",
            70,
            70,
        ),
        (
            "本期保养计划要求完成10次，共收到14次，其中4次由客户撤销，其他全部完成。与计划是否一致？",
            10,
            10,
        ),
        (
            "合同要求本周发运40台，打包完40台，仓库已经发出三批，每批12台。实际发货量是否够了？",
            40,
            36,
        ),
    ],
)
def test_independent_lots_cancellations_and_packets(text, target, actual):
    result = compare(text)
    assert result and (result.target, result.actual) == (target, actual), result


@pytest.mark.parametrize(
    "text",
    [
        "第一组完成巡检30次，第二组做完10次，任务要求40次。两组有重叠，没核实重叠数。实际巡检达标吗？",
        "客户应收款3万元，到账3万元，后来签的变更单缺了写金额的那页。和最终应收一致吗？",
        "本月账面库存20件，北仓实盘20件，南仓没有清点。总数相符吗？",
    ],
)
def test_never_assume_no_overlap_or_an_empty_bin(text):
    assert compare(text).status == "ambiguous"


@pytest.mark.parametrize(
    "intent", ["付款预约", "预约转账", "转账截图", "汇款回执", "付款申请", "付款回单"]
)
def test_payment_intent_is_not_bank_evidence(intent):
    prompt = f"应收2000元，客户发来{intent}2000元，银行还没核实。收齐了吗？"
    outcome = search({"_generation": 20}, prompt, "销售")
    assert outcome["comparison"]["status"] == "ambiguous"
    assert "银行" in outcome["guidance"]["question"]
    assert "stable" not in outcome["routes"]
    paid = compare(prompt.replace("银行还没核实", "银行确认到账1500元"))
    assert (paid.target, paid.actual) == (2000, 1500)


def test_unallocated_quantity_never_proves_a_site_target():
    result = compare(
        "约定本月巡检30次，东区和西区合计完成30次，没按各区拆分。东区实际巡检量符合约定吗？"
    )
    assert result.issue == "allocation"


def test_a_second_receipt_pending_verification_cannot_be_counted_as_zero():
    pending = "租金应收9000元，流水确认到账4000元，另一笔银行还在查是否到账。"
    assert compare(pending + "收入对得上吗？").issue == "bank"
    resolved = compare(pending + "银行确认到账5000元。收入对得上吗？")
    assert resolved.status == "equal"


def test_weekend_scope_filter_rejects_undated_work():
    base = "约好周末做完20单清洗，周六完成12单，周日完成7单，"
    q = "只看周末，完成数对得上吗？"
    value = compare(base + "周一补做了1单。" + q)
    assert (value.target, value.actual) == (20, 19)
    assert compare(base + "又完成1单。" + q).status == "ambiguous"


@pytest.mark.parametrize(
    "sequence", list(permutations(("派工31单", "24单已完成", "7单还没处理")))
)
def test_assigned_and_pending_are_not_completions(sequence):
    value = compare(
        "上门维修承诺办结31单，" + "，".join(sequence) + "。实际办结数和承诺相同吗？"
    )
    assert (value.stage, value.target, value.actual) == ("service", 31, 24)


@pytest.mark.parametrize(
    "notes",
    [
        "系统派单40单",
        "系统派单40单，已完成36单，其他4单是否完成还未确认",
        "系统派单40单，已完成40单，其中32单客服完成，8单售后完成",
    ],
)
def test_no_completion_evidence_or_unresolved_grouping(notes):
    value = compare("维修承诺完成40单，" + notes + "。实际完成量与承诺一致吗？")
    assert value.status == "ambiguous" and value.actual is None


def test_completion_subset_of_dispatch():
    value = compare(
        "维修承诺完成40单，系统派单42单，其中32单已办结，10单待办。实际完成量与承诺一致吗？"
    )
    assert (value.stage, value.target, value.actual) == ("service", 40, 32)


def test_reporting_gap_is_not_a_valid_team_count():
    result = compare(
        "承诺完成12单商户维修，商户和居民合计完成29单，报表未拆分。只看商户，实际维修数量与承诺相同吗？"
    )
    assert result.status == "ambiguous" and result.issue == "allocation"


@pytest.mark.parametrize("parts", ["东区16单，西区15单", "西区15单，东区16单"])
def test_partition_can_change_order_without_changing_owner(parts):
    value = compare(
        "东区维修计划完成17单，全市完成31单，其中"
        + parts
        + "。东区实际完成量和计划相符吗？"
    )
    assert (value.stage, value.target, value.actual) == ("service", 17, 16)


@pytest.mark.parametrize(
    "parts",
    [
        "东区16单，西区9单",
        "西区15单，北区16单",
        "东区16单，东区15单",
        "东区16单，乙组15单",
    ],
)
def test_never_replace_an_unresolved_share_with_total(parts):
    value = compare(
        "东区维修计划完成17单，全市完成31单，其中"
        + parts
        + "。东区实际完成量和计划相符吗？"
    )
    assert value.status == "ambiguous" and value.actual is None
