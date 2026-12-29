"""Shared 960 pt scene recipes. Rebuild the web snapshot with -m app.services.commercial_slides_scene."""

from __future__ import annotations

import json
import re
from pathlib import Path

LAYOUTS = ("evidence", "journey", "layers")


def split_item(line):
    label, divider, text = line.partition("｜")
    if divider and 0 < len(label.strip()) <= 18 and text.strip():
        return label, text
    return "", line


def dates(lines):
    """A date index, only when one year is explicit. Never infer missing deadlines."""
    copy = " ".join(lines)
    if "同年" not in copy or re.search(
        r"跨年|次年|翌年|明年|上年|去年|[0-9]{4}年", copy
    ):
        return []
    matches = re.findall(r"(?<![0-9])([0-9]{1,2})[ ]*月[ ]*([0-9]{1,2})[ ]*日", copy)
    days = sorted({(int(m), int(d)) for m, d in matches})
    last_day = (0, 31, 29, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)
    if len(days) != 3 or any(
        not (1 <= m <= 12 and 1 <= d <= last_day[m]) for m, d in days
    ):
        return []
    return [f"{m} 月 {d} 日" for m, d in days]


def split_panel(line):
    """Only split at natural CJK boundaries, without deleting a character."""
    if not 36 <= len(line) <= 132 or "\n" in line:
        return None
    for separators in ("。；", "，"):
        cuts = [
            i
            for i, c in enumerate(line, 1)
            if c in separators
            and 0.32 * len(line) <= i <= 0.73 * len(line)
            and not line[i].isspace()
            and max(i, len(line) - i) <= 77
        ]
        if cuts:
            point = min(cuts, key=lambda i: abs(i * 100 - len(line) * 54))
            return line[:point], line[point:]
    return None


def fields(page, number, count):
    lines = [s.strip() for s in page["body"] if s.strip()]
    full = len(lines) >= 4
    content = lines[1:-1] if full else lines
    if not content:
        return {}, None
    values = {
        "title": page["title"],
        "source": page["source"],
        "folio": f"{number:02} / {count:02}",
    }
    if full:
        values.update(lead=lines[0], decision=lines[-1])
    for i, line in enumerate(content):
        label, text = split_item(line)
        values[f"head{i}"] = label
        values[f"text{i}"] = text if label else ""
        values[f"plain{i}"] = line if not label else ""
        values[f"num{i}"] = f"{i + 1:02}"
    layout = page["layout"]
    if (
        layout == "layers"
        and full
        and len(content) >= 3
        and sum(map(len, content)) >= len(content) * 54
    ):
        pairs = [split_panel(values[f"text{i}"]) for i in range(len(content))]
        if all(pairs):
            layout = "blueprint"
            for i, (left, right) in enumerate(pairs):
                values[f"text{i}"], values[f"tail{i}"] = left, right
    if layout == "evidence" and (marked := dates(lines)):
        layout = "dates"
        values.update({f"date{i}": d for i, d in enumerate(marked)})
    return values, (layout, len(content), full)


