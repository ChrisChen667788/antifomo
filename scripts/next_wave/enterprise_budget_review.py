"""Local budget review. Only fixed labels and questions cross the boundary."""

import itertools
import re
from dataclasses import dataclass, field
from fractions import Fraction

from enterprise_balance import (
    _CURRENCY,
    _IGNORE,
    _INEXACT,
    _MEASURE,
    _NUMBER,
    _multiply,
    _normalized,
    _number,
    _Value,
)
from enterprise_itemized import _COUNT, _REFUND, _SPAN, _SPENT, _exact, _half
from enterprise_quantities import _ACTUAL_LABEL, _PENDING, _PLAN_LABEL, _prepare

# A missing comparator, a pending payment and an incompatible unit need different
# answers. Do not use the caller's basis as a diagnostic (it may contain input).
_REASON = {
    "equal": "同口径计划与实耗相等",
    "different": "同口径计划与实耗不同",
    "absent": "未发现预算与实耗比较",
}
_QUESTIONS = {
    "pending": ("结算或实耗尚未确认", "费用、退款和工时都已结清并入账了吗？"),
    "plan": ("生效的预算版本不明确", "应采用哪一版正式审批的额度？"),
    "phase": ("不同阶段不能直接抵销", "要逐阶段核对，还是按整个项目合计？"),
    "sum": ("分项与合计无法核对", "请确认分项是否齐全、合计是否已包含退款？"),
    "unit": ("计量口径不足或不一致", "计划与实耗的单位和换算依据是什么？"),
    "ratio": ("百分比的基数或性质不明确", "这是已结算的预算执行率，还是预测或目标？"),
    "partial": ("缺少可核对的计划或实耗", "同一范围内的批准额度和最终实耗各是多少？"),
}


def _answer(status, scope="budget", basis=""):
    if status in _QUESTIONS:
        reason, question = _QUESTIONS[status]
        return {
            "status": "ambiguous",
            "basis": reason,
            "scope": scope,
            "clarify": question,
        }
    return {
        "status": status,
        "basis": basis or _REASON[status],
        "scope": scope,
        "clarify": "",
    }


