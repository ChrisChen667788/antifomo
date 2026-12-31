"""Exact comparisons for a single allocation with dependent line items.

Only claim a comparison when a dependency is resolved locally. Keep the ordinary
quantity reader in charge of simple lists, exchange rates and open ledgers.
No input fragments or numeric values appear in the public explanations.
"""

import re
from dataclasses import dataclass
from fractions import Fraction

from enterprise_balance import _NUMBER, _normalized, _number
from enterprise_budget_review import _answer
from enterprise_itemized import _SPAN, _half
from enterprise_quantity import Book, Measure, Unresolved
from enterprise_quantity_flow import _BOUND, _META, _coverage, _guard, _preflight

_PLAN = re.compile(r"预算|额度|预留|原定|原批|核定|批[的了]|留了|给了|计划|报的是|排了")
_SPENT = re.compile(
    r"实[付款际耗做投]|给了|付清|收了钱|先付|另付|开支|支付|付了|已付|开销|支出|花[了去]|用了|记了|做了|结算|结清|工时|工作|报销|花费|用时"
)
_EXCLUDE = re.compile(
    r"美元|日元|欧元|港币|美金|港元|英镑|新币|汇率|折算|[a-z]{3}|[$€¥]|人员编制|回款|应收|实收|收入|利润|销售额|"
    r"示例|举例|假定|假如|引用|例如|若|预测|暂估|只[付算花]|仅[付算花]|没[付花用]|未[付批结]|尚未|"
    r"另[计算结]|还要|在途|漏[报记]|不计|不算|并非|排除|忽略|重复|累计|其中包含|已含|已包含|抵[了扣]|"
    r"订金抵|冲抵|退款中|申请|待[定批审退]|几乎|左右|接近|四舍五入|不同项目|不清楚|不确定|没[给写定说]|还没|"
    r"年度预算|月度预算|去年|上期|上月|今年|下月|明年|分期|分摊|阶梯|封顶|起步|税率未知|[+*/=−-]"
)
# Partial evidence is sometimes hidden behind an apparent exact total.
_GAPS = (
    (
        (
            r"(?:没记|未记|漏记|没有记录|记不清|没写|未写|不知道)[^。;,]{0,8}(?:多久|多长时间|时长|工时|几小时|多少小时)"
            r"|(?:工时|时长|耗时)[^。;,]{0,8}(?:没记|未记|漏记|缺失|不详|未知|没写|没找到)"
        ),
        "partial",
    ),
    (
        (
            r"(?:调减|调增|追加|加批|补批|削减|上调|下调|压缩)(?:了)?(?:预算|额度|工时|金额|数额)?"
            r"[^。;\d一二三四五六七八九十百千万]{0,16}(?:没看|看不|没记|不清|不详|不知|未知|缺失|模糊|糊了|丢了|未填|没填|空白)"
        ),
        "plan",
    ),
    (
        (
            r"(?:是否|有没有|要不要)(?:已)?(?:计入|包括|包含|算入|纳入|算在)[^。;]{0,16}(?:未定|没定|不清|不明|没说|未知|没确认)"
            r"|(?:不清楚|不知道|未明确|没确认|未确认)[^。;]{0,10}(?:是否|有没有|要不要)(?:计入|包括|包含|算入|纳入|算在)"
        ),
        "sum",
    ),
    (r"四舍五入|取整后|舍入后", "partial"),
    (
        r"(?:几[成折块件箱台个份张套次]|多少[个件台份次]|[、或还]是.{0,4}[次张件箱台套]).{0,16}(?:不清|没说|没写|未列|找不到|不知道|漏了|没拿到|不详)",
        "partial",
    ),
    (
        r"(?:算不算|包不包含|走.{1,8}还是|有没有算|含不含).{0,20}(?:不清|没定|未定|未知|不明|没说)|(?:没弄清|未确认|不确定).{0,10}(?:包不包含|算不算|是否含)",
        "sum",
    ),
    (
        r"(?:上期|去年|上月).{0,16}(?:没|缺|找不到)(?:有)?(?:上期|去年|上月).{0,5}(?:账|记录|数|表)",
        "plan",
    ),
)
_COUNT = "个人|人|名|位|周|天|单|笔|箱|站|次|场|张|套|台|个|件|份|班|区|个月|辆"
_ATOM = re.compile(
    rf"(?:(?P<den>{_NUMBER})分之)?(?P<num>{_NUMBER})(?P<scale>[千万亿])?"
    rf"(?P<unit>个?小时|人时|工时|分钟|元|块钱?|%|成|折|人日|{_COUNT})?"
    rf"(?:(?<=小时)(?P<min>{_NUMBER})分钟?)?"
)
_INC = re.compile("上调|调增|增批|追加|补批|加了原|调高|增加|加批|又批|再批|追批")
_DEC = re.compile("削[了减]|下调|调减|调低|砍[了掉]|转出|调走|减少|压缩|核减|缩减")
_DAY_RATE = re.compile(rf"每个?人[日天](?:按|计|算|折合?)?({_NUMBER})个?小时")
_REFUND = re.compile("退[还回了]|退款|返还|返利|拿回|退货|减了|扣除|冲减|补贴|赞助")
_TIME = ("小时", "个小时", "人时", "工时", "分钟")


