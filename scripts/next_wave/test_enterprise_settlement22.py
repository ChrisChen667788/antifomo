"""Fictional settlement examples. The two columns in each test docstring form the index."""

from fractions import Fraction
from itertools import permutations

import enterprise_settlement22 as ledger
from enterprise_reconciliation import compare


def exact(text, target, actual, unit="元"):
    p = ledger.resolve(text)
    assert p is not None and not p.issue, (text, p)
    assert (p.domain, p.stage) == (
        ("income", "receipt") if unit == "元" else ("service", "service")
    )
    assert (p.target, p.actual) == (target, actual), p
    integrated = compare(text)
    assert (
        integrated.target,
        integrated.actual,
        integrated.stage,
        integrated.unit,
    ) == (target, actual, p.stage, unit) and not integrated.summary()["clarify"]
    assert p.events and {row.unit for row in p.events} == {unit}
    assert all(row.part > 0 and row.certain for row in p.events)
    for side, expected in (("baseline", target), ("evidence", actual)):
        value = None
        for row in p.events:
            if row.side == side:
                assert row.action in ("set", "add", "subtract")
                if row.action == "set":
                    value = row.amount
                else:
                    value = (value or 0) + (
                        -row.amount if row.action == "subtract" else row.amount
                    )
        assert value == expected, p
    return p


def ask(text, issue):
    p = ledger.resolve(text)
    assert p is not None and p.issue == issue, (text, p)
    assert p.target is None and p.actual is None
    integrated = compare(text)
    assert integrated.issue == issue and integrated.summary()["clarify"]


def test_2200_future_balance():
    """未来尾款|只累计已入账部分，明日再付的余款不覆盖当日实收"""
    exact(
        "应收4620元。银行查到3500元已经入账，余下1120元约好次日再付。到今天收齐了吗？",
        4620,
        3500,
    )


def test_2201_no_receipt():
    """无到账证据|只有付款安排时追问银行入账，不以零代替未知"""
    ask("租金应收3万元，客户约好下周支付3万元。今天收齐了吗？", "bank")


def test_2202_unconfirmed_claim():
    """付款方陈述|客户自述已转账仍需收款侧确认"""
    ask("应收720元，客户说已转账720元。到账金额对得上吗？", "bank")


def test_2203_receipt_supersedes_instruction():
    """指令与回款|转账预约与财务实收同时存在时只用实收凭证"""
    exact(
        "本次应收2300元，客户预约转账2300元，银行确认到账2250元。收齐了吗？", 2300, 2250
    )


def test_2204_pending_tranche():
    """未核第二笔|首笔有凭证时仍要追问另一笔未核实的来款"""
    ask("应收770元，已收710元，另一笔60元是否到账银行还在查。收齐了吗？", "bank")


def test_2205_list_header():
    """流水分笔|入账标题约束后续明细，保留不同分句的来源位置"""
    p = exact(
        "这单约定收3400元。流水中有两笔入账，一笔2500元，一笔880元。实收跟应收相符吗？",
        3400,
        3380,
    )
    assert [e.part for e in p.events if e.side == "evidence"] == [3, 4]


def test_2206_header_cardinality():
    """笔数完整性|明示笔数多于列出的明细时停止结算"""
    ask("本月应收300元。银行有三笔入账，分别是150元、150元。收齐了吗？", "missing")


def test_2207_shared_postfix():
    """共同到账凭证|定金和尾款共用后置的到账确认，不漏计前项"""
    exact(
        "这笔货款共计2.3万元，定金4000元、尾款1.9万元均已入账。金额对得上吗？",
        23000,
        23000,
    )


def test_2208_repeat_credit():
    """等额进账|仅在笔数明确且每笔等额时按份数展开"""
    exact("按约应收7.5万元，银行实际收到三笔款，每笔25000元。是否收齐？", 75000, 75000)


def test_2209_fee_basis():
    """按人数计费|将已确认的计费人数乘单价，再核对多笔实收"""
    exact(
        "培训按每人375元结算，确认计费8人。已收到两笔付款，各1490元。实收和应收一样吗？",
        3000,
        2980,
    )


