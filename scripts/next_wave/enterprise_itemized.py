"""Reconcile an explicit allocation with itemized costs or measured effort locally."""

import re
from fractions import Fraction

from enterprise_balance import (
    _INEXACT,
    _MEASURE,
    _NUMBER,
    _normalized,
    _number,
    _read,
    _Value,
)
from enterprise_quantities import _PENDING, _PLAN_LABEL, _prepare

_UNCLEAR = {"status": "ambiguous", "basis": "分项未结清或计量依据不足"}
_PLAN = re.compile(rf"{_PLAN_LABEL}|原排|给了")
_SPENT = re.compile(
    r"先付|首付|先交|实际|实付|实耗|实打实|支出|支了|支付|付款|扣了|扣款|发票|账单|账上|走账|结算|花了?|付了|用掉|用了|用时|耗时|投入了|记了|记录了|报销|写了|干了|做了|工时单|各投|另付|另记|各用|另花|多付|补付"
)
_MORE = re.compile(
    r"另(?:外|付|花|用|加|记|有|计)|又(?:付|用|花|扣|记)|加上|追加|额外|补付|多付|再(?:用|付|花|扣)|还(?:有|付|花)|退款|退回|退了"
)
_REFUND = re.compile(r"退款|退回|退了|退还|返还")
_UNFINISHED = re.compile(
    r"另有支出|另计|待到账|拟退款|申请退|还没|未完|尚有|待付|待退|待入账|申请退款|申请退回|没给明细|未录|未齐|没录|未到账|待开票|暂估|预计退款|可能退|预算执行率.{0,6}(?:能写|能填)"
)
_OTHER = re.compile(
    r"回款|收款|应收|实收|收入|利润|营收|销量|销售额|货款到账|同比|环比|非支出|报价|单价|费率|合同金额|未计入|不含|排除|忽略|不算|别算|并非|不是|不计|没有花|没花|没用|退给客户|退客户|[负−-]\s*\d"
)
# Numbered periods and document counts must not silently become line items.
_ORDINAL = re.compile(
    rf"(?:第|前|后)(?:{_NUMBER})个?(?:周|季度|月|天|阶段|笔|批|张|次|轮|组)(?!各)"
)
_COUNT = re.compile(
    r"个?(?:档|下|端|项|次|轮|笔|张|套|单|期|站|件|个项目|个城市|场|季度|家|批|遍|份|页|条|种|块怎么|周|日历|分不|分钱的|样|栏|起|共|直|块钱的差)"
)
_PERIODS = re.compile(
    rf"({_NUMBER})个?(?:季度|月|批|张|次|轮|笔|天)(?:实际|最后|分别)?各"
)
_STAFF = re.compile(rf"({_NUMBER})个?人(?!天|时|日|月|民币|小时)")
_PER = re.compile(r"各|每人|一起|[×*]|合力|共同")
_SPAN = re.compile(
    rf"({_NUMBER})个?半(小时|人时|工时|人天|天)|({_NUMBER})(小时|人时|工时|人天|天)半"
)
_RATE = re.compile(
    rf"每(次|张|项)(?:安排|预留|计划)?({_NUMBER})(分钟|小时|人时|工时).{{0,10}}?(?:排了|安排了|计划)({_NUMBER})\1"
)
_DAY = re.compile(rf"(?:一天|每天|每人天|一人天)(?:按|算|计|为|折合)({_NUMBER})小时")


def _half(m):
    value = _number(m[1] or m[3])
    if value.denominator != 1:
        return m[0]
    return f"{value}.5{m[2] or m[4]}"


def _clean(q):
    q = _prepare(q.replace(" ", ""))
    q = _SPAN.sub(_half, q)
    q = re.sub(r"半个?(小时|人时|工时|人天|天)", r"0.5\1", q)
    q = re.sub(rf"小时({_NUMBER})分(?!钟)", r"小时\1分钟", q)
    q = q.replace("整天", "天").replace("一共", "共").replace("一起", "共同")
    return _ORDINAL.sub("", q)


