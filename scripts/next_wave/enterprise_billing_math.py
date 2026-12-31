"""Closed, exact billing equations. No guessing a missing rate, unit or settlement."""

import re
from collections import defaultdict
from fractions import Fraction

from enterprise_balance import _INEXACT, _MEASURE, _NUMBER, _normalized, _number
from enterprise_budget_review import _PENDING_COST, _answer
from enterprise_itemized import _exact
from enterprise_quantities import _PENDING, _prepare

# Match only a full dimensional signature. Extra amounts, including a declared
# total, prevent a partial equation from being treated as a complete comparison.
_MARK = {
    "CNY": "C",
    "hour": "H",
    "person-day": "D",
    "percent": "P",
    "USD": "U",
    "EUR": "E",
}
_PLAN = r"(?:批了|批的|原批|留了|核了|安排了|核定|原定|计划|预算|预留|额度|排了)"
_PAID = r"(?:实付|实际|已付|花了|花掉|付了|刷了|支付|结算|结了|扣款|支出|付清)"
_CLOSED = r"(?:关账|结清|结账|已入账|封账|付款|付清|全[部都]|已核完|已锁定|结算)"
_BLOCK = re.compile(
    r"预计|预测|大概|假设|暂按|上限|下限|拟调|可能|将要|计划中|未批|未获|申请中|"
    r"没报|漏报|漏记|没录|另算|另收|另有支出|不确定|未计入|暂不|先不|不含运费|"
    r"不算|不计入|忽略|排除|不考虑|还在等退款|退款中|没退|尚欠|待定|同比|转化率|"
    r"未结|结算待|汇率待|没到账|退款中|正在退|没算|不确定|未确定|不清楚|未支付|办理中|未入账|预计退款|未清|尚在|欠款|在途|另加|另付|另有|尚有|其他费用未|费用另|还有一笔|退款在途|未到账|未收齐|待退|未申报|不确定|报完了吗|尚未|未完|没结|待报|待补|结算中|预付|未报|报销中|未付|未出|未核|(?<![a-z])[+-]\d|"
    r"\d[eE][+-]?\d|\d{35}|[零一二三四五六七八九十百千万亿]{35}|[<>]"
)


def _result(plan, actual, basis):
    if min(plan, actual) < 0:
        return None
    return _answer("equal" if plan == actual else "different", basis=basis)


def _tokens(q):
    fields = defaultdict(list)
    order = []

    def capture(m):
        value = _exact(m)
        unit = value.unit
        if not unit and (m["scale"] in ("万", "亿") or m["num"].endswith(("万", "亿"))):
            unit = "CNY"
        if not unit or unit == "day":
            # Quantities such as number of classes and clock times are
            # consumed only by a matching frequency or clock equation.
            return m[0]
        code = _MARK.get(unit, "?") if not value.per else "?"
        fields[code].append(Fraction(value.amount))
        order.append(code)
        return "<" + code + ">"

    return _MEASURE.sub(capture, q), "".join(order), fields


def _price_lines(q, money):
    pair = re.compile(
        rf"({_NUMBER})(场|节|次|件|台|套|本|份|张|天|月)每\2(?:收|结算|按)?<C>"
    )
    lines = list(pair.finditer(q))
    if lines and len(lines) + 1 == len(money) and re.search(_CLOSED, q):
        counts = [_number(m[1]) for m in lines]
        if all(n > 0 and n.denominator == 1 for n in counts):
            return _result(
                money[0],
                sum(n * p for n, p in zip(counts, money[1:], strict=True)),
                "按各项实付次数和对应单价核对",
            )
    purchase = re.search(
        rf"(?:印了|采购了?|买了|购入|实购|实际)(?:共)?({_NUMBER})(本|份|件|台|套|张),?单价<C>",
        q,
    )
    if (
        purchase
        and len(money) == 3
        and re.search(r"(?:整单|总共|合计|一次性)(?:优惠|减免|折扣|立减)<C>", q)
        and re.search(r"已付款|付清|已结算|结清", q)
    ):
        n = _number(purchase[1])
        if n.denominator == 1 and n > 0 and not re.search(r"运费|邮费|手续费", q):
            return _result(
                money[0], n * money[1] - money[2], "按采购数量乘单价并扣除整单减免"
            )
    return None