def test_2210_quarterly_share():
    """年度等额分摊|指定季度只取全年合同的四分之一，排除单付附加费"""
    exact(
        "年度维护费总共80000元，每季度等额收取。二季度实际到账两笔，各10000元，客户另单付材料费700元。只看二季度维护费，实收和应收一致吗？",
        20000,
        20000,
    )


def test_2211_approved_discount():
    """有效折让|已签字的减免只冲减应收，保留实际到账"""
    exact(
        "原价7200元，双方签字减免400元。实际汇到公司账户6600元，跟优惠后的应收差多少？",
        6800,
        6600,
    )


def test_2212_rejected_change():
    """拒绝变更|被驳回的减免申请不修改原应收"""
    exact(
        "应收3万元，客户申请减收300元，财务已驳回。实际入账29700元。收齐了吗？",
        30000,
        29700,
    )


def test_2213_unresolved_change():
    """变更待批|减免申请没有最终决定时追问变更效力"""
    ask(
        "应收3万元，申请减免300元，财务仍在审批。实际进账29700元。和调整后的应收一样吗？",
        "pending",
    )


def test_2214_replace_receivable():
    """目标改签|以正式改签后的应收替代原值，后续加收仍可叠加"""
    p = exact(
        "原应收800元，双方确认应收改为700元，另应加收运费50元。实收750元。收齐了吗？",
        750,
        750,
    )
    assert any(e.action == "set" and e.amount == 700 for e in p.events)


def test_2215_refund_execution():
    """退款执行状态|只扣已实际退回的金额，未来拟退部分不抵实收"""
    exact(
        "应收850元，银行入账1000元，已退回100元，另计划明天退款50元。当前净回款够吗？",
        850,
        900,
    )


def test_2216_paid_before_repricing():
    """调价后未退|调低合同金额且尚未退款时保留此前实际付清的金额"""
    exact(
        "原应收1250元，双方把费用调低50元，客户此前已付清1250元，至今尚未退款。实际收款和调整后的应收一致吗？",
        1200,
        1250,
    )


def test_2217_net_includes_refund():
    """净额中的退款|净额已扣除的退款明细不做第二次扣减"""
    exact("应收990元，财务确认净收980元，已扣除退款120元。实收和应收一样吗？", 990, 980)


def test_2218_credit_offset():
    """抵扣尾款|以已用于抵扣的预付款计算尚应付尾款，单独比较新增到账"""
    exact(
        "合同总价6400元，预付款1800元已抵扣，尾款到账4600元。尾款收齐了吗？", 4600, 4600
    )


def test_2219_returned_transfer():
    """退汇冲正|银行冲正与重新入账按发生顺序折算，保留精确小数"""
    exact(
        "应收500元，到账500元，银行已冲正120.25元，又到账120元。金额相符吗？",
        500,
        Fraction(1999, 4),
    )


def test_2220_bad_debit():
    """冲减上限|退款超出已知入账时不允许后续来款掩盖缺口"""
    ask("应收500元，先到账100元，原路退回200元，后来到账600元。收齐了吗？", "scope")


def test_2221_selected_installment():
    """按期选款|同一合同多期各有目标与入账时仅使用指明的期次"""
    p = exact(
        "第一期应收150元，第一期到账150元，第二期应收700元，第二期到账580元。只看第二期，收齐了吗？",
        700,
        580,
    )
    assert len({r.installment for r in p.events}) == 1 and p.events[0].installment


def test_2222_ambiguous_installment():
    """跨期归属|多期并列时不把未标明归属的补款分配给指定期次"""
    ask(
        "一期应收150元，二期应收700元，银行补收700元。只看二期，收齐了吗？",
        "allocation",
    )


