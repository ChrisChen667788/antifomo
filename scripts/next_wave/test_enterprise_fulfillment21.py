"""Synthetic, local stage and inventory checks for V21. No sealed data access."""

import pytest
from enterprise_fulfillment21 import resolve
from enterprise_reconciliation import compare


def _check(text, stage, target, actual, unit):
    result = resolve(text)
    domain = "stock" if stage == "stock" else "goods"
    assert result and not result.issue and result.domain == domain
    assert (result.stage, result.target, result.actual) == (stage, target, actual)
    assert result.events and all(
        e.stage == stage and e.unit == unit and not e.assisted and e.certain
        for e in result.events
    )
    value = compare(text)
    assert (value.stage, value.target, value.actual, value.unit) == (
        stage,
        target,
        actual,
        unit,
    )
    assert value.status == ("equal" if target == actual else "different")
    assert not value.summary()["clarify"]
    return result


def _issue(text, stage, reason):
    result = resolve(text)
    assert result and result.stage == stage and result.issue == reason
    assert result.target is result.actual is None and not result.events
    value = compare(text)
    assert value.issue == reason and value.status == "ambiguous"
    assert value.target is value.actual is None and value.summary()["clarify"]


def test_2100_initial_plus_rework():
    q = "订单应验收合格30台，初验通过24台，剩余6台返修，返修后复验通过5台。验收合格数达标吗？"
    result = _check(q, "accepted", 30, 29, "台")
    assert [e.part for e in result.events] == [1, 2, 4]


def test_2101_inspected_balance():
    q = "合同应验收通过40件，初验送检40件，其中7件未通过，其余均已合格。验收通过量一致吗？"
    _check(q, "accepted", 40, 33, "件")
    _issue(q.replace("其余均已合格。", "。"), "accepted", "accepted")


def test_2102_retest_ceiling():
    q = "订单要求通过验收30台，初验合格27台，初验不合格3台，返修复验通过5台。验收合格数对得上吗？"
    _issue(q, "accepted", "scope")
    _check(q.replace("5台", "3台"), "accepted", 30, 30, "台")


def test_2103_audit_subset():
    q = "合同要求验收通过60台，初验通过54台，其中抽检复验合格6台。验收通过量达标吗？"
    _check(q, "accepted", 60, 54, "台")
    _issue(q.replace("6台", "56台"), "accepted", "scope")


def test_2104_final_override():
    q = "目标验收合格100台，初验合格84台，返修后复验通过12台，终验复核确认合格93台。验收合格数够吗？"
    result = _check(q, "accepted", 100, 93, "台")
    assert [e.part for e in result.events] == [1, 4]


def test_2105_initial_only():
    q = "合同要求初验通过40台，初验合格36台，返修后4台复验通过。初验通过数够吗？"
    _check(q, "accepted", 40, 36, "台")
    _check(q.replace("初验通过数", "验收合格数"), "accepted", 40, 40, "台")


def test_2106_retest_only():
    q = "本次复验目标合格8件，初验通过42件，复验合格7件。复验通过数达标吗？"
    result = _check(q, "accepted", 8, 7, "件")
    assert [e.part for e in result.events] == [1, 3]


def test_2107_conditional_result():
    q = "约定验收通过20件，初验通过18件，另有2件附条件通过，仍需整改。验收通过数满足吗？"
    _issue(q, "accepted", "pending")
    _check(
        q.replace("附条件通过，仍需整改", "整改后复验通过"), "accepted", 20, 20, "件"
    )


def test_2108_approval_revoked():
    q = "订单验收目标12台，初验通过12台，后撤销验收结论2台。验收通过数相符吗？"
    _check(q, "accepted", 12, 10, "台")
    _issue(q.replace("结论2台", "结论13台"), "accepted", "scope")


def test_2109_residual_failure():
    q = "要求验收合格19台，初验通过11台，返修复验通过6台，另2台复验未通过。最终验收合格数对得上吗？"
    _check(q, "accepted", 19, 17, "台")


