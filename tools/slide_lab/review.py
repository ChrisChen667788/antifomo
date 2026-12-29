"""Portable blind comparison. The local HTML contains the rendered pages, not any source assets."""

from __future__ import annotations

import json
import re
import secrets
from pathlib import Path

from .catalog import atomic
from .model import LAYOUTS, contrast


def valid_profile(v):
    return (
        isinstance(v, dict)
        and set(v) == {"format", "accent", "decks", "assets", "pages", "points"}
        and v["format"] == "af-style-1"
        and all(
            type(v[k]) is int and 0 <= v[k] <= 10_000_000
            for k in ("decks", "assets", "pages")
        )
        and 3 <= v["decks"] <= v["pages"]
        and isinstance(v["accent"], str)
        and bool(re.fullmatch("[A-F0-9]{6}", v["accent"]))
        and contrast(v["accent"]) >= 4.5
        and isinstance(v["points"], list)
        and len(v["points"]) == 3
        and all(
            isinstance(row, list)
            and len(row) == 5
            and all(type(i) is int and -8 <= i <= 8 for i in row)
            for row in v["points"]
        )
    )


def review(out, style, trace, pairs):
    if not valid_profile(style):
        raise ValueError("invalid profile")
    cards = []
    for entry, pair in zip(trace, pairs, strict=True):
        # Raters see two renderings with the same typography and palette.
        if pair is None:
            continue
        (left, first), (right, second) = pair
        if left not in LAYOUTS or right not in LAYOUTS or left == right:
            continue
        if first.stats["blocked"] or second.stats["blocked"]:
            continue
        items = [[left, first.preview], [right, second.preview]]
        if secrets.randbelow(2):
            items.reverse()
        cards.append({"page": entry["page"], "bin": entry["bin"], "pair": items})
    if not cards:
        return 0
    data = json.dumps(
        {"style": style, "cards": cards, "order": LAYOUTS},
        ensure_ascii=True,
        allow_nan=False,
    ).replace("<", "\\u003c")
    template = Path(__file__).with_name("review.html").read_text(encoding="utf-8")
    atomic(out / "review.html", template.replace("__REVIEW_DATA__", data))
    return len(cards)