def _amount(raw):
    # In spoken amounts the last place is often elided, e.g. 七千六.
    m = re.fullmatch(r"(.+[百千万])([一二三四五六七八九])", raw)
    if m:
        return (
            _number(m[1]) + _number(m[2]) * {"百": 10, "千": 100, "万": 1000}[m[1][-1]]
        )
    return _number(raw)


@dataclass(frozen=True)
class _Term:
    before: str
    n: Fraction
    unit: str


def _read(text):
    text = (
        _SPAN.sub(_half, text).replace("半小时", "0.5小时").replace("一半", "二分之一")
    )
    text = re.sub(
        r"(?:这|那)?[一二三四五六七八九十]+(?:类合计|项可以|项合计|轮工时|期账单|款合并|笔合计|种共|笔费用|轮合并|部分合并)",
        "·",
        text,
    )
    text = re.sub(r"第[一二三四五六七八九十\d]+(?:轮|笔|期|批|次|天)", "该轮", text)
    text = re.sub(
        r"一共|一次性|一起|一笔(?=\d)|一项|一下|一致|一样|一个数|同一|对一[下对]|一分不差|这[二三]项",
        "·",
        text,
    )
    text = re.sub(
        "这[一二三]次|这一项|这一笔|这一回|一回事|二项合计|二笔合起来|这一次|一季|一单$|一个样|二者|同一个|一模一样",
        "·",
        text,
    )
    text = re.sub(
        r"(?<![0-9])(?:1[0-2]|[1-9]|[一二三四五六七八九十])月(?!份?每|底|末|初|[0-9])|最后一班|其中一位|[二三]边|这一次",
        "·",
        text,
    )
    end = 0
    for m in _ATOM.finditer(text):
        before = text[end : m.start()]
        end = m.end()
        u = m["unit"] or ""
        value = (
            Fraction(_amount(m["num"]))
            * {"千": 1000, "万": 10000, "亿": 10**8, None: 1}[m["scale"]]
        )
        if m["den"]:
            denominator = _number(m["den"])
            if not denominator or u:
                raise Unresolved("ratio")
            value /= denominator
            u = "ratio"
        elif u in ("成", "%", "折"):
            value /= 100 if u == "%" or u == "折" and value >= 10 else 10
            u = "discount" if u == "折" else "ratio"
        elif u in _TIME:
            if u == "分钟":
                value /= 60
            if m["min"]:
                value += Fraction(_number(m["min"]), 60)
            u = "hour"
        elif u in ("元", "块", "块钱") or m["scale"] or "万" in m["num"]:
            u = "CNY"
        yield _Term(before, value, u)


