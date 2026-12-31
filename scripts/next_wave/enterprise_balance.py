"""Compare stated budgets and actuals locally. No text or values leave analyze()."""

import re
import unicodedata
from dataclasses import dataclass
from fractions import Fraction

# Magnitudes are never inherited. Units can be elided, e.g. 计划四十工时，实做四十。
_FINANCIAL = str.maketrans(
    "〇两壹贰叁肆伍陆柒捌玖拾佰仟萬億圓點", "零二一二三四五六七八九十百千万亿元点"
)
_DIGITS = "零一二三四五六七八九"
_SMALL = {"十": 10, "百": 100, "千": 1000}
_LARGE = {"万": 10_000, "亿": 100_000_000}
_SCALE = {**_SMALL, **_LARGE, "k": 1000, "m": 10**6, "million": 10**6, "billion": 10**9}
_CURRENCY = {
    "CNY": r"人民币|[¥元圆块]|rmb|cny|yuan",
    "USD": r"美元|美金|us\$|\$|usd|dollars?",
    "EUR": r"欧元|€|eur|euros?",
    "GBP": r"英镑|£|gbp",
    "HKD": r"港(?:币|元)|hk\$|hkd",
    "JPY": r"日(?:币|元)|jpy",
}
_TIME = {
    "hour": r"(?:人|个)?小时|个?(?:工时|人时)|(?:person[- ]?|man[- ]?)?hours?|hrs?|h",
    "minute": r"分钟|minutes?|mins?",
    "person-day": r"(?:个?人[天日]|工日|(?:person|man)[- ]?days?|pd)",
    "person-month": r"个?人月|(?:person|man)[- ]?months?",
    "day": r"个?工作日|天|日|days?",
    "month": r"个月|months?",
    "staff": r"个人(?![天日月时])|人(?!民币)|名(?:工程师|员工|同事|开发者)?|people|persons?|engineers?",
}
_UNITS = {**_CURRENCY, **_TIME, "percent": r"%|percent"}
_COIN = "|".join(_CURRENCY.values())
_UNIT = "|".join(_UNITS.values())
_NUMBER = rf"\d+(?:\.\d+)?|\.\d+|[{_DIGITS}十百千万亿]+(?:点[{_DIGITS}]+)?"
_MEASURE = re.compile(
    rf"(?:(?P<coin>{_COIN})\s*)?(?P<num>{_NUMBER})"
    r"(?:\s*(?P<scale>[十百千万亿]|(?:k|m|million|billion)(?![a-z])))?"
    rf"(?:\s*(?P<unit>{_UNIT})(?![a-z]))?"
    rf"(?:\s*(?:/|per )\s*(?P<per>{_UNIT}|时)(?![a-z]))?"
)


def _integer(raw):
    total = part = carry = 0
    for c in raw:
        if c in _DIGITS:
            carry = 10 * carry + _DIGITS.index(c)
        elif c in _SMALL:
            part += (carry or 1) * _SMALL[c]
            carry = 0
        else:
            part += carry
            if c == "亿":
                total = (total + part) * _LARGE[c]
            else:
                total += part * _LARGE[c]
            part = carry = 0
    return total + part + carry


def _number(raw):
    if raw[0].isdecimal() or raw.startswith("."):
        return Fraction(raw)
    integer, _, fraction = raw.partition("点")
    decimals = sum(Fraction(_DIGITS.index(c), 10**i) for i, c in enumerate(fraction, 1))
    return _integer(integer) + decimals


def _unit(token):
    if token == "时":
        return "hour"
    return next(
        (k for k, pattern in _UNITS.items() if re.fullmatch(pattern, token)), ""
    )


@dataclass(frozen=True)
class _Value:
    amount: Fraction
    unit: str
    per: str = ""


def _read(match):
    coin, number, scale, unit, per = (s or "" for s in match.groups())
    amount = _number(number) * _SCALE.get(scale, 1)
    currency, dim, rate = _unit(coin), _unit(unit), _unit(per)
    if currency and dim and currency != dim:
        dim = "incompatible"
    if rate == "minute":
        amount *= 60
        rate = "hour"
    if dim == "minute":
        amount /= 60
        dim = "hour"
    return _Value(amount, dim or currency, rate)


def _multiply(left, right):
    """Only multiply quantities with an explicit dimensional interpretation."""
    if left.per:
        left, right = right, left
    if right.per and right.per == left.unit and not left.per:
        return _Value(left.amount * right.amount, right.unit)
    if right.unit == "staff":
        left, right = right, left
    if left.unit == "staff" and right.unit in ("day", "hour", "month"):
        unit = "hour" if right.unit == "hour" else "person-" + right.unit
        return _Value(left.amount * right.amount, unit)
    return _Value(Fraction(0), "incompatible")


