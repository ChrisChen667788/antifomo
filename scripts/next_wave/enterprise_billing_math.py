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
    durations = 0

    def capture(m):
        nonlocal durations
        value = _exact(m)
        unit = value.unit
        if not unit and (m["scale"] in ("万", "亿") or m["num"].endswith(("万", "亿"))):
            unit = "CNY"
        if not unit or unit == "day":
            # Quantities such as number of classes and clock times are
            # consumed only by a matching frequency or clock equation.
            return m[0]
        code = _MARK.get(unit, "?") if not value.per else "?"
        if (
            code == "H"
            and order
            and order[-1] == "H"
            and m["unit"] == "分钟"
            and q[: m.start()].endswith("小时")
        ):
            if value.amount >= 1:
                order.append("?")
                return "<?>"
            fields["H"][-1] += Fraction(value.amount)
            durations += 1
            return ""
        fields[code].append(Fraction(value.amount))
        order.append(code)
        return "<" + code + ">"

    return _MEASURE.sub(capture, q), "".join(order), fields, durations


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
        order in {"CUUUC", "CEEEC"}
        and re.search(
            r"(?:预算|额度|核定|给的是|给了|原批)[^<]{0,5}<C>[^<]*(?:实付|付款|支付)分别(?:为|是)?<([UE])>[和及、]<\1>[^<]*按<\1>(?:折|兑)?<C>",
            q,
        )
        and re.search("入账|结清|已付清", q)
        and re.search("没有别的费用|无其他费用|无手续费|免手续费", q)
        and not re.search("另收|不同汇率|分别按|退款|含税|未税|退回", q)
    ):
        a, b, base = f[order[1]]
        if base == 1 and cash[1] > 0:
            return _result(cash[0], (a + b) * cash[1], "按同一入账汇率折算两笔已付外币")
    if (
        order == "CCP"
        and re.search(
            r"预算按含税[^<]*<C>[^<]*结算[^<]*不含税<C>[^<]*税率(?:为|是)?<P>", q
        )
        and re.search(r"价税合计.{0,4}(?:全付|付清|已入账)", q)
        and not re.search("抵扣|减免|附加税|不同税率|部分", q)
        and 0 <= f["P"][0] <= 100
    ):
        return _result(
            cash[0], cash[1] * (100 + f["P"][0]) / 100, "按明示税率核对价税合计"
        )
    if (
        q.split("<C>")[0].endswith("总盘子")
        and re.search("付清|已结算", q)
        and set(order) == {"C"}
        and not re.search("优惠|折扣|退款|未税|返还|不含税|抵扣|含运费", q)
    ):
        return _price_lines(q, cash)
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


# Certain classes of ledger have more than two amounts. Admit only fully
# consumed lists. A stated subtotal, another currency, a partial invoice or
# an unallocated expense must never silently become an independent line.
_COMPLEX = re.compile(
    r"其中|小计|另含|包含|不含|收入|利润|回款|报价|含税|未税|税率|抵扣|折扣|退款|返款|退回|"
    r"未定|待批|待办|未通过|仅|部分|申请|多算|重复|上期|去年|汇率|尾款|[×*/]|每月|每年|"
    r"各自|分别是每|折让|补偿|返还|减免|从未|没有付|没有花|没花|已撤回|未生效|未批准|未执行|否决|不包括|差额为|结余为|取消|作废|待审|拟|估计|估算|原价|单价|利率|节省|目标|预计|预估"
)
_BOOKED = re.compile(
    r"最终账单|结清|关账|结账|结算|账都封了|封账|都已付|全部入账|全部报齐|全部签认|已完结|关项|已付清"
)
_INCREASE = re.compile(r"(?:调增|追加|上调|转回|转入|增批|增加|追批|补批)(?:了)?$")
_DECREASE = re.compile(r"(?:调减|核减|下调|削减|转出|划走|扣减|减少)(?:了)?$")