def test_2223_shared_payment():
    """项目分摊|合并来款仅在同一维度的明细核平后取所选项目金额"""
    p = exact(
        "甲项目应收600元。合计到账1000元，其中乙项目420元，甲项目580元。甲项目实收对得上吗？",
        600,
        580,
    )
    assert {e.subject for e in p.events} == {"甲项目"}


def test_2224_unreconciled_payment():
    """分摊校验|分摊金额合计与凭证不符时追问，拒绝仅按目标项匹配"""
    ask(
        "甲项目应收600元。合计到账1000元，其中乙项目420元，甲项目600元。甲项目实收对得上吗？",
        "allocation",
    )


def test_2225_mixed_account():
    """合付未拆分|其他业务混入同一笔支付且没有分摊信息时追问"""
    ask(
        "维修款应收920元。客户把维修费和材料费一起打了950元，没写各付多少。只算维修费，实收对得上吗？",
        "allocation",
    )


def test_2226_itemized_bill():
    """分项应收|同一订单的多项应付费用合并与单笔进账比较，排除未来订单"""
    exact(
        "本单要向客户收材料款4270元、配送费300元，合并转来的4570元已经入账。另有下个月的订单还没定价。只看本单，实收与应收相符吗？",
        4570,
        4570,
    )


def test_2227_status_partition():
    """工单阶段|分别绑定接单、完工和在修，调整表达顺序也不重复计数"""
    for sequence in permutations(("共接到31单", "26单已完工", "5单还在维修")):
        exact(
            "维修承诺修完28单，" + "，".join(sequence) + "。实际完工量对得上吗？",
            28,
            26,
            "单",
        )


def test_2228_assigned_not_done():
    """派单缺凭证|只有分派数量时追问实际完成数"""
    ask("客服承诺本班办结27单，系统已派工27单。实际办结数对得上吗？", "actual")


def test_2229_rescheduled():
    """改约不算完成|延期数量不冲减原承诺，也不作为已完成服务"""
    exact(
        "业务员答应今天完成12单取件。当天派出14单，确认取件成功10单，另4单改约到明天。完成量达标吗？",
        12,
        10,
        "单",
    )


def test_2230_enclosed_quota():
    """总体内的承诺|从明确的批次总数扣除待料与未派单，再和承诺子集比较"""
    exact(
        "承诺处理完这批42单报修中的34单，5单待备件，4单尚未派工，其余均已完工。实际完工数与承诺相符吗？",
        34,
        33,
        "单",
    )


def test_2231_report_remainder():
    """报表中的剩余量|以已列总数扣除单一未完成类别，仅在其余均完成时采用"""
    exact(
        "检修组承诺完成16单。交接表共列了20单，4单还在等配件，其他全修完了。完成数达标吗？",
        16,
        16,
        "单",
    )


def test_2232_missing_population():
    """总体缺失|承诺数不可替代实际受理总数来推算完工量"""
    ask(
        "服务站承诺完成20单，3单仍在处理，其余已经完工。完工数和承诺相符吗？", "missing"
    )


def test_2233_open_population():
    """非穷尽状态|只说明部分未结且未确认其余完成时不反推结果"""
    ask("维修站承诺完工20单，共受理25单，其中5单待备件。实际完成量够吗？", "actual")


def test_2234_residual_bounds():
    """剩余量边界|各类未完数量之和超过该批总量时追问"""
    ask(
        "维修承诺完成8单。共接到10单，6单在修，7单待派工，其余均已完成。完工量够吗？",
        "scope",
    )


def test_2235_overlapping_open():
    """交叉待办|一个待办类别包含另一类别时不重复扣除"""
    exact(
        "维修承诺完成16单。共受理20单，4单尚未完成，其中2单在等配件，其他均已完成。完工量够吗？",
        16,
        16,
        "单",
    )


def test_2236_partial_restoration():
    """取消后补做|从取消后的实绩中恢复有完工证明的补做数量"""
    exact(
        "巡检要求本月完成18次，排班共20次，4次取消，其余全部完成，后来补做了其中1次。完成量达标吗？",
        18,
        17,
        "次",
    )


