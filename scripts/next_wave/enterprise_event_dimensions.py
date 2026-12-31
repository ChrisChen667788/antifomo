"""Structural modifiers of measured values. All factors require an explicit anchor."""

import re
from fractions import Fraction

from enterprise_balance import _number

NUMBER = r"[零一二三四五六七八九十百千万亿\d]+"
# The unit of a modifier (sites, shifts, installments) is not the unit of
# the amount it governs. Avoid interpreting an ordinal as a multiplier.
DISTRIBUTION = re.compile(
    rf"(?<!第)({NUMBER})(?:个)?(?:条|家|间|批|笔|期|班|天|组|处|个|所|座|趟|月|周|日)(?:[一-龥]{{0,7}}?)各(?!自|不|占|有不同)"
)
RELATIVE = re.compile(
    rf"(?:的|按|收|付|交|要|为|做|占|取|算)(?:其中的?)?(?:一半|半数|({NUMBER})分之({NUMBER}))"
)
PERIOD = re.compile(rf"第?({NUMBER})期")
HORIZON = re.compile(rf"(?:连续|合计|共|这|为期|跨|按)({NUMBER})个?(月|周|天|季度|年)")
META = re.compile(
    r"(?:库区|分区|小组|班组|组|不同组|库房|仓库|门店|项目|人员|人|机房|终端|签收单|回执|回单|收据|账本|台账|账|部门|网点|区域|工厂|车间|批次|现场|服务点)"
)
RATE = re.compile(
    r"(?:每|单)(台|件|套|箱|次|单|个|份|吨|公斤)(?:按|收|计费|计|价格|定价|为|收取|价|应收|合同价)*$"
)


def metadata(fact):
    if fact.unit in {"条", "个", "次"} and re.match(
        "仓|线|生产线|季度|送抵|送达|发出", fact.after
    ):
        return True
    if fact.unit == "季度" and not fact.before.endswith(("连续", "每", "为期")):
        return True
    if fact.unit in {"份", "个", "张", "笔", "次", "单", "批", "组"} and AUX.match(
        fact.after
    ):
        return True
    if fact.unit in {"车", "份", "个", "张"} and re.match(
        "已生效|生效|签署|班|组|号|也出发|也发出", fact.after
    ):
        return True
    if fact.unit in {"周", "天", "个月", "季度"} and re.match(
        "每|合起来|总共|合计|累计", fact.after
    ):
        return True
    if fact.unit == "车" and (
        fact.before.endswith("第") or re.search("车号|机器|调去", fact.after)
    ):
        return True
    if fact.unit in {"周", "个月", "天", "季度", "年"} and re.search(
        "连续|合计|共|这|为期|跨|按", fact.before
    ):
        return True
    if fact.unit in {
        "个",
        "本",
        "间",
        "张",
        "次",
        "处",
        "家",
        "组",
        "批",
        "笔",
        "个月",
        "周",
        "天",
    }:
        if META.match(fact.after) or re.match("分别|各自|各有|按每|均为", fact.after):
            return True
        if fact.unit == "次" and re.search("到[账款]|收款|汇入|分$", fact.before):
            return True
    return False


def period(text):
    found = set(PERIOD.findall(text))
    return next(iter(found)) if len(found) == 1 else ""


def factor(body, clause, previous, local, side):
    """Return None when two explicit scopes conflict; never guess distribution."""
    if side not in ("baseline", "evidence", "movement"):
        return Fraction(1)
    parts = []
    distribution = DISTRIBUTION.search(clause)
    if (
        distribution
        and ("各" in local or local.startswith("各"))
        and "分别" not in local
    ):
        parts.append(Fraction(_number(distribution[1])))
    if (
        side == "baseline"
        and ("全年" in local or "总额" in local or "总价" in local)
        and (share := RATE_SHARE.search(previous))
    ):
        if _number(share[1]) > 10:
            return None
        parts.append(Fraction(_number(share[1]), 10))
    if (
        side == "baseline"
        and re.search("各", local)
        and not distribution
        and not re.search("各自|分别", local)
    ):
        # No explicit number of entities: the rate cannot be the whole order.
        return None
    if side == "baseline" and (
        rate := re.search(
            "每(?:个)?(车间|网点|站点|门店|团队|小组|部门|公司|分店|办事处|仓库|厂区)",
            local,
        )
    ):
        quantities = set(re.findall(rf"({NUMBER})个?{rate[1]}", body))
        if len(quantities) != 1:
            return None
        parts.append(Fraction(_number(quantities.pop())))
    if side == "baseline":
        ratio = RELATIVE.search(local)
        if ratio is None and re.search("总价|总额|原定|总量", local):
            ratio = RELATIVE.search(previous)
        if ratio:
            denominator = _number(ratio[1]) if ratio[1] else 2
            numerator = _number(ratio[2]) if ratio[2] else 1
            if not denominator or numerator > denominator:
                return None
            parts.append(Fraction(numerator, denominator))
        cadence = re.search("每(?:个)?(月|周|天|季度|年)", local)
        if cadence:
            periods = {
                _number(m[1]) for m in HORIZON.finditer(body) if m[2] == cadence[1]
            }
            if cadence[1] == "季度" and re.search(
                "上半年|下半年|两个季度|二个季度", body
            ):
                periods.add(2)
            if len(periods) > 1:
                return None
            if periods:
                parts.append(Fraction(periods.pop()))
    value = Fraction(1)
    for scale in parts:
        value *= scale
    return value