def _lines(q, order, f, clock_parts):
    if re.search(
        r"人均|均摊|少算|漏算|再减|剩下|仍需|正在|未批|尚无|作废|只看第|仅核对|按阶段|分阶段|分别看|逐阶段",
        q,
    ):
        return None
    if _COMPLEX.search(q) or re.search(
        r"\d+(?![\d.])(?!(?:组|笔|批|场|次|期|单)各)", q
    ):
        return None
    # Record hours and minutes as a single duration. Reject a mixed list
    # without clear addends or with invalid minute values.
    if (
        order == "HHH"
        and clock_parts == 3
        and re.search(
            rf"{_PLAN}[^<]{{0,6}}<H>[^<]*(?:打卡|实际|实记|实耗|签退|已完工)[^<]*<H>[^<]+<H>",
            q,
        )
    ) and not re.search(
        "合计|总计|各|总共|每|扣除|调整|调减|调增|剩余|余额|差额|还余|省下|未用|少用|超支|扣完后|减去|节余|多用|节约",
        q.split("<H>", 1)[1],
    ):
        return _result(f["H"][0], sum(f["H"][1:]), "按两段实际用时合并核对")
    if (
        order.startswith("HDH")
        and set(order[2:]) == {"H"}
        and _BOOKED.search(q)
        and re.search(
            rf"(?:每天|一天|每人日|每人天)(?:折|算|按|计|折合)<H>[^<]*{_PLAN}[^<]*<D>[^<]*(?:实记|实报|实耗|实际)",
            q,
        )
    ):
        hours = f["H"]
        if 0 < hours[0] <= 24 and not re.search(
            "合计|总计|每|各|小计", q.split("<D>")[1]
        ):
            return _result(
                f["D"][0] * hours[0],
                sum(hours[1:]),
                "按明示日工时换算并合并实报明细",
            )
    if len(set(order)) != 1 or order[0] not in "CHD":
        return None
    unit = order[0]
    amounts = f[unit]
    links = q.split("<" + unit + ">")
    if not re.search(_PLAN + "|原排|原计划|最新批复|原来", links[0]):
        return None
    # A single fully settled unit price paid identically several times.
    if len(amounts) == 2 and re.search("最终|实付|结清|已完结|全部入账|实际|已结算", q):
        times = re.search(
            rf"({_NUMBER})(?:组|笔|批|次|场|期|单)各(?:支付|花费|记|付|用|花|报)(?:了)?$",
            links[1],
        )
        if (
            times
            and not re.search("每|各", links[0])
            and not re.search("合计|总计", links[1])
        ):
            n = _number(times[1])
            if 1 <= n <= 10000 and n.denominator == 1:
                return _result(amounts[0], n * amounts[1], "按相同的逐笔实耗乘已结笔数")
    if (
        not _BOOKED.search(q)
        or len(amounts) < 3
        or re.search(
            "每|各|小计|合计|总计|转为|调至|调整到|调整为", q.rsplit("<", 1)[0]
        )
    ):
        return None
    # Budget amendments are signed deltas and must precede all actuals.
    split = 1
    plan = amounts[0]
    while split < len(amounts):
        link = links[split]
        if _INCREASE.search(link) or _DECREASE.search(link):
            if re.search("没|否|拒|撤销|未|不准|申请|建议|打算|如果|假设", link):
                return None
            if not re.search(
                "正式|批复|获批|批准|转出|转入|转回|调增|调减|核减|追批|增批",
                link + links[0],
            ):
                return None
            plan += amounts[split] * (1 if _INCREASE.search(link) else -1)
        elif re.search(r"(?:预算|计划|额度)(?:是|为)?$", link) and re.search(
            "整体|合着|一并|一共|合并|总额", q
        ):
            plan += amounts[split]
        elif (
            split == 1
            and re.search(
                r"(?:分项|原计划|计划分别|原预算|计划第[一二三四五六]期)", links[0]
            )
            and link.startswith("、")
            and re.fullmatch(r"、[\u4e00-\u9fff]{0,6}", link)
        ):
            if re.search(
                "实际|结算|实付|使用|耗用|用了|花了|投入|实耗|支出", link
            ) or not re.search(r"整体|一共|合并|总额|整个", q):
                return None
            plan += amounts[split]
        else:
            break
        split += 1
    if split == 1 or split >= len(amounts) or plan < 0:
        return None
    if not re.search(
        r"实[付际耗]|支付|结账|最终账单|封账|账都封了|结算|实报|结清|支出|花了|用了",
        links[split],
    ):
        return None
    for link in links[split + 1 : -1]:
        if not re.fullmatch(
            r"(?:、|和|及|,|另)[\u4e00-\u9fff]{0,8}", link
        ) or re.search(
            "计划|预算|还余|剩余|余额|节余|调整|超|少|增|差额|冲销|折让|减|退|扣|已付",
            link,
        ):
            return None
    return _result(
        plan, sum(amounts[split:]), "统一计划分项与已生效的增减，按结算明细核对"
    )