def test_2237_restore_limit():
    """补做约束|恢复的数量不能超过原来被取消的数量"""
    ask(
        "巡检要求本月完成18次，排班共20次，4次取消，其余全部完成，补做了其中5次。完成量达标吗？",
        "scope",
    )


def test_2238_cancelled_closures():
    """撤销结单|已关闭包含客户撤销和办结，取明确的有效办结量"""
    exact(
        "售后答应办结20单。系统22单已关闭，其中4单客户撤销，另外18单已办结。撤销不计入办结，实际办结数够吗？",
        20,
        18,
        "单",
    )


def test_2239_unexplained_closures():
    """关闭原因缺失|包含未拆分的取消状态时不能以关闭量证明成功"""
    ask(
        "客服承诺完成14单，系统关闭14单，关闭原因包含成功和撤销，没有拆分。办结数相符吗？",
        "allocation",
    )


def test_2240_success_only():
    """执行与成功|按成功条件核对服务，分开执行总次数、成功与失败"""
    exact(
        "合同要求每月完成27次备份服务。系统共执行30次，其中成功完成27次，另3次失败。只算成功，核下完成次数。",
        27,
        27,
        "次",
    )


def test_2241_total_controls_parts():
    """班次小计|两班完工明细与全天合计核平后仅计一次"""
    exact(
        "答应当天做完15单调试，完工清单上，上午有8单，下午又完成9单，全天共17单。实际完成量一致吗？",
        15,
        17,
        "单",
    )


def test_2242_total_conflict():
    """汇总冲突|完工明细与全天合计矛盾时不采信任一结果"""
    ask(
        "维修承诺完成17单。上午完成8单，下午完成9单，全天共完成16单。达标了吗？",
        "scope",
    )


def test_2243_enumerated_periods():
    """连续周期明细|按明确列出的多个周期服务量逐项求和"""
    exact(
        "合同约定本季上门维护20次，三个月分别完成5次、8次、6次。完成量达标吗？",
        20,
        19,
        "次",
    )


def test_2244_partial_periods():
    """周期缺项|要求覆盖三个周期却只有两项数据时追问"""
    ask("约定本季设备保养12次，三个月分别完成5次、7次。实际达标了吗？", "missing")


def test_2245_bilateral_distributions():
    """双方按点计量|同一批网点的约定和完工分别按网点数相乘"""
    exact(
        "五家店各要做4次消杀，完工记录显示每家都只做完3次。加起来少了几次？",
        20,
        15,
        "次",
    )


def test_2246_specific_site_set():
    """指定场所|从服务地点总数计算目标，明细仅取范围内的场所"""
    exact(
        "每个车间应做4次巡查，共3个车间。三个车间实际做完次数依次是5次、4次、3次，办公楼另做2次。只看车间，总次数相符吗？",
        12,
        12,
        "次",
    )


def test_2247_branch_service():
    """分支工单|不同分支各有承诺和实绩，核对时独立选择同一分支的两侧"""
    exact(
        "西区承诺办结15单，东区承诺办结22单，西区办结14单，东区办结23单。只看东区，实际办结量达标吗？",
        22,
        23,
        "单",
    )


def test_2248_reopened():
    """重新打开|从已办结中剔除已重开的工单，重新办结后只恢复对应部分"""
    exact(
        "本周承诺完成18单维修。已办结20单，其中4单又重开，重开后重新办结1单。当前有效完成数相同吗？",
        18,
        17,
        "单",
    )


def test_2249_reopened_bound():
    """重新办结边界|重开后再次办结的数量超出已重开数时拒绝推算"""
    ask(
        "售后承诺办结12单，已办结11单，其中1单重开，重开后重新办结2单。实际办结量一致吗？",
        "scope",
    )


def test_partial_credit_and_unrealized_promise():
    exact(
        "合同应收3200元，银行已确认到账2100元，客户承诺近期到账1100元。实际收齐了吗？",
        3200,
        2100,
    )
    ask("应收3200元，银行预计到账两笔，每笔1600元。实际到账一致吗？", "bank")