def rate_basis(rows):
    """Reduce a money-per-piece basis iff there is one unambiguous count."""
    rate = [r for r, _, _ in rows if r.unit == "元" and RATE.search(r.before)]
    if len(rate) != 1:
        return rows
    unit = RATE.search(rate[0].before)[1]
    volume = [
        r
        for r, _, _ in rows
        if r.unit == unit and re.search("共|合计|总计|总量|订购|数量|订单", r.before)
    ]
    if len(volume) != 1:
        return rows
    from dataclasses import replace

    return [
        (
            replace(r, before=r.before + "应收", value=r.value * volume[0].value)
            if r is rate[0]
            else r,
            c,
            s,
        )
        for r, c, s in rows
        if r is not volume[0]
    ]


# Classifiers attached to a batch, document, or shift cannot be treated as
# additional delivered items just because they also have a numeric prefix.
AUX = re.compile(
    "复印件|协议|合同|票据|清单|维修单|订单|签收单|收货单|回单|单据|原件|报告|凭证|备份|证明|表格|明细|班|组|网点|库区|分店"
)
SPLIT = re.compile(rf"(?<!第)({NUMBER})个?(批|车|笔|轮|组|趟|班|月|周|天|箱|家|期)")
PAIR = re.compile(
    rf"(?:前|后|连续|共)?({NUMBER})个?(批|笔|轮|趟|班|月|周|天|组|期).{{0,6}}?每(?:个)?\2"
)
RATE_SHARE = re.compile(rf"(?:收|付|交|计|占|按|回)({NUMBER})成(?![本交])")


def repetition(clause, prefix, local):
    # e.g. 两次汇款分别..., 两批每批..., 前三周每周..., 两个班组各...
    if "各自" in local or "分别" in local:
        return 1
    if m := PAIR.search(clause):
        return _number(m[1])
    for matched in SPLIT.finditer(clause):
        if re.search(r"都(?:是|为)|均为", local) and matched[2] in (
            "批",
            "笔",
            "期",
            "趟",
            "组",
        ):
            return _number(matched[1])
    if re.search("每(?:批|箱|车|趟|班|家|组|期)", local):
        inline = re.search(rf"({NUMBER})(箱|批|车|组|班|家|期)每\2", clause)
        if inline:
            return _number(inline[1])
        multipliers = [
            _number(m[1]) for m in SPLIT.finditer(prefix) if "每" + m[2] in local
        ]
        if len(multipliers) == 1:
            return multipliers[0]
    return 1


def unknown_evidence(clauses):
    """An incomplete snapshot or unresolved overlap is not an observed zero."""
    for i, clause in enumerate(clauses):
        facts = clause + (clauses[i + 1] if i + 1 < len(clauses) else "")
        if re.search(
            "缺了|没附|漏掉|没拿到|遗失|找不到|缺少|看不到|没有收到|没发来|未拿到|丢失",
            clause,
        ) and re.search(
            "变更|调整|新|金额|数量|页|件数|附件|明细|补充|尾款|数字|总数|记录|数据",
            facts,
        ):
            return "missing"
        if re.search(
            "没有清点|还未盘点|没清点|未清点|没报件数|未出结果|没回音|还未反馈|没有清完|还没核清|还没核完|没法拆分|数不详|漏了一笔|金额待|还没盘|还没查明|没见到|未知|金额不详|尚未统计|没法核实|尚未反馈",
            clause,
        ):
            return "missing"
        if re.search(
            "重叠|重合|共同处理|重复|两边都有|二边都有|合并支付|合付|混在一起", clause
        ) and re.search(
            "不清|没核|不详|没去重|还没|待查|待确认|不知道|没算|未分|未知|没分|没拆|未拆|没说|不明|没标",
            facts,
        ):
            return "scope"
    return ""


