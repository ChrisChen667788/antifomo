"""Conservative, local-only amount/date limits on already authorised evidence.

One unambiguous value per dimension is required in each candidate line.
Interpret explicit ranges in the question, never convert currencies or
select the more convenient of two conflicting amounts. All rewrites are
returned to the submitting user only. They are never saved as project data.
"""

import re
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

CODES = ("CNY", "USD", "GBP", "SGD", "EUR")
NAMES = {
    "人民币": "CNY",
    "元": "CNY",
    "美元": "USD",
    "英镑": "GBP",
    "欧元": "EUR",
    "新加坡元": "SGD",
    "新元": "SGD",
    "S$": "SGD",
    "US$": "USD",
    "£": "GBP",
    "€": "EUR",
}
# Preserve invalid separators inside the candidate for validation. Never
# interpret a truncated prefix of 12,34, 1.2.3 or 100000000000000.
CURRENCY = r"(?:人民币|美元|英镑|欧元|新加坡元|新元|元|US\$|S\$|USD|CNY|RMB|GBP|SGD|EUR|JPY|AUD|CAD|HKD|[$¥￥£€])"
VALUE = r"(?P<digits>[0-9]+(?:[.,，][0-9]+)*)"
NUMBER = re.compile(r"(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)(?:[.][0-9]{1,6})?")
MONEY = re.compile(
    rf"(?P<prefix>{CURRENCY})?\s*{VALUE}(?:\s*(?P<scale>万|亿))?(?:\s*(?P<suffix>{CURRENCY}))?",
    re.IGNORECASE,
)
# Match only rows with at least one currency marker. Anchoring at the marker
# or the start of a number avoids re-scanning long runs of untrusted digits.
MARKER = re.compile(CURRENCY, re.IGNORECASE)
CANDIDATE = re.compile(
    rf"(?<![A-Za-z0-9])(?={CURRENCY}|[0-9])" + MONEY.pattern, re.IGNORECASE
)
# The entire modal phrase must belong to the facet. Matching just 超过
# inside 不得超过 reverses the limit and leaves a dangling negation on removal.
NEGATIVE_MODAL = r"不(?:得|应当?|能|可以?|允许|准)?\s*"
BOUND = re.compile(
    rf"(?P<at_most>{NEGATIVE_MODAL}(?:超过|高于|大于))|"
    rf"(?P<at_least>{NEGATIVE_MODAL}(?:低于|少于|小于))|"
    r"至多|至少|少于|小于|低于|高于|大于|超过|"
    r"(?<![a-z])(?:no more than|no less than|not more than|not less than|at most|at least|less than|more than|under|below|above|over)(?![a-z])|"
    r"<=|>=|[<>≤≥]",
    re.IGNORECASE,
)
MONEY_KEYS = {
    "at_most": {
        "至多",
        "at most",
        "no more than",
        "not more than",
        "<=",
        "≤",
    },
    "at_least": {
        "至少",
        "at least",
        "no less than",
        "not less than",
        ">=",
        "≥",
    },
    "above": {"超过", "高于", "大于", "more than", "above", "over", ">"},
}
NON_MONEY = re.compile(
    r"^(?:年|月|周|日|天|分钟|小时|秒|次|人|页|条|份|项|台|%|％|hours?\b|days?\b|weeks?\b|months?\b|years?\b|minutes?\b|pages?\b|users?\b)",
    re.IGNORECASE,
)
DAY = re.compile(
    r"(?<!\d)(?P<year>\d{4})(?P<sep>[-/年])(?P<month>\d{1,2})(?P<second>[-/月])(?P<day>\d{1,2})(?P<end>日?)(?!\d)"
)
RELATIVE = re.compile(
    r"下月前|下个月前|(?<![a-z])before\s+next\s+month\b", re.IGNORECASE
)
WHEN = re.compile(
    rf"(?P<through>{NEGATIVE_MODAL}(?:晚于|迟于))|(?P<since>{NEGATIVE_MODAL}早于)|"
    r"早于|晚于|迟于|截止到|截至|(?<![a-z])(?:on or before|on or after|not after|not before|before|after)(?![a-z])",
    re.IGNORECASE,
)
DAY_KEYS = {
    "截至": "through",
    "截止到": "through",
    "on or before": "through",
    "not after": "through",
    "on or after": "since",
    "not before": "since",
    "晚于": "after",
    "迟于": "after",
    "after": "after",
}
# An extra/unknown negation, including a soft recommendation, cannot
# safely be discarded. Keep this check local to the comparator's clause.
UNRESOLVED_NEGATION = re.compile(
    r"(?:(?:不(?!含税|计税|含增值税)|未(?!税|含税|中标)|并非|请勿|勿|禁止|严禁|避免|拒绝|排除|无须|无需|切忌)"
    r"(?:[\u3400-\u9fff]){0,8}|"
    r"(?<![a-z])(?:no|not|never|without|avoid|except|excluding|cannot|can't|mustn't|shouldn't)"
    r"(?:\s+[a-z]+){0,3})\s*$",
    re.IGNORECASE,
)
LOWER = {"above", "at_least", "since", "after"}
MONEY_LIMITS = {"above", "at_least", "at_most", "below"}
TIME_LIMITS = {"before", "through", "since", "after"}
RANGE = re.compile(
    r"^(?:[-~–—至到]|to\b|or\b|或)\s*(?:[0-9]|" + CURRENCY + ")", re.IGNORECASE
)
# Qualifiers and shorthand ranges do not state exact payable amounts.
APPROXIMATE = re.compile(
    r"(?:大约|(?<![合签契履])约为?|近|大概|预计|将近|近似|超过约|[~≈]|"
    r"\b(?:about|roughly|circa|approx[.]?|approximately|around))\s*$",
    re.IGNORECASE,
)
SCALE = re.compile(
    r"^(?:million|billion|thousand|k|mn|bn)\b|^(?:余|多|左右|上下|起|以上|以下|以内|[+%％])",
    re.IGNORECASE,
)
RANGE_PREFIX = re.compile(
    r"(?:[0-9][,.，]|[-+−–—~至]|[0-9]\s*(?:到|to|or|或))\s*$",
    re.IGNORECASE,
)
SHORTHAND = re.compile(
    rf"(?:\bbetween\s+(?:{CURRENCY}\s*)?[0-9][.,0-9]{{0,26}}\s+and\s+|"
    rf"(?<![\w./-]){CURRENCY}\s*[0-9][.,0-9]{{0,26}}\s*(?:[-~–—至到]|to\b)\s*|"
    rf"[0-9][.,0-9]{{0,26}}\s*(?:[-~–—至到]|to\b)\s*[0-9][.,0-9]{{0,26}}\s*(?:[万亿]|{CURRENCY}))",
    re.IGNORECASE,
)
DATE_TAIL = re.compile(r"^(?:[Tt]\d|[~–—至到-]\s*\d|to\s+\d|[/.]\d)", re.IGNORECASE)
PRICE_QUALIFIER = re.compile(rf"(?:{BOUND.pattern})\s*$", re.IGNORECASE)
DATE_QUALIFIER = re.compile(rf"(?:{WHEN.pattern})\s*$", re.IGNORECASE)
ALTERNATIVE = re.compile(r"或|(?<![a-z])or(?![a-z])", re.IGNORECASE)
JOIN = r"(?:并且|以及|同时满足|且|和|\band\b|[；;，,、])"