def _exact(m):
    # Keep Chinese integer minutes rational during conversion to hours.
    value = _read(m)
    if m["unit"] == "分钟" and not m["scale"] and value.unit == "hour":
        return _Value(Fraction(_number(m["num"])) / 60, "hour", value.per)
    return value


def _plan(parts):
    """Return the index of the first actual and the one explicit allocation."""
    for i, part in enumerate(parts):
        anchor = _PLAN.search(part)
        if not anchor:
            continue
        body = part[anchor.end() :]
        measures = list(_MEASURE.finditer(body))
        if not measures:
            continue
        if len(measures) == 2:
            people, span = map(_exact, measures)
            if (
                people.unit == "staff"
                and span.unit in ("day", "hour")
                and re.search(r"干|做|各|×|每人|共同", body)
            ):
                return i + 1, _Value(
                    people.amount * span.amount,
                    "person-day" if span.unit == "day" else "hour",
                )
        if len(measures) != 1:
            return None
        m = measures[0]
        value = _exact(m)
        if value.per or value.unit not in (
            "",
            "CNY",
            "hour",
            "person-day",
            "day",
            "person-month",
        ):
            return None
        if not value.unit and _COUNT.match(body[m.end() :]):
            return None
        return i + 1, _Value(value.amount, value.unit or "CNY")
    return None


def _items(part):
    items = []
    for m in _MEASURE.finditer(part):
        tail = part[m.end() :]
        if not m["unit"] and _COUNT.match(tail):
            continue
        if not m["unit"] and tail.startswith(
            ("年", "个月", "分", "箱", "公里", "万", "千", "亿")
        ):
            return None
        v = _exact(m)
        if v.per or v.unit not in (
            "",
            "hour",
            "day",
            "person-day",
            "person-month",
            "CNY",
        ):
            return None
        items.append(v)
    return items


def _total(items, unit, day_hours, staffed):
    total = Fraction(0)
    for item in items:
        source = item.unit or next((x.unit for x in items if x.unit), unit)
        if source == unit or source == "day" and unit == "person-day" and staffed:
            total += item.amount
        elif source == "hour" and unit == "person-day" and day_hours:
            total += Fraction(item.amount) / day_hours
        else:
            return None
    return total


_PRICED = re.compile(
    rf"(?:实际|最终|共计|一共|共)(?:发了?|完成了?|共计|计|使用了?)?"
    rf"(?P<count>{_NUMBER})(?P<scale>万)?(?P<unit>条|张|次|件|份|套|台),?"
    rf"每(?P=unit)(?:结算|收取|付了?|扣了?)?(?P<price>{_NUMBER})(?P<coin>元|角|分钱)"
)


def _priced(parts):
    # A unit price alone is not an expense. Require both actual volume and
    # exactly the same counting unit on the invoice.
    def product(m):
        count = _number(m["count"]) * (10000 if m["scale"] else 1)
        price = (
            Fraction(_number(m["price"])) / {"元": 1, "角": 10, "分钱": 100}[m["coin"]]
        )
        cents = count * price * 100
        if count.denominator != 1 or cents.denominator != 1:
            return m[0]
        return f"实付{cents.numerator // 100}.{cents.numerator % 100:02d}元"

    source = ",".join(parts)
    replaced = _PRICED.sub(product, source)
    return replaced.split(","), replaced != source