def _expand_units(q):
    # No scale inheritance. In particular never interpret “2和3万元” as 5元.
    def span(match):
        return match[1] + re.sub(
            r"(\d+(?:\.\d+)?)", lambda n: n[0] + match[3], match[2]
        )

    return re.sub(
        r"((?:实付|付款|扣款|支付|实际|实耗|实记|实际费用,)(?:依次|分别)(?:为|是|记了|签了|用掉|花了|花费)?)(\d+(?:\.\d+)?(?:[、和及]\d+(?:\.\d+)?)+)(小时|工时|人天|人日|美元|欧元|元)",
        span,
        q,
    )


# A cash ledger is accepted only when every amount has a single role and
# no open obligations remain. No guessing totals by trying +/- permutations.
_RECEIPT = re.compile(
    r"(?:已付清|付清|支付|已付|付出|付|结|花|实付|收取|扣款|扣了|支出|用|计费|实耗|打款)(?:了|是|为)?(?:尾款|运费|服务费|交通费)?$"
)
_HOLD = re.compile(
    r"待|未|不明|没定|没有定|还没|缺|在途|还在|暂时|将|申请|另算|仍有|预计|大约|如果|比较|"
    r"折扣|优惠|报价|预付|上限|含税|未税|税率|不同币种|折算|汇率|目标|最多|最少|尚|不确定|"
    r"拒绝|还有|还需|漏|可能|取消|不包括|多计|多付|少付|不计入|分摊|含有|其中|未报|免除|保证金"
)


