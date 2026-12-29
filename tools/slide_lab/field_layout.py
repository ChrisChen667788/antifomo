"""Three controlled design comparisons for a verified title and three excerpts."""

from __future__ import annotations

import re
from io import BytesIO

from .blueprint import _new_deck
from .blueprint_art import box, bundle
from .field_deck_art import (
    AQUA,
    BLUE,
    INK,
    LINE,
    NAVY,
    TEAL,
    WHITE,
    document_properties,
    gradient,
    icon,
    rule,
    text,
)
from .field_source import AXES, ROLES

ICE = "EFF5FF"


def _units(t):
    return sum(1 if ord(c) > 127 or c in "MW@%#" else 0.65 for c in t)


class LineBreakError(ValueError):
    """The text does not fit at this size without a prohibited break."""


def lines(t, width, size):
    """Balance lines, keep Latin words and punctuation together, never ellipsize."""
    words = re.findall(r"[A-Za-z0-9_./%+-]+|.", t)
    best = {len(words): (0, [])}
    for i in range(len(words) - 1, -1, -1):
        span = ""
        for j in range(i + 1, len(words) + 1):
            span += words[j - 1]
            remaining = width / size - _units(span)
            if remaining < 0:
                break
            if (
                j not in best
                or span[-1] in "（《【“("
                or (j < len(words) and words[j] in "）。，；：！？、】》”.,) ")
            ):
                continue
            cost = best[j][0] + remaining**2 + (0 if span[-1] in "，；。：、" else 16)
            if i not in best or cost < best[i][0]:
                best[i] = cost, [span, *best[j][1]]
    if 0 not in best or "".join(best[0][1]) != t:
        raise LineBreakError("不可安全折行，请另选原文")
    return best[0][1]


def _block(s, x, mid, width, height, items, cap):
    for size in range(cap, 12, -1):
        plan = []
        try:
            for label, heading in items:
                fs = size + 2 if heading else size
                for line in lines(label, width - 3, fs):
                    plan.append((line, fs, heading))
        except LineBreakError:
            continue
        h = sum(fs * 1.5 for _, fs, _ in plan)
        if h <= height:
            y = mid - h / 2
            for label, fs, bold in plan:
                text(s, x, y, width, label, fs, BLUE if bold else INK, bold)
                y += fs * 1.5
            return
    raise ValueError("信息超出容量，请更换节选")


def _heading(s, title, x, y, w, h, cap, ink):
    for size in range(cap, 19, -1):
        try:
            seq = lines(title, w - 4, size)
        except LineBreakError:
            continue
        if len(seq) * size * 1.5 <= h:
            y -= len(seq) * size * 0.75
            for part in seq:
                text(s, x, y, w, part, size, ink, True)
                y += size * 1.5
            return
    raise ValueError("标题超出容量")


def draw_excerpt(
    deck, row, variant, icons, *, footer="内部评审    /    商业演示稿节选"
):
    """No arrows or implied workflow. The marker numbers only index excerpts."""
    if (
        variant not in (0, 1)
        or row["role"] not in ROLES
        or row["axis"] not in AXES
        or len(row["items"]) != 3
    ):
        raise ValueError("invalid design")
    page = deck.slides.add_slide(deck.slide_layouts[6])
    s = page.shapes
    axis = row["axis"]
    accent = TEAL if row["role"] == "service" else BLUE
    eyebrow = "服务评审" if row["role"] == "service" else "售前交流"
    side = axis == "focus" and variant == 1
    columns = axis == "layout" and variant == 1
    dark = axis == "contrast" and variant == 1
    if side:
        gradient(s, 0, 0, 355, 540, "E4F0FE", "EFF6FF", "标题区")
        text(s, 36, 32, 280, eyebrow, 14, accent, True)
        _heading(s, row["title"], 36, 158, 287, 158, 29, INK)
        icon(s, icons, row["mark"], 55, 248, 233)
    else:
        if axis == "contrast":
            gradient(
                s,
                0,
                0,
                960,
                158,
                NAVY if dark else ICE,
                "124795" if dark else "DDEFFF",
                "标题区",
            )
        else:
            rule(s, 44, 146, 872)
        text(s, 44, 21, 280, eyebrow, 14, AQUA if dark else accent, True)
        _heading(s, row["title"], 44, 91, 716, 91, 30, WHITE if dark else INK)
        icon(s, icons, row["mark"], 792, 10, 134)
    for i, group in enumerate(row["items"]):
        start = len(s)
        numbered = f"{i + 1:02d}"
        items = [(t, len(group) == 2 and j == 0) for j, t in enumerate(group)]
        if columns:
            x = 44 + 300 * i
            if i:
                box(s, x - 15, 201, 0.8, 238, LINE, "栏线")
            text(s, x, 191, 120, numbered, 29, accent, True)
            box(s, x, 251, 31, 3, accent, "定位线")
            _block(s, x, 362, 268, 203, items, 20)
        else:
            x, w, dy, top = (386, 537, 146, 40) if side else (44, 872, 104, 178)
            y = top + dy * (i + 0.5)
            if i:
                rule(s, x, top + dy * i, w)
            text(s, x, y - 17, 58, numbered, 22, accent, True)
            _block(s, x + 63, y, w - 63, dy - 10, items, 20)
        bundle(s, start, "原文摘录 " + numbered)
    rule(s, 386 if side else 44, 499, 537 if side else 872)
    text(
        s,
        386 if side else 44,
        507,
        350,
        footer,
        12,
        "4A6583",
    )
    return page


def manuscript(rows, variant, icons):
    deck = _new_deck("商业演示稿节选 · 内部评审")
    for index, row in enumerate(rows, 1):
        try:
            draw_excerpt(deck, row, variant, icons)
        except ValueError as e:
            raise ValueError(
                f"第 {index} 题、版式 {variant}，请核对原文容量或图标"
            ) from e
    document_properties(deck, "内部评审，请勿转发。")
    buf = BytesIO()
    deck.save(buf)
    return buf.getvalue()