def _dimension(u):
    return "人" if u in ("个人", "名", "位") else u


def _products(items, notes):
    """Reduce only explicitly distributed counts; a subtotal stays singular."""
    result = []
    allocated = {}
    while items:
        x = items.pop(0)
        if x.unit in ("", "CNY", "hour", "ratio", "discount"):
            if rate := re.search("每(天|周|月|箱|人|场|单|台)", x.before):
                if (
                    not result
                    and items
                    and _dimension(items[0].unit) == rate[1]
                    and re.search("一共|共计|合计|·", items[0].before)
                ):
                    count = items.pop(0)
                    x = _Term(x.before, x.n * count.n, x.unit)
                    notes.add("按明确数量和单价计算计划。")
                elif (
                    rate[1] in allocated
                    and len(result) == 1
                    and "实际" in x.before
                    and not re.search("变成|延长|缩短|改为|天数变|取消", x.before)
                ):
                    x = _Term(x.before, x.n * allocated[rate[1]], x.unit)
                    notes.add("核对计划与实际采用相同计量周期。")
                else:
                    return None
            result.append(x)
            continue
        u = _dimension(x.unit)
        if not x.n or x.n.denominator != 1:
            return None
        if (
            result
            and re.search("一?共|总共", x.before)
            and "每" + u in result[-1].before
        ):
            p = result.pop()
            result.append(_Term(p.before, p.n * x.n, p.unit))
            notes.add("按计划数量与每单位定额计算总预算。")
            continue
        if not items:
            return None
        y = items[0]
        if u in ("次", "笔") and x.before.endswith("分") and _SPENT.search(y.before):
            # An enumerated list already contains all installments.
            if x.n != len(items) or any(
                not re.fullmatch("和|、|及|与", z.before) for z in items[1:]
            ):
                raise Unresolved("sum")
            continue
        if re.search("分别|合计|共付|合起来", y.before):
            if _PLAN.search(y.before):
                return None
            if "分别" in y.before and x.n != len(items):
                return None
            continue
        if "每" + u not in y.before and "各" not in y.before:
            return None
        items.pop(0)
        if (
            _dimension(y.unit) == "人"
            and y.n > 0
            and y.n.denominator == 1
            and items
            and re.search("每人|各", items[0].before)
            and not re.search("合计|共计|总共", items[0].before)
        ):
            x = _Term(x.before, x.n * y.n, x.unit)
            y = items.pop(0)
        if y.unit not in ("", "hour", "CNY"):
            return None
        allocated[u] = x.n
        result.append(_Term(x.before + y.before, x.n * y.n, y.unit))
        notes.add("将明确逐份计量的数量与单价或时长相乘。")
    return result


