"""Self-contained no-script viewer of the exact component rasters saved in each PSD."""

from __future__ import annotations

import base64
import io

from .catalog import atomic

_PAGE = """<!doctype html>
<html lang="zh-CN">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>条款检索 · 材质与图层对照</title>
<style>
*{box-sizing:border-box}
body{margin:0;color:#182e46;background:#f1f5f9;font:16px/1.55 system-ui,"PingFang SC",sans-serif}
main{width:min(1140px,94%);margin:auto;padding:clamp(24px,4vw,56px) 0}
header{display:flex;align-items:center;justify-content:space-between;gap:12px;border-bottom:1px solid #cdd9e4;padding-bottom:12px}
header b{letter-spacing:.03em;font-weight:650}header small{font-variant-numeric:tabular-nums;color:#4b6378}
h1{font-size:clamp(26px,3vw,37px);margin:20px 0 4px;font-weight:650}p{margin:0 0 16px;color:#4b6378}
input{accent-color:#0b64d0;height:19px;width:19px;vertical-align:middle;cursor:pointer;margin:0 6px 0 0}
label{cursor:pointer;display:inline-block;padding:12px 16px 12px 0;vertical-align:middle}
input:focus-visible{outline:3px solid #0945ae;outline-offset:3px}
section{display:grid;grid-template-columns:1fr 1fr;gap:16px;margin-top:12px}
figure{margin:0;border:1px solid #d3deea;border-radius:16px;overflow:hidden;background:white}
aside{background:#fff;display:grid;place-items:center;height:clamp(284px,38vw,446px)}
.stack{display:grid;grid-template:minmax(0,1fr)/minmax(0,1fr);place-items:center;width:min(94%,42vw,440px);aspect-ratio:1}
.stack img{grid-area:1/1;min-width:0;min-height:0;width:100%;height:100%;user-select:none;pointer-events:none}
figcaption{padding:17px 22px 20px;border-top:1px solid #e0e7ef}
figcaption b{font-size:21px;font-weight:650}figcaption p{font-size:15px;margin:3px 0 0}
footer{margin-top:18px;font-size:14px;color:#496179}
#base:not(:checked)~section .z0,#page:not(:checked)~section .z1,#search:not(:checked)~section .z2{display:none}
#dark:checked~section aside{background:#152434}
#small:checked~section .stack{width:64px}
@media(max-width:680px){section{grid-template-columns:1fr}.stack{width:min(290px,88vw)}aside{height:292px}label{padding-right:10px}main{font-size:15px}}
</style>
<main>
<header><b>Anti-FOMO　/　设计工作台</b><small>768 × 768　·　透明图标</small></header>
<h1>条款检索的两种材质</h1>
<p>两组使用相同的造型和视角。切换图层，观察镜片、银边和底座在不同背景上的表现。</p>
<input id="base" type="checkbox" checked><label for="base">底座</label>
<input id="page" type="checkbox" checked><label for="page">原始条款</label>
<input id="search" type="checkbox" checked><label for="search">放大镜</label>
<input id="dark" type="checkbox"><label for="dark">深色背景</label>
<input id="small" type="checkbox"><label for="small">64 像素</label>
<section aria-label="材质对照">
__CARDS__
</section>
<footer>图层直接读取自两份 PSD。这里的操作只改变当前预览，关闭页面后会重置。变更物件、灯光或投影时，请使用可编辑的 Blender 工程。</footer>
</main></html>
"""

_CAPTIONS = (
    ("钴蓝亮面", "镜框的高光更集中，适合在白底方案页标出检索入口。"),
    ("青蓝柔瓷", "银边和纸面过渡更柔和，适合与其他图标并排说明操作步骤。"),
)


def preview(folder, finishes, groups):
    from psd_tools import PSDImage

    lights = tuple(finishes) == ("diffuse", "edge")
    captions = (
        (
            ("柔光棚", "宽主光与补光照亮纸面，比较浅底与深底的轮廓。"),
            ("侧逆光", "缩小轮廓光源、压低环境亮度，检查镜框边缘和银色高光。"),
        )
        if lights
        else _CAPTIONS
    )
    rims = tuple(finishes) == ("satin", "polish")
    if rims:
        captions = (
            ("缎面  ·  0.44", "较宽的反射带，观察银边与底座之间能否分开。"),
            ("亮面  ·  0.14", "反射带收窄，观察镜框转角、银边与玻璃接缝。"),
        )
    cards = []
    size = None
    for name, (label, detail) in zip(finishes, captions, strict=True):
        psd = PSDImage.open(folder / (name + ".psd"))
        if tuple(layer.name for layer in psd) != groups or (size and size != psd.size):
            raise ValueError("invalid preview source")
        size = psd.size
        rasters = []
        for i, layer in enumerate(psd):
            frame = io.BytesIO()
            layer.topil().save(frame, format="PNG")
            data = base64.b64encode(frame.getvalue()).decode("ascii")
            rasters.append(
                f'<img alt="" class="z{i}" src="data:image/png;base64,{data}">'
            )
        cards.append(
            '<figure><aside><div class="stack" role="img" aria-label="'
            + label
            + '检索图标">'
            + "".join(rasters)
            + "</div></aside><figcaption><b>"
            + label
            + "</b><p>"
            + detail
            + "</p></figcaption></figure>"
        )
    page = _PAGE.replace("__CARDS__", "\n".join(cards)).replace(
        "768 × 768", f"{size[0]} × {size[1]}"
    )
    if lights:
        page = page.replace("材质", "布光").replace(
            "相同的造型和视角", "完全相同的钴蓝材质、造型和视角"
        )
    if rims:
        page = page.replace(
            "条款检索的两种材质", "同一枚图标，镜框高光有什么差别？"
        ).replace(
            "相同的造型和视角",
            "相同的造型、配色、视角和四盏灯，只调整镜框与银边的粗糙度",
        )
    atomic(folder / "compare.html", page)