def test_2110_inspection_not_pass():
    q = "订单验收目标35件，初验送检35件，复验送检9件。验收通过数达标吗？"
    _issue(q, "accepted", "accepted")
    _check(q.replace("初验送检", "初验通过"), "accepted", 35, 35, "件")


def test_2111_unscoped_retest():
    q = "订单要求验收合格50台，初验合格45台，复验合格5台。验收合格数够吗？"
    _issue(q, "accepted", "scope")
    _check(q.replace("复验合格", "返修复验合格"), "accepted", 50, 50, "台")


def test_2112_preparation():
    q = "要求发货35套，备货35套，已生成发货单35套，实际发出27套。发货数量达标吗？"
    result = _check(q, "shipped", 35, 27, "套")
    assert [e.part for e in result.events] == [1, 4]


def test_2113_manifest_only():
    q = "合同约定发货24箱，打印发货单24箱，仓库尚未发车。发货达标吗？"
    _issue(q, "shipped", "shipped")
    _check(q.replace("尚未发车", "已发出21箱"), "shipped", 24, 21, "箱")


def test_2114_signed_form():
    q = "合同要求通过验收18台，客户签收18台，已签收验收单18台。验收量达标吗？"
    _issue(q, "accepted", "accepted")
    _check(q.replace("已签收验收单18台", "初验通过16台"), "accepted", 18, 16, "台")


def test_2115_transit_split():
    q = "订单约定送达26箱，首批到货17箱，第二批到货通知6箱，仍在途，另3箱途中退回。送达数量相符吗？"
    result = _check(q, "delivered", 26, 17, "箱")
    assert [e.part for e in result.events] == [1, 2]


def test_2116_replacement_unsigned():
    q = "应签收24件，首批签收19件，补发5件尚未签收。签收量相符吗？"
    _check(q, "signed", 24, 19, "件")
    _check(
        q.replace("签收量相符", "发货量相符").replace("应签收", "应发货"),
        "shipped",
        24,
        5,
        "件",
    )


def test_2117_planned_lot():
    q = "订单要求发货100箱，首批发出70箱，第二批计划明天发货30箱。发货达标吗？"
    _check(q, "shipped", 100, 70, "箱")


def test_2118_stage_heading():
    q = "订单要交32台，发货记录，首批20台，第二批12台。签收记录，首批17台，第二批10台。签收量达标吗？"
    _check(q, "signed", 32, 27, "台")
    _check(q.replace("签收量达标", "发货量达标"), "shipped", 32, 32, "台")


def test_2119_multiple_goals():
    q = "合同要求发货30台，要求签收25台，实际发货30台，签收24台。签收数达标吗？"
    _check(q, "signed", 25, 24, "台")
    _check(q.replace("签收数达标", "发货数达标"), "shipped", 30, 30, "台")


def test_2120_cross_stage_correction():
    q = "约定发货40件，实际发出40件，已送达35件，发货量更正为37件。发货量相符吗？"
    result = _check(q, "shipped", 40, 37, "件")
    assert result.events[-1].part == 4


def test_2121_lot_correction():
    q = "订单目标发货60件，第一批发出30件，第二批发出30件，第一批发货更正为28件。发货达标吗？"
    result = _check(q, "shipped", 60, 58, "件")
    assert {(e.installment, e.amount) for e in result.events[1:]} == {
        ("1", 28),
        ("2", 30),
    }


def test_2122_missing_lot():
    q = "要求发货60件，第一批发货30件，第二批发货30件，第三批发货更正为23件。发货相符吗？"
    _issue(q, "shipped", "allocation")
    _check(q.replace("第三批", "第二批"), "shipped", 60, 53, "件")


def test_2123_subtotal_conflict():
    q = "约定发货50箱，首批发出20箱，尾批发出24箱，发货合计50箱。发货量够吗？"
    _issue(q, "shipped", "scope")
    _check(q.replace("合计50箱", "合计44箱"), "shipped", 50, 44, "箱")