_PLAN = (
    r"预算|计划|原估|预估|预计|估算|预留|测算|预[先定]|原定|核定|批复|批准|批[了的]|额度|"
    r"留[了的]|事前|立项|初估|原先估|当初估|拟投|概算|原先安排|原来安排|当初安排|原先定|批下|"
    r"(?<![a-z])(?:budget(?:ed)?|plan(?:ned)?|estimat(?:e[ds]?|ion)|forecast|allocated)(?![a-z])"
)
_ACTUAL = (
    r"实[耗投支用付花报做际]|最终|最后|结算|决算|总投入|支出|消耗|开销|耗费|花了|花费|用了|"
    r"用掉|花掉|耗时|汇总|结项|做完|做了|干了|落地|总计花|总共花|一共花|"
    r"(?<![a-z])(?:actuals?|outturn|spent|spend(?:ing)?|used|consumed|incurred|final cost)(?![a-z])"
)
_MONEY = r"成本|费用|经费|投入|支出|花销|总额|用钱|花钱|花得|实耗|人天|工时|\bcosts?\b"
_OTHER = (
    r"报价|回款|应收|实收|收款|退款|收入|收支|利润|盈亏|合同[额价]|开票|发票|付款|对账|"
    r"销售额|同比|环比|去年|上期|昨天|上周|上月|准确率|通过率|股价|比分|需求范围|交付范围|前后二版|"
    r"\b(?:quotes?|invoices?|payments?|revenue|receipts?|profits?|last year)\b"
)
_GAP = r"偏差|差额|差异|差距|相差|差值|\b(?:budget |cost )?(?:variance|delta|difference|gap)\b"
_RATIO = r"预算(?:执行|使用|消耗|达成|完成|利用)率|执行率|(?:budget )?(?:utili[sz]ation|execution rate)"
_ROLE = re.compile(
    rf"(?P<ratio>{_RATIO})|(?P<gap>{_GAP}|结余|余额)|(?P<other>{_OTHER})|"
    rf"(?P<plan>{_PLAN})|(?P<actual>{_ACTUAL})"
)
_INEXACT = re.compile(
    r"大概|大约|约为|约(?=\s*[\d零一二三四五六七八九十百千万亿¥$])|上下|左右|不到|将近|"
    r"近(?=\s*[\d零一二三四五六七八九十百千万亿¥$])|多(?:元|万|小时|人天)|余(?:元|万|小时|人天)|"
    r"接近|近似|基本|大致|几乎|差不多|近乎|大体|粗略|四舍五入|取整|舍入|"
    r"至少|至多|不超过|不高于|不低于|区间|范围|[~≈±<>≤≥]|"
    r"\b(?:about|roughly|approximately|approx|around|nearly|almost|rounded|at (?:least|most)|between)\b"
)
_RANGE = re.compile(r"^\s*(?:至|到|[-~—–]|to|or|或)\s*$")
_TIMES = re.compile(
    r"^\s*(?:[×*x@]|at|每|按|每天|每人|做了?|干了?|工作|for|each|投入)?\s*$"
)
_UNRELATED_COUNT = re.compile(
    r"(?:个?(?:项|站|接口|用例|客户|功能|模块|单子|系统|项目|文件)|次|台|遍|轮|笔|份|套|张|分[不没都也钱]|样|致|对|起|直|共|共计|些|点)"
)
_IGNORE = re.compile(
    r"先?不(?:想|要)?(?:看|查|谈|说|讨论|考虑|需要|包含|涉及|提|问)|别(?:再)?(?:看|查|提|算)|"
    r"排除|忽略|去掉|不关注|不要$|无关|\b(?:exclude|ignore|skip|except|do not show|don't show)\b"
)
_NOT = re.compile(
    r"并非|不是|不曾|没有|没能|未能|并不|并未|不再|未|没|不|\b(?:not|never|[a-z]+n't)\b"
)
_EVEN = re.compile(
    r"持平|打平|齐平|相等|等于|一致|一样(?:多)?|相同|吻合|相符|对得上|对上了?|正相抵|相吻合|"
    r"分毫不差|一分(?:钱)?(?:都|也)?不差|不差一分|不多不少|一分不多一分不少|不偏不倚|花得刚刚好|"
    r"(?:刚好|正好|恰好|恰巧|刚刚好).{0,7}(?:花完|用完|用光|花光|耗尽|够用)|"
    r"按.{0,8}(?:预算|批的|批复).{0,6}(?:花完|用完|结算)|"
    r"(?:正好|刚好|恰好).{0,4}(?:用了|用掉|花了).{0,3}预算|"
    r"(?:预算|计划|预留|准备)(?:多少|多少钱).{0,5}(?:花|用)了?多少|"
    r"均为|都是|都为|同为|同样是|均是|(?<![<>!])=(?!=)|"
    r"\b(?:match(?:ed|es)?|equal(?:s|led|ed)?(?: to)?|identical|the same as|both (?:were|are)|"
    r"(?:exactly|right) (?:on|at) (?:the )?budget|exactly as (?:planned|budgeted)|"
    r"(?:spent|spend) exactly (?:the budget|what (?:we|they) budgeted))\b"
)
_ZERO = re.compile(
    rf"(?:无|没有|没(?:有)?任何|毫无)(?:任何|一分钱)?(?:预算|成本)?(?:{_GAP})|"
    rf"零(?:预算|成本)?(?:{_GAP})|\b(?:no|zero) (?:{_GAP})\b|"
    rf"\b(?:{_GAP}) (?:is |was |of )?zero\b|(?:didn't|did not) differ from (?:the )?budget"
)
_NO_OVER = r"(?:没(?:有)?|未|不)(?:多(?:花)?|超(?:支|出)?)|no overspend"
_NO_UNDER = r"(?:没(?:有)?|未|不)(?:少(?:花)?|节省|省|剩|结余|剩余)|no underspend"
_DIFFERENT = re.compile(
    r"超支|超出预算|超过预算|超预算|预算超[了出]|有结余|有剩余|有(?:一点|些许)?(?:预算|成本)?(?:差额|偏差|差异)|"
    r"比.{0,10}(?:多|少|高|低|贵|省)|(?:高|低|多|少)于|多花|少花|多用|少用|不符|对不上|≠|!=|"
    r"\b(?:over|under) (?:the )?budget\b|\b(?:overran|exceeded|overspent|underspent|differ(?:s|ed)?)\b"
)
_LIMIT = re.compile(
    rf"{_NO_OVER}|{_NO_UNDER}|预算(?:内|以内)|控制在|符合预算|"
    r"\b(?:within (?:the )?budget|no (?:budget |cost )?overrun|on budget)\b"
)