def _lines(parts, plan, day_hours, derived):
    """Return total only for a supported arithmetic construction, never just a subtotal."""
    total = Fraction(0)
    count = 0
    group = None
    single = bool(re.search(r"都(?:是|由)一(?:个)?人", ",".join(parts)))
    for part in parts:
        if (
            _MORE.search(part)
            and re.search(r"开支|付费|补款|支出|追加|报销|退款|退回|另付|再付", part)
            and not _MEASURE.search(part)
        ):
            return None
        if not part or not _MEASURE.search(part):
            continue
        if re.search(r"(?:总?计划|预算)的?一半", part) and _SPENT.search(part):
            if len(list(_MEASURE.finditer(part))) != 1:
                return None
            total += Fraction(plan.amount) / 2
            count += 1
            derived = True
            continue
        if _PLAN.search(part) and not _SPENT.search(part):
            return None
        if re.search(r"都是一(?:个)?人", part):
            continue
        people = _STAFF.search(part)
        periods = _PERIODS.search(part)
        factor = None
        if people:
            group = _number(people[1])
            if not _PER.search(part) and group != 1:
                return None
            part = part[: people.start()] + part[people.end() :]
            factor = group
        elif group and "共同" in part:
            factor = group
        elif periods:
            factor = _number(periods[1])
            part = part[: periods.start()] + part[periods.end() :]
        items = _items(part)
        if items is None:
            return None
        if not items:
            if _REFUND.search(part):
                return None
            continue
        if not (
            _SPENT.search(part)
            or _MORE.search(part)
            or _REFUND.search(part)
            or factor
            or (count and re.search(r"费|住宿|车票|餐饮|交通|材料", part))
        ):
            return None
        if count and re.search(r"总计|合计|加起来|小计|一共|共计|净支出|总支出", part):
            return None
        duration = bool(re.search(r"小时.+分钟", part))
        if len(items) > 1 and not (
            duration or re.search(r"、|和|与|加上|及|又付|另付|再付|\+", part)
        ):
            return None
        if factor is not None:
            if factor <= 0 or factor.denominator != 1:
                return None
            if len(items) > 1 and not duration:
                if factor != len(items):
                    return None
                factor = 1
            derived = True
        if _REFUND.search(part):
            if not count or plan.unit != "CNY" or len(items) != 1:
                return None
            factor = -1
        staffed = people or single or re.search(r"工时单|各|分别|人日|人天", part)
        value = _total(items, plan.unit, day_hours, staffed)
        if value is None:
            return None
        total += value * (factor or 1)
        count += len(items)
    return total if count >= 2 or (count and derived) else None


def resolve(raw, comparison):
    """Revisit only disaggregated quantities, keeping previous non-arithmetic decisions."""
    q = _normalized(raw)
    equal = comparison["status"] == "equal"
    if re.search(
        r"尚待|未支付|没到账|尚未退款|还会花|退款中|拟退|明天再|或许|预付定金", q
    ):
        return dict(_UNCLEAR) if equal else comparison
    if _UNFINISHED.search(q):
        return dict(_UNCLEAR) if equal else comparison
    # A share of the existing plan is not a second forecast.
    pending = _PENDING.search(re.sub(r"计划的?一半", "半数", q))
    if _OTHER.search(q) or _INEXACT.search(q) or pending:
        return dict(_UNCLEAR) if equal and _MORE.search(q) else comparison
    q = _clean(q)
    rate = _RATE.search(q)
    if rate:
        amount = _number(rate[2]) * _number(rate[4])
        if amount.denominator == 1:
            q = q[: rate.start()] + f"计划{amount}{rate[3]}" + q[rate.end() :]
    parts = re.split(r"[,。;?！!]", q)
    allocation = _plan(parts)
    if not allocation:
        return comparison
    start, plan = allocation
    day = _DAY.search(q)
    hours = _number(day[1]) if day else None
    if hours is not None and not 0 < hours <= 24:
        return dict(_UNCLEAR)
    lines = parts[start:]
    lines, priced = _priced(lines) if plan.unit == "CNY" else (lines, False)
    total = _lines(lines, plan, hours, rate is not None or priced)
    if total is None:
        # A first payment equal to the budget is not proof when another is mentioned.
        if equal and any(
            _MORE.search(x)
            and (
                _MEASURE.search(x)
                or re.search(r"开支|付费|补款|支出|追加|报销|退款|退回|另付|再付", x)
            )
            for x in lines
        ):
            return dict(_UNCLEAR)
        return comparison
    if total != plan.amount:
        return {"status": "different", "basis": "分项净额与计划量不同"}
    return {"status": "equal", "basis": "分项净额与计划量相等"}