def test_external_share_inside_or_outside_credit():
    exact("应收400元，合计到账500元，其中100元属于其他项目。收齐了吗？", 400, 400)
    exact("应收400元，到账400元，其他项目另到账100元。收齐了吗？", 400, 400)


def test_observed_same_transfer_twice():
    exact(
        "合同应收1600元，银行到账800元，出纳复查该笔到账800元。实收和应收一致吗？",
        1600,
        800,
    )
    ask(
        "合同应收1600元，银行到账800元，出纳复查该笔到账900元。实收和应收一致吗？",
        "bank",
    )


def test_latest_claim_requires_evidence():
    ask("合同应收200元，对方实付200元，银行未见到账。收齐了吗？", "bank")
    ask("应收500元，客户已付清500元，还有一笔退款金额没登记。实际收齐了吗？", "missing")


def test_interrogative_remainder_is_not_attestation():
    ask(
        "维修承诺完成10单。共受理12单，2单在修，其余都完成了吗？完成量达标吗？",
        "actual",
    )


def test_outside_settlement_domain():
    for text in (
        "回款应收40元和已收40元两个字段有什么区别？",
        "预算40元，支出40元。对得上吗？",
        "订单应发10台，发货10台。是否达标？",
        "应收10元，收到10美元。收齐了吗？",
    ):
        assert ledger.resolve(text) is None


def test_partially_unverified_instalment_even_if_previous_hits_target():
    from enterprise_finder import search

    for extra in ("金额还没确认", "金额没有确认", "数额还没有核定"):
        text = (
            "本期应收6400元，第一笔到账6400元，另一笔" + extra + "。回款目标是否达标？"
        )
        assert ledger.resolve(text).issue == "missing"
        item = search({"_generation": 20}, text, "销售")
        assert item["comparison"]["status"] == "ambiguous"
        assert item["guidance"]["question"] and not item["routes"].get("stable")


def test_unpriced_bill_addition_beats_matching_base():
    from enterprise_finder import search

    for name in ("搬运费", "加班费"):
        text = (
            f"应收710元，另计{name}，金额等客户确认。银行入账710元。收款总额对得上吗？"
        )
        ask(text, "target")
        response = search({"_generation": 20}, text, "销售")
        assert response["comparison"]["status"] == "ambiguous"
        assert response["guidance"]["question"] and "stable" not in response["routes"]


def test_narrow_owner_cannot_use_an_aggregate_without_breakdown():
    ask("南区承诺办结22单。全市合计完成22单。南区完工数达标吗？", "allocation")
    ask(
        "门店维修承诺办结22单，三个分店合计办结22单，没有分店小计。每店实际完成数相符吗？",
        "allocation",
    )


def test_scheduled_only_differs_from_missing_record():
    base = "客户约定做8次保养，已完成6次，另外2次预约。"
    exact(base + "完成次数相符吗？", 8, 6, "次")
    ask(base + "另两次未见完工凭证。完成次数相符吗？", "actual")


def test_missing_monthly_quota_is_not_the_annual_target():
    ask("年度合同约定完成80次维护，本月完成8次。本月完成量跟约定相同吗？", "target")
    ask(
        "本月完成12次培训，约定数量按月计划执行，计划未下达。实际完成数与约定一致吗？",
        "target",
    )


def test_fee_line_count_independent_of_credit_count():
    exact(
        "本期收三项费用，材料应收420元、维护应收370元、保险应收150元。银行查到两次入账，分别是500元和390元。合计实收与应收总额一致吗？",
        940,
        890,
    )
    ask(
        "本期收三项费用，材料应收420元、保险应收150元。实收570元。总额相符吗？",
        "target",
    )


def test_effective_concession_and_outbound_reversal():
    exact(
        "本期应收1900元，按补充协议优惠120元，实际入账1920元后原路退回140元。收齐了吗？",
        1780,
        1780,
    )
    ask("本期应收1900元，申请优惠120元，实收1780元。收齐了吗？", "pending")


