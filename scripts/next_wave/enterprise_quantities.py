"""Conservative additions to the plan/actual comparison. Never return source text."""

import re

from enterprise_balance import (
    _ACTUAL,
    _CURRENCY,
    _DIFFERENT,
    _IGNORE,
    _INEXACT,
    _MEASURE,
    _NUMBER,
    _PLAN,
    _normalized,
    _read,
    _Value,
)

_UNCERTAIN = {"status": "ambiguous", "basis": "实耗未确定或数量口径不一致"}
_EQUAL = {"status": "equal", "basis": "明确的计划量与实耗量相等"}
_DIFFERENT_AMOUNT = {"status": "different", "basis": "计划量与实耗量不同"}
_PENDING = re.compile(
    rf"(?:{_ACTUAL})(?:支出|费用|投入|成本)?(?:也|还|才)?(?:是否|能否|会不会|打算|准备|计划|要投|要用|要花|超出|超过|多出|少了)|"
    rf"(?:{_ACTUAL})[^,。;?偏差]{{0,12}}(?:[0-9零一二三四五六七八九十百千万亿](?:元|块|人月|人天|小时|工时)?|这个数|那个数)(?:了|的)?(?:吗|么)|"
    r"未发生|没算|没结清|没齐|没报完|未报|未结|待结|未出|未核|未决|未付|还不知道|无法确定|要是|如果|假如|假设|"
    r"不清楚|没法确定|未定|待定|未确认|尚不|还不确定|不确定|还没(?:有)?(?:出|报|齐|算|结|核|对|发生|付)|"
    r"没(?:有)?(?:报齐|结清|算完|核完|到账|出账|对完|报完|结算|发生)|尚未|暂未|待核|待确认|"
    r"可能|也许|或许|预计会|预计将|预计能|将会|到时会|将要|有望|还要花|准备花|预计要花|"
    r"(?:实际|实耗|最后|结算|最终)(?:开销|金额|花费|成本|支出|投入)?(?:预计|预估|预测|估计|将|会用|会花|应该|可能)|"
    r"(?:预计|估计|预估|预测)(?:实际|实耗|最后|最终|结算)|"
    r"(?:明天|下月|未来|下周|届时).{0,10}(?:用|花|支出|结算|实耗|一样|持平)|"
    r"\b(?:pending|unknown|might|could|will|expected to|not yet)\b"
)
_QUESTION = re.compile(
    r"(?:是否|能否|能不能|会不会|会否|能先说|可以说|可否|能说|能先写|不知).{0,15}(?:相同|一样|一致|相等|持平|等于|吻合|对得上|用完|打平)|"
    r"(?:一样|一致|持平|相等|吻合|打平|用完)(?:了|的)?(?:吗|么|吧)|"
    r"(?:偏差|差额|差异)(?:率)?(?:是否|能否|能不能|会不会)(?:为|是)?零"
)
_PLAN_LABEL = (
    rf"{_PLAN}|打算(?:花|投|用)|定了|定的是|排了|排给|配了|安排了|分配了|盘子是"
)
_ACTUAL_LABEL = rf"{_ACTUAL}|(?:收尾|结束|完工)(?:时)?(?:核|算|查)|核下来|报销了|报了|付出去|(?:发票|账单)(?:加|合)起来|分别用(?=\s*[0-9零一二三四五六七八九十])"
_LABELS = re.compile(rf"(?P<plan>{_PLAN_LABEL})|(?P<actual>{_ACTUAL_LABEL})")
_STAFF = re.compile(
    rf"(?P<n>{_NUMBER})\s*个?人\s*(?:各|每人)(?:做满|做了?|干了?|工作了?|投入了?|用了?)?"
    rf"\s*(?P<d>{_NUMBER})\s*个?(?P<unit>工作日|天|日|周|月|小时)"
)
_COUNTER = re.compile(
    r"\s*个?(?:期|件|项|轮|端|家|个?城市|次|个?地区|笔|栏|张|分不|分没|块怎么|遍|站|样|致|份|场|台|单|套|个?项目|页|功能|批|个?站点|个?客户)"
)
_BLOCK = re.compile(
    rf"(?:偏差|差额|差异|结余|余额)(?:为|是|有|率)?\s*(?:{_NUMBER})|"
    r"单价|费率|利率|税率|每(?:天|月|小时)|报价|合同额|付款额|收款|回款|实收|利润|同比|环比|"
    r"多花|少花|额外|另有|还有一笔|另加|仅供|不是|不等于|不一致|不一样|并未|未用|未花|未付|没用|没花|没付|余款|"
    r"[-~至—–]\s*[0-9零一二三四五六七八九十]|[×*/%]|或是|或者|(?:余|多)(?:万|元|人天|小时)"
)
_SAME = re.compile(
    r"(?:刚好|恰好|正好|正是|就是|也是)(?:也|还)?(?:是|为)?(?:这|那)(?:个数|笔钱|个金额|个量)"
)
_LINK = re.compile(
    r"(?:正好|刚好|恰好|恰巧|正是|就是)(?:还|也)?(?:是|为|用掉|用了|花了)?(?:原)?(?:计划|预算|预留|批复|核定)(?:的|里|里的)?\s*$"
)


def _short_scale(match):
    # 两万四 means 24,000. An explicit 零 (两万零四) must not be expanded.
    return match[1] + match[2] + {"万": "千", "千": "百", "百": "十"}[match[1]]


