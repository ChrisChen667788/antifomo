"""Review copy layout, manually labelled notes, CER and independent decisions."""

import json
import unicodedata
from hashlib import sha256
from html import escape

from PIL import ImageStat


def distance(text, truth):
    # Bounded by per-block and batch limits in scan.py. Count insertions too.
    line = list(range(len(text) + 1))
    for i, a in enumerate(truth, 1):
        prev, line = line, [i]
        for j, b in enumerate(text, 1):
            line.append(min(prev[j] + 1, line[-1] + 1, prev[j - 1] + (a != b)))
    return line[-1]


def candidates(code):
    # One substitution per suggestion. No replacement of the source, no
    # combinatorial guesses when a code contains more than one ambiguous glyph.
    alternatives = {
        "O": "0",
        "0": "O",
        "1": "Il",
        "I": "1",
        "l": "1",
        "S": "5",
        "5": "S",
        "8": "B",
        "B": "8",
    }
    versions = []
    for i, c in enumerate(code):
        norm = unicodedata.normalize("NFKC", c)
        glyphs = list(alternatives.get(norm, ""))
        if norm != c and len(norm) == 1:
            glyphs.append(norm)
        for glyph in glyphs:
            versions.append(
                {
                    "offset": i,
                    "from": c,
                    "to": glyph,
                    "candidate": code[:i] + glyph + code[i + 1 :],
                }
            )
    return versions