_PLAN = re.compile(
    rf"{_PLAN_LABEL}|原批|核准|审批|原排|(?:当初|事先|原先)报了|排的|给了|划了|获批|经费|定的"
)
_ACTUAL = re.compile(
    rf"{_ACTUAL_LABEL}|{_SPENT.pattern}|实记|实录|实结|填了|报了?|投了|值了|"
    r"干完|发放|工资发了|薪资发了|用去|扣除|记账|报销额|核销|已付|工时合|开支|付出|用光|全用了"
)
_BUDGET = re.compile(
    r"预算|budget|费用|支出|成本|经费|执行率|实耗|实付|实花|超支|决算|"
    r"工时偏差|偏差率|差额|打平|持平|variance|overspend"
)
_VOLUME = re.compile(
    r"人头|人数|编制|人手数量|门店数|店铺数|转化|通过率|增长率|毛利率|达成率|"
    r"续费率|续签率|完成率|准确率|成功率|同比|环比|营收|[销产]量|收入|利润|回款(?!会|讨论)|销售额|"
    r"成交额|报价(?!组|团队|部)|合同额|收款|出货|客流|访问量|股价|预订量|客单价|借贷|"
    r"(?:与|跟|和|比)(?:去年|上月|上期|上个项目)|"
    r"headcount|stores?|conversion|year.on.year|yoy|revenue|sales"
)
_COUNTED = re.compile(
    rf"(?:{_NUMBER})\s*(?:个?\s*(?:人(?![天时日月民])|名|位|家|店|门店|站点|"
    r"城市|客户|用户|台|套|终端|订单|项目|账号|人次|座|间|户|顾问|工程师|员工|实施(?:人员|驻)|开发人员|同事)|people|persons?)"
)
_EFFORT = re.compile(
    r"小时|分钟|工时|人[时天月日]|工日|hours?|person.days?|"
    r"(?:人|名|位).{0,8}(?:各|每人|×|干|做|工作).{0,10}(?:天|日|月|周)"
)
_CASH = re.compile(r"元|人民币|块|[¥$€£]|万|cny|usd|eur|支出|开销|实付|花了|费用")
_PENDING_COST = re.compile(
    r"未(?:全部)?(?:结|清|完|报|录|入账|到账|支付|付清|出账|确认|定稿|对账|计入|开票|核实|统计)|"
    r"没(?:有)?(?:全|都)?(?:报|录|结(?!余)|付|到账|出账|清|入账|核|算|对|拿到|确认|给明细|汇总)|"
    r"待(?:报|入账|清|退|结|核|支付|付|到账|确认|审批|批复|对账|补|开票)|"
    r"还在(?:报销|确认|核算|对账)|(?:退款|退费|报销|结算|审批|核算|对账)(?:申请)?(?:中|在途|处理中)|"
    r"(?:申请|拟|预计|准备|可能|将|要|等)(?:再)?(?:退|报销|付|追加|调|花|入账)|"
    r"(?:退款|尾款|余款|发票|账单).{0,10}(?:在路上|在途|办理中|处理中|申请中|审核中|没到|未到|没出|不齐|以后|下月|明天)|"
    r"(?:还有|尚有|剩余|剩下).{0,12}(?:要付|需付|要报|得付|没报|未报|待付)|"
    r"(?:预计|计划|下月|明天|未来).{0,6}(?:再付|再报销|再退)|还需(?:要)?(?:报销|支付|结算)|暂估|暂记|暂报|预付定金|另有支出|另计|还会花|没有结清|还差.{0,6}(?:发票|账单|报销)|"
    r"(?:实际|实耗|执行率|实付|支出|最终)[^,。;、等同和与跟比于]{0,6}(?:预[测计估]|估计|预计|可能|大概|将会|将达|目标)|"
    r"(?:预测|预计|目标|希望|力争|预期|争取)[^,。;、等同和与跟比于]{0,6}(?:实际|实耗|实付|执行率|持平|结算)|计划(?:预算)?执行率|"
    r"(?:能|可以|能否)(?:先|直接)?(?:说|填|写|报).{0,8}(?:持平|%|执行率)|"
    r"pending|not yet|forecast actual|projected spend"
)
_REVISION = re.compile(
    r"调(?:整)?(?:至|到|为|增|减|高|低)|追加(?!接口|功能|需求|服务|模块)|追批|下调|上调|削减|核减|"
    r"提高到|降到|改[为到成]|变更为|调整后|重新批|最新(?:批|预算|核)|新批|最终批|"
    r"修订|增批|又批|补批|再批|最新审批|再次批|重新核定|(?:后来|随后|之后)(?:正式|又)?批|revised|amended"
)
_APPROVAL = re.compile(
    r"正式|已批|获批|核准|批复|批准|最新审批|重新核定|完成审批|已通过|审批通过|审批(?:后|调)|追批|增批|补批|又批|再批|批了|新批|最终批|approved"
)
_STAGE = re.compile(
    r"第?([一二三四五六七八九十\d]+)(?:期|阶段|批次)|"
    r"(试点|推广|扩容|实施|验收|上线|部署|开发|测试)阶段|(?:phase|stage)\s*(\d+)"
)
_OVERALL = re.compile(
    r"跨(?:期|阶段)|(?:全|整|总|整个)(?:期|项目|体|单|程|盘)|(?:合并|总体|合起来|加起来)|"
    r"(?:[两二三各]个?(?:期|阶段)|项目)(?:一起|合计|总计|总共|总预算)|按(?:总额|总量|合计)|overall"
)
_SUM = re.compile(
    r"合计|总计|共计|小计|总支出|总实耗|净支出|加起来|合起来|共花|合共|total"
)
_RATE = re.compile(
    r"(?:预算|工时|成本|经费)(?:执行|利用|消耗|使用|完成|达成)率|预算占比|占预算|预算的|budget utili[sz]ation"
)
_SPLIT = re.compile(r"[,。;?!\n]|(?:但|不过|其中)|(?<=元)和(?=实际)")


def _outside(q):
    # A location may also be the subject of a budget, e.g. 门店预算. Do not
    # treat an incidental site count as a veto when cost evidence is explicit.
    monetary_pair = (
        _CASH.search(q)
        and _PLAN.search(q)
        and re.search(
            r"实付|实耗|花了|开销|实支|支出|实际(?:费用|成本)|实际\s*\d+元", q
        )
    )
    if re.search(r"同比|环比|转化率|人头|人数|门店数", q):
        return True
    if _VOLUME.search(q) and not monetary_pair:
        return True
    return bool(_COUNTED.search(q) and not (_EFFORT.search(q) or monetary_pair))


