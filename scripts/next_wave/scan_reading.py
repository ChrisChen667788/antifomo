"""Compatibility entry for shared, offline scan_reading functions."""

import sys
from html import escape
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))
from app.services.commercial_wave_scan_reading import (  # noqa: F401
    assessment,
    candidates,
    consensus,
    distance,
    layout,
    target,
)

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