def target(page, block):
    return sha256(
        json.dumps(
            [
                page.sha256,
                page.order,
                page.clockwise,
                page.gutter,
                block.rect,
                block.kind,
                block.raw,
            ],
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode()
    ).hexdigest()


def consensus(votes, digest):
    if any(v.target_sha256 != digest for v in votes):
        raise ValueError("stale_vote")
    actors = {
        unicodedata.normalize("NFKC", v.reviewer).strip().casefold() for v in votes
    }
    if "" in actors or len(actors) != len(votes):
        raise ValueError("duplicate_reviewer")
    if len(votes) < 2:
        return "awaiting_pair", None
    if votes[0].choice == votes[1].choice:
        if len(votes) == 3:
            raise ValueError("unnecessary_adjudication")
        return "agreed", votes[0].choice
    if len(votes) == 2:
        return "needs_third", None
    return "adjudicated", votes[2].choice


def layout(page, image):
    if page.gutter is not None and not 0 < page.gutter < image.width:
        raise ValueError("gutter_outside")
    std = None
    if page.background is not None:
        crop = image.crop(page.background.checked(image.size))
        if min(crop.size) < 8:
            raise ValueError("small_noise_sample")
        std = ImageStat.Stat(crop.convert("L")).stddev[0]
    blocks = []
    seen = set()
    for index, block in enumerate(page.blocks, 1):
        rect = block.checked(image.size)
        if rect in seen:
            raise ValueError("duplicate_block")
        seen.add(rect)
        col = 1
        if page.gutter is not None:
            if rect[0] < page.gutter < rect[2] and block.kind != "note":
                raise ValueError("ambiguous_column")
            if rect[0] >= page.gutter:
                col = 2
        digest = target(page, block)
        state, choice = consensus(block.votes, digest)
        candidate = candidates(block.raw) if block.kind == "code" else []
        blocks.append(
            {
                "block": index,
                "column": col,
                "rect": rect,
                "kind": block.kind,
                "raw": block.raw,
                "candidates": candidate,
                "target_sha256": digest,
                "votes": [v.model_dump() for v in block.votes],
                "decision": state,
                "choice": choice,
                "truth_chars": len(block.truth or ""),
                "errors": distance(block.raw, block.truth)
                if block.truth is not None
                else None,
            }
        )
    blocks.sort(key=lambda b: (b["column"], b["rect"][1], b["rect"][0]))
    body = [b for b in blocks if b["kind"] != "note"]
    return {
        "dpi": page.dpi,
        "background_stddev": std,
        "gutter": page.gutter,
        "reading": body,
        "margin_notes": [b for b in blocks if b["kind"] == "note"],
        "source_text": "\n".join(b["raw"] for b in body),
    }


def assessment(pages):
    groups = {}
    pending = []
    conflicts = pairs = 0
    for page in pages:
        view = page["layout"]
        dpi, std = view["dpi"], view["background_stddev"]
        resolution = (
            "unknown"
            if dpi is None
            else "<200"
            if dpi < 200
            else "200-299"
            if dpi < 300
            else "300+"
        )
        noise = (
            "unknown"
            if std is None
            else "<5"
            if std < 5
            else "5-14"
            if std < 15
            else "15+"
        )
        group = groups.setdefault(
            (resolution, noise),
            {
                "dpi": resolution,
                "noise": noise,
                "pages": 0,
                "truth_chars": 0,
                "errors": 0,
                "unlabelled": 0,
            },
        )
        group["pages"] += 1
        for entry in [*view["reading"], *view["margin_notes"]]:
            if entry["kind"] != "note":
                if entry["errors"] is not None:
                    group["truth_chars"] += entry["truth_chars"]
                    group["errors"] += entry["errors"]
                else:
                    group["unlabelled"] += 1
            if entry["decision"] != "awaiting_pair":
                pairs += 1
                conflicts += entry["decision"] != "agreed"
            if entry["decision"] == "needs_third":
                pending.append(
                    {
                        "page": page["order"],
                        "block": entry["block"],
                        "target_sha256": entry["target_sha256"],
                    }
                )
    for group in groups.values():
        group["cer"] = (
            group["errors"] / group["truth_chars"] if group["truth_chars"] else None
        )
    return {
        "quality": list(groups.values()),
        "pairs": pairs,
        "disagreements": conflicts,
        "agreement": (pairs - conflicts) / pairs if pairs else None,
        "needs_third": pending,
    }


_LABELS = {
    "invalid_start": "开始日期无效",
    "invalid_end": "结束日期无效",
    "reversed_interval": "日期倒置",
    "missing_item": "缺少事项",
    "uppercase_review": "大写金额待核",
    "invalid_amount": "数字金额无法读取",
}


def table_section(table):
    if not table["rows"]:
        return ""
    amount = table["sum_fen"]
    amount_label = (
        f"¥ {amount // 100:,}.{amount % 100:02d}"
        if amount is not None
        else "暂无法汇总"
    )
    comparison = {True: "与申报额一致", False: "与申报额不同", None: "尚未比较"}[
        table["agrees"]
    ]
    parts = [
        f"<h2>跨页表格 · {len(table['rows'])} 行</h2><p>数字栏合计 {amount_label}　{comparison}</p>"
    ]
    for row in table["rows"]:
        item, number, upper, start, end = map(escape, row["cells"])
        trace = " · ".join(
            f'<a href="#p{f["page"]}">第 {f["page"]} 页第 {f["line"]} 行</a>'
            for f in row["fragments"]
        )
        issues = "、".join(_LABELS[c] for c in row["issues"])
        start_open = " open" if issues else ""
        parts.append(
            f'<details class="line"{start_open}><summary>{item}　{number} <strong>{issues}</strong></summary><small>{trace}</small><p>{upper}　{start} 至 {end}</p>'
        )
        if "uppercase_review" in row["issues"]:
            parts.append(f"<p>根据数字栏换算　{escape(row['expected_uppercase'])}</p>")
        parts.append("</details>")
    return "".join(parts)


def html_preview(report):
    parts = [
        """<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; img-src 'self' file:; base-uri 'none'">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>扫描件复核 · Anti-FOMO</title>
<style>
:root{color-scheme:light dark;font:16px/1.65 system-ui,sans-serif}main{max-width:58rem;margin:auto;padding:1rem;overflow-wrap:anywhere}
h1{font-size:1.6rem}h2{font-size:1.15rem}img{display:block;max-width:100%;margin:1rem 0}
summary{cursor:pointer;padding:.6rem 0}article{margin:1.5rem 0;border-top:1px solid #8888}
p{white-space:pre-wrap}aside{padding:.75rem 1rem;background:#7a94c51a;border-radius:.5rem}
small{display:block;opacity:.88}li{padding:.5rem 0}
:root{--bg:#f4f6fa;--card:white;--fg:#172234;--link:#1652be;--warn:#924300}
@media(prefers-color-scheme:dark){:root{--bg:#12161d;--card:#1d2530;--fg:#edf2ff;--link:#9fc1ff;--warn:#ffbc75}}
body{background:var(--bg);color:var(--fg);margin:0}a{color:var(--link)}strong{color:var(--warn);font-size:.92em}
summary{min-height:44px;box-sizing:border-box}summary:focus-visible,a:focus-visible{outline:3px solid var(--link);outline-offset:3px}
.line,article{padding:.15rem 1rem;border:1px solid #7a94c529;border-radius:.65rem;background:var(--card);margin:.5rem 0}
article:target{outline:2px solid var(--link)}
@media(min-width:700px){main{padding:2rem}.line,article{padding:.4rem 1.35rem}}
</style><main><h1>扫描件复核</h1><p>离线派生页 · 原文转录与批注分开显示。请回到原件核验后再引用。</p>"""
    ]
    stats = report["assessment"]
    parts.append(
        f"<aside>{len(report['pages'])} 页　双人已审 {stats['pairs']} 项　待第三人裁定 {len(stats['needs_third'])} 项</aside>"
    )
    parts.append(table_section(report["table"]))
    for page in report["pages"]:
        header = f"第 {page['order']} 页"
        changed = any(r["rescan"] for r in page["regions"])
        label = "含复扫替换，转录及判断仍指向原件" if changed else "校正页图"
        parts.append(
            f'<article id="p{page["order"]}"><h2>{header}</h2><details><summary>{label}</summary><img alt="{header}" src="{page["derived"]}"></details>'
        )
        for mark in page["regions"]:
            if mark["review_required"]:
                parts.append(
                    f"<aside><strong>印章区域 {mark['seal']} 与文字相交</strong><br>像素坐标 {list(mark['rect'])}　请核对原件</aside>"
                )
        for field in ("reading", "margin_notes"):
            records = page["layout"][field]
            if not records:
                continue
            if field == "margin_notes":
                parts.append("<aside>手写批注 · 不进入正文")
            parts.append("<ol>")
            for block in records:
                state = {
                    "awaiting_pair": "待双人复核",
                    "agreed": "判断一致",
                    "needs_third": "待第三人裁定",
                    "adjudicated": "已裁定",
                }[block["decision"]]
                outcome = {"accept": " · 认可", "reject": " · 驳回", None: ""}[
                    block["choice"]
                ]
                parts.append(
                    f"<li><small>栏 {block['column']}　原块 {block['block']}　{state}{outcome}</small><p>{escape(block['raw'])}</p>"
                )
                if block["candidates"]:
                    alternatives = "　".join(
                        escape(c["candidate"]) for c in block["candidates"]
                    )
                    parts.append(
                        f"<details><summary>查看易混编号候选</summary>{alternatives}</details>"
                    )
                parts.append("</li>")
            parts.append("</ol>")
            if field == "margin_notes":
                parts.append("</aside>")
        parts.append("</article>")
    return "".join(parts) + "</main></html>"
