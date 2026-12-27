"""Inspect transcribed rows in physical page order. No correction of source text."""

import re
from datetime import date

HEAD = ["事项", "金额", "大写", "开始", "结束"]
MONEY = re.compile(
    r"(?:0|[1-9][0-9]{0,11}|[1-9][0-9]{0,2}(?:,[0-9]{3}){1,3})(?:\.[0-9]{1,2})?"
)
DIGITS = "零壹贰叁肆伍陆柒捌玖"


def fen(text):
    s = text.strip().removeprefix("人民币").strip()
    if s.startswith(("¥", "￥")):
        s = s[1:].strip()
    if not MONEY.fullmatch(s):
        return None
    whole, _, fraction = s.replace(",", "").partition(".")
    return int(whole) * 100 + int(fraction.ljust(2, "0"))


def uppercase(cents):
    """Generate one conservative canonical comparison form, up to 9999 亿."""
    if not 0 <= cents < 10**14:
        raise ValueError("money_range")
    yuan, part = divmod(cents, 100)
    words = ""
    skipped = False
    for power, suffix in ((8, "亿"), (4, "万"), (0, "")):
        group = yuan // 10**power % 10000
        if not group:
            skipped |= bool(words)
            continue
        if words and (skipped or group < 1000):
            words += "零"
        skipped = False
        chunk = ""
        for level in range(3, -1, -1):
            digit = group // 10**level % 10
            if digit:
                if skipped:
                    chunk += "零"
                chunk += DIGITS[digit] + ("", "拾", "佰", "仟")[level]
                skipped = False
            elif chunk:
                skipped = True
        words += chunk + suffix
        skipped = False
    words = (words or "零") + "元"
    if not part:
        return words + "整"
    jiao, cents = divmod(part, 10)
    if jiao:
        words += DIGITS[jiao] + "角"
    elif yuan:
        words += "零"
    return words + (DIGITS[cents] + "分" if cents else "整")


def normal_form(text):
    return (
        "".join(text.split())
        .removeprefix("人民币")
        .translate(str.maketrans("圆正", "元整"))
    )


def parse_day(raw):
    text = raw.strip()
    hit = re.fullmatch(r"([0-9]{4})年([0-9]{1,2})月([0-9]{1,2})日", text)
    if not hit:
        hit = re.fullmatch(r"([0-9]{4})([-/.])([0-9]{1,2})\2([0-9]{1,2})", text)
        if not hit:
            return None
        parts = hit.group(1, 3, 4)
    else:
        parts = hit.groups()
    try:
        return date(*map(int, parts))
    except ValueError:
        return None


def inspect(cells):
    item, amount, capitals, start, end = cells
    errors = []
    if not item.strip():
        errors.append("missing_item")
    number = fen(amount)
    expected = None
    if number is None:
        errors.append("invalid_amount")
    else:
        expected = uppercase(number)
        options = {expected}
        if expected.endswith("角整"):
            options.add(expected[:-1])
        if normal_form(capitals) not in options:
            errors.append("uppercase_review")
    a, b = parse_day(start), parse_day(end)
    if a is None:
        errors.append("invalid_start")
    if b is None:
        errors.append("invalid_end")
    if a and b and a > b:
        errors.append("reversed_interval")
    return {
        "cells": cells,
        "amount_fen": number,
        "expected_uppercase": expected,
        "issues": errors,
    }


def merge(pages, claimed):
    """Merge only explicitly flagged first data rows on adjacent pages."""
    rows, headers = [], []
    for p, page in enumerate(pages, 1):
        first = True
        for i, row in enumerate(page.rows, 1):
            trace = {"page": p, "line": i, "source": page.file, "raw": row.cells}
            values = [c.strip() for c in row.cells]
            if values == HEAD:
                if row.continuation or i != 1:
                    raise ValueError("ambiguous_header")
                headers.append(trace)
                continue
            if not any(values):
                raise ValueError("empty_row")
            if row.continuation:
                if not first or not rows or rows[-1][-1]["page"] != p - 1:
                    raise ValueError("disconnected_continuation")
                # A repeated amount could be a second line item, not a wrapped
                # description. Refuse to count or concatenate such a row.
                if any(t["raw"][1].strip() for t in rows[-1]) and values[1]:
                    raise ValueError("ambiguous_amount")
                rows[-1].append(trace)
            else:
                rows.append([trace])
            first = False
    reviewed = []
    for fragments in rows:
        fields = [
            "".join(f["raw"][i].strip() for f in fragments) for i in range(len(HEAD))
        ]
        reviewed.append({"fragments": fragments, **inspect(fields)})
    amounts = [r["amount_fen"] for r in reviewed]
    total = sum(amounts) if amounts and None not in amounts else None
    control = fen(claimed) if claimed is not None else None
    if claimed is not None and control is None:
        raise ValueError("invalid_claimed_total")
    return {
        "headings": headers,
        "rows": reviewed,
        "sum_fen": total,
        "declared_total": claimed,
        "agrees": control == total
        if control is not None and total is not None
        else None,
    }