def _compute(text, day_rate=None):
    notes = set()
    if day_rate:
        notes.add("按明确的每人日工时换算计划和调整量。")
    grouped = re.search("预算总和|总预算|预算合计", text)
    if grouped and "批预算" in text:
        labels = re.findall(rf"第({_NUMBER})批预算", text)
        expected = rf"(?:分成了?|分为)({_NUMBER})批|({_NUMBER})批(?=预算总和|预算合计)"
        declared = [_number(a or b) for a, b in re.findall(expected, text)]
        if labels and (
            sorted(map(_number, labels)) != list(range(1, len(labels) + 1))
            or any(count != len(labels) for count in declared)
        ):
            raise Unresolved("sum")
        text = re.sub(expected, "", text)
    raw = list(_read(text))
    if day_rate:
        raw = [
            _Term(t.before, t.n * day_rate, "hour") if t.unit == "人日" else t
            for t in raw
        ]
    if len(raw) < 3 or any(a.before.count("每") > 1 for a in raw):
        return None
    # Extra untyped terms can be narrative counts rather than money.
    if any(
        t.unit == ""
        and t.n < 10
        and not re.search(
            "买|付|扣|额|单价|每|价|花|用了|收入|支出|优惠|退|补贴|花费|实耗|另加",
            t.before,
        )
        for t in raw[1:]
    ):
        return None
    if re.search("同价|这个价|同样的价|单价不变", text):
        if (
            len(raw) < 4
            or raw[-1].unit != raw[-3].unit
            or "每" + raw[-1].unit not in raw[-2].before
        ):
            return None
        raw.append(raw[-2])
        notes.add("仅对明确沿用前一单价的同类数量复用单价。")
    terms = _products(raw, notes)
    if not terms or len(terms) < 2:
        return None
    # The reported work may precede the authorization. Move only one
    # unambiguous plan and its adjoining changes, never a mixed ledger.
    if not _PLAN.search(terms[0].before) and all(t.unit == "hour" for t in terms):
        plans = [
            i for i, t in enumerate(terms) if re.search("计划|原批|预算|核定", t.before)
        ]
        if len(plans) == 1 and _SPENT.search(terms[0].before):
            pos = plans[0]
            if (
                pos
                and all(
                    (_INC.search(t.before) or _DEC.search(t.before))
                    and not _SPENT.search(t.before)
                    for t in terms[pos + 1 :]
                )
                and not any(
                    _REFUND.search(t.before)
                    or _PLAN.search(t.before)
                    or re.search("每人日|其中|包含|总计|小计", t.before)
                    for t in terms[:pos]
                )
            ):
                terms = terms[pos:] + terms[:pos]
                notes.add("将先列出的实际投入与后列的计划、调额分开核对。")
    unit = terms[0].unit or "CNY"
    if unit not in ("hour", "CNY") or any(
        t.unit not in (unit, "ratio", "discount", "") for t in terms
    ):
        return None
    if unit == "hour" and any(not t.unit for t in terms):
        return None
    first, second = terms[:2]
    if not _PLAN.search(first.before + second.before) or (
        not _PLAN.search(first.before) and _SPENT.search(first.before)
    ):
        return None
    book = Book(Measure(first.n, unit))
    if grouped and "批预算" in text and "该轮预算" in first.before:
        while len(terms) > 2 and "该轮预算" in terms[1].before:
            if terms[1].unit != unit:
                return None
            book.amend(Measure(terms.pop(1).n, unit), 1)
            notes.add("按所问总额合并分批批复的预算。")
    elif (
        unit == "hour"
        and len(terms) > 2
        and re.fullmatch(r"[^,。;]{0,8}(?:和|及|与|、)", second.before)
        and not _SPENT.search(second.before)
        and not re.search("其中|包含|含|合计|分配|分给", second.before)
        and second.unit == unit
        and re.search("总人时|总工时|合计工时|整体用时", text)
    ):
        book.amend(Measure(terms.pop(1).n, unit), 1)
        notes.add("按所问总工时合并并列的计划分项。")
    if re.search("预算分[为成]|预算拆[为成]", first.before):
        if not re.search("整体|合并|合起来|总预算", text):
            return None
        while (
            len(terms) > 2 and "、" in terms[1].before and terms[1].unit in ("", unit)
        ):
            book.amend(Measure(terms.pop(1).n, unit), 1)
            notes.add("汇总可合并的分项预算后再取总额比例。")
    if not _SPENT.search("".join(t.before for t in terms[1:])) and not re.search(
        "就按.{0,6}付了|结清|已付清|收了钱|按每人.{1,6}结的|每笔.{1,6}钱都走完", text
    ):
        return None
    if re.search("同一笔|原本已含|预付款已冲|冲销后", text):
        return None
    if re.search("定金|押金", text) and re.search("尾款|退回|退还", text):
        notes.add("核对定金与尾款，已退押金从付款中扣除。")
    if re.search("补贴|赞助", text) and not re.search(
        "已.{0,6}到账|已.{0,12}打来|已收到", text
    ):
        return None
    if re.search("实际|花费|开销", text) and re.search(
        "已付.{0,5}确定待付|计进去|计入待付", text
    ):
        notes.add("按指定范围合并已付和金额已确定的待付款。")
    last = None
    credit = False
    for i, t in enumerate(terms[1:], 1):
        b, v = t.before, t.n
        if (
            not book.actual
            and (_DEC.search(b) or _INC.search(b))
            and not _SPENT.search(b)
        ):
            if re.search(
                "调[高低增减][到至为]|增加到|减少到|削减至|(?:压缩|缩减|再批|又批|加批)[到至为]",
                b,
            ):
                return None
            book.amend(
                Measure(v, "ratio" if t.unit == "ratio" else unit),
                -1 if _DEC.search(b) else 1,
            )
            notes.add("以增减后的获批额度为比较基准。")
            continue
        subtract = bool(_REFUND.search(b)) or credit and "另加" in b
        if t.unit == "discount":
            if not last or v > 1:
                return None
            if re.search("按.*该轮|按.*上[次轮]", b):
                v *= last
            elif re.search("标价|原价|定价", terms[i - 1].before):
                v = last * (1 - v)
                subtract = True
            else:
                return None
            notes.add("折扣只作用于对应原价，附加费用单独计入。")
        elif t.unit == "ratio":
            if re.search("预算的|额度的", b):
                v *= book.plan.value
                notes.add("按已核定的预算总额计算明确占用比例。")
            elif last and re.search("加税|再加|另加", b) and re.search("%的?税", text):
                v *= last
                notes.add("以未税价为基数补入明确的税额。")
            elif last and (
                re.search("之和的|实付的|购买金额的|上笔的", b)
                or re.search("费是.+的$", b)
            ):
                v *= last
                notes.add("按对应的实付基数计算分摊或补贴。")
            else:
                return None
        elif (
            i > 1
            and _PLAN.search(b)
            and not _SPENT.search(b)
            or book.actual
            and re.search("合计|总计|一共|其中|含在|包括", b)
        ):
            return None
        credit = subtract and bool(re.search("补贴|赞助", b))
        if subtract:
            notes.add("扣除已经退回或到账的金额。")
        book.post(Measure(v, unit), "subtract" if subtract else "add")
        last = v
    if re.search("定价|说定的|已确认金额", text) and re.search(
        "计进去|已付加定价|计入待付", text
    ):
        notes.add("按所问范围合并已付和价格确定的应付，不表示已经结清。")
    if not notes or not book.actual:
        return None
    return _answer(book.close()), [*sorted(notes), *book.steps]