@dataclass(frozen=True)
class Parse:
    limits: dict
    terms: str
    facets: list
    issue: str = ""
    fixes: tuple = ()


def _day(m):
    if (m["sep"], m["second"], m["end"]) not in {
        ("-", "-", ""),
        ("/", "/", ""),
        ("年", "月", "日"),
    }:
        raise ValueError("invalid_date")
    return date(int(m["year"]), int(m["month"]), int(m["day"]))


def _money(m):
    digits = m["digits"].replace("，", ",")
    if not NUMBER.fullmatch(digits) or len(digits.split(".")[0].replace(",", "")) > 14:
        raise ValueError("invalid_amount")
    codes = set()
    for raw in (m["prefix"], m["suffix"]):
        if raw:
            code = NAMES.get(raw.upper(), raw.upper())
            if code == "RMB":
                code = "CNY"
            if code not in CODES:
                raise ValueError("unknown_currency")
            codes.add(code)
    if len(codes) > 1:
        raise ValueError("mixed_currency")
    return next(iter(codes), ""), Decimal(digits.replace(",", "")) * {
        "万": 10000,
        "亿": 100000000,
    }.get(m["scale"], 1)


def _drop(text, start, end):
    left, right = text[:start].rstrip(), text[end:].lstrip()
    # Keep a conjunction between two retained clauses, not a dangling one.
    if re.search(JOIN + r"$", left, re.IGNORECASE):
        left = re.sub(JOIN + r"$", "", left, flags=re.IGNORECASE).rstrip()
    elif not left:
        right = re.sub("^" + JOIN, "", right, flags=re.IGNORECASE).lstrip()
    return (
        (left + " " + right).rstrip(" ,，、；;") if left else right.strip(" ,，、；;")
    )