def recipe(layout, n, full):
    """Drawing operations use palette roles. Only named text slots contain business content."""
    ops = []

    def op(*args):
        ops.append([round(v, 2) if isinstance(v, float) else v for v in args])

    def box(x, y, w, h, color):
        op("rect", color, x, y, w, h)

    def dot(x, y, r, color):
        op("oval", color, x - r, y - r, r * 2, r * 2)

    def path(color, *xy):
        op("path", color, *xy)

    def text(key, x, y, w, h, pt, color="ink", bold=False, center=False):
        op("text", color, x, y, w, h, key, pt, int(bold), int(center))

    def tick(x, y, r, c):
        path(
            c,
            x - r,
            y,
            x - 0.8 * r,
            y - 0.24 * r,
            x - 0.31 * r,
            y + 0.18 * r,
            x + 0.77 * r,
            y - 0.88 * r,
            x + r,
            y - 0.66 * r,
            x - 0.28 * r,
            y + 0.64 * r,
        )

    def paper(x, y, k):
        box(x, y, 40 * k, 50 * k, "accent")
        box(x + 2 * k, y + 2 * k, 36 * k, 46 * k, "bg")
        box(x + 7 * k, y + 9 * k, 10 * k, 5 * k, "accent")
        for j, w in enumerate([26, 26, 18, 12]):
            box(
                x + 7 * k,
                y + (20 + 6 * j) * k,
                w * k,
                1.9 * k,
                "dim" if j == 0 else "rule",
            )

    def iso(x, y, w, h, shade):
        # Editable top plane and two extruded faces.
        d = 9
        path("dim", x - w, y, x, y + h, x, y + h + d, x - w, y + d)
        path("ink", x + w, y, x, y + h, x, y + h + d, x + w, y + d)
        path(shade, x, y - h, x + w, y, x, y + h, x - w, y)
        path("bg", x - w * 0.65, y, x, y - h * 0.65, x + w * 0.65, y, x, y + h * 0.65)
        path(shade, x - w * 0.59, y, x, y - h * 0.59, x + w * 0.59, y, x, y + h * 0.59)

    if layout == "cover":
        # A stack of review copies. Keep every facet editable. No faux metrics.
        for k in range(3):
            for j in range(5):
                dot(868 + 15 * j, 101 + 15 * k, 1.5, "rule")
                dot(672 + 15 * j, 371 + 15 * k, 1.5, "rule")
        for x, y, c in [(686, 160, "accent"), (909, 380, "dim")]:
            box(x - 7, y - 1, 14, 2, c)
            box(x - 1, y - 7, 2, 14, c)
        # Parallel faces share the same projection.
        for k in (2, 1, 0):
            y = 174 + 52 * k
            path(
                "ink" if not k else "dim",
                685,
                y + 37,
                803,
                y + 96,
                902,
                y + 48,
                902,
                y + 56,
                803,
                y + 105,
                685,
                y + 46,
            )
            path(
                "dim" if not k else "rule",
                685,
                y + 37,
                803,
                y + 96,
                803,
                y + 105,
                685,
                y + 46,
            )
            path(
                "accent" if not k else "tint",
                685,
                y + 37,
                784,
                y - 12,
                902,
                y + 48,
                803,
                y + 96,
            )
            if k:
                path("rule", 697, y + 37, 784, y - 6, 890, y + 48, 803, y + 90)
                path("tint", 701, y + 37, 784, y - 4, 886, y + 48, 803, y + 88)
                for x in range(3):
                    dot(874 + x * 7, y + 66 - x * 3.5, 1.3, "bg")
        # Raised paper and fold.
        path(
            "rule",
            709,
            196,
            771,
            165,
            771,
            118,
            843,
            153,
            857,
            175,
            857,
            229,
            798,
            257,
            709,
            213,
        )
        path(
            "dim", 710, 119, 720, 114, 794, 150, 816, 177, 816, 243, 806, 249, 710, 201
        )
        path("bg", 716, 124, 789, 160, 806, 184, 806, 243, 716, 199)
        path("rule", 789, 160, 789, 177, 806, 184)
        for i, w in enumerate((24, 61, 53, 39)):
            t = 142 + i * 12
            path(
                "accent" if not i else "dim",
                729,
                t,
                729 + w,
                t + w / 2,
                729 + w,
                t + w / 2 + 4,
                729,
                t + 4,
            )
        dot(842, 228, 35, "bg")
        dot(842, 228, 30, "accent")
        tick(842, 231, 17, "bg")
        return ops

    def pictogram(i, x, y):
        # A question, a source, a comparison and a review. Pure illustration.
        dot(x, y, 36, "tint")
        if i == 0:
            box(x - 21, y - 17, 42, 28, "accent")
            path("accent", x - 12, y + 10, x - 12, y + 20, x - 2, y + 10)
            for j in (-1, 0, 1):
                dot(x + 10 * j, y - 3, 2.5, "bg")
        elif i == n - 1:
            dot(x, y, 21, "accent")
            tick(x, y + 1, 13, "bg")
        elif i == 1:
            paper(x - 15, y - 18, 0.75)
        else:
            for j, h in enumerate((12, 22, 34)):
                box(x - 18 + j * 14, y + 16 - h, 8, h, "dim" if j == 0 else "accent")

    # Editorial header and signature.
    box(36, 27, 5, 30, "accent")
    text("title", 53, 13, 842, 56, 30, "ink", True)
    for k, shade in enumerate(["rule", "dim", "accent"]):
        path(
            shade,
            893 + 10 * k,
            52,
            902 + 10 * k,
            31,
            909 + 10 * k,
            31,
            900 + 10 * k,
            52,
        )
    if full:
        text("lead", 54, 68, 868, 38, 16, "dim")
    top, bottom = (121, 399) if full else (87, 471)
    h = bottom - top
    box(36, top - 9, 888, 1, "rule")
    if layout == "blueprint":
        # A locator per row highlights its plane in the same stack. The right
        # rail holds the remainder of the user's sentence, never generated text.
        row = h / n
        for i in range(n):
            r = top + i * row
            mid = r + row / 2
            box(36, r + 2, 212, row - 4, "tint")
            box(36, r + 2, 4, row - 4, "accent" if not i else "rule")
            if i:
                box(256, r, 346, 0.8, "rule")
            for j in reversed(range(n)):
                y = mid + (j - (n - 1) * 0.5) * 10
                color = "accent" if j == i else "rule"
                path(
                    "ink" if j == i else "dim",
                    52,
                    y,
                    74,
                    y + 8,
                    96,
                    y,
                    96,
                    y + 2,
                    74,
                    y + 10,
                    52,
                    y + 2,
                )
                path(color, 52, y, 74, y - 8, 96, y, 74, y + 8)
                if i == j:
                    path("bg", 66, y, 74, y - 3, 82, y, 74, y + 3)
            text(f"num{i}", 111, mid - 23, 112, 16, 12, "accent", True)
            text(f"head{i}", 110, mid - 7, 133, 34, 18, "ink", True)
            box(243, mid, 15, 1, "dim")
            dot(244, mid + 0.5, 2.6, "accent")
            text(f"text{i}", 268, r + 4, 319, row - 8, 15, "ink")
            box(623, r + 2, 301, row - 4, "tint")
            box(623, mid - 11, 3, 22, "accent")
            path(
                "dim",
                601,
                mid - 1,
                611,
                mid - 1,
                611,
                mid - 4,
                617,
                mid,
                611,
                mid + 4,
                611,
                mid + 1,
                601,
                mid + 1,
            )
            text(f"tail{i}", 637, r + 5, 276, row - 10, 15, "ink")
    elif layout == "journey":
        w = 888 / n
        middle = top + h * 0.207
        for i in range(n - 1):
            x = 36 + w * (i + 0.5) + 38
            end = x + w - 76
            box(x, middle - 1, end - x - 7, 2, "rule")
            path("accent", end - 10, middle - 5, end, middle, end - 10, middle + 5)
        for i in range(n):
            x = 36 + i * w
            pictogram(i, x + w / 2, middle)
            if i:
                box(x, top + h * 0.42, 1, h * 0.53, "rule")
            text(f"num{i}", x + 5, top + h * 0.34, w - 10, 21, 12, "accent", True, True)
            text(
                f"head{i}",
                x + 8,
                top + h * 0.42,
                w - 16,
                h * 0.16,
                21,
                "ink",
                True,
                True,
            )
            text(
                f"text{i}",
                x + 10,
                top + h * 0.57,
                w - 20,
                h * 0.44,
                16,
                "ink",
                False,
                True,
            )
            text(
                f"plain{i}",
                x + 10,
                top + h * 0.42,
                w - 20,
                h * 0.54,
                19,
                "ink",
                False,
                True,
            )
    else:
        layers = layout == "layers"
        width = 232 if layers else 200
        box(36, top, width, h, "tint")
        cx = 36 + width / 2
        y = top + h / 2
        if layout == "dates":
            box(68, y - 81, 2, 162, "rule")
            for i in range(3):
                cy = y + (i - 1) * 79
                dot(69, cy, 9, "bg")
                dot(69, cy, 6, "accent" if i == 2 else "dim")
                box(88, cy - 26, 134, 52, "accent" if i == 2 else "bg")
                text(
                    f"date{i}",
                    88,
                    cy - 23,
                    134,
                    46,
                    20,
                    "bg" if i == 2 else "ink",
                    True,
                    True,
                )
        elif not layers:
            dot(cx, y, 81, "bg")
            dot(cx, y, 74, "tint")
            box(cx - 53, y - 46, 83, 106, "rule")
            paper(cx - 42, y - 61, 2.08)
            dot(cx + 34, y + 32, 34, "bg")
            dot(cx + 34, y + 32, 29, "accent")
            tick(cx + 34, y + 34, 17, "bg")
            for a, b in [(-67, -81), (66, 87)]:
                box(cx + a - 5, y + b, 10, 1.75, "accent")
                box(cx + a - 0.875, y + b - 4, 1.75, 10, "accent")
        row = h / n
        start = 36 + width + 26
        if layers:
            for i in reversed(range(n)):
                cy = top + (i + 0.5) * row
                iso(
                    cx,
                    cy - 4,
                    80,
                    min(31, row * 0.39),
                    "accent" if i == 0 else "dim" if i % 2 else "rule",
                )
                # Repeated ports tie each labelled interface to a distinct plane.
                for j in range(3):
                    dot(
                        cx + 43 + j * 9,
                        cy + 4 + (min(31, row * 0.39)) * (37 - 9 * j) / 80 - 3,
                        1.4,
                        "bg",
                    )
                box(cx + 82, cy - 5, start - cx - 87, 1.5, "rule")
                dot(cx + 82, cy - 4, 2.8, "accent")
        for i in range(n):
            r = top + i * row
            if i:
                box(start, r, 924 - start, 1, "rule")
            mid = r + row / 2
            dot(start + 17, mid, 16, "accent" if layers or i == 0 else "tint")
            text(
                f"num{i}",
                start,
                mid - 13,
                34,
                26,
                13,
                "bg" if layers or i == 0 else "accent",
                True,
                True,
            )
            left = start + 48
            text(f"head{i}", left, r + 4, 136, row - 8, 18, "ink", True)
            text(f"text{i}", left + 150, r + 5, 924 - left - 150, row - 10, 16, "ink")
            text(f"plain{i}", left, r + 6, 924 - left, row - 12, 18, "ink")
    if full:
        box(36, 419, 888, 68, "ink")
        box(36, 419, 6, 68, "accent")
        path("bg", 59, 450, 76, 450, 76, 445, 86, 453, 76, 461, 76, 456, 59, 456)
        text("decision", 103, 425, 804, 56, 18, "bg", True)
    box(36, 502, 888, 0.9, "rule")
    text("source", 36, 504, 800, 33, 11, "dim")
    text("folio", 843, 504, 81, 33, 12, "accent", True, True)
    return ops


def snapshot():
    return {"cover": recipe("cover", 0, False)} | {
        f"{layout}-{n}-{int(full)}": recipe(layout, n, full)
        for layout in (*LAYOUTS, "dates", "blueprint")
        for full in (False, True)
        for n in (range(2, 5) if full else range(1, 4))
        if layout != "blueprint" or (full and n >= 3)
    }


if __name__ == "__main__":
    path = (
        Path(__file__).resolve().parents[3]
        / "src/components/commercial/slides-scenes.json"
    )
    path.write_text(json.dumps(snapshot(), separators=(",", ":")) + "\n")
