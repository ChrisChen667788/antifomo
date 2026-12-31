"""Exact conversions for explicit CNY subunits, half-years and two-tier tariffs."""

import re
from fractions import Fraction

from enterprise_balance import _NUMBER, _SCALE, _number
from enterprise_quantity import Factor, Measure, Unresolved, product

_N = rf"(?:{_NUMBER})"
_AMOUNT = rf"{_N}[十百千万亿]?"
_MINOR = re.compile(
    rf"(?:(?P<whole>{_N})(?:元|块))?"
    rf"(?:(?P<jiao>{_N})(?:角(?!度|色|形|星|函|落|标|洲|钱币)|毛(?!利|病))(?:钱)?"
    rf"(?:(?P<fen>{_N})分(?!钟|项|成|期|配|数|组|之|时|段|类|拆|制)钱?)?"
    rf"|(?P<cents>{_N})分(?!钟|项|成|期|配|数|组|之|时|段|类|拆|制)钱?)"
)
_HALF = re.compile(r"上半年|下半年|(?<![一二三四五六七八九十\d个年])半年(?!前|后)")
_MONTHLY = re.compile("每个?月(?!度?预算|额度)")
_MONTHS = re.compile(rf"({_N})个月")
_DIM = r"(?:分钟|小时|公里|个月|人日|人天|天|日|次|条|件|张|笔|页|个|台)"
_VOLUME = re.compile(rf"(?P<count>{_AMOUNT}|半)(?P<unit>{_DIM})")
_HEAD = re.compile(rf"(?:前|首|起步)(?P<count>{_AMOUNT}|半)(?P<unit>{_DIM})")
_OVER = re.compile(
    r"(?:超出|超过)(?:的)?(?:部分)?|超额(?:部分)?|超量(?:部分)?|余下部分|剩余部分|之后|以外|续时|其余"
)
_RATE = re.compile(
    rf"[,、]?(?:按|收取|收|计费)?(?:"
    rf"每(?P<per>{_AMOUNT})?(?P<unit>{_DIM})(?:按|计|收费|收取|收|为|单价|实付)?(?P<rate>{_AMOUNT})元"
    rf"|(?P<price>{_AMOUNT})元/(?P<denom>{_DIM}))"
)
_FLAT = re.compile(rf"(?:共收|共计|收取|收费|合计|收|计)?(?P<rate>{_AMOUNT})元(?!/)")


def _decimal(value):
    """Emit a finite decimal without rounding an incompatible unit conversion."""
    whole, tail = divmod(value.numerator, value.denominator)
    digits = ""
    while tail:
        if len(digits) >= 24:
            raise Unresolved("unit")
        digit, tail = divmod(tail * 10, value.denominator)
        digits += str(digit)
    return str(whole) + ("." + digits if digits else "")


def _coin(m):
    if re.search(
        "美元|港元|欧元|日元|英镑|港币", m.string[max(0, m.start() - 2) : m.start()]
    ):
        raise Unresolved("unit")
    # A score or a clock fragment is not a price.
    if (
        m["cents"]
        and not m["whole"]
        and not m[0].endswith("钱")
        and not re.search(
            rf"每{_DIM}|单价|计费|实付|价格|收费",
            m.string[max(0, m.start() - 9) : m.start()],
        )
    ):
        return m[0]
    total = _number(m["whole"] or "0")
    total += Fraction(_number(m["jiao"] or "0"), 10)
    total += Fraction(_number(m["fen"] or m["cents"] or "0"), 100)
    return _decimal(total) + "元"


def _months(text):
    halves = list(_HALF.finditer(text))
    prices = list(_MONTHLY.finditer(text))
    if not halves or not prices:
        return text
    if len(halves) == 2 and {h[0] for h in halves} == {"上半年", "下半年"}:
        if (
            len(prices) != 2
            or not halves[0].end()
            <= prices[0].start()
            < halves[1].start()
            < prices[1].start()
        ):
            raise Unresolved("period")
    elif len(halves) != 1 or len(prices) != 1 or re.search("全年|年度|整年", text):
        raise Unresolved("period")
    # A matching total number of paid months confirms coverage. It cannot
    # multiply a monthly price for a second time.
    explicit = list(_MONTHS.finditer(text))
    if explicit:
        if len(explicit) == len(prices) and all(
            count.end() == price.start() and _number(count[1]) == 6
            for count, price in zip(explicit, prices, strict=True)
        ):
            return text
        if len(explicit) != 1 or _number(explicit[0][1]) != 6 * len(halves):
            raise Unresolved("period")
        span = explicit[0]
        text = text[: span.start()] + "全期" + text[span.end() :]
    return _MONTHLY.sub(lambda m: "6个月" + m[0], text)


def _value(token):
    if token[-1] in _SCALE and (token[0].isdecimal() or token.startswith(".")):
        return _number(token[:-1]) * _SCALE[token[-1]]
    return Fraction(_number(token))


def _quantity(token, unit):
    n = Fraction(1, 2) if token == "半" else _value(token)
    if unit == "分钟":
        return Measure(n / 60, "小时")
    return Measure(n, "天" if unit == "日" else unit)


def _charge(amount, rate):
    basis = _quantity(rate["per"] or "1", rate["unit"] or rate["denom"])
    if not basis.value:
        raise Unresolved("unit")
    price = Measure(_value(rate["rate"] or rate["price"]) / basis.value, "CNY")
    return product([Factor(amount), Factor(price, (basis.unit,))])


def _tiers(text):
    start = _HEAD.search(text)
    if not start:
        return text
    split = _OVER.search(text, start.end())
    if not split:
        return text
    first = _RATE.match(text, start.end())
    flat = None if first else _FLAT.match(text, start.end())
    extra = _RATE.match(text, split.end())
    if not (extra or first or flat or re.search("单价|费率|计价|收费|阶梯", text)):
        return text
    if not extra or not (first or flat):
        raise Unresolved("unit")
    if text[(first or flat).end() : split.start()].strip(",;。、"):
        raise Unresolved("unit")
    limit = _quantity(start["count"], start["unit"])
    prefix, suffix = text[: start.start()], text[extra.end() :]
    # Accept one explicit realized quantity on either side of the tariff.
    volumes = list(_VOLUME.finditer(prefix + "," + suffix))
    if len(volumes) != 1 or not limit.value:
        raise Unresolved("unit")
    volume = volumes[0]
    total = _quantity(volume["count"], volume["unit"])
    if total.unit != limit.unit:
        raise Unresolved("unit")
    used = min(total.value, limit.value)
    if first:
        base = _charge(Measure(used, total.unit), first)
    elif used < limit.value:
        raise Unresolved("unit")
    else:
        base = Measure(_value(flat["rate"]), "CNY")
    tail = _charge(Measure(total.value - used, total.unit), extra)
    charge = _decimal(base.combine(tail).value) + "元"
    priced = _VOLUME.sub(charge, prefix + "分段计价" + suffix)
    return priced.replace("阶梯计费", "分段计费").replace("阶梯价", "分段价")


def normalize_tariffs(text):
    """Retain budget, payment and uncertainty wording for downstream checks."""
    return _tiers(_months(_MINOR.sub(_coin, text)))
