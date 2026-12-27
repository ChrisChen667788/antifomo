"""Exact, single-currency quotation arithmetic. No tax rules or default rates."""

import re
from decimal import ROUND_HALF_EVEN, ROUND_HALF_UP, Decimal, localcontext

DIGITS = {"CNY": 2, "USD": 2, "EUR": 2, "GBP": 2, "SGD": 2, "JPY": 0, "KWD": 3}
ROUNDING = {"half_up": ROUND_HALF_UP, "half_even": ROUND_HALF_EVEN}
IDENTIFIER = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")
AMOUNT = re.compile(r"([0-9]{1,34})(?:\.([0-9]{1,8}))?")
ROW_KEYS = {
    "id",
    "currency",
    "quantity",
    "unit_price",
    "subtotal",
    "tax_included",
    "tax_rate_pct",
    "tax_base",
    "declared_tax",
}
KEYS = {"schema", "currency", "rounding", "inclusive_split", "declared_total", "rows"}


def decimal_text(value, places, digits=34):
    """Reject binary floats, exponent notation and unagreed precision."""
    if not isinstance(value, str):
        return None
    m = AMOUNT.fullmatch(value)
    if not m or len(m[1]) > digits or len(m[2] or "") > places:
        return None
    return Decimal(value)


def amount(value):
    return format(value, "f")


def delta(reported, expected, unit):
    # Positive means the supplied value is greater. Output as a string to
    # preserve units even beyond a JSON consumer's safe integer range.
    return str(int((reported - expected) / unit))


def source(row):
    if (
        not isinstance(row, dict)
        or set(row) - ROW_KEYS
        or not isinstance(row.get("id"), str)
        or not IDENTIFIER.fullmatch(row["id"])
    ):
        raise ValueError("invalid row")
    if not isinstance(row.get("currency"), str) or not re.fullmatch(
        "[A-Z]{3}", row["currency"]
    ):
        raise ValueError("invalid currency")
    return row["id"]


def line(row, currency, rounding, split):
    result = {"id": row["id"], "currency": row["currency"], "issues": []}
    issues = result["issues"]
    # Keep the submitted monetary evidence even when its currency or tax
    # context cannot be reconciled. Do not echo arbitrary malformed text.
    result["original"] = {
        k: row[k]
        for k in (
            "quantity",
            "unit_price",
            "subtotal",
            "tax_rate_pct",
            "tax_base",
            "declared_tax",
        )
        if decimal_text(row.get(k), 8) is not None
    }
    if type(row.get("tax_included")) is bool:
        result["original"]["tax_included"] = row["tax_included"]
    if currency != row["currency"]:
        issues.append("currency_mismatch")
    places = DIGITS.get(row["currency"])
    if places is None:
        issues.append("unsupported_currency")
        return result, None
    unit = Decimal(1).scaleb(-places)
    result["minor_unit"] = amount(unit)
    q = decimal_text(row.get("quantity"), 6, 12)
    price = decimal_text(row.get("unit_price"), 8, 16)
    reported = decimal_text(row.get("subtotal"), places)
    if q is None or q <= 0:
        issues.append("quantity")
    if price is None:
        issues.append("unit_price")
    if reported is None:
        issues.append("subtotal_precision_or_missing")
    if rounding is None:
        issues.append("rounding_required")
    if issues:
        return result, None

    def rounded(value):
        return value.quantize(unit, rounding=rounding)

    extended = q * price
    expected = rounded(extended)
    result.update(
        raw_product=amount(extended),
        expected_subtotal=amount(expected),
        subtotal_delta_minor=delta(reported, expected, unit),
    )
    if reported != expected:
        issues.append("subtotal_mismatch")

    # A tax rate of zero still requires an explicit basis and inclusion flag.
    included = row.get("tax_included")
    base = decimal_text(row.get("tax_base"), places)
    percent = decimal_text(row.get("tax_rate_pct"), 6, 3)
    declared = decimal_text(row.get("declared_tax"), places)
    if type(included) is not bool:
        issues.append("tax_flag_required")
    if base is None:
        issues.append("tax_base_required")
    if percent is None or percent > 100:
        issues.append("tax_rate_required")
    if included is True and split not in ("net_first", "tax_first"):
        issues.append("inclusive_split_required")
    if "declared_tax" in row and declared is None:
        issues.append("tax_precision")
    if issues:
        return result, None
    rate = percent / 100
    if included:
        gross = expected
        # Compare the two legitimate mathematical rounding orders; the
        # caller supplies the agreed one, never the script.
        tax_first = rounded(gross * rate / (1 + rate))
        net_first = rounded(gross / (1 + rate))
        result["split_difference_minor"] = delta(tax_first, gross - net_first, unit)
        net = net_first if split == "net_first" else gross - tax_first
        tax = gross - net
    else:
        net = expected
        tax = rounded(net * rate)
        gross = net + tax
    if base != net:
        issues.append("tax_base_mismatch")
        result["base_delta_minor"] = delta(base, net, unit)
        return result, None
    if declared is not None:
        result["tax_delta_minor"] = delta(declared, tax, unit)
        if declared != tax:
            issues.append("tax_mismatch")
            return result, None
    result.update(net=amount(net), tax=amount(tax), gross=amount(gross))
    return result, (net, tax, gross)


def check(data):
    if (
        not isinstance(data, dict)
        or set(data) - KEYS
        or data.get("schema") != "quote-check-1"
    ):
        raise ValueError("unexpected fields or version")
    rows = data.get("rows")
    if not isinstance(rows, list) or not 1 <= len(rows) <= 5000:
        raise ValueError("row count")
    ids = [source(row) for row in rows]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate line")
    currency = data.get("currency")
    if not isinstance(currency, str) or not re.fullmatch("[A-Z]{3}", currency):
        raise ValueError("invalid quote currency")
    rounding = data.get("rounding")
    split = data.get("inclusive_split")
    if rounding is not None and not isinstance(rounding, str):
        raise ValueError("rounding")
    if split is not None and split not in ("net_first", "tax_first"):
        raise ValueError("inclusive split")
    result = {
        "currency": currency,
        "rounding": rounding if rounding in ROUNDING else None,
        "inclusive_split": split,
        "status": "review",
        "issues": [],
        "rows": [],
    }
    with localcontext() as ctx:
        ctx.prec = 80
        totals = [Decimal(0), Decimal(0), Decimal(0)]
        for row in rows:
            detail, values = line(row, currency, ROUNDING.get(rounding), split)
            result["rows"].append(detail)
            if values is not None:
                for i, val in enumerate(values):
                    totals[i] += val
        blocked = [row["id"] for row in result["rows"] if row["issues"]]
        if blocked:
            result["issues"].append("unresolved_rows")
            result["blocked_rows"] = blocked
            return result
        if "declared_total" in data:
            places = DIGITS[currency]
            submitted = decimal_text(data["declared_total"], places)
            if submitted is None:
                result["issues"].append("declared_total_precision")
                return result
            result["total_delta_minor"] = delta(
                submitted, totals[2], Decimal(1).scaleb(-places)
            )
            if submitted != totals[2]:
                result["issues"].append("total_mismatch")
                return result
        result["totals"] = {
            key: amount(value)
            for key, value in zip(("net", "tax", "gross"), totals, strict=True)
        }
        result["status"] = "arithmetic_match"
        return result