def _role(before, after):
    """Use labels in the same clause only. A trailing label supports '40 hours planned'."""
    labels = list(_ROLE.finditer(before))
    if labels:
        # A projected cost is still a plan even if its noun is 'spending'.
        tag = labels[-1]
        if (
            tag.group() in ("支出", "消耗", "花费", "spending", "spend")
            and len(labels) > 1
        ):
            return labels[-2].lastgroup
        return tag.lastgroup
    suffix = _ROLE.match(after.lstrip())
    return suffix.lastgroup if suffix else None


def _measurements(clause):
    """Yield role/value pairs. Non-quantitative uses of 一 and 分 are common."""
    fields = []
    end = 0
    for match in _MEASURE.finditer(clause):
        before, after = clause[end : match.start()], clause[match.end() :]
        role = _role(before, after)
        if not (match["coin"] or match["unit"] or match["scale"]):
            if _UNRELATED_COUNT.match(after.lstrip()) or after.startswith(
                ("偏差", "差异", "差额")
            ):
                continue
            if match["num"] == "一" and not role:
                continue
            if not role and not fields:
                continue
        value = _read(match)
        if fields and not role and _RANGE.fullmatch(before):
            fields[-1] = ("uncertain", value)
        elif fields and _TIMES.fullmatch(before):
            fields[-1] = (fields[-1][0], _multiply(fields[-1][1], value))
        elif role:
            if re.search(r"[-−负]\s*$", before):
                value = _Value(-value.amount, value.unit, value.per)
            if role in ("plan", "actual") and re.search(
                r"(?:不是|没有|不到|非|不为|not|n't)\s*$", before
            ):
                role = "uncertain"
            if (
                role == "plan"
                and value.unit == "percent"
                and re.search(
                    r"(?:花了|用了|执行了|实耗|支出|实际).*预算的?\s*$", before
                )
            ):
                role = "ratio"
            if role in ("ratio", "gap") and re.search(
                r"(?:非|不是|不等于|不为|not)\s*$", before
            ):
                if value.amount:
                    role = "uncertain"
                else:
                    role = "nonzero"
            fields.append((role, value))
        end = match.end()
    return fields


def _normalized(text):
    q = unicodedata.normalize("NFKC", text).casefold().translate(_FINANCIAL)
    q = " ".join(q.replace("’", "'").split())
    q = re.sub(r"(?<=\d),(?=\d{3}(?:[^\d]|$))", "", q)
    q = re.sub(r"百分之([零一二三四五六七八九十百千万亿点\d.]+)", r"\1%", q)
    return (
        q.replace("有没有", "是否有")
        .replace("有无", "是否有")
        .replace("是不是", "是否")
    )