@dataclass
class _Book:
    plan: list = field(default_factory=list)
    items: list = field(default_factory=list)
    totals: list = field(default_factory=list)
    revised: bool = False
    error: str = ""

    def add(self, role, value, prefix):
        if role == "revise":
            if not _APPROVAL.search(prefix):
                self.error = "plan"
                return
            # A new cap replaces the old plan. An approved delta modifies it.
            delta = re.search(
                r"调增|调减|上调|下调|追加|削减|核减|增批|追批|补批|再批|又批", prefix
            )
            if delta and not re.search(r"至|到|为", prefix[delta.end() :]):
                if len(self.plan) != 1:
                    self.error = "plan"
                    return
                old = self.plan[0]
                if value.unit == "percent":
                    value = _Value(old.amount * Fraction(value.amount, 100), old.unit)
                if old.unit and value.unit and old.unit != value.unit:
                    self.error = "unit"
                    return
                sign = -1 if re.search(r"减|下调", delta[0]) else 1
                value = _Value(old.amount + sign * value.amount, old.unit or value.unit)
            self.plan = [value]
            self.revised = True
        elif role == "plan":
            self.plan.append(value)
        elif role == "total":
            self.totals.append(value)
        elif role == "refund":
            if not self.items:
                self.error = "sum"
                return
            if value.unit == "percent":
                if len(self.items) != 1:
                    self.error = "ratio"
                    return
                paid = self.items[0]
                value = _Value(paid.amount * Fraction(value.amount, 100), paid.unit)
            self.items.append(_Value(-value.amount, value.unit))
        else:
            self.items.append(value)

    def reconcile(self):
        if self.error:
            return self.error
        values = self.plan + self.items + self.totals
        units = {v.unit for v in values if v.unit}
        if len(units) > 1 or units & {"staff", "percent", "incompatible"}:
            return "unit"
        if units & (set(_CURRENCY) - {"CNY"}) and not all(v.unit for v in values):
            return "unit"
        plans = {v.amount for v in self.plan}
        totals = {v.amount for v in self.totals}
        if len(plans) > 1:
            return "plan"
        if len(totals) > 1:
            return "sum"
        actual = sum((v.amount for v in self.items), Fraction())
        if totals and self.items and actual not in totals:
            return "sum"
        if not plans or not (totals or self.items):
            return "partial"
        return (
            "equal"
            if (next(iter(totals)) if totals else actual) in plans
            else "different"
        )


def _role(part, last):
    if _REFUND.search(part) or "退费" in part:
        return "refund"
    if _REVISION.search(part):
        return "revise"
    if _PLAN.search(part) and not re.search(r"占预算|预算的", part):
        return "plan"
    if _SUM.search(part):
        return "total"
    if _ACTUAL.search(part) or re.search(
        r"住宿|机票|差旅|材料|餐饮|交通|服务费|税款|运维|开发|测试|前端|后端|"
        r"加上|另外|另付|再付|各|分别|每个月|每月|补了|补付",
        part,
    ):
        return "actual"
    return last if re.match(r"^[+、]", part) else ""


def _values(part):
    pairs = []
    for m in _MEASURE.finditer(part):
        tail = part[m.end() :]
        if not (m["unit"] or m["coin"]) and (
            _COUNT.match(tail)
            or re.match(
                r"个?(?:阶段|园区|月|年|位|区|组|地区|城市|家|种|处|遍|名|角|分钱|栏|刻|版|点|件事)",
                tail,
            )
        ):
            continue
        if (
            m["num"] == "一"
            and not m["unit"]
            and not m["scale"]
            and re.match(r"下|眼|起|样|致|共|点|对|分", tail)
        ):
            continue
        v = _exact(m)
        if tail.startswith("成"):
            v = _Value(v.amount * 10, "percent")
        pairs.append((m, v))
    if not pairs:
        return []
    result = [pairs[0][1]]
    for (prev, _), (m, v) in itertools.pairwise(pairs):
        join = part[prev.end() : m.start()]
        if re.search(r"[×*x]|各|每人|工作|干了?|做了?", join):
            result[-1] = _multiply(result[-1], v)
        elif re.search(r"[-−~至或到]", join):
            return [_Value(0, "incompatible")]
        else:
            result.append(v)
    return result