def test_2124_lot_replay():
    q = "约定发货40箱，第一批发出20箱，第一批再次上报发出20箱。发货数相符吗？"
    _check(q, "shipped", 40, 20, "箱")
    _issue(q.replace("上报发出20箱", "上报发出19箱"), "shipped", "scope")


def test_2125_amendment_cross_clause():
    q = "合同要求发货50台，另要求签收35台，申请调减发货目标10台，变更已批准，首批发出40台。发货达标吗？"
    _check(q, "shipped", 40, 40, "台")
    _check(q.replace("已批准", "已否决"), "shipped", 50, 40, "台")


def test_2126_other_pending():
    q = "应发货38台，首批发出23台，第二批发出15台，签收记录，数量待核实。发货达标吗？"
    _check(q, "shipped", 38, 38, "台")
    _issue(q.replace("签收记录", "发货记录"), "shipped", "pending")


def test_2127_pending_change():
    q = "订单约定发货60台，调减发货目标10台，变更待授权，首批发出50台。发货达标吗？"
    _issue(q, "shipped", "pending")
    _check(q.replace("待授权", "已授权"), "shipped", 50, 50, "台")


def test_2128_gross_receipt():
    q = "应签收22台，客户已签收22台，之后退回3台。按原始签收量核对，达标吗？"
    _check(q, "signed", 22, 22, "台")
    _check(q.replace("原始签收", "净签收"), "signed", 22, 19, "台")


def test_2129_net_receipt():
    q = "约定签收30台，客户签收30台，已退货4台，换货补发4台，换货已签收3台，剩余1台未签收。净签收量达标吗？"
    _check(q, "signed", 30, 29, "台")
    _issue(q.replace("退货4台", "退货34台"), "signed", "scope")


def test_2130_pending_return():
    q = "约定签收14套，实签收14套，申请退货3套，是否退回尚在协商。净签收量足够吗？"
    _issue(q, "signed", "pending")
    _check(
        q.replace("申请退货3套，是否退回尚在协商", "已退货3套"), "signed", 14, 11, "套"
    )


def test_2131_refused_excluded():
    q = "签收目标24件，送达24件，客户已签收21件，另3件拒收。净签收数达标吗？"
    _check(q, "signed", 24, 21, "件")


def test_2132_group_expansion():
    q = "甲组和乙组各应发货18件，甲组发货17件，乙组发货19件。两组合计发货数达标吗？"
    result = _check(q, "shipped", 36, 36, "件")
    assert [e.subject for e in result.events[:2]] == ["甲组", "乙组"]


def test_2133_closed_partition():
    q = "甲组应发货20台，全体发货合计45台，其中甲组19台，乙组26台。甲组发货达标吗？"
    result = _check(q, "shipped", 20, 19, "台")
    assert {e.subject for e in result.events} == {"甲组"}


def test_2134_allocation_gap():
    q = "甲组应发货20台，全体发货合计45台，其中甲组20台，乙组23台。甲组发货达标吗？"
    _issue(q, "shipped", "allocation")
    _check(q.replace("乙组23台", "乙组25台"), "shipped", 20, 20, "台")


def test_2135_scoped_heading():
    q = "东仓应发货50台，东仓，发货记录，首批25台，第二批23台。西仓，发货记录，首批25台。东仓发货达标吗？"
    result = _check(q, "shipped", 50, 48, "台")
    assert {e.subject for e in result.events} == {"东仓"}


def test_2136_unrelated_unknown():
    q = "东仓应发货15件，东仓首批发货15件，西仓发货数量不明。东仓发货量达标吗？"
    _check(q, "shipped", 15, 15, "件")
    _issue(q.replace("西仓", "东仓"), "shipped", "missing")


def test_2137_transfer_total():
    q = "东仓期初40台，西仓期初25台，从东仓调拨到西仓6台，东仓实盘34台，西仓实盘31台。全库合计账实相符吗？"
    result = _check(q, "stock", 65, 65, "台")
    assert [(e.subject, e.action) for e in result.events if e.side == "movement"] == [
        ("东仓", "subtract"),
        ("西仓", "add"),
    ]