def _ledger(q, order, f, clock_parts):
    if not re.search(
        r"预算|原批|计划|原定|预留|核定|额度|批了|留了", q
    ) or _HOLD.search(q):
        return None
    if not re.search(r"实际|最终|最后|合计|结清|付清|实付|实耗|结账|已付", q):
        return None
    if len(order) < 3 or re.search(
        "人民币以外|总计<|合计<|小计<|共计<|差额<|仍欠|只算|忽略", q
    ):
        return None
    # Allow the same role to repeat, including quantities in different units
    # of time. A multiplier must account for every numeric token outside a tag.
    before = q.split("<", 1)[0]
    if not re.search(
        "原批|预算|原定|预留|核定|额度|批了|留了|计划", before + q.split(">", 1)[1][:4]
    ):
        return None
    if (
        order == "CPCC"
        and re.search(
            r"<C>[^<]*(?:原数|原额|正式|批复|批准|核准)(上调|下调|增加|调增|调减|削减)了?<P>[^<]*",
            q,
        )
        and not re.search(r"\d|各|每|退款|收入|已含|包含|原价|打折", q)
    ):
        direction = -1 if re.search(r"下调|调减|削减", q) else 1
        rate = f["P"][0]
        a, b, c = f["C"]
        if 0 < rate <= 100 and all(
            _RECEIPT.search(x) for x in q.split("<P>")[1].split("<C>")[:-1]
        ):
            return _result(
                a * (1 + direction * rate / 100),
                b + c,
                "按生效调幅计算新额度并合并已付分期",
            )
    if len(set(order)) != 1 or order[0] not in "CH" or re.search(r"\d|每|各", before):
        return None
    code = order[0]
    values = f[code]
    parts = q.split("<" + code + ">")
    if re.search(
        r"\d|各|每|累计|含|免|冲|退|还|调整|减|已付", parts[-1]
    ) and not re.search("都已付|均已付", parts[-1]):
        return None
    if (
        code == "H"
        and clock_parts == 1
        and re.search(r"分开计时|分别计时|分段计时", q)
        and all(
            re.search(r"(?:实际|用了|耗时|记了|播了|用时|实记|^和$|^、$)", p)
            for p in parts[1:-1]
        )
        and not re.search(r"各|每|减|扣|包含|包括|休息|重复|核减|调增|调减|\d", q)
    ):
        return _result(values[0], sum(values[1:]), "合并分别计时的时长并统一小时和分钟")
    if code != "C" or not re.search("最后|最终|实付|付清|已付清|已结清", q):
        return None
    total = Fraction(0)
    adjustment = False
    saw_payment = False
    for idx, (p, amount) in enumerate(zip(parts[1:-1], values[1:], strict=True), 1):
        priced = re.search(
            rf"({_NUMBER})(趟|车|件|场|份|套|台|次|天|小时|张|人)[\u4e00-\u9fff]{{0,4}},?每\2(?:收|付|计费|单价)?$",
            p,
        )
        if priced and not re.search(
            "减|退|省|含|免|已付|未付|另计|累计|\\d", p[: priced.start()]
        ):
            n = _number(priced[1])
            if n <= 0 or n.denominator != 1 or n > 100000:
                return None
            total += n * amount
        elif re.search(r"\d|各|每|调增|调减|申请|追加|节省|节约", p):
            return None
        elif (
            idx == 2
            and re.search("累计", parts[1])
            and re.search(
                r"(?:里面含|包含|已含|已包括)(?:启动款|定金|首付|预付款|首付款)?$", p
            )
            and amount <= values[1]
        ):
            adjustment = True
            continue
        elif idx > 1 and re.search(
            r"(?:最终|已|完成)(?:冲销|冲减|退还|退款|核减)了?$|(?:结账|结算)(?:时|已)?减免了?$",
            p,
        ):
            total -= amount
            adjustment = True
            continue
        elif re.search(
            "减免|冲销|退款|包含|已含|首付|折让|退还|费用另|(?:总计|共计|合计|小计|差额)$",
            p,
        ):
            return None
        elif (
            _RECEIPT.search(p)
            or (idx == 1 and re.search("原价$|实际费用,分别是$", p))
            or (p in ("和", "及", "、") and "分别" in parts[idx - 1])
        ):
            total += amount
            saw_payment = True
            continue
        else:
            return None
        adjustment = True
        saw_payment = True
    if adjustment and saw_payment and ("原价" not in q or "减免" in q):
        return _result(values[0], total, "逐笔核对数量单价、已付金额及已确认的抵减项")
    return None


_CLOCK = r"(\d{1,2})(?:点|:)(半|\d{1,2})?分?"
_SPAN = re.compile(
    _CLOCK
    + r"(?:一直)?(?:值到|干到|工作到|至|到|-|~)(次日|第二天)?(?:凌晨|上午|下午|晚上)?"
    + _CLOCK
)