def _prepare_text(q):
    q = _prepare(q)
    q = re.sub(
        rf"({_NUMBER})个半(人月|人日|天)", lambda m: f"{_number(m[1])}.5{m[2]}", q
    )
    q = _SPAN.sub(_half, q)
    q = re.sub(r"(?:一|1)刻钟?", "15分钟", q)
    q = re.sub(r"半个?(小时|人时|工时|天|人天)", r"0.5\1", q)
    q = re.sub(rf"({_NUMBER})个半(?=[。;,]|$)", lambda m: f"{_number(m[1])}.5", q)
    return q.replace("整天", "天").replace("一共", "共")


def _ledger(q):
    book = _Book()
    month = re.search(
        rf"(?:每人月|一人月|1人月)(?:按|算|计|为|折合|=)?({_NUMBER})个?人[天日]", q
    )
    days = _number(month[1]) if month else None
    if month:
        q = q[: month.start()] + q[month.end() :]
        if not 0 < days <= 31:
            book.error = "unit"
    day = re.search(
        rf"(?:一天|每天|每人天|一人天|1人天)(?:按|算|计|为|折合|=)?({_NUMBER})(?:个)?(?:小时|工时)",
        q,
    )
    hours = _number(day[1]) if day else None
    if day:
        q = q[: day.start()] + q[day.end() :]
        if not 0 < hours <= 24:
            book.error = "unit"
    if "单人" in q:
        # Explicit individual half-day entries, not a fractional duration.
        q = re.sub(
            r"([一二三四五六七八九十]+)个半天",
            lambda m: f"{_number(m[1]) // 2}.{5 if _number(m[1]) % 2 else 0}天",
            q,
        )
    # A declaration followed by an itemization is one total, not a new cost.
    q = re.sub(
        r"((?:实付|实际|实耗|支出|花了)[^,。;]{1,15})[,;]?其中", r"合计\1,其中", q
    )
    q = re.sub(r"(?<=[元时天日万千百块\d])=(?=[\d零一二三四五六七八九十])", ",合计", q)
    q = _prepare_text(q)
    q = re.sub(
        r"(?<=[\d万千百元块时日月天])(?=实际|实耗|实付|预算|合计|总计|已批|正式)",
        ",",
        q,
    )
    last = ""
    plan_periods = set()
    actual_periods = set()
    for part in _SPLIT.split(q):
        if not part or re.search(r"偏差|差额|差异|结余|余额|执行率|同比|环比", part):
            continue
        if re.search(r"少写|省下|省了|节约|省掉", part) and not _PLAN.search(part):
            continue
        # Period labels are keys, never quantities. Summing is only allowed
        # for different periods and an explicit aggregate or closed ledger.
        period = re.search(
            r"(?:上半|下半)(?:年|月)|^(?:[一二三四五六七八九十]{1,2}|1[0-2]|[1-9])月",
            part,
        )
        if period:
            part = part[: period.start()] + part[period.end() :]
        role = _role(part, last)
        if period:
            role = role or (last if last == "actual" else "")
            periods = plan_periods if role == "plan" else actual_periods
            if period[0] in periods:
                book.error = "sum"
            periods.add(period[0])
        if role == "total":
            part = re.sub(r"(?:[一二三四五六七八九十]+)个?半(?:年|月)段", "", part)
        if not role:
            continue
        staff = re.search(rf"({_NUMBER})位(?:一人)?(?:也)?各", part)
        if staff:
            part = part[staff.end() :]
        values = _values(part)
        if len(values) == 1 and (staff or re.search(r"组(?:和|与).{1,8}组各", part)):
            factor = _number(staff[1]) if staff else 2
            values = [_Value(values[0].amount * factor, values[0].unit)]
        if (
            role == "plan"
            and _ACTUAL.search(part)
            and re.search(r"都写|都记|均填|都填|都用了|均用了|均投入|都是|均为", part)
        ):
            book.items.extend(values)
        if not values:
            continue
        if role == "revise" and len(values) > 1 and re.search(r"从|由", part):
            values = values[-1:]
        if len(values) > 1 and not (
            re.search(r"和|与|及|加|另|再|又|、|\+|分别|小时.+分钟", part)
        ):
            book.error = "sum"
            continue
        if len(values) > 1 and role in ("plan", "total"):
            if len({v.unit for v in values if v.unit}) > 1:
                book.error = "unit"
            values = [
                _Value(
                    sum(v.amount for v in values),
                    next((v.unit for v in values if v.unit), ""),
                )
            ]
        for value in values:
            if value.per:
                book.error = "unit"
            if days and value.unit == "person-month":
                value = _Value(value.amount * days, "person-day")
            if hours and value.unit in ("person-day", "day"):
                value = _Value(value.amount * hours, "hour")
            if value.unit == "day" and "单人" in q:
                value = _Value(value.amount, "person-day")
            if "每月" in part or "每个月" in part:
                count = re.search(rf"({_NUMBER})个月", part)
                if "半年" in part:
                    value = _Value(value.amount * 6, value.unit)
                elif count:
                    value = _Value(value.amount * _number(count[1]), value.unit)
                else:
                    book.error = "unit"
            book.add(role, value, part)
        last = role
    if len(plan_periods) == len(book.plan) > 1 and book.totals:
        units = {v.unit for v in book.plan if v.unit}
        if len(units) > 1:
            book.error = "unit"
        book.plan = [_Value(sum(v.amount for v in book.plan), next(iter(units), ""))]
    if (
        len(actual_periods) > 1
        and not book.totals
        and not re.search(r"已结清|关账|全报齐|全部结算|齐了", q)
    ):
        book.error = "sum"
    return book