def test_contract_cancellation_only_modifies_the_revised_quota():
    body = "检修原约定完成21次，双方同意取消3次。第一阶段完成8次，第二阶段完成10次。"
    exact(body + "调整后的目标达标了吗？", 18, 18, "次")
    exact(body + "按原约定算，完成数达标吗？", 21, 18, "次")
    ask(body.replace("双方同意", "客户提议") + "调整后的目标达标了吗？", "pending")


def test_revised_service_frequency_is_an_increment():
    exact(
        "维护服务原定每月7次，补充协议要求每月再加3次。本月完成9次。是否达到新约定？",
        10,
        9,
        "次",
    )


def test_deferred_quota_and_independent_group_cardinality():
    base = "本月承诺办结32单，双方同意把2单推迟到下月。"
    exact(
        base + "本月三个小组分别办结10单、12单和9单。按调整后目标比较，办结量相符吗？",
        30,
        31,
        "单",
    )
    ask(base + "三个小组分别办结10单和20单。按调整后的目标，办结量达标吗？", "missing")


def test_aggregate_obligations_must_mention_both_categories():
    base = "本周维护部承诺完成巡检17单、清洗10单。"
    exact(base + "清洗已完成12单，巡检已完成14单。总单量和承诺相同吗？", 27, 26, "单")
    ask(base + "清洗已完成12单，故障排查已完成15单。总单量和承诺相同吗？", "allocation")


def test_branch_quota_can_be_reconciled_on_a_different_partition():
    exact(
        "培训承诺给总部办6次，给分公司合办9次。线上完成4次，线下完成11次。合起来的总次数达标吗？",
        15,
        15,
        "次",
    )


def test_draft_cannot_reduce_original_obligation():
    ask("应收2300元，按补充协议草案优惠300元，已到账2000元。收齐了吗？", "pending")
    ask(
        "本月巡检原定8次，新协议草案要求再加2次。本月完成10次。新协议目标达标了吗？",
        "pending",
    )


def test_reversals_bind_to_the_named_credit_and_preserve_source():
    base = "本周应收900元，先到账110元，又到账290元，再到账500元。"
    for ref, net in (("首笔", 790), ("第2笔", 610), ("最后一笔", 400)):
        p = exact(base + ref + "被银行全额冲正。净入账相符吗？", 900, net)
        assert (p.events[-1].part, p.events[-1].action) == (5, "subtract")
    exact(base + "第一笔全额冲回，第三笔也被全额冲回。实收一致吗？", 900, 290)


def test_reversal_without_unique_amount_or_unambiguous_scope():
    from enterprise_finder import search

    base = "应收600元，到账260元，随后收到340元。"
    for entry in (
        "第二笔部分冲回",
        "其中一笔全额冲回",
        "第四笔全额冲回",
        "第一笔申请全额冲回",
        "首笔全额冲回，第一笔又全额冲回",
    ):
        text = base + entry + "。收齐了吗？"
        ask(text, "bank")
        output = search({"_generation": 20}, text, "销售")
        assert output["comparison"]["status"] == "ambiguous"
        assert output["guidance"]["question"]
    ask(base + "其他项目第一笔全额冲正。实收和应收一样吗？", "allocation")


def test_reversal_cannot_use_a_total_or_future_instruction_as_one_receipt():
    ask("应收600元，银行合计入账600元。第二笔全额冲销。实收相符吗？", "bank")
    ask("应收600元，预计明天到账300元，收到300元。第一笔全额冲销。实收相符吗？", "bank")


def test_zero_only_when_bank_positively_reports_none():
    exact(
        "租金应收560元，客户约好后日付款，财务核实今天一分钱都没有收到。收齐了吗？",
        560,
        0,
    )
    ask("租金应收560元，客户说一分钱也没收到。收齐了吗？", "bank")
    ask("租金应收560元，银行已到账10元，出纳核对一分钱也未收到。收齐了吗？", "bank")