def _phrase(clause, evidence):
    has_plan = bool(re.search(_PLAN, clause))
    has_actual = bool(re.search(_ACTUAL, clause))
    if re.search(_OTHER, clause):
        return
    if re.search(_NO_OVER, clause):
        evidence.add("no_over")
    if re.search(_NO_UNDER, clause):
        evidence.add("no_under")
    if _LIMIT.search(clause) or re.search(_GAP, clause):
        evidence.add("limit")
    if _ZERO.search(clause):
        if re.search(r"并非|不是|并不|非零|not zero|not no", clause):
            evidence.add("different")
        else:
            evidence.add("uncertain" if _INEXACT.search(clause) else "same")
        return
    direct = re.search(r"持平|打平|分毫不差|不多不少|预算|budget|variance|超支", clause)
    if not (has_plan or has_actual or direct or re.search(_MONEY, clause)):
        return
    for match in _EVEN.finditer(clause):
        before = clause[: match.start()]
        if match[0] == "等于" and re.search("预算的?.*%", clause[match.end() :]):
            continue
        if match[0] in ("均为", "都是", "都为", "同为", "同样是", "均是", "=") and not (
            has_plan and has_actual
        ):
            continue
        if _INEXACT.search(clause):
            evidence.add("uncertain")
        elif _NOT.search(before.replace("不多不少", "")[-10:]):
            evidence.add("different")
        else:
            evidence.add("same")
    for match in _DIFFERENT.finditer(clause):
        before = clause[: match.start()]
        if re.search(
            r"(?:是否|有无|还是|或者|或|没|没有|不|未|并非|不是|not |no )$", before
        ):
            continue
        if re.search(r"是否|有无|有没有|吗|多少", clause):
            continue
        evidence.add("different")


def _numeric(values, evidence):
    for key in ("gap", "ratio"):
        for value in values[key]:
            target = 0 if key == "gap" else 100
            if key == "ratio" and value.unit != "percent":
                evidence.add("uncertain")
            else:
                evidence.add("exact" if value.amount == target else "different")
    if not values["plan"] or not values["actual"]:
        return
    if len(values["plan"]) != 1 or len(values["actual"]) != 1:
        evidence.add("conflict")
        return
    plan, actual = next(iter(values["plan"])), next(iter(values["actual"]))
    if (
        plan.per
        or actual.per
        or (plan.unit and actual.unit and plan.unit != actual.unit)
        or {plan.unit, actual.unit} & {"staff", "incompatible", "percent"}
    ):
        evidence.add("units")
    else:
        evidence.add("exact" if plan.amount == actual.amount else "different")


def _result(evidence):
    if {"no_over", "no_under"} <= evidence:
        evidence.add("same")
    matches = evidence & {"exact", "same"}
    if "conflict" in evidence or (matches and "different" in evidence):
        return "ambiguous", "计划、实耗或差额证据相互矛盾"
    if "units" in evidence:
        return "ambiguous", "计量口径无法直接比较"
    if "uncertain" in evidence:
        return "ambiguous", "约数或范围不足以确认持平"
    if "different" in evidence:
        return "different", "计划与实耗存在明确差异"
    if "exact" in evidence:
        return "equal", "换算后数值相等或差额为零"
    if matches:
        return "equal", "明确表达计划与实耗持平"
    if evidence:
        return "ambiguous", "未提供可确认持平的双向证据"
    return "absent", "未发现预算与实耗比较"


def analyze(text: str) -> dict[str, str]:
    """Classify a budget relation, with fixed explanations safe for diagnostics."""
    q = _normalized(text)
    evidence = set()
    values = {k: set() for k in ("plan", "actual", "gap", "ratio")}
    for clause in re.split(r"[,。;?]|!(?!=)|\.(?!\d)|但(?:是)?|而是|\bbut\b", q):
        if not clause or _IGNORE.search(clause):
            continue
        _phrase(clause, evidence)
        if re.search(_OTHER, clause):
            continue
        if re.search("返工|返修|重测|等待|复用|省下", clause) and not re.search(
            r"预算|实际|实耗|原估|结算|计划", clause
        ):
            continue
        fields = _measurements(clause)
        if fields and _INEXACT.search(clause):
            evidence.add("uncertain")
        if re.search(r"费率|单价|\b(?:(?:hourly|daily) rate|unit price)\b", clause):
            evidence.add("units")
        for role, value in fields:
            if role == "uncertain":
                evidence.add("uncertain")
            elif role == "nonzero":
                evidence.add("different")
            elif role in values:
                values[role].add(value)
                evidence.add("partial")
    _numeric(values, evidence)
    if not evidence and re.search(r"预算|budget|偏差|variance", q):
        evidence.add("partial")
    status, basis = _result(evidence)
    return {"status": status, "basis": basis}