def _cash(q, order, f):
    cash = f["C"]
    if (
        order == "CPC"
        and re.search(
            rf"{_PAID}[^<]{{0,6}}<C>[^<]*(?:承担|分摊|分担|负担)<P>[^<]*{_PLAN}[^<]*<C>",
            q,
        )
        and re.search(_CLOSED, q)
        and 0 <= f["P"][0] <= 100
    ):
        return _result(cash[1], cash[0] * f["P"][0] / 100, "按已入账的项目分摊比例核对")
    if not re.search(rf"{_PLAN}[^<,。;]{{0,12}}<C>", q.split("<C>", 1)[0] + "<C>"):
        return None
    if order == "CCP" and re.search(r"税率(?:为|是)?<P>", q) and re.search(_PAID, q):
        rate = f["P"][0]
        if 0 <= rate <= 100 and not re.search(r"多种税率|部分抵|免税|附加税", q):
            if re.search(r"不含税<C>[^<]*(?<!不)含税<C>", q) and re.search(
                r"剔除|扣除|不含税入账|除税", q
            ):
                return _result(
                    cash[0], cash[1] * 100 / (100 + rate), "按明示税率还原不含税成本"
                )
            if re.search(r"(?<!不)含税<C>[^<]*不含税<C>", q) and re.search(
                r"加税|加上税|含税入账", q
            ):
                return _result(
                    cash[0], cash[1] * (100 + rate) / 100, "按明示税率核对含税成本"
                )
    if order in ("CUC", "CEC") and re.search(_PAID, q) and "汇率" in q:
        code = order[1]
        coin = "美元" if code == "U" else "欧元"
        if (
            ("每" + coin + "<C>") in q
            and cash[1] > 0
            and re.search(r"免手续费|无手续费|没收手续费|不收手续费|未收手续费", q)
        ):
            return _result(cash[0], f[code][0] * cash[1], "按指定入账汇率折算外币实付")
    if set(order) != {"C"}:
        return None
    if (
        order == "CCC"
        and re.search(rf"<C>[^<]*{_PAID}[^<]{{0,6}}<C>[^<]*<C>", q)
        and re.search(r"(?:已|收到|原路).{0,6}(?:退回|退款|退还)|退款.{0,6}已到账", q)
    ):
        return _result(cash[0], cash[1] - cash[2], "按实付扣除已到账退款核对")
    if (
        re.search(r"正式|已批|批准|获批|审批通过", q)
        and re.search(r"调(?:整|减|增)?(?:至|到|为)<C>", q)
        and len(cash) >= 3
        and re.search(_CLOSED, q)
    ):
        lines = q.split("<C>")[2:-1]
        if all(re.search(_PAID, line) for line in lines):
            return _result(cash[1], sum(cash[2:]), "按正式修订额度核对全部结算分项")
    if re.search(r"每月[^<]{0,6}<C>", q.split("<C>", 1)[0] + "<C>") and re.search(
        r"按季|季度|按年|全年", q
    ):
        months = 12 if re.search(r"按年|全年", q) else 3
        if len(cash) == months + 1 and re.search(r"最终扣款|已结清|全部入账|已支付", q):
            return _result(
                cash[0] * months, sum(cash[1:]), "按月额度乘账期数核对实际扣款"
            )
    return _price_lines(q, cash)


def _attendance(q, hours):
    span = re.search(
        rf"({_NUMBER})天,?每天(\d{{1,2}})(?:点|:)(半|\d{{1,2}})?(?:分)?(?:签到|上班|到岗)[、,至到-](\d{{1,2}})(?:点|:)(半|\d{{1,2}})?分?(?:离场|下班|签退)",
        q,
    )
    if not (
        span
        and re.search(r"(?<![零一二三四五六七八九十百千万亿\d])(?:一|1)(?:位|个?人)", q)
        and re.search(r"休息<H>不计", q)
    ):
        return None
    days = _number(span[1])
    start, end = int(span[2]), int(span[4])
    a, b = [30 if x == "半" else int(x or 0) for x in (span[3], span[5])]
    if max(a, b) >= 60 or max(start, end) >= 24 or days.denominator != 1:
        return None
    return _result(
        hours[0],
        days * (end - start + Fraction(b - a, 60) - hours[1]),
        "按每日签到签退差扣除休息后汇总",
    )


