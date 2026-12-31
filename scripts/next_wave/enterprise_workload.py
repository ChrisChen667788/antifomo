"""Compare explicit team effort in person-hours without pricing or scheduling it."""

import re
from fractions import Fraction

from enterprise_balance import _INEXACT, _NUMBER, _normalized, _number

_TARGET = r"计划|目标|原定|(?<!实际)安排|核定|预留|预估|预计|约定|预算"
_ROLE = re.compile(rf"(?P<target>{_TARGET})|实际|实耗|实做|实投|实报|实记|最后|最终")
_STAFF = r"个?人(?!时|小时|天|日|月)|名(?:工程师|同事|员工|成员|技术员)?|个"
_EACH = r"各自|各|每人|人均|每位|分别|[×*x]"
_TERM = re.compile(
    rf"(?:(?P<count>{_NUMBER})(?P<staff>{_STAFF})[,、:]?"
    rf"(?P<each>{_EACH})?(?:做|干|工作|投入|花费|花|用时|用|耗时|记|登记|报|加班|做满)?了?)?"
    rf"(?P<hours>{_NUMBER})(?P<unit>人小时|人时|工时|个?小时)(?P<half>半)?"
)
_GROUP = re.compile(r"(?:组|队)[^,。;?]{0,14}(?:人时|工时|人小时)")
_GROUP_ID = re.compile(
    r"(?:[甲乙丙丁戊己庚辛壬癸a-z]|第?[一二三四五六七八九十0-9]+)(?:组|队)"
)
_UNKNOWN = re.compile(
    r"另行通知|待定|未定|没定|未明确|不确定|未确定|未确认|没确认|待确认|待核|"
    r"没报|未报|没填|未填|未提供|没给|未给|未公布|暂无|未知|不详|缺失|没记|未记|"
    r"(?:没|未)(?:有)?(?:统计|登记|算完|收齐|明确|核实|汇总|出结果|下达)|待补|待查"
)
_MONEY = re.compile(
    r"元|块钱|[¥$€]|费用|成本|单价|时薪|费率|工资|金额|支出|报价|回款|开票"
)
# Repeated shifts, batches and periods need another factor in the existing ledger.
_REPEATED = re.compile(
    rf"(?:每|各)个?(?:[早中晚夜白日]?班|轮|批|天|日|工作日|周|场|期|晚|次|月)|"
    rf"(?:{_NUMBER})个?(?:[早中晚夜白日]?班|轮次?|批次?|工作日)"
)
_TOTAL = re.compile(r"合计|总计|共计|一共|累计|总共")
_METHOD = "按人数乘每人投入时长，已折算的人时直接计入。分别汇总计划与实际。"


def _issue(code):
    return None, None, "", code


def workload(raw):
    """Return (planned, actual, method, issue) or defer to the regular ledger."""
    if not re.search(r"人时|工时|小时", raw):
        return None
    text = _normalized(raw).replace(" ", "")
    if _MONEY.search(text) or _REPEATED.search(text) or not re.search(_TARGET, text):
        return None
    if "个工时" in text:
        # Leave measured time plus additional singleton logs to the time ledger.
        return None
    terms = list(_TERM.finditer(text))
    if not _GROUP.search(text) and not any(m["each"] for m in terms):
        return None
    if not re.search(
        r"差|一致|相等|一样|持平|相符|相同|超|对比|比较|核对|吻合|相抵|对得上|比计划",
        text,
    ):
        return None

    for clause in re.split(r"[,;。?]", text):
        if _UNKNOWN.search(clause):
            return _issue("target" if re.search(_TARGET, clause) else "actual")
    if _INEXACT.search(text) or re.search(
        r"[\d一二三四五六七八九十][-至到~][\d一二三四五六七八九十]", text
    ):
        return _issue("range")
    if re.search(r"人天|人日|人月|分钟|半个?小时", text):
        return _issue("unit")
    if re.search(
        r"其中|含有|包括|包含|已含|重复|撤销|减去|扣除|不计|不算|改为|变成|"
        r"调整为|改成|变更|取消|追加|如果|假设|可能|尚未完成|暂记",
        text,
    ):
        return _issue("scope")
    # Any unparsed duration could change the sum, e.g. a missing multiplier.
    remainder = _TERM.sub("", text)
    if re.search(rf"(?:{_NUMBER})(?:个人|人(?!时)|名|个?小时|人时|工时)", remainder):
        return _issue("scope")

    side = "actual"
    values = {"target": [], "actual": []}
    totals = {}
    groups = set()
    previous = 0
    for term in terms:
        context = text[previous : term.start()]
        previous = term.end()
        markers = list(_ROLE.finditer(context))
        if markers:
            side = "target" if markers[-1]["target"] else "actual"
        elif re.search(r"记了|登记了|实录|报了|做了|用了", context):
            side = "actual"

        # Do not silently merge repeated statements for the same team and side.
        if re.search(r"每[组队]|[组队](?:均|各|分别)", context):
            return _issue("scope")
        for group_id in _GROUP_ID.findall(context):
            if (side, group_id) in groups:
                return _issue("scope")
            groups.add((side, group_id))
        hours = Fraction(_number(term["hours"]))
        if term["half"]:
            hours += Fraction(1, 2)
        if term["count"]:
            count = Fraction(_number(term["count"]))
            if (
                count.denominator != 1
                or count <= 0
                or (count != 1 and not term["each"])
            ):
                return _issue("scope")
            if term["staff"] == "个" and not context.endswith(
                ("另", "另外", "其余", "剩下")
            ):
                return _issue("scope")
            hours *= count
        elif term["unit"] in ("小时", "个小时") and not (
            side == "target"
            and re.search("总工时|合计工时|总人时", text)
            and not re.search("工期|窗口|时限|耗时|自然时|时长|历时", text)
        ):
            return _issue("unit")

        if _TOTAL.search(context) and not term["count"]:
            if side in totals:
                return _issue("scope")
            totals[side] = hours
        else:
            values[side].append(hours)

    for side, details in values.items():
        if side in totals:
            if details and sum(details) != totals[side]:
                return _issue("scope")
            values[side] = [totals[side]]
        if not values[side]:
            return _issue(side)
    return sum(values["target"]), sum(values["actual"]), _METHOD, ""