def _phase_review(q):
    markers = list(_STAGE.finditer(q))
    if len(markers) < 2:
        return None
    phases = {}
    prefix = q[: markers[0].start()]
    whole = q
    # A final project-wide total is not an extra item in the last phase.
    last_phase = markers[-1].end()
    suffix = re.search(
        r"[,;。](?=跨期|跨阶段|全项目|整单|总体|合并|整个项目|项目合计)", q[last_phase:]
    )
    if suffix:
        end = last_phase + suffix.start()
        prefix += q[end:]
        q = q[:end]
    wanted = None
    for i, m in enumerate(markers):
        name = next(g for g in m.groups() if g)
        if re.search(
            r"只(?:看|查|比|算|核对)|单看|仅看", q[max(0, m.start() - 4) : m.start()]
        ):
            wanted = name
        end = markers[i + 1].start() if i + 1 < len(markers) else len(q)
        body = q[m.end() : end]
        if re.search(
            r"下次|怎么估|该估|估计得|要配|该配|怎么算|得投|得多少", body
        ) and not _ACTUAL.search(body):
            continue
        if _MEASURE.search(body) or _PENDING_COST.search(body):
            phases[name] = phases.get(name, "") + "," + body
    if wanted:
        if wanted not in phases:
            return _answer("phase")
        segment = phases[wanted]
        if _PENDING_COST.search(segment) or _PENDING.search(segment):
            return _answer("pending")
        return _answer(_ledger(segment).reconcile())
    if len(phases) < 2:
        return None
    if _PENDING_COST.search(whole) or _PENDING.search(whole):
        return _answer("pending")
    ledgers = [_ledger(body) for body in phases.values()]
    if _OVERALL.search(whole) or (
        _PLAN.search(prefix) and all(not b.plan for b in ledgers)
    ):
        combined = _ledger(prefix)
        for b in ledgers:
            result = b.reconcile()
            if result not in ("equal", "different", "partial") or not (
                b.items or b.totals
            ):
                return _answer("phase")
            combined.items.extend(b.totals[:1] or b.items)
        if not combined.plan:
            if not all(b.plan for b in ledgers):
                return _answer("phase")
            units = {b.plan[0].unit for b in ledgers if b.plan[0].unit}
            if len(units) > 1:
                return _answer("unit")
            combined.plan = [
                _Value(sum(b.plan[0].amount for b in ledgers), next(iter(units), ""))
            ]
        return _answer(combined.reconcile(), basis="按项目合计核对各阶段计划和实耗")
    results = {b.reconcile() for b in ledgers}
    if results <= {"equal", "different"} and (
        len(results) == 1 or re.search(r"分别|逐期|逐阶段|各期|都|每期", q)
    ):
        return _answer(
            "different" if "different" in results else "equal",
            basis="各阶段分别核对，未跨期抵销",
        )
    return _answer("phase")