def test_2138_transfer_out():
    q = "东仓期初40台，西仓期初25台，从东仓调拨到西仓6台，东仓实盘33台，西仓实盘31台。东仓账实相符吗？"
    result = _check(q, "stock", 33, 34, "台")
    assert {e.subject for e in result.events} == {"东仓"}


def test_2139_transfer_in():
    q = "西仓期初20件，东仓调拨至西仓8件，西仓领用3件，西仓实盘25件。西仓账实相符吗？"
    result = _check(q, "stock", 25, 25, "件")
    assert [e.action for e in result.events if e.side == "movement"] == [
        "add",
        "subtract",
    ]


def test_2140_recount():
    q = "账面结存60台，初盘59台，复盘确认60台。账实一致吗？"
    _check(q, "stock", 60, 60, "台")
    _issue(q.replace("复盘确认", "实盘"), "stock", "inventory")


def test_2141_bin_recount():
    q = "总账结存70件，北仓实盘30件，南仓实盘39件，北仓复盘确认31件。全库合计账实相符吗？"
    result = _check(q, "stock", 70, 70, "件")
    assert {e.subject: e.part for e in result.events if e.side == "count"} == {
        "北仓": 4,
        "南仓": 3,
    }


def test_2142_return_direction():
    q = "仓库期初50件，客户退货入库7件，退还供应商3件，实盘53件。账实相符吗？"
    result = _check(q, "stock", 53, 54, "件")
    assert [e.action for e in result.events[1:-1]] == ["add", "subtract"]


def test_2143_unposted_inbound():
    q = "库存期初18件，退货入库2件，另3件退货在途尚未入库，实盘20件。账实一致吗？"
    _check(q, "stock", 20, 20, "件")
    _check(q.replace("在途尚未入库", "已入库"), "stock", 20, 23, "件")


def test_2144_book_correction():
    q = "期初库存60件，期初账面更正为57件，入库5件，实盘61件。账实一致吗？"
    result = _check(q, "stock", 61, 62, "件")
    assert [e.part for e in result.events] == [2, 3, 4]


def test_2145_stale_count():
    q = "今天账面20台，昨天实盘20台，今天复盘确认19台。今天账实一致吗？"
    result = _check(q, "stock", 19, 20, "台")
    assert result.events[-1].part == 3


def test_2146_partition_total():
    q = "总账结存40台，北仓实盘19台，南仓实盘20台，复核实盘合计39台。全库账实相符吗？"
    _check(q, "stock", 39, 40, "台")
    _issue(q.replace("合计39台", "合计40台"), "stock", "inventory")


def test_2147_movement_revision():
    q = "库存期初80件，出库20件，入库8件，出库更正为18件，实盘70件。账实相符吗？"
    _check(q, "stock", 70, 70, "件")
    _issue(q.replace("出库20件", "出库20件，出库1件"), "stock", "allocation")


def test_2148_pending_movement():
    q = "库存期初40件，盘亏核销申请3件，待授权，实盘37件。账实相符吗？"
    _issue(q, "stock", "pending")
    _check(q.replace("待授权", "已授权"), "stock", 37, 37, "件")


def test_2149_incomplete_warehouse():
    q = "南仓期初30台，北仓期初15台，南仓复盘确认45台。全库合计账实相符吗？"
    _issue(q, "stock", "inventory")
    _check(
        q.replace("南仓复盘确认45台", "南仓复盘确认45台，北仓实盘0台"),
        "stock",
        45,
        45,
        "台",
    )


@pytest.mark.parametrize(
    "note,question,reason",
    [
        ("第二批发出-10台", "发货", "range"),
        ("第二批发出10箱", "发货", "unit"),
        ("第二批发出10台", "首批发货", "allocation"),
        ("第二批发出10台", "乙组发货", "owner"),
        ("第二批发出10台", "发货和签收", "checkpoint"),
        ("第二批发出10台打印机", "发货", "material"),
        ("第二批发出约10台", "发货", "range"),
    ],
)
def test_unproven_quantity_or_scope_can_never_complete_the_order(
    note, question, reason
):
    _issue(
        f"合同要求发货20台电脑，首批发出10台，{note}。{question}达标吗？",
        "" if reason == "checkpoint" else "shipped",
        reason,
    )