def parse(query, now, zone):
    entries = []

    def problem(reason, fixes=()):
        return Parse({"invalid": reason}, "", [], reason, fixes)

    if SHORTHAND.search(DAY.sub(" ", query)):
        return problem("ambiguous_range")
    for op in BOUND.finditer(query):
        offset = op.end()
        token = MONEY.match(
            query, offset + len(query[offset:]) - len(query[offset:].lstrip())
        )
        if not token:
            if re.match(
                r"\s*(?:约|近|大约|[≈~]|about\b|around\b|approximately\b)",
                query[offset:],
                re.IGNORECASE,
            ):
                return problem("ambiguous_range")
            if re.match(r"\s*[a-z]{3}\s*[0-9]", query[offset:], re.IGNORECASE):
                return problem("unknown_currency")
            if re.match(rf"\s*(?:{CURRENCY}|[+\-.,])", query[offset:], re.IGNORECASE):
                return problem("invalid_amount")
            continue
        remainder = query[token.end() :].lstrip()
        if not (token["prefix"] or token["suffix"]) and NON_MONEY.match(remainder):
            continue
        if (
            re.match(r"^[.,，][.,，]+\d", remainder)
            or RANGE.match(remainder)
            or re.match(r"^[A-Za-z]", query[token.end() :])
            or SCALE.match(remainder)
            or APPROXIMATE.search(query[: op.start()])
            or UNRESOLVED_NEGATION.search(query[: op.start()])
            or MARKER.match(remainder)
            or re.match(r"^\d", remainder)
        ):
            return problem("ambiguous_range")
        try:
            code, value = _money(token)
        except ValueError as exc:
            return problem(str(exc))
        assumed = False
        if not code:
            if re.match(r"^[A-Z]{3}\b", remainder) and not re.match(
                r"^(?:AND|FOR|DUE)\b", remainder
            ):
                return problem("unknown_currency")
            if zone != "Asia/Shanghai":
                fixes = tuple(
                    {
                        "code": c,
                        "query": query[: token.start()]
                        + c
                        + " "
                        + query[token.start() :],
                    }
                    for c in CODES
                    if len(query) <= 236
                )
                return problem("currency_needed", fixes)
            code = "CNY"
            assumed = True
        kind = op.lastgroup or next(
            (k for k, v in MONEY_KEYS.items() if op[0].lower() in v), "below"
        )
        entries.append((op.start(), token.end(), kind, value, code, assumed))
    for rel in RELATIVE.finditer(query):
        if UNRESOLVED_NEGATION.search(query[: rel.start()]):
            return problem("ambiguous_range")
        today = now.astimezone(ZoneInfo(zone)).date()
        first = (today.replace(day=28) + timedelta(days=4)).replace(day=1)
        entries.append((rel.start(), rel.end(), "before", first, "", False))
    for op in WHEN.finditer(query):
        start = op.end()
        tail = query[start:].lstrip()
        if not tail[:1].isdigit():
            continue
        if UNRESOLVED_NEGATION.search(query[: op.start()]):
            return problem("ambiguous_range")
        m = DAY.match(query, len(query) - len(tail))
        if (
            not m
            or RANGE.match(query[m.end() :].lstrip())
            or DATE_TAIL.match(query[m.end() :].lstrip())
        ):
            return problem("invalid_date")
        try:
            day = _day(m)
        except ValueError:
            return problem("invalid_date")
        kind = op.lastgroup or DAY_KEYS.get(op[0].lower(), "before")
        entries.append((op.start(), m.end(), kind, day, "", False))
    if not entries:
        return Parse({}, query, [])
    limits = {}
    facets = []
    bounds = {}
    terms = query
    for start, end, kind, value, code, assumed in sorted(entries, reverse=True):
        if code and limits.setdefault("currency", code) != code:
            return problem("mixed_currency")
        bound = (bool(code), kind in LOWER)
        if bound in bounds:
            return problem("ambiguous_range")
        bounds[bound] = (kind, value)
        limits[kind] = str(value)
        terms = _drop(terms, start, end)
        facets.append(
            {
                "kind": kind,
                "value": str(value),
                "currency": code,
                "assumed": assumed,
                "without": _drop(query, start, end),
            }
        )
    if ALTERNATIVE.search(terms):
        return problem("ambiguous_range")
    for dimension in (False, True):
        lower = bounds.get((dimension, True))
        upper = bounds.get((dimension, False))
        if (
            lower
            and upper
            and (
                lower[1] > upper[1]
                or (
                    lower[1] == upper[1]
                    and (
                        lower[0] in {"above", "after"}
                        or upper[0] in {"before", "below"}
                    )
                )
            )
        ):
            return problem("empty_range")
    return Parse(limits, terms.strip(" ,，、；;"), facets[::-1])