def test_signed_concession_replaces_price_context():
    exact(
        "设备原报价1200元，双方签署减价70元的补充协议，首付330元和余款800元都到账了。最终应收和净到账相符吗？",
        1130,
        1130,
    )


def test_current_terms_exclude_only_explicitly_pending_change():
    exact(
        "年费680元，合同中优惠80元已生效。客户申请再减40元，尚未生效。已净收560元。和当前生效价格相符吗？",
        600,
        560,
    )
    ask(
        "年费680元，合同中优惠80元已生效。客户申请再减40元，尚未生效。已净收560元。和新价格相符吗？",
        "pending",
    )


def test_channel_net_credit_requires_an_actual_posting():
    body = "租金费800元、配送费50元，两项均应收。买方已付850元，收单方代扣12元"
    exact(body + "后转入公司账户。净到账和应收一致吗？", 850, 838)
    ask(body + "后预计转入公司账户。净到账和应收一致吗？", "bank")


def test_settlement_statement_plus_confirmed_return():
    exact(
        "加工费结算单核定4700元，客户转来4900元，出纳已原路退回200元。净到账与结算单一致吗？",
        4700,
        4700,
    )


def test_income_scope_excludes_a_superseded_estimate():
    exact(
        "业主付两笔，3100元和700元均已入账。原先预算为4200元，双方把结算价确定为3900元。实收和最终结算价相符吗？",
        3900,
        3800,
    )
    assert (
        ledger.resolve("原先预算为4300元，实际支出4000元。和原先预算相符吗？") is None
    )


def test_confirmed_billable_people_are_not_all_visitors():
    exact(
        "游学团按每人220元结算，最终确认收费15人，同车另有3人免票。两笔入账1800元和1500元。到账与应收相符吗？",
        3300,
        3300,
    )


def test_explicit_replacement_is_not_an_increment():
    exact(
        "维修班答应修完23单，双方书面确认将目标改为21单。上午修好12单，下午修好10单，工单互不重复。调整后达标吗？",
        21,
        22,
        "单",
    )
    ask(
        "维修班答应修完23单，客户提议将目标改为21单。已完成21单。调整后达标吗？",
        "pending",
    )


def test_excluded_visits_require_an_attested_yield_on_remaining_visits():
    base = "本年合同约定上门做20次清洁，检测另算。上门共12次，其中2次只做检测。"
    exact(base + "其余每次完成两次清洁。实际清洁次数和合同相符吗？", 20, 20, "次")
    ask(base + "实际清洁次数和合同相符吗？", "actual")
    ask(base + "其余每次完成一次调试。实际清洁次数和合同相符吗？", "scope")
    ask(
        base.replace("2次只做", "14次只做")
        + "其余每次完成一次清洁。实际清洁次数和合同相符吗？",
        "scope",
    )


def test_report_count_requires_an_explicit_conversion_after_deduplication():
    base = "本周有52条办结记录，其中7条重复提交。"
    exact(
        base
        + "去重后每条对应一单独立完成的服务。维修团队承诺办结46单，实际完成数达标吗？",
        46,
        45,
        "单",
    )
    ask(base + "维修团队承诺办结45单，实际完成量达标吗？", "unit")


def test_in_person_scope_omits_other_channels():
    exact(
        "合同约定本月现场培训7次，远程培训另算。本月排了7次，实际现场培训6次，另开了1次视频课。现场培训次数达标吗？",
        7,
        6,
        "次",
    )


def test_attempted_contacts_need_a_complete_partition():
    base = "客服承诺回访17次，约定完成问卷才算一次，实际拨出26次，6次无人接听，4次中途挂断。"
    exact(base + "剩下都完成了问卷。实际回访量达标吗？", 17, 16, "次")
    ask(base + "实际回访量达标吗？", "actual")


def test_cancelled_booking_is_not_a_debit_against_confirmed_service():
    exact(
        "客户应享受9次护理。月初完成5次，中间1次预约取消，月底已完成4次。实际服务次数相符吗？",
        9,
        9,
        "次",
    )