# Evidence precedence applies before calendar, subtotal and amount solvers.
# A payment instruction does not prove a credit. Another party's statement,
# invoice or reservation is acceptable only as context.
INSTRUCTION = re.compile(
    r"(?:预约|申请|计划|拟|待)(?:[了的]?)(?:转账|付款|打款|划款)|(?:转账|付款|汇款|打款)(?:预约|申请|计划|指令)|转账排队|付款回单|汇款回执|转账截图|付款截图|转账凭证"
)
NOT_VERIFIED = re.compile(
    r"没核实|没核对|没查实|尚未确认|没有核实|还没查到|没确认|没查到|待核验|未核实|待入账|还没核|未证实|待核对|未核对|对不上流水|未见到账|无法确认"
)
SPLIT_UNCLEAR = re.compile(
    r"没按.{0,8}(?:分|拆)|没有.{0,6}(?:拆分|分开)|未拆分|未区分|没有分开|没单列|没留.{0,6}明细|没给.{0,6}明细|没法分|分不出|分不清|没分摊|没分列|没说各占|未列明各"
)
SETTLED = re.compile(
    r"实(?:际)?(?:收|到[账款])|(?:银行|出纳|财务|已|确[认实])(?:确认|核实|查到|已|确实)?(?:进账|入账|到账)|查到(?:已)?到账"
)


def unresolved_scope(domain, parts):
    if any(SPLIT_UNCLEAR.search(p) for p in parts):
        return "allocation"
    if domain != "income":
        return ""
    for i, part in enumerate(parts):
        # A pending tranche is not a zero receipt. Only a subsequent
        # bank-confirmed amount can resolve it, not a repeated instruction.
        if (
            re.search(
                "是否(?:已经|已)?(?:到账|入账|进账)|(?:银行|出纳|财务).{0,5}(?:还在查|待查|待核|在核实|在核对|正查)|还在查.{0,6}款",
                part,
            )
            and re.search("一笔|这笔|银行|出纳|财务|款项", part)
            and not re.search("确认到账|实际到账", part)
        ) and not any(
            SETTLED.search(later)
            and re.search(r"[零一二三四五六七八九十百万千亿\d]+元", later)
            and not NOT_VERIFIED.search(later)
            and not re.search("另|又|首笔|其他|下笔|下一笔|尚未|没有|是否|未", later)
            for later in parts[i + 1 :]
        ):
            return "bank"
    if not any(INSTRUCTION.search(p) for p in parts):
        return ""
    status = "bank"
    for p in parts:
        if NOT_VERIFIED.search(p) or INSTRUCTION.search(p):
            status = "bank"
        elif (
            SETTLED.search(p)
            and re.search(r"[零一二三四五六七八九十百万千亿\d]+(?:万|亿)?元", p)
            and not re.search("未|没|预计|如果|假设|是否|不确定|尚待|待批", p)
        ):
            status = ""
    return status


_WEEK_LABEL = re.compile(r"(?:周|星期|礼拜)([一二三四五六日天])")
_DAY_NO = {v: k for k, v in enumerate("一二三四五六日", 1)}
_DAY_NO["天"] = 7


def workweek_scope(events, clauses, question):
    """Constrain explicitly scoped counts. Don't infer a workday calendar.

    Relative holidays and real trading calendars require confirmation.
    A weekend belongs to the ISO week in the user's question. Never turn
    a mixed or undated amount into a known zero.
    """
    if not re.search("周末|星期六和星期日|周六和周日", question):
        return events, ""
    if re.search("补班|调休|跨周|法定假期|上周末|下周末|隔周", question):
        return events, "time"
    kept = []
    for e in events:
        if e.side != "evidence":
            kept.append(e)
            continue
        text = clauses[e.part - 1]
        days = {_DAY_NO[m] for m in _WEEK_LABEL.findall(text)}
        if len(days) > 1 or re.search("上周|下周|隔周|跨周", text):
            return events, "scope"
        if days and max(days) < 6:
            continue
        if not days and "周末" not in text:
            return events, "scope"
        kept.append(e)
    return tuple(kept), ""