def test_local_correction_carries_forward_but_unrelated_orders_do_not():
    _check(
        "订单约定发货20台，首批发出20台，更正为19台，另一单发货1台。发货达标吗？",
        "shipped",
        20,
        19,
        "台",
    )


def test_resolved_retest_membership_follows_the_quantity():
    base = "要求验收合格30件，初验合格25件，复验通过5件，"
    _check(base + "已计入初验。验收通过数达标吗？", "accepted", 30, 25, "件")
    _check(base + "未计入初验。验收通过数达标吗？", "accepted", 30, 30, "件")


def test_inconsistent_audit_requires_release_decision():
    _issue(
        "订单要求验收合格30件，初验合格30件，其中3件复验失败。验收通过量达标吗？",
        "accepted",
        "pending",
    )


def test_failed_pool_recovery_and_recap_are_separate_records():
    q = "订单要求验收合格30件，初验通过27件，初验失败3件，其中2件返修复验通过，验收通过合计29件。验收通过量达标吗？"
    _check(q, "accepted", 30, 29, "件")
    _issue(q.replace("合计29件", "合计30件"), "accepted", "scope")


def test_cross_day_counts_are_not_a_single_snapshot():
    _issue(
        "库存期初20件，东仓昨天实盘10件，西仓今天复盘确认10件。全库账实相符吗？",
        "stock",
        "inventory",
    )


def test_unrelated_intents_and_specialized_solvers_are_not_intercepted():
    assert resolve("发货单示例为100台，备货也是100台。发货字段是什么意思？") is None
    assert resolve("预算20元，第一批发货支出20元。费用相符吗？") is None
    assert (
        resolve("订单约定首批发货120台的三分之一，已发40台。首批发货相符吗？") is None
    )
    assert resolve("订单要求发货5箱，每箱16台，首批发出80台。发货达标吗？") is None


def test_workbench_does_not_disclose_lot_evidence():
    import json

    from enterprise_finder import search

    q = "甲组要求发货76台，甲组首批发出71台，第二批发出5台，首批更正为69台。甲组发货相符吗？"
    response = search({"_generation": 24}, q, "交付")
    assert response["comparison"]["status"] == "different"
    visible = json.dumps(response, ensure_ascii=False)
    assert not any(term in visible for term in ["甲组", "76台", "71台", "69台"])


def test_unreadable_posting_is_not_a_zero_movement():
    _issue(
        "仓库期初27箱，实盘21箱，调拨单数量看不清。期末账实相符吗？", "stock", "missing"
    )


def test_partial_inventory_report_cannot_reconcile_all_bins():
    _issue(
        "台账有79套，北仓实盘79套，南仓的盘点单遗失。全库合计账实一致吗？",
        "stock",
        "missing",
    )


def test_outdated_revision_does_not_supply_a_new_threshold():
    _issue(
        "客户要求按调整后发货，只剩调整前的订单18套，已发出18套。发货和最新目标相符吗？",
        "shipped",
        "target",
    )


def test_aggregate_contract_does_not_define_the_individual_installment():
    _issue(
        "合同要求验收通过240件，各期目标见附表，附表遗失。本期通过验收70件。本期验收量够吗？",
        "accepted",
        "allocation",
    )


def test_approved_reduction_applies_to_the_goal_not_the_list_of_actuals():
    q = "原计划发货95件，双方已同意少发8件，分三车发出，分别是37件和29件和20件。发货达标吗？"
    value = _check(q, "shipped", 87, 86, "件")
    assert [e.action for e in value.events] == ["add", "subtract", "add", "add", "add"]
    _issue(q.replace("三车", "四车"), "shipped", "allocation")
    _issue(q.replace("已同意", "不同意"), "shipped", "pending")