def _percentage(q, book):
    if "%" not in q or not _RATE.search(q):
        return None
    if re.search(r"目标|预计|预测|预期|拟定|争取|暂按|能否|是否|将达", q):
        return _answer("ratio")
    rates = [_exact(m).amount for m in _MEASURE.finditer(q) if m["unit"] == "%"]
    if len(rates) != 1:
        return _answer("ratio")
    result = "equal" if rates[0] == 100 else "different"
    if len(book.plan) == len(book.items) == 1 and not book.totals:
        plan, actual = book.plan[0], book.items[0]
        if actual.unit != "percent" and (
            not plan.amount or plan.amount * rates[0] != actual.amount * 100
        ):
            return _answer("ratio")
    return _answer(result, basis="按明确的预算执行比例核对")


def _offsets(q):
    """Only net signed differences for a stated, complete set of items."""
    if not re.search(r"就这|仅这|合计|总开销|总支出|总工时|总成本", q):
        return None
    terms = []
    for part in _SPLIT.split(q):
        change = re.search(
            r"比(?:原)?(?:计划|预算)(多|少|高|低)(?:了|花了?|用[了掉]?)?", part
        )
        if not change:
            continue
        v = _values(part[change.end() :])
        if len(v) != 1 or v[0].unit in {"percent", "staff", "incompatible"} or v[0].per:
            return _answer("unit")
        terms.append((v[0], 1 if change[1] in "多高" else -1))
    if len(terms) < 2:
        return None
    if len(re.findall(r"比(?:原)?(?:计划|预算)", q)) != len(terms):
        return _answer("sum")
    if not re.search(r"(?:就|仅)这|一分不差|全部(?:项目|费用|明细)|都齐了|已关账", q):
        return _answer("sum")
    if len({v.unit for v, sign in terms}) > 1:
        return _answer("unit")
    net = sum(v.amount * sign for v, sign in terms)
    if net and re.search(r"不差|持平|打平", q):
        return _answer("sum")
    return _answer("different" if net else "equal", basis="按同口径的各项增减额核对")