def _effort(q, order, f):
    hours = f["H"]
    if (
        order in ("DHH", "HDH")
        and re.search(_PLAN, q)
        and re.search(r"实[际耗报]|收尾|结算", q)
    ):
        marker = re.search(
            r"(?:每天|一天|每人[日天]|一人[日天])(?:按|算|计|折合|为)?<H>", q
        )
        if marker:
            index = q[: marker.start()].count("<H>")
            if 0 < hours[index] <= 24 and re.search(rf"{_PLAN}[^<,。]{{0,8}}<D>", q):
                return _result(
                    f["D"][0] * hours[index], hours[1 - index], "按明示日工时换算后核对"
                )
    if (
        order == "HPH"
        and re.search(_PLAN, q.split("<H>")[0])
        and re.search(
            r"(?:正式批复|已批准|核准|审批通过)[^<]{0,10}(?:增加|调增|上调|调减|下调|减少)<P>",
            q,
        )
        and re.search(r"完工|锁定|结算|实耗", q)
    ):
        sign = -1 if re.search(r"调减|下调|减少", q) else 1
        return _result(
            hours[0] * (100 + sign * f["P"][0]) / 100,
            hours[1],
            "按批准的增减比例核对最终工时",
        )
    if set(order) != {"H"} or not re.search(_PLAN, q):
        return None
    if order == "HH" and re.search(_PLAN, q.split("<H>")[0]):
        return _attendance(q, hours)
    if (
        (
            order in ("HHH", "HHHH")
            and (order == "HHH" or "<H><H>" in q)
            and re.search(r"(?:已|完成)去重", q)
            and re.search(r"(?:算了|记了|录了)(?:二|2)遍|重复了一次", q)
        )
        and re.search(r"工时表|汇总|合计", q.split("<H>")[0])
        and re.search(rf"{_PLAN}[^<]*<H>[^<]*$", q)
    ):
        return _result(
            hours[-1], hours[0] - sum(hours[1:-1]), "按已去重的重复记录时长核对"
        )
    if len(hours) >= 3 and re.search(r"总计<H>|合计<H>", q) and re.search(_CLOSED, q):
        owner = re.search(
            r"(?:剩下|剩余|余下)(?:的)?(?:全|全部)?归([\u4e00-\u9fff]{1,4})[,。;]\1的?(?:预算|计划)(?:是|为)?<H>",
            q,
        )
        if (
            owner
            and re.search(r"总计<H>|合计<H>", q[: q.index("<H>") + 3])
            and all(
                re.search(r"记了|用了|报了|占用|分配", x) for x in q.split("<H>")[1:-2]
            )
        ):
            return _result(
                hours[-1],
                hours[0] - sum(hours[1:-1]),
                "从已结总工时扣除其他分配后核对余额",
            )
    if order == "HHH" and re.search(
        r"(?:少花了|省下|节约了)<H>[^<]*计划[^<]*<H>[^<]*(?:合计|总计)[^<]*<H>", q
    ):
        return _result(hours[1], hours[2], "按最终工时合计核对，不重复抵扣节省量")
    if order == "HHHH" and re.search(
        rf"{_PLAN}[^<]*<H>[^<]*(?:结账|封账)[^<]*<H>、[^<]+<H>[^<]*每天<H>", q
    ):
        return _result(hours[0], sum(hours[1:3]), "核对本期已结账的明细工时")
    if (
        len(hours) >= 3
        and re.search(r"<H>的?总(?:计划|预算)[^<]*$", q)
        and re.search(r"全部完工|已结清|全报齐", q)
    ) and all(re.search(r"用[了掉]?|耗时|记了", x) for x in q.split("<H>")[:-2]):
        return _result(hours[-1], sum(hours[:-1]), "按全部完工明细核对总工时")
    return None


def reconcile(raw: str) -> dict | None:
    """Return only a solved comparison. The ordinary review handles abstentions."""
    if not raw or len(raw) > 512:
        return None
    q = _normalized(raw).replace(" ", "")
    if (
        _BLOCK.search(q)
        or _PENDING_COST.search(q)
        or _PENDING.search(q)
        or _INEXACT.search(q.replace("基本版", ""))
    ):
        return None
    q = _prepare(q)
    q = re.sub(r"小时(\d+)分(?!钟)", r"小时\1分钟", q)
    # A trailing unit is shared only by an explicit list of account charges.
    q = re.sub(
        r"((?:扣款|支付|付款)(?:依次|分别)(?:为|是)?)(\d+(?:、\d+)+)元",
        lambda m: m[1] + "元、".join(m[2].split("、")) + "元",
        q,
    )
    # Separate the currency name from its rate to the local currency.
    q = re.sub(r"每(美元|欧元)(?=\d)", r"每\1兑", q)
    tokens, order, fields = _tokens(q)
    tokens = tokens.replace("兑<C>", "<C>")
    if "?" in order or len(order) < 2:
        return None
    if "C" in order:
        return _cash(tokens, order, fields)
    return _effort(tokens, order, fields)
