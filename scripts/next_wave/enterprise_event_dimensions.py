"""Structural modifiers of measured values. All factors require an explicit anchor."""

import re
from fractions import Fraction

from enterprise_balance import _number

NUMBER = r"[零一二三四五六七八九十百千万亿\d]+"
# The unit of a modifier (sites, shifts, installments) is not the unit of
# the amount it governs. Avoid interpreting an ordinal as a multiplier.
DISTRIBUTION = re.compile(
    rf"(?<!第)({NUMBER})(?:个)?(?:家|间|批|笔|期|班|天|组|处|个|所|座|趟|月|周|日)(?:[一-龥]{{0,7}}?)各(?!自|不|占|有不同)"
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
    r"(?:每|单)(台|件|套|箱|次|单|个|份)(?:按|收|计费|计|价格|定价|为|收取|价|应收|合同价)*$"
)


def metadata(fact):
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
        if fact.unit == "次" and re.search("到[账款]|收[款到]|汇入|分$", fact.before):
            return True
    return False


def period(text):
    found = set(PERIOD.findall(text))
    return next(iter(found)) if len(found) == 1 else ""


def factor(body, clause, previous, local, side):
    """Return None when two explicit scopes conflict; never guess distribution."""
    if side not in ("baseline", "evidence"):
        return Fraction(1)
    parts = []
    distribution = DISTRIBUTION.search(clause)
    if (
        distribution
        and ("各" in local or local.startswith("各"))
        and "分别" not in local
    ):
        parts.append(Fraction(_number(distribution[1])))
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
