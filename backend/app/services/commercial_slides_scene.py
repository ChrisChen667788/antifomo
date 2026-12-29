"""Shared 960 pt scene recipes. Rebuild the web snapshot with -m app.services.commercial_slides_scene."""

from __future__ import annotations

import json
import math
import re
from pathlib import Path

if __package__:
    from . import commercial_slides_dispatch as dispatch
    from . import commercial_slides_illustrate as illustration
else:
    import commercial_slides_dispatch as dispatch
    import commercial_slides_illustrate as illustration

LAYOUTS = ("evidence", "journey", "layers")
TRIPLE = ("columns", "sectionLight", "sectionDark")
TREATMENTS = ("focus", *TRIPLE)


def split_item(line):
    label, divider, text = line.partition("｜")
    if (
        divider
        and label.strip() == label
        and text.strip() == text
        and 0 < len(label) <= 18
        and text
    ):
        return label, text
    return "", line


def dates(lines):
    """A date index, only when one year is explicit. Never infer missing deadlines."""
    copy = " ".join(lines)
    if not re.search(r"同一?年", copy) or re.search(
        r"不同一?年|非同一?年|跨年|次年|翌年|明年|上年|去年|[0-9]{4}年", copy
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


# Select a diagram only if its roles are actually present, in the authored
# order. These expressions also drive the browser through the scene snapshot.
_ROLES = {
    "choiceTitle": r"(?:还是|两种(?:方案|办法|选择)|取舍|如何兼顾|二选一|\b(?:choose between|trade-offs?|two options)\b)",
    "peopleTitle": r"(?:三个岗位|三类人员|三方分工|三方职责|\b(?:three roles|role assignment)\b)",
    "parallel": r"^(?:售前|交付|服务|运营|门店|销售|产品|财务|商务|法务|presales|delivery|service|operations|sales|product|finance|legal)$",
    "conditional": r"(?:没有|缺少|缺失|若|如|未能|未附|不满足|不通过|when |if )",
    "negatedReturn": r"(?:禁止|无需|不得|不宜|不应|不能|不可|不必|不再|不要|并非|避免|取消|切勿|不允许|不建议|不需要|不可以|无需再|勿)[^。；.!?]{0,15}(?:送回|退回)|不(?:直接|予以|再|应当)?(?:送回|退回)|(?:not|never|avoid|cannot|n['’]t|no need to) [a-z ]{0,30}return",
    "front": r"服务台|客服台|客服端|工作台|问答|助手|答复|应答|界面|前端|入口|客户端|应用层|(?:^| )(?:(?:service|help) desk|assistant|portal|workspace|answer|client|ui|chat)(?: |$)",
    "lookup": r"检索|召回|查找|搜索|匹配|(?:^| )(?:search|retrieval|lookup|retriever|rag)(?: |$)",
    "store": r"制度库|知识库|资料库|数据库|条款库|规则库|文档库|索引库|向量库|证据库|数据源|原文库|语料库|(?:^| )(?:knowledge base|index|repository|store|documents|database|sources|corpus)(?: |$)",
    "check": r"核对|复核|核验|审批|签审|会签|审核|审查|审定|验证|验收|审阅|复验|校验|评审|核查|(?:^| )(?:review|verify|approval|validation|check|inspection|verification)(?: |$)",
    "skip": r"免审|免核|不|跳过|无需|禁止|取消|绕过|n[’']t|(?:^| )(?:skip|no|never|not|without|bypass)(?: |$)",
    "exempt": r"无需(?:复核|核验|审核)|跳过审查|免于审批|(?:^| )(?:skip review|no review required|without approval)(?:[., ]|$)",
    "return": r"(?:回到|返回|回至|回到流程|返回流程)(?:第一步|首步|起点|第 *1 *步)|(?:^| )(?:return|go back|loop back) to (?:step (?:1|one)|the start)(?:[., ]|$)",
    "qualifier": r"未|不|否|无|若|如|暂|禁止|必须先|避免|除非|仅在|才能|视情况|条件|[？?]|n[’']t|(?:^| )(?:if|when|unless|not|never|avoid|cannot|without|may|could|might)(?: |$)",
    "handoff": r"签发|发布|留存|回传|移交|转交|交接|发送|记录|归档|存档|提交|交付|交由|上报|发出|处置|执行|出具|回填|投递|办理|放行|跟进|(?:^| )(?:handoff|hand off|record|sign|publish|issue|send|submit|release|deliver|archive|log|transfer)(?: |$)",
}


def _semantic(layout, values, n):
    if layout not in ("layers", "journey") or n not in (3, 4):
        return layout
    labels = [values[f"head{i}"].strip().lower() for i in range(n)]
    if not all(labels):
        return layout
    copy = [values[f"text{i}"] for i in range(n)]
    if any("\n" in s for s in labels + copy):
        return layout

    def has(role, index):
        return re.search(_ROLES[role], labels[index])

    if (
        layout == "layers"
        and n == 3
        and has("lookup", 1)
        and not any(has("skip", i) for i in range(n))
    ):
        # A person-facing surface, retrieval and source. Do not infer service
        # calls or change the order of captions on a source-first slide.
        if has("front", 0) and has("store", 2):
            return "retrieval"
        if has("store", 0) and has("front", 2):
            return "retrievalUp"
    if (
        layout == "journey"
        and max(map(len, labels)) <= 14
        and max(map(len, copy)) <= 64
    ):
        closure = labels[-1] + " " + copy[-1].lower()
        if (
            n == 4
            and re.search(_ROLES["return"], closure)
            and not re.search(_ROLES["qualifier"], closure)
        ):
            return "cycle"
        if (
            has("check", -2)
            and not has("skip", -2)
            and has("handoff", -1)
            and not has("skip", -1)
            and not re.search(_ROLES["exempt"], copy[-2].lower())
        ):
            return "gate"
    return layout


def fields(page, number, count):
    lines = [s.strip() for s in page["body"] if s.strip()]
    if page["layout"] in LAYOUTS and dispatch.ambiguous_metrics(lines):
        return {}, None
    full = len(lines) >= 4 and not (
        len(lines) == 4 and dispatch.detect(lines, page["layout"])
    )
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
    # An explicit three-point composition never turns a lead or a decision
    # into a third point. Temporarily incompatible edits use normal layouts.
    if (
        layout == "evidence"
        and page.get("treatment") in TRIPLE
        and len(lines) == 3
        and not page.get("chart")
        and not page.get("image")
    ):
        return values, (page["treatment"], 3, False)
    # Explicit opt-in to the illustrated evidence treatment. It keeps the
    # literal rows and cannot override process or architecture contracts.
    if (
        layout == "evidence"
        and page.get("treatment") == "focus"
        and 2 <= len(content) <= 4
    ):
        # Only use a metaphor when title and row structure agree. Unlabeled
        # notes, dates and decisions are not evidence of an approved route.
        if full and all(values[f"head{i}"] for i in range(len(content))):
            for item_count, pattern, name in (
                (2, "choiceTitle", "focusChoice"),
                (3, "peopleTitle", "focusPeople"),
            ):
                if len(content) == item_count and re.search(
                    _ROLES[pattern], page["title"].lower()
                ):
                    return values, (name, item_count, True)
        return values, ("focus", len(content), full)
    special = dispatch.detect(content, layout)
    if special:
        name, pairs = special
        for i, (label, detail, sep) in enumerate(pairs):
            values[f"head{i}"] = label
            values[f"text{i}"] = detail
            values[f"join{i}"] = sep
            values[f"plain{i}"] = ""
        if name == "exceptionRow":
            detail = values["text3"].lower()
            start = values["head0"].lower()
            if (
                re.search(_ROLES["conditional"], detail)
                and not re.search(_ROLES["negatedReturn"], detail)
                and any(
                    re.search(_ROLES["conditional"], sentence)
                    and any(
                        part.strip().endswith(
                            ("退回" + start, "送回" + start, "return to " + start)
                        )
                        for part in re.split("[，,]", sentence)
                    )
                    for sentence in re.split("[。；.!?！？;]", detail)
                )
            ):
                name = "returnBranch"
            if page.get("treatment") == "focus":
                name = "conditionList"
        return values, (name, len(content), full)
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
    labels = [values[f"head{i}"].strip().lower() for i in range(len(content))]
    if layout == "compare":
        if (
            not full
            or not all(labels)
            or split_item(lines[0])[0]
            or split_item(lines[-1])[0]
        ):
            return {}, None
        if len(content) == 2:
            layout = "alternatives"
        elif labels == ["接收条件", "退回条件", "办理责任"]:
            layout = "peers"
        else:
            return {}, None
    elif (
        layout == "journey"
        and full
        and len(content) == 3
        and len(set(labels)) == 3
        and all(re.search(_ROLES["parallel"], label) for label in labels)
    ):
        layout = "peers"
    else:
        layout = _semantic(layout, values, len(content))
    if layout == "evidence" and (marked := dates(lines)):
        layout = "dates"
        # An event row is aligned to a date only when its one literal date
        # is the one printed beside it. Do not reorder or bind ambiguous copy.
        if (
            full
            and len(content) in (3, 4)
            and all(values[f"head{i}"] for i in range(len(content)))
        ):
            groups = [
                re.findall(r"(?<![0-9])([0-9]{1,2}) *月 *([0-9]{1,2}) *日", row)
                for row in content
            ]
            per_row = [
                [f"{int(m)} 月 {int(d)} 日" for m, d in matches] for matches in groups
            ]
            if per_row[:3] == [[d] for d in marked] and not any(per_row[3:]):
                layout = "timeline"
            elif len(content) == 3 and all(
                re.fullmatch(r"[0-9]{1,2} *月 *[0-9]{1,2} *日。?", values[f"text{i}"])
                for i in range(3)
            ):
                # Dates out of order: keep each event in the same editable
                # column as its literal date. No sorted secondary index.
                layout = "datePairs"
        values.update({f"date{i}": d for i, d in enumerate(marked)})
    if layout == "timeline":
        # A separate date column is reversible only with an explicit boundary.
        # Keep dates in prose intact (a qualification can depend on them).
        for i in range(3):
            found = re.fullmatch(
                r"([0-9]{1,2} *月 *[0-9]{1,2} *日)，(\S.*)", values[f"text{i}"]
            )
            if found:
                values[f"date{i}"], values[f"text{i}"] = found.groups()
                values[f"moved{i}"] = "yes"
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
            # No status inferred from position.
            paper(x - 15, y - 18, 0.75)
        elif i == 1:
            paper(x - 15, y - 18, 0.75)
        else:
            for j, h in enumerate((12, 22, 34)):
                box(x - 18 + j * 14, y + 16 - h, 8, h, "dim" if j == 0 else "accent")

    if layout in TRIPLE:
        # Parallel points have no connectors or implied recommendation.
        # Every text and number remains a native, independently editable run.
        if layout == "columns":
            box(36, 41, 6, 36, "accent")
            text("title", 56, 16, 866, 84, 33, "ink", True)
            for i in range(3):
                x = 36 + i * 304
                box(x, 126, 280, 1, "rule")
                box(x, 124, 49, 5, "accent")
                text(f"num{i}", x, 141, 140, 66, 42, "accent", True)
                text(f"head{i}", x, 209, 268, 72, 23, "ink", True)
                text(f"text{i}", x, 285, 268, 179, 18)
                text(f"plain{i}", x, 207, 268, 244, 21)
        else:
            # Resolve the title pair against the effective brand, even when
            # a midnight base deck is switched to a light master or vice versa.
            dark = layout == "sectionDark"
            box(36, 20, 888, 124, "dark" if dark else "light")
            box(36, 20, 8, 124, "accent")
            text("title", 68, 27, 828, 110, 35, "light" if dark else "dark", True)
            for i in range(3):
                y = 154 + i * 113
                if i:
                    box(36, y, 888, 1, "rule")
                text(f"num{i}", 42, y + 9, 60, 96, 26, "accent", True)
                text(f"head{i}", 114, y + 9, 213, 96, 21, "ink", True)
                text(f"text{i}", 348, y + 9, 568, 96, 18)
                text(f"plain{i}", 114, y + 9, 802, 96, 20)
        box(36, 502, 888, 0.9, "rule")
        text("source", 36, 504, 800, 33, 11, "dim")
        text("folio", 843, 504, 81, 33, 12, "accent", True, True)
        return ops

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
        lead_y = 70
        text("lead", 54, lead_y, 868, 38, 16, "dim")
    top, bottom = (121, 399) if full else (87, 471)
    h = bottom - top
    box(36, top - 9, 888, 1, "rule")
    if layout in (*dispatch.CONTRACTS, "indicators", "returnBranch", "conditionList"):
        illustration.draw(layout, n, top, h, box, dot, path, text, op)
    elif layout == "alternatives":
        # Both options have exactly the same color, geometry and weight.
        for i in range(2):
            x = 36 + i * 455
            box(x, top + 14, 433, 247, "tint")
            box(x, top + 14, 433, 4, "accent")
            text(f"head{i}", x + 24, top + 32, 385, 70, 24, "ink", True)
            box(x + 24, top + 104, 385, 1, "rule")
            text(f"text{i}", x + 24, top + 114, 385, 125, 19, "ink")
    elif layout == "peers":
        for i in range(3):
            r = top + i * h / 3
            if i:
                box(36, r, 888, 1, "rule")
            box(36, r + 10, 215, h / 3 - 20, "tint")
            box(36, r + 10, 4, h / 3 - 20, "accent")
            text(f"head{i}", 54, r + 13, 185, h / 3 - 26, 20, "ink", True)
            text(f"text{i}", 277, r + 6, 637, h / 3 - 12, 18, "ink")
    elif layout == "datePairs":
        for i in range(3):
            x = 36 + 303 * i
            y = top + h / 2
            box(x, y - 84, 282, 168, "tint")
            box(x, y - 84, 282, 3, "accent")
            text(f"head{i}", x + 9, y - 64, 264, 53, 20, "ink", True, True)
            text(f"text{i}", x + 9, y - 6, 264, 68, 29, "accent", True, True)
    elif layout == "timeline":
        # The optional fourth block carries responsibilities across the whole
        # decision. Giving it its own full-width row avoids a fictitious date.
        row = (h - (80 if n == 4 else 0)) / 3
        box(36, top, 210, 3 * row, "tint")
        box(58, top + row / 2, 2, row * 2, "rule")
        for i in range(3):
            cy = top + (i + 0.5) * row
            if i:
                box(257, top + i * row, 667, 0.9, "rule")
            dot(59, cy, 8, "bg")
            dot(59, cy, 5, "accent" if i == 2 else "dim")
            box(79, cy - 21, 147, 42, "accent" if i == 2 else "bg")
            text(
                f"date{i}",
                83,
                cy - 19,
                139,
                38,
                19,
                "bg" if i == 2 else "ink",
                True,
                True,
            )
            text(f"head{i}", 269, cy - row / 2 + 4, 161, row - 8, 18, "ink", True)
            text(f"text{i}", 440, cy - row / 2 + 4, 484, row - 8, 17, "ink")
        if n == 4:
            box(36, bottom - 68, 888, 68, "tint")
            box(36, bottom - 68, 4, 68, "accent")
            text("head3", 55, bottom - 62, 180, 56, 18, "ink", True)
            text("text3", 250, bottom - 62, 657, 56, 17, "ink")
    elif layout in ("retrieval", "retrievalUp"):
        # Exploded view. The source, search lens and answer window align
        # with their own captions. Horizontal leaders are not flow arrows.
        row = h / 3
        box(36, top, 324, h, "tint")
        cx = 190

        def slab(y, fill, edge):
            path("dim", cx - 95, y, cx, y + 29, cx, y + 36, cx - 95, y + 7)
            path(edge, cx, y + 29, cx + 95, y, cx + 95, y + 7, cx, y + 36)
            path(fill, cx - 95, y, cx, y - 29, cx + 95, y, cx, y + 29)

        for i in range(3):
            r = top + i * row
            cy = r + row / 2
            role = 2 - i if layout == "retrievalUp" else i
            if i:
                box(395, r, 529, 0.8, "rule")
            if role == 0:
                # Answer window with two lines and a paired citation.
                slab(cy + 5, "rule", "ink")
                x, y = cx - 64, cy - 39
                box(x + 5, y + 4, 128, 61, "dim")
                box(x, y, 128, 61, "bg")
                box(x, y, 128, 11, "ink")
                for j in range(3):
                    dot(x + 7 + 6 * j, y + 5.5, 1.5, "bg")
                box(x + 10, y + 21, 57, 4, "accent")
                box(x + 10, y + 32, 88, 3, "rule")
                box(x + 10, y + 41, 72, 3, "rule")
                box(x + 10, y + 50, 45, 3, "rule")
                box(x + 101, y + 31, 38, 23, "accent")
                path("accent", x + 108, y + 53, x + 119, y + 53, x + 108, y + 62)
                for j in (0, 1):
                    box(x + 111 + j * 10, y + 38, 6, 6, "bg")
                    path(
                        "bg",
                        x + 111 + j * 10,
                        y + 44,
                        x + 117 + j * 10,
                        y + 43,
                        x + 111 + j * 10,
                        y + 48,
                    )
            elif role == 1:
                # Search over result lines. The magnifier highlights one row.
                slab(cy + 3, "accent", "ink")
                x, y = cx - 60, cy - 29
                box(x + 5, y + 4, 112, 50, "dim")
                box(x, y, 112, 50, "bg")
                for j in range(3):
                    c = "accent" if j == 1 else "rule"
                    box(x + 9, y + 9 + 13 * j, 6, 6, c)
                    box(x + 21, y + 10 + 13 * j, 77 - j * 9, 4, c)
                x, y = cx + 35, cy - 8
                path(
                    "ink",
                    x + 12,
                    y + 18,
                    x + 18,
                    y + 12,
                    x + 41,
                    y + 35,
                    x + 35,
                    y + 41,
                )
                dot(x, y, 25, "ink")
                dot(x, y, 20, "bg")
                for j in (-1, 0, 1):
                    box(
                        x - 15 + abs(j) * 4,
                        y - 2 + j * 9,
                        30 - abs(j) * 8,
                        4,
                        "accent" if j == 0 else "rule",
                    )
            else:
                # Three offsets of the source document in a single archive.
                for j in (1, 0, -1):
                    slab(cy + j * 12 - 5, "rule" if j == 1 else "bg", "ink")
                for j in range(3):
                    xx, yy = cx - 38 - j * 10, cy - 23 + j * 4
                    path(
                        "accent" if not j else "dim",
                        xx,
                        yy,
                        xx + 62,
                        yy + 19,
                        xx + 57,
                        yy + 21,
                        xx - 5,
                        yy + 2,
                    )
            box(cx + 95, cy + 2, 98, 1.4, "rule")
            dot(cx + 95, cy + 2.7, 3, "accent")
            dot(cx + 193, cy + 2.7, 2, "dim")
            text(f"head{i}", 407, r + 4, 176, row - 8, 19, "ink", True)
            text(f"text{i}", 590, r + 5, 334, row - 10, 16, "ink")
    elif layout == "gate":
        # The diamond marks a review, independent of the outcome. Keep the
        # condition visible and give it its own non-overlapping text budget.
        mid = top + h / 2
        focus = mid - 40
        gate = n - 2
        for i in range(gate):
            cy = mid + (i - 0.5) * 138 if gate == 2 else focus + 43
            if i:
                box(81, mid, 223, 1, "rule")
                box(54, cy - 165, 2, 98, "rule")
                path("dim", 50, cy - 68, 60, cy - 68, 55, cy - 59)
            dot(55, cy - 42, 16, "tint")
            text(f"num{i}", 39, cy - 54, 32, 24, 13, "accent", True, True)
            text(f"head{i}", 81, cy - 62, 223, 39, 20, "ink", True)
            text(f"text{i}", 81, cy - 23, 223, 84, 16)
        if gate == 2:
            # Route the elbow out of the second item, not the dividing line.
            box(310, mid + 26, 26, 2, "dim")
            box(334, focus - 1, 2, 68, "dim")
        for x in (334, 586):
            box(x, focus - 1, 33, 2, "dim")
            path("dim", x + 33, focus - 6, x + 43, focus, x + 33, focus + 6)
        for radius, c in ((98, "tint"), (89, "accent")):
            path(
                c,
                480,
                focus - radius,
                480 + radius,
                focus,
                480,
                focus + radius,
                480 - radius,
                focus,
            )
        dot(480, focus - 40, 15, "bg")
        text(f"num{gate}", 464, focus - 53, 32, 26, 13, "accent", True, True)
        text(f"head{gate}", 416, focus - 19, 128, 42, 21, "bg", True, True)
        box(467, focus + 36, 26, 2, "bg")
        box(331, mid + 66, 298, 72, "tint")
        box(479, focus + 92, 2, 14, "accent")
        dot(480, mid + 66, 2.6, "accent")
        text(f"text{gate}", 339, mid + 68, 282, 68, 16, "ink", False, True)
        x = 647
        dot(x + 16, focus, 16, "ink")
        text(f"num{n - 1}", x, focus - 12, 32, 24, 13, "bg", True, True)
        text(f"head{n - 1}", x + 43, focus - 20, 234, 41, 20, "ink", True)
        text(f"text{n - 1}", x + 43, focus + 22, 234, 84, 16)
    elif layout == "cycle":
        # A directed four-part loop is used only for an explicit return to
        # the first step. Keep labels in authored order for assistive reading.
        mid = top + h / 2
        dot(480, mid, 131, "tint")
        for i in range(4):
            angle = 180 + i * 90

            def polar(radius, delta, start=angle):
                a = math.radians(start + delta)
                return [480 + radius * math.cos(a), mid + radius * math.sin(a)]

            points = []
            for degree in range(5, 87, 4):
                points.extend(polar(108, degree))
            points.extend([*polar(118, 85), *polar(99, 92), *polar(80, 85)])
            for degree in range(85, 4, -4):
                points.extend(polar(90, degree))
            path("accent" if i in (0, 3) else "dim", *points)
            x, y = polar(100, 45)
            dot(x, y, 20, "tint")
            dot(x, y, 17, "ink")
            text(f"num{i}", x - 16, y - 12, 32, 24, 13, "bg", True, True)
            left = i in (0, 3)
            sx = 36 if left else 646
            box(36 if left else 646, y + 16, 278, 1, "rule")
            box(314 if left else 603, y + 15.5, 43, 2, "accent")
            dot(357 if left else 603, y + 16.5, 3, "accent")
            text(f"head{i}", sx, y - 30, 278, 43, 20, "ink", True)
            text(f"text{i}", sx, y + 18, 278, 49, 16)
        paper(456, mid - 34, 1.24)
        # A native pencil crossing the sheet illustrates iteration. There is
        # no implied success mark and no arbitrary claim in the centre.
        path(
            "ink",
            484,
            mid + 24,
            521,
            mid - 13,
            530,
            mid - 4,
            493,
            mid + 33,
            481,
            mid + 36,
        )
        path("bg", 488, mid + 27, 520, mid - 5, 522, mid - 3, 490, mid + 29)
        path("accent", 522, mid - 14, 528, mid - 20, 537, mid - 11, 531, mid - 5)
    elif layout == "blueprint":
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
        elif layout in ("focusChoice", "focusPeople"):
            op(
                "symbol",
                "alternatives" if layout == "focusChoice" else "responsibilities",
                0,
                0,
                0,
                0,
            )
            dot(cx, y, 81, "bg")
            dot(cx, y, 73, "tint")
            if layout == "focusChoice":
                # Two equal branches. Neither endpoint gets an approval mark.
                box(cx - 4, y - 12, 8, 60, "ink")
                for sign in (-1, 1):
                    dx = cx + sign * 38
                    box(min(cx, dx), y - 15, 38, 8, "ink")
                    box(dx - 4, y - 41, 8, 34, "ink")
                    dot(dx, y - 38, 16, "bg")
                    dot(dx, y - 38, 12, "accent")
                    dot(dx, y - 38, 5, "bg")
                dot(cx, y + 38, 17, "bg")
                dot(cx, y + 38, 12, "ink")
                dot(cx, y + 38, 4, "bg")
            else:
                for x, dy in ((cx - 37, -12), (cx + 37, -12), (cx, 10)):
                    color = "accent" if x == cx else "ink"
                    dot(x, y + dy - 19, 17, "tint")
                    dot(x, y + dy - 19, 12, color)
                    dot(x, y + dy + 19, 24, "tint")
                    dot(x, y + dy + 19, 19, color)
                    box(x - 20, y + dy + 19, 40, 22, "tint")
                    box(x - 19, y + dy + 18, 38, 6, color)
            op("end", "", 0, 0, 0, 0)
        elif not layers:
            if layout == "focus":
                op("symbol", "source-review", 0, 0, 0, 0)
            dot(cx, y, 81, "bg")
            dot(cx, y, 74, "tint")
            box(cx - 53, y - 46, 83, 106, "rule")
            paper(cx - 42, y - 61, 2.08)
            dot(cx + 34, y + 32, 34, "bg")
            dot(cx + 34, y + 32, 29, "accent")
            # A magnifier denotes review. A tick can imply approval of a pending item.
            dot(cx + 30, y + 28, 14, "bg")
            dot(cx + 30, y + 28, 10, "accent")
            path(
                "bg", cx + 37, y + 38, cx + 40, y + 35, cx + 52, y + 47, cx + 49, y + 50
            )
            for a, b in [(-67, -81), (66, 87)]:
                box(cx + a - 5, y + b, 10, 1.75, "accent")
                box(cx + a - 0.875, y + b - 4, 1.75, 10, "accent")
            if layout == "focus":
                op("end", "", 0, 0, 0, 0)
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
    return {
        "roles": _ROLES,
        "patterns": dispatch.PATTERNS,
        "contracts": {k: list(v) for k, v in dispatch.CONTRACTS.items()},
        "pair": dispatch.PAIR,
        **{
            f"{kind}-{n}-{int(full)}": recipe(kind, n, full)
            for kind in (*dispatch.CONTRACTS, "indicators")
            for n in (
                range(2, 5)
                if kind == "indicators"
                else (len(dispatch.CONTRACTS[kind]) - 1,)
            )
            for full in (True, False)
        },
        **{
            f"focus-{n}-{int(full)}": recipe("focus", n, full)
            for n in range(2, 5)
            for full in (False, True)
        },
        **{f"{kind}-3-0": recipe(kind, 3, False) for kind in TRIPLE},
        "focusChoice-2-1": recipe("focusChoice", 2, True),
        "focusPeople-3-1": recipe("focusPeople", 3, True),
        "cover": recipe("cover", 0, False),
        "cycle-4-1": recipe("cycle", 4, True),
        "alternatives-2-1": recipe("alternatives", 2, True),
        "conditionList-4-0": recipe("conditionList", 4, False),
        "conditionList-4-1": recipe("conditionList", 4, True),
        "returnBranch-4-0": recipe("returnBranch", 4, False),
        "returnBranch-4-1": recipe("returnBranch", 4, True),
        "peers-3-1": recipe("peers", 3, True),
        "datePairs-3-1": recipe("datePairs", 3, True),
        "timeline-3-1": recipe("timeline", 3, True),
        "timeline-4-1": recipe("timeline", 4, True),
    } | {
        f"{layout}-{n}-{int(full)}": recipe(layout, n, full)
        for layout in (
            *LAYOUTS,
            "dates",
            "blueprint",
            "retrieval",
            "retrievalUp",
            "gate",
        )
        for full in (False, True)
        for n in (range(2, 5) if full else range(1, 4))
        if layout != "blueprint" or (full and n >= 3)
        if not layout.startswith("retrieval") or n == 3
        if layout != "gate" or n >= 3
    }


if __name__ == "__main__":
    path = (
        Path(__file__).resolve().parents[3]
        / "src/components/commercial/slides-scenes.json"
    )
    path.write_text(json.dumps(snapshot(), separators=(",", ":")) + "\n")