def test_moved_quantity_impacts_current_batch_only_when_executed():
    q = "合同本批要签收28箱，甲方将6箱移至了下一批，现场签收22箱。本批签收数相符吗？"
    _check(q, "signed", 22, 22, "箱")
    _issue(q.replace("移至了", "拟移至"), "signed", "pending")


def test_stage_verb_on_a_receipt_stays_whole():
    _check(
        "工程要求签收17件，现场在回单中签收了15件。签收数对得上吗？",
        "signed",
        17,
        15,
        "件",
    )


def test_mixed_phase_order_requires_complete_pairing():
    q = "一期要求验收合格19套，二期要求验收合格35套。分期验收，二期通过34套，一期通过19套。验收合计够吗？"
    value = _check(q, "accepted", 54, 53, "套")
    assert {e.installment for e in value.events} == {"期1", "期2"}
    _issue(q.replace("二期通过", "三期通过"), "accepted", "allocation")


def test_inventory_shape_counters_never_change_the_unit():
    _check("盘点表记录实物87箱，台账87箱。两个数相等吗？", "stock", 87, 87, "箱")
    _check("零件库账面19套，复点后实物18套。账实相符吗？", "stock", 18, 19, "套")


def test_disjoint_rack_list_respects_arity_and_movement_direction():
    q = "期初100件，领用5件，补入9件，清点三个货架分别数出33件和34件和36件。账实对得上吗？"
    _check(q, "stock", 103, 104, "件")
    _issue(q.replace("三个", "四个"), "stock", "allocation")


def test_named_zones_must_close_with_distinct_names():
    q = "库存期初80件，出库25件，现场盘点，成品区有45件，返修区有10件，两个区覆盖全部库存。账实对得上吗？"
    _check(q, "stock", 55, 55, "件")
    _issue(q.replace("返修区", "成品区"), "stock", "inventory")
    _issue(q.replace("两个区", "三个区"), "stock", "inventory")


def test_sale_and_posted_customer_return_affect_book_only():
    _check(
        "开门时账面82套，已售出17套，有3套退回并入库。实盘69套。账实对得上吗？",
        "stock",
        69,
        68,
        "套",
    )


def test_unposted_reservation_and_refused_delivery_are_no_movements():
    q = "仓库期初24台，出库5台，预留3台仍在库内，送来8台已拒收，未入库。全仓清点19台。账实一致吗？"
    _check(q, "stock", 19, 19, "台")


def test_physical_custody_reduces_only_the_included_third_party_share():
    q = "自有库存账面80件，仓库实盘92件，其中11件是替客户寄存的。自有实盘和账面相符吗？"
    result = _check(q, "stock", 81, 80, "件")
    assert result.events[-1].side == "count" and result.events[-1].action == "subtract"
    _issue(q.replace("其中", "另有"), "stock", "inventory")
    _issue(q.replace("11件", "110件"), "stock", "inventory")


def test_floor_counts_cover_the_declared_space():
    q = "库存期初53套，库内把8套从二楼搬到三楼。二楼实盘28套，三楼实盘25套，全部货在这两层。全仓账实相符吗？"
    _check(q, "stock", 53, 53, "套")
    _issue(q.replace("这两层", "这三层"), "stock", "inventory")


def test_zone_count_at_end_must_match_disjoint_detail():
    q = "台账结存65件，盘点表上东区有25件，西区有38件，只有两个区。实盘合计与账面相符吗？"
    _check(q, "stock", 63, 65, "件")
    _issue(q.replace("西区", "东区"), "stock", "inventory")


def test_carton_capacity_cannot_replace_actual_content():
    q = "盘点整箱5箱，每箱实装16件，散件另数到4件。期末账面86件。账实相符吗？"
    _check(q, "stock", 84, 86, "件")
    _issue(q.replace("实装", "最多装"), "stock", "unit")
    _issue(q.replace("实装", "容量"), "stock", "unit")


def test_loss_not_posted_is_not_a_book_deduction():
    q = "账面库存74台，报损销毁4台已销账，实盘70台。账实相符吗？"
    _check(q, "stock", 70, 70, "台")
    _issue(q.replace("已销账", "尚未销账"), "stock", "pending")