def review(text: str, previous: dict) -> dict:
    """Refine route(...)[comparison] without echoing or mutating source data."""
    q = _normalized(
        re.sub(r"两(?:个阶段|期)(?=合计|总计|总预算|共计|一起)", "跨期", text)
    )
    if len(q) > 4096 or re.search(
        r"\d{40}|[零一二三四五六七八九十百千万亿]{40}|\d[eE][+-]?\d|∞|(?<![a-z])(?:nan|inf(?:inity)?)(?![a-z])",
        q,
    ):
        return _answer("partial")
    prior = previous.get("status", "absent")
    if prior not in ("equal", "different", "absent", "ambiguous"):
        prior = "absent"
    if (
        previous.get("basis") == "已排除持平判断"
        or _IGNORE.search(q)
        and re.search(r"(?:不看|别看|忽略|排除|不查)(?:预算|持平|实耗)", q)
    ):
        return _answer("absent", "unknown")
    if _outside(q):
        return _answer("absent", "outside", "该指标不属于预算与实耗比较")
    if not (
        _BUDGET.search(q)
        or _PLAN.search(q)
        and (_ACTUAL.search(q) or _MEASURE.search(q))
        or prior in ("equal", "different")
    ):
        return _answer("absent", "unknown")
    q = re.sub(r"(?<![a-z])\s+|\s+(?![a-z])", "", q)
    if _INEXACT.search(q) or re.search(
        r"上限|下限|封顶|大致|约等于|暂定|估摸|差不离", q
    ):
        return _answer("partial")
    # Do not allow a percent or textual equality to override mixed currencies.
    denominations = {
        _exact(m).unit for m in _MEASURE.finditer(q) if m["coin"] or m["unit"]
    }
    if (
        len(denominations.intersection(_CURRENCY)) > 1
        or "incompatible" in denominations
    ):
        return _answer("unit")
    phase = _phase_review(q)
    if phase:
        return phase
    # A delayed permit is unrelated to the settlement of completed work.
    pending_text = re.sub(
        r"(?:保函|通行证|进场证|许可证|白名单|访问权限)(?:还|尚)?没(?:有)?(?:出|开|批|下来)",
        "",
        q,
    )
    if _PENDING_COST.search(q) or _PENDING.search(
        re.sub(r"计划的?一半", "半数", pending_text)
    ):
        return _answer("pending")
    if re.search(
        r"(?:拟|建议|申请|计划|尚未).{0,6}(?:调[整增减]|追加|变更|改为)|未获批|未批|未通过",
        q,
    ):
        return _answer("plan")
    if re.search(r"退款|退费", q) and not re.search(
        r"已退|已收|到账|收到|退了|退回|已入账|已结清|已完成", q
    ):
        return _answer("pending")
    if re.search(
        r"不是|并非|未用|并未|不等于|不一样|不一致|没说|[-−负]\d|单价|费率", q
    ):
        return _answer("partial" if prior == "ambiguous" else prior)
    changes = _offsets(q)
    if changes:
        return changes
    book = _ledger(q)
    pct = _percentage(q, book)
    if pct:
        return pct
    status = book.reconcile()
    if _REVISION.search(q):
        if not book.revised:
            return _answer("plan")
        return _answer(status, basis="按正式调整后的预算核对实耗")
    if book.totals and book.items:
        return _answer(status, basis="分项与合计交叉核对，合计只计一次")
    # Confirm a linguistic equality only in the absence of conflicting
    # measurements. A unit in "一小时不差" is idiomatic, not time spent.
    if (
        status == "partial"
        and _PLAN.search(q)
        and not re.search(
            r"是否|会不会|不一定|不确定|能否|可能|相差|差额|超[出了]|不符|不能", q
        )
    ):
        if (
            re.search(r"(?:正好|恰好|刚好)等于(?:原)?计划(?:工时|成本|投入)", q)
            and not book.plan
            and not book.items
        ):
            return _answer("equal")
        if (
            (
                re.search(r"一(?:个?小时|工时|分|人天|元)(?:都|也)?不差", q)
                and not book.items
                and not book.totals
            )
            and len(book.plan) <= 1
            and re.search(r"结算|核[的算]|盘完|实耗|实际|验收|结项", q)
        ):
            return _answer("equal")
        if re.search(
            r"(?:刚好|正好|恰好)(?:花|用)(?:完|掉|了)(?:剩下|剩余)的?全部(?:预算|额度)",
            q,
        ) and re.search(r"结清|核销完|已关账", q):
            return _answer("equal")
    if (
        len(book.items) >= 2
        and re.search(r"关账|已结清", q)
        and re.search(r"[一二三四五六七八九十0-9]月", q)
    ):
        return _answer(status, basis="按已关账的分期明细核对")
    if prior in ("equal", "different"):
        if re.search(
            r"另付|补付|另支|退款|退回|退了|[+]|调减|按每天|每天按|一天按|一刻钟|每个月|每人月|结项一核",
            q,
        ):
            if status in ("equal", "different") and len(book.plan) == 1:
                return _answer(status, basis="按分项净额或明示换算核对")
            if book.error:
                return _answer(book.error)
        return _answer(prior)
    if (
        status == "equal"
        and re.search(r"关账|已结清", q)
        and len(book.items) >= 2
        and re.search(r"结余(?:吗|多少)", q)
    ):
        return _answer(status, basis="按已关账的分期明细核对")
    if re.search(
        r"偏差|差异|差额|结余|不符|矛盾|超支|没超|没花|多花|少花|不是|比.*多|比.*少", q
    ) and not re.search(r"(?:偏差|差额|差异).{0,6}(?:怎么|多少|吗|吧|填|写)", q):
        return _answer("partial")
    if status == "different" and re.search(r"持平|一样|相等|相同|一致|打平", q):
        return _answer("sum")
    if status in ("equal", "different"):
        if (
            re.search(r"还[有剩]|另有|余款|不含|另需|另外还有", q)
            and not re.search(r"已结清|账结清|全报齐", q)
            and not _COUNTED.search(q)
        ):
            return _answer("sum")
        return _answer(status, basis="按明确的计划和实际分项核对")
    if _PLAN.search(q) and re.search(r"丝毫不差|刚好全用光|刚好全用了|恰好全用完", q):
        return _answer("equal", basis="明确说明计划量已恰好用完")
    if prior == "absent" and status == "partial" and not _BUDGET.search(q):
        return _answer("absent", "unknown")
    return _answer(status)
