"""Calendar and language-pack validation. No implicit regional choices."""

import json
import re
import unicodedata
from collections import Counter
from datetime import date, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from forecast_io import day, fields, instant

# Template choices for this preview only. Region and language are independent.
REGIONS = {
    "CN": ("Asia/Shanghai", "YMD"),
    "GB": ("Europe/London", "DMY"),
    "SG": ("Asia/Singapore", "DMY"),
    "US": ("America/New_York", "MDY"),
}


def calendar_days(c):
    holidays = set(map(day, c.holidays))
    extra = set(map(day, c.extra))
    if holidays & extra or len(set(c.week)) != len(c.week):
        raise ValueError("invalid_calendar")
    return lambda d: d in extra or d.isoweekday() in c.week and d not in holidays


def windows(data):
    deadline = instant(data.deadline)
    zone = ZoneInfo(REGIONS[data.customer.region][0])
    local = deadline.astimezone(zone)
    end = local.date()
    customer = calendar_days(data.customer)
    delivery = calendar_days(data.delivery)
    first = end
    remaining = data.lead_days
    for _ in range(730):
        first -= timedelta(days=1)
        if customer(first):
            remaining -= 1
        if not remaining:
            break
    if remaining:
        raise ValueError("no_business_day")
    dates = [(first + timedelta(days=i)) for i in range((end - first).days + 1)]
    return {
        "deadline_local": local.isoformat(),
        "internal_due_date": first.isoformat(),
        "customer_region": data.customer.region,
        "delivery_region": data.delivery.region,
        "customer_open": [d.isoformat() for d in dates if customer(d)],
        "delivery_open": [d.isoformat() for d in dates if delivery(d)],
        "shared_dates": [d.isoformat() for d in dates if customer(d) and delivery(d)],
    }


def resolve(raw, confirmed=None):
    try:
        iso = day(raw)
        return {"raw": raw, "date": iso.isoformat(), "confirmation_needed": False}
    except ValueError:
        pass
    match = re.fullmatch(r"([0-9]{1,2})/([0-9]{1,2})/([0-9]{4})", raw)
    if not match:
        raise ValueError("unsupported_date")
    a, b, y = map(int, match.groups())
    choices = {}
    for order, d, m in [("DMY", a, b), ("MDY", b, a)]:
        try:
            choices[order] = date(y, m, d).isoformat()
        except ValueError:
            continue
    if not choices:
        raise ValueError("invalid_date")
    if confirmed:
        preferred = REGIONS[confirmed][1]
        if preferred not in choices:
            raise ValueError("incompatible_region")
        value = choices[preferred]
    else:
        value = (
            next(iter(choices.values())) if len(set(choices.values())) == 1 else None
        )
    return {
        "raw": raw,
        "date": value,
        "options": choices,
        "confirmation_needed": value is None,
    }


def amount(number, currency, language):
    if not re.fullmatch(r"-?(?:0|[1-9][0-9]{0,14})(?:\.[0-9]{1,6})?", number):
        raise ValueError("amount_format")
    whole, dot, fraction = number.partition(".")
    grouped = f"{int(whole.lstrip('-')):,}"
    label = ("-" if whole.startswith("-") else "") + grouped + dot + fraction
    if language == "de":
        label = label.translate(str.maketrans(".,", ",."))
    return {
        "source": number,
        "currency": currency,
        "scale": len(fraction),
        "display": label + " " + currency
        if language == "de"
        else currency + " " + label,
    }


TOKEN = re.compile(r"\{\{[a-zA-Z0-9_.-]+\}\}|\$?\{[a-zA-Z0-9_.-]+\}|%[sd]")


def placeholders(text):
    rest = TOKEN.sub("", text)
    if "{" in rest or "}" in rest:
        return None
    tokens = TOKEN.findall(text)
    return Counter(tokens), tuple(t for t in tokens if t.startswith("%"))


def visible_text(value):
    # Invisible, combining-only and direction-control-only strings can pass str.strip().
    return any(unicodedata.category(c)[0] in "LNPS" for c in value)


def validate_pack(base, translations):
    issues = {}
    for key, source in base.items():
        value = translations.get(key)
        if not visible_text(source) or not value or not visible_text(value):
            issues[key] = "missing"
        elif placeholders(source) is None or placeholders(source) != placeholders(
            value
        ):
            issues[key] = "placeholder"
    for key in translations.keys() - base.keys():
        issues[key] = "unknown_key"
    return {
        "source_count": len(base),
        "target_count": len(translations),
        "issues": issues,
        "ready": not issues,
    }


def catalog():
    file = Path(__file__).resolve().parents[2] / "src/lib/i18n.ts"
    data = {}
    for name, body in re.findall(
        r'^  "?([\w-]+)"?: \{(.*?)^  \},', file.read_text(), re.MULTILINE | re.DOTALL
    ):
        if name in data:
            raise ValueError("duplicate_locale")
        data[name] = json.loads(
            "{" + body.rstrip().removesuffix(",") + "}", object_pairs_hook=fields
        )
    if set(data) != {"zh-CN", "zh-TW", "en", "ja", "ko"}:
        raise ValueError("unexpected_catalog")
    return {k: validate_pack(data["zh-CN"], v) for k, v in data.items() if k != "zh-CN"}