def _inside(value, limits):
    for kind, threshold in limits.items():
        if kind in MONEY_LIMITS and isinstance(value, Decimal):
            boundary = Decimal(threshold)
        elif kind in TIME_LIMITS and isinstance(value, date):
            boundary = date.fromisoformat(threshold)
        else:
            continue
        if kind in LOWER:
            if value < boundary or (value == boundary and kind in {"after", "above"}):
                return False
        elif value > boundary or (value == boundary and kind in {"before", "below"}):
            return False
    return True


def allowed(text, limits):
    if not limits:
        return True
    if "invalid" in limits:
        return False
    if MONEY_LIMITS.intersection(limits):
        if not MARKER.search(text):
            return False
        # An ISO day before a currency code is not a suffix amount.
        text_for_money = DAY.sub(" ", text)
        if SHORTHAND.search(text_for_money):
            return False
        found = []
        for m in CANDIDATE.finditer(text_for_money):
            if m["prefix"] or m["suffix"]:
                if (
                    found
                    or RANGE.match(text_for_money[m.end() :].lstrip())
                    or re.match("[A-Za-z]", text_for_money[m.end() :])
                    or SCALE.match(text_for_money[m.end() :].lstrip())
                    or MARKER.match(text_for_money[m.end() :].lstrip())
                    or APPROXIMATE.search(text_for_money[: m.start()])
                    or PRICE_QUALIFIER.search(text_for_money[: m.start()])
                    or RANGE_PREFIX.search(text_for_money[: m.start()])
                ):
                    return False
                try:
                    found.append(_money(m))
                except ValueError:
                    return False
        if (
            len(found) != 1
            or found[0][0] != limits["currency"]
            or not _inside(found[0][1], limits)
        ):
            return False
    if TIME_LIMITS.intersection(limits):
        dates = list(DAY.finditer(text))
        if len(dates) != 1 or re.search(
            r"\d{1,2}[-/]\d{1,2}[-/]\d{2,4}", DAY.sub(" ", text)
        ):
            return False
        try:
            match = dates[0]
            if DATE_QUALIFIER.search(text[: match.start()]):
                return False
            if DATE_TAIL.match(text[match.end() :].lstrip()) or APPROXIMATE.search(
                text[: match.start()]
            ):
                return False
            return _inside(_day(match), limits)
        except ValueError:
            return False
    return True