def _pair(plan, actual, step):
    if plan < 0 or actual < 0:
        return None
    return _answer("equal" if plan == actual else "different"), [
        step,
        "统一计量口径，核对预算与实际的差额。",
    ]


def _allocation(text):
    """One explicit parent and its constrained children, without implicit conversion."""
    if re.search(
        "低于|少于|不够|打折|不含|未|退货|调额|折算|四舍五入|不详|还要|大概|估计|待付|尚|另付|不确定|没[有给]|跨[月日]|上月|去年|按天|上限|下限",
        text,
    ):
        return None
    xs = list(_read(text))
    amounts = [x.n for x in xs]
    units = [x.unit for x in xs]
    if len(xs) < 3:
        return None
    if (
        units[0] == "ratio"
        and re.search("上期.{0,4}(实耗|实际|支出|结算)的$", xs[0].before)
        and "上期" in xs[1].before
        and re.search("本期|这期|当期", xs[2].before)
        and units[1] in ("hour", "CNY")
        and len(set(units[1:])) == 1
        and not re.search("累计|总计|合计|其中|冲|退|折|调整|转入", text)
    ):
        return _pair(
            amounts[0] * amounts[1],
            sum(amounts[2:]),
            "按明确的上期实耗与比例确定本期额度。",
        )
    if (
        len(xs) == 4
        and units[0] in ("区", "组", "站", "人", "位", "家")
        and amounts[0] == 2
        and units[1] in ("hour", "CNY")
        and units[3] == units[1]
        and units[2] == "ratio"
        and "各" in xs[1].before
        and re.search("合并|合计|合起来|总计", text)
        and re.search("额度|预算", xs[2].before)
    ):
        sign = _direction(xs[2].before)
        if sign and not re.search("退|冲减|扣款", text):
            return _pair(
                2 * amounts[1],
                amounts[1] * (1 + sign * amounts[2]) + amounts[3],
                "各组分配相同，偏差比例只用于对应组。",
            )
    if (
        len(xs) in (4, 5)
        and units[:4] == ["hour", "hour", "ratio", "ratio"]
        and "、" in xs[1].before
        and re.search("整个|一共|总工时|合计|整体", text)
    ):
        delta = Fraction()
        for idx in range(2):
            base = xs[idx].before[-2:]
            clause = xs[idx + 2].before
            sign = _direction(clause)
            if not sign or len(base) < 2 or base not in clause:
                return None
            delta += xs[idx].n * sign * xs[idx + 2].n
        if len(xs) == 5:
            if units[4] != "hour" or not re.search("另|加|再", xs[4].before):
                return None
            delta += xs[4].n
        return _pair(
            sum(amounts[:2]),
            sum(amounts[:2]) + delta,
            "分别按各分项的原定工时计算增减量，再汇总。",
        )
    if (
        len(xs) in (4, 5)
        and units[1] in ("个", "个月")
        and re.search("半年|全年|季度", xs[1].before)
        and all("每月" in xs[i].before for i in (0, 2, 3))
        and all(units[i] in ("", "CNY") for i in (0, 2, 3))
        and re.search("后面|其余|剩下|余下|后续", xs[3].before)
    ):
        duration = 6 if "半年" in xs[1].before else 12 if "全年" in xs[1].before else 3
        if not 0 < amounts[1] < duration or amounts[1].denominator != 1:
            return None
        spent = amounts[1] * amounts[2] + (duration - amounts[1]) * amounts[3]
        if len(xs) == 5:
            if units[4] not in ("", "CNY") or not _REFUND.search(xs[4].before):
                return None
            spent -= amounts[4]
        return _pair(
            duration * amounts[0],
            spent,
            "按前后两段实际月数分别计费，已收到的返利只抵一次。",
        )
    if (
        len(xs) in (5, 6)
        and units[0] == "hour"
        and _dimension(units[1]) == "人"
        and units[2:5] == ["", "", "hour"]
        and re.search("下午|上午|早上", xs[2].before)
        and re.search("晚上|下午|上午", xs[3].before)
        and re.search("各休息|每人休息|都休息", xs[4].before)
    ):
        start, end = amounts[2:4]
        if not (
            1 <= start <= 12
            and 1 <= end <= 12
            and start.denominator == end.denominator == 1
            and amounts[1].denominator == 1
        ):
            return None
        if "下午" in xs[2].before and start < 12:
            start += 12
        if re.search("晚上|下午", xs[3].before) and end < 12:
            end += 12
        if start >= end or amounts[4] > end - start:
            return None
        work = (end - start - amounts[4]) * amounts[1]
        if len(xs) == 6:
            if (
                units[5] != "hour"
                or not re.search("另|额外", xs[5].before)
                or re.search("各|每", xs[5].before)
            ):
                return None
            work += amounts[5]
        return _pair(
            amounts[0],
            work,
            "每人净时长扣除各自休息后再乘人数，单独追加的工时只计一次。",
        )
    return None