def test_remaining_delivered_requires_explicit_proof():
    q = "要求送达41套，实际发出44套，其中6套还在途，其余已送达，客户签了33套。送达量相符吗？"
    _check(q, "delivered", 41, 38, "套")
    _issue(q.replace("6套", "46套"), "delivered", "delivery")
    _issue(q.replace("其余已送达", "其余已送达但尚未确认"), "delivered", "pending")


def test_signed_storage_and_delivered_counts_cannot_be_reused_as_approval():
    q = "要求验收通过30套，现场收到并签收31套，质检通过26套，返修复验通过3套。验收合格量够吗？"
    _check(q, "accepted", 30, 29, "套")


def test_screened_rejects_and_future_retest_do_not_amend_current_pass_count():
    q = "合同要求验收通过40件，43件已签收并送检，其中5件不合格，其余通过，下一轮复检。验收通过数一致吗？"
    _check(q, "accepted", 40, 38, "件")
    _issue(q.replace("其余通过，", ""), "accepted", "accepted")


def test_signed_manifest_list_requires_one_count_per_document():
    q = "要求签收41箱，送来42箱，两张回单上分别签了21箱和19箱。签收量相符吗？"
    _check(q, "signed", 41, 40, "箱")
    _issue(q.replace("两张", "三张"), "signed", "allocation")


def test_dispatch_multiplicity_is_anchored_to_confirmed_checkpoint():
    q = "订单要求发货60件，已打包60件，实际发走三批，各19件。发货量达标吗？"
    _check(q, "shipped", 60, 57, "件")
    _issue(q.replace("实际发走", "计划发走"), "shipped", "pending")


def test_disjoint_transport_list_and_approved_amendment():
    q = "原订单要发28件，已生效的追加单增加3件，两车分别发出19件和12件，其中26件已到客户仓。发货量与订单一致吗？"
    _check(q, "shipped", 31, 31, "件")


def test_store_cardinality_blocks_a_missing_delivery_breakdown():
    q = "两家门店合计应收到30件，东店收到18件，西店收到12件，另有2件运输途中。合计送达量达标吗？"
    _check(q, "delivered", 30, 30, "件")
    _issue(q.replace("两家", "三家"), "delivered", "allocation")


def test_missing_truck_load_must_block_matching_partial_dispatch():
    _issue(
        "订单应发货57件，已发走57件，另外一车已驶离，装货数量没记。发货达标吗？",
        "shipped",
        "missing",
    )


def test_future_inspection_cannot_establish_a_passed_remainder():
    _issue(
        "订单验收目标21件，计划送检25件，其中4件不合格，其余通过。验收通过量达标吗？",
        "accepted",
        "pending",
    )


def test_signed_reduction_and_multilot_passed_heading():
    q = "原合同要求验收合格52套，双方已签署补充协议取消4套。三批分别验收通过17套和14套和16套。验收数量与目标一致吗？"
    _check(q, "accepted", 48, 47, "套")
    _issue(q.replace("已签署", "未签署"), "accepted", "pending")
    _issue(q.replace("三批", "四批"), "accepted", "allocation")


@pytest.mark.parametrize(
    "query,target,actual",
    [
        (
            "两个库区共用一本账，期初账存70件，采购入库9件、销售出库12件，另有3件从甲区搬到乙区。甲区实点37件、乙区29件，合计账实相符吗？",
            66,
            67,
        ),
        (
            "仓库账存50件，出库18件，退库7件。清点整箱区26件、零散区13件。全仓账实相符吗？",
            39,
            39,
        ),
        (
            "仓库账存70件，收货入账15件，发货销账14件。清点整托货物65件，另有零散货物7件，实盘数和账面相符吗？",
            72,
            71,
        ),
    ],
)
def test_area_names_do_not_expand_cartons_or_duplicate_book_movements(
    query, target, actual
):
    value = compare(query)
    assert (value.domain, value.unit, value.target, value.actual) == (
        "stock",
        "件",
        target,
        actual,
    )