def _intervals(q):
    """Only disjoint activity spans. Never infer crossing midnight or paid rest."""
    spans = list(_SPAN.finditer(q))
    if (
        not spans
        or "小时" not in q[: spans[0].start()]
        or not re.search(r"预算|原定|计划|排了", q[: spans[0].start()])
    ):
        return None
    if not re.search(r"实际|最终|实记|实报", q) or re.search(
        "排班计划|其中|可能|大约|差不多|待|未|轮班|每人|每天|各|另计|补贴|交接|休息计入|其他时段|加班费",
        q,
    ):
        return None
    # Strip known activity intervals, then check for unallocated units.
    body = _SPAN.sub("", q)
    body = re.sub(
        r"(?<![零一二三四五六七八九十百千万亿\d])(?:1|一)(?:个?人|名员工)(?!天|时|日)",
        "",
        body,
    )
    tokens, order, f, _ = _tokens(body)
    if order not in ("H", "HH") or re.search(
        r"\d|点|时刻|人天|半小时|人均|(?<!工)人(?:一起|同时|合计)", tokens
    ):
        return None
    if "休息" in body:
        if order != "HH" or not re.search(r"休息了?<H>[^<]{0,8}(?:不计|扣除)", tokens):
            return None
    elif order != "H":
        return None
    if len(spans) > 1 and not re.search(
        r"分段计时|中间不算时间|中间不计|分别计时|只算两段", q
    ):
        return None
    duration = 0
    end = -1
    for span in spans:
        left, a, tomorrow, right, b = span.groups()
        start_hour, end_hour = map(int, (left, right))
        m, n = [30 if x == "半" else int(x or 0) for x in (a, b)]
        if max(start_hour, end_hour) >= 24 or max(m, n) >= 60:
            return None
        if (
            re.search(r"(?:下午|晚上)[^,。;]{0,6}$", q[: span.start()])
            and start_hour < 12
        ):
            return None
        if re.search("下午|晚上", span.group()) and end_hour < 12:
            return None
        start = start_hour * 60 + m
        stop = end_hour * 60 + n + (1440 if tomorrow else 0)
        if start < end or not 0 < stop - start <= 1440:
            return None
        end = stop
        duration += stop - start
    return _result(
        f["H"][0],
        Fraction(duration, 60) - sum(f["H"][1:]),
        "按不重叠的实记时段扣除明确不计工时的休息",
    )


def reconcile(raw: str) -> dict | None:
    """Return only a solved comparison. The ordinary review handles abstentions."""
    if not raw or len(raw) > 512:
        return None
    q = _normalized(raw).replace(" ", "")
    if ("点" in q or ":" in q) and not any(
        p.search(q.replace("中间不算时间", ""))
        for p in (_BLOCK, _PENDING_COST, _PENDING, _INEXACT)
    ):
        spans = _intervals(q)
        if spans:
            return spans
    if (
        _BLOCK.search(q)
        or _PENDING_COST.search(q)
        or _PENDING.search(q)
        or _INEXACT.search(q.replace("基本版", ""))
    ):
        return None
    q = _prepare(q)
    if re.search(r"\d+小时(?:[6-9]\d|\d{3,})分", q):
        return None
    q = re.sub(r"小时(\d+)分(?!钟)", r"小时\1分钟", q)
    # A trailing unit is shared only by an explicit list of account charges.
    q = re.sub(
        r"((?:扣款|支付|付款)(?:依次|分别)(?:为|是)?)(\d+(?:、\d+)+)元",
        lambda m: m[1] + "元、".join(m[2].split("、")) + "元",
        q,
    )
    # Separate the currency name from its rate to the local currency.
    q = re.sub(r"每(美元|欧元)(?=\d)", r"每\1兑", q)
    tokens, order, fields, durations = _tokens(_expand_units(q))
    tokens = tokens.replace("兑<C>", "<C>")
    if "?" in order or len(order) < 2:
        return None
    solved = _ledger(tokens, order, fields, durations) or _lines(
        tokens, order, fields, durations
    )
    if solved:
        return solved
    if "C" in order:
        return _cash(tokens, order, fields)
    return _effort(tokens, order, fields)