def _direction(context):
    if re.search("少了|少用|低了?|减少|节约", context):
        return -1
    if re.search("多了|多用|高了?|增加|超了", context):
        return 1
    return 0


def resolve(raw):
    text = _normalized(raw).replace(" ", "")
    # The act of comparing figures is not an outstanding approval.
    text = re.sub("(?<![还仍尚正])在核对", "核对", text)
    if (
        not _PLAN.search(text)
        or _META.search(text)
        or re.search(
            "一个月后|定金已含|期间未|[~～]|差不多|折合|打比方|假设|草案|打算|拟定",
            text,
        )
    ):
        return None
    if (
        re.search("预算|额度|工时", text)
        and re.search("四舍五入|向上取整|向下取整", text)
        and re.search("精确|原始|真[的实]|到分钟|未取整", text)
    ):
        return _answer("partial"), ["取整后的合计无法证明原始值相等。"]
    if not _SPENT.search(text):
        return None
    if len(re.findall(_NUMBER, text)) < 2:
        return None
    if (
        re.search("(?<!不)含税|税后", text)
        and re.search("不含税|未税|税前", text)
        and not re.search(
            r"税率.{0,3}[零一二三四五六七八九十百点\d]+(?:\.\d+)?%|(?<!含)税[款额](?:为|是|共|计)?[零一二三四五六七八九十百千万亿\d]"
            r"|(?:百分之[零一二三四五六七八九十百点\d.]+|[零一二三四五六七八九十百点\d]+(?:\.\d+)?%)(?:的|加|补足|计|增值|另加|为)?税",
            text,
        )
    ):
        return dict(
            _answer("partial"),
            basis="税额口径不同",
            clarify="请补充税额或统一为同一含税口径后再比较。",
        ), ["税前税后不可直接比较。"]
    for pattern, code in _GAPS:
        if re.search(pattern, text):
            answer = _answer(code)
            return answer, ["暂停合并。" + answer["basis"] + "。"]
    confirmed_due = re.search("已付.{0,5}确定待付|计进去|计入待付", text) and re.search(
        "结算价定了|说定的|已定价|已确认金额", text
    )
    if confirmed_due:
        text = re.sub("还没给钱|确定待付", "定价", text)
    if re.search(
        "驳回|拒绝|未批准|否决|作废|未通过|没有批准|还在审批|撤销|人均|多退少补|预计|假设|计划外|原价.*另.*折|没退|未退|未到|另付.*没|另有.*没|未报|未入账|未到账|未完成|不含.{0,6}费用|前期.*后期.*分别|要是|如果|还需|不包括|正在|尚有|没有退|并没有|先后批|跨项目|到账前",
        text,
    ):
        return None
    if (
        not _BOUND.search(text)
        and not _EXCLUDE.search(
            text.replace("上期", "")
            if re.search("上期.{0,4}(?:实耗|实际|支出|结算)的", text)
            else text
        )
        and not _preflight(text)
    ):
        try:
            _coverage(text)
            _guard(text.replace("上期", "").replace("这期", ""))
            answer = _allocation(text)
            if answer:
                return answer
        except Unresolved:
            return None
    day_rate = None
    if re.search("人日|人天", text) and re.search(
        "调减|减了|核减|加批|补批|追加", text
    ):
        rates = _DAY_RATE.findall(text)
        if len(rates) != 1 or not 0 < _number(rates[0]) <= 24:
            return None
        day_rate = _number(rates[0])
        text = _DAY_RATE.sub("", text)
        text = re.sub("个?人[日天]", "人日", text)
        text = re.sub(r"(?<![\d一二三四五六七八九十])半人日", "0.5人日", text)
        text = re.sub(r"(取消|删去|移除)一个(?=环节|步骤|阶段|任务)", r"\1", text)
        text = re.sub(
            r"减了(?=(?:\d+(?:\.\d+)?|[一二三四五六七八九十]+)人日)", "调减", text
        )
    if (
        _EXCLUDE.search(text)
        or _BOUND.search(text)
        or re.search("每.+?价未|人月|点到|点干|[零一二三四五六七八九十]点钟", text)
        or not day_rate
        and re.search("人日|人天", text)
    ):
        return None
    try:
        _coverage(text)
        _guard(text)
        if _preflight(text):
            return None
        return _compute(text, day_rate)
    except Unresolved:
        return None