def _prepare(q):
    q = re.sub(
        r"(?<![.\d])(\d+)\s*万\s*(\d)(?![.\d千百十])",
        lambda m: str(int(m[1]) * 10000 + int(m[2]) * 1000),
        q,
    )
    q = re.sub(
        r"(?<=[零一二三四五六七八九])(万|千|百)\s*([一二三四五六七八九\d])(?![零一二三四五六七八九十百千万亿\d.])",
        _short_scale,
        q,
    )
    return re.sub(
        r"一(?:看|算|查|核|开始)|[那这]?一栏|一分不多一分不少|不多不少|[这那]?二件事|一遍",
        "",
        q,
    )


def _values(part):
    products = []
    for m in _STAFF.finditer(part):
        head = _read(_MEASURE.fullmatch(m["n"]))
        duration = _read(_MEASURE.fullmatch(m["d"]))
        unit = {"周": "person-week", "月": "person-month", "小时": "hour"}.get(
            m["unit"], "person-day"
        )
        products.append(_Value(head.amount * duration.amount, unit))
    part = _STAFF.sub("", part)
    for m in _MEASURE.finditer(part):
        tail = part[m.end() :].lstrip()
        if not m["unit"] and _COUNTER.match(tail):
            continue
        if (
            not m["unit"]
            and not m["coin"]
            and tail.startswith(
                ("周", "年", "个月", "张", "箱", "万", "千", "百", "亿", "块钱以外")
            )
        ):
            return None
        if (
            m["num"] == "一"
            and not m["unit"]
            and not m["scale"]
            and tail.startswith(("共", "起", "直", "点"))
        ):
            continue
        v = _read(m)
        if v.unit in ("staff", "incompatible", "percent") or v.per:
            return None
        products.append(v)
    if len(products) == 1:
        return products[0]
    if (
        len(products) == 2
        and re.search(r"分别|分二笔|二项合计", part)
        and re.search(r"和|加上|与|及|\+", part)
    ):
        a, b = products
        if not a.unit or not b.unit or a.unit == b.unit:
            return _Value(a.amount + b.amount, a.unit or b.unit)
    return None


def refine(raw, comparison):
    """Extend explicit role-labelled quantities only. Preserve unrelated comparisons."""
    q = _normalized(raw)
    status = comparison["status"]
    if re.search(
        r"营收|销售额|销量|营业额|营业收入|销售收入|到账|回款|收入|利润|出货量|成交额|收款|实收|\b(?:revenue|turnover|sales|receipts|profits)\b",
        q,
    ):
        return dict(_UNCERTAIN) if status == "equal" else comparison
    if _PENDING.search(q):
        return dict(_UNCERTAIN) if status == "equal" else comparison
    question = bool(_QUESTION.search(q)) and not (
        re.search(r"是否有.{0,30}(?:例子|单子|记录|项目|案例)", q)
        or re.search(r"执行率.{0,6}100(?:\.0+)?%|(?:刚好|恰好|正好)(?:用完|花完)", q)
    )
    if _INEXACT.search(q) or _BLOCK.search(q) or _IGNORE.search(q):
        return dict(_UNCERTAIN) if status == "equal" and question else comparison
    original = q
    q = _prepare(q)
    found = {"plan": [], "actual": []}
    shared = repeated = invalid = False
    previous = None
    for part in re.split(r"[,。;?！!]", q):
        labels = list(_LABELS.finditer(part))
        if not labels:
            if _SAME.search(part) and previous:
                repeated = True
            continue
        role = previous = labels[-1].lastgroup
        pair = len({m.lastgroup for m in labels}) == 2
        body = part[labels[0].end() :]
        if re.search(r"(?:偏差|差异|差额)(?:率)?(?:填|写|是否|那栏|怎么)", body):
            continue
        if "分别" in part[: labels[0].end()]:
            body = "分别" + body
        if _SAME.search(body) and not _MEASURE.search(body):
            repeated = True
            continue
        if pair and re.search(
            r"一(?:小时|人天|人日|人月|分钟|元|分)(?:都|也)?不差", body
        ):
            shared = True
            continue
        if not _MEASURE.search(body):
            continue
        value = _values(body)
        if not value:
            invalid = True
            continue
        if pair and _LINK.search(
            part[: _MEASURE.search(part, labels[0].end()).start()]
        ):
            shared = True
        found[role].append(value)
    plan, actual = found.values()
    if not invalid and len(plan) == len(actual) == 1:
        left, right = plan[0], actual[0]
        currency = {left.unit, right.unit} & set(_CURRENCY)
        if "" in (left.unit, right.unit) and currency - {"CNY"}:
            return dict(_UNCERTAIN)
        if left.unit and right.unit and left.unit != right.unit:
            return dict(_UNCERTAIN)
        if left.amount != right.amount:
            return dict(_DIFFERENT_AMOUNT)
        if (
            status != "different"
            or original != q
            and re.search(r"[万千百][一二三四五六七八九](?![十百千万亿])", original)
        ) and not _DIFFERENT.search(q):
            return dict(_EQUAL)
    if status == "equal":
        return dict(_UNCERTAIN) if question or (invalid and "分别" in q) else comparison
    if status == "different" or invalid or question or _DIFFERENT.search(q):
        return comparison
    if shared and len(plan) + len(actual) <= 1:
        return dict(_EQUAL)
    if (
        repeated
        and len(plan) + len(actual) == 1
        and re.search(_PLAN_LABEL, q)
        and re.search(_ACTUAL_LABEL, q)
    ):
        return dict(_EQUAL)
    return comparison
