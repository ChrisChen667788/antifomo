"""Read-only comparison for the confirmed drafts of one offline review."""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import re
from pathlib import Path
from urllib.parse import quote

from .catalog import atomic, digest
from .field_trial import merge, score, verify
from .trials import _read

_ROLES = {"presales": "售前", "service": "服务"}
_AXES = {"layout": "版式", "contrast": "明暗对比", "focus": "视觉重心"}
_DESIGNS = {
    "layout": ("纵向分行", "横向分栏"),
    "contrast": ("浅色标题区", "深色标题区"),
    "focus": ("通栏标题", "侧栏主图"),
}
_REASONS = {
    "tone": "色调",
    "balance": "视觉重心",
    "icon": "图标隐喻",
    "composition": "整体构图",
    "hierarchy": "主次层级",
    "readability": "易读性",
    "density": "信息量",
    "material": "材质光影",
    "meaning": "含义准确",
    "brand": "品牌感",
}


def _directories(root, dest):
    if any(
        p.is_symlink() or not p.is_dir()
        for p in (
            root,
            dest,
            root / "blind",
            root / "blind" / "assets",
            root / "0",
            root / "1",
        )
    ):
        raise ValueError("invalid private directory")
    base, chosen = root.resolve(), dest.resolve()
    if chosen.parent == base and chosen.name not in ("blind", "0", "1"):
        return "../blind/assets"
    if (
        chosen.parent == base.parent
        and base != chosen
        and re.fullmatch(r"[a-zA-Z0-9_-][a-zA-Z0-9_. -]{0,127}", base.name)
    ):
        return "../" + quote(base.name, safe="") + "/blind/assets"
    raise ValueError("chosen must be a child or sibling of the trial")


def _downloads(dest, alias, count):
    folder = dest / alias
    if folder.is_symlink() or not folder.is_dir():
        raise ValueError("invalid draft directory")
    proof = _read(folder / "proof.json", 1_000_000)
    if proof.get("passed") is not True or len(proof["pages"]) != count:
        raise ValueError("incomplete draft proof")
    for ext in ("pdf", "pptx"):
        path = folder / ("selected." + ext)
        if (
            path.is_symlink()
            or not path.is_file()
            or digest(path) != proof[ext + "_sha256"]
        ):
            raise ValueError("changed draft")


def _joined(session, receipt, dest):
    manifest = _read(dest / "manifest.json", 1_000_000)
    if (
        manifest.get("status") != "personal_drafts_only"
        or manifest.get("batch") != session["batch"]
    ):
        raise ValueError("manifest batch")
    votes = {v["q"]: v for v in receipt["votes"] if v["choice"] in ("A", "B")}
    # Reconstruct the selection export's stable (project, source) partition.
    groups = {}
    for r in session["rows"]:
        if r["q"] not in votes:
            continue
        if (
            not re.fullmatch(r"P[0-9]{2,4}", r["project"])
            or type(r["page"]) is not int
            or r["page"] < 1
            or r["role"] not in _ROLES
            or r["axis"] not in _AXES
        ):
            raise ValueError("invalid source metadata")
        groups.setdefault((r["project"], r["source"]), []).append(r)
    expected = []
    for i, ((project, _), rows) in enumerate(sorted(groups.items()), 1):
        alias = f"{project}-{i:02d}"
        for slot, r in enumerate(sorted(rows, key=lambda item: item["page"]), 1):
            expected.append((r, votes[r["q"]], alias, slot))
    if not expected or len(expected) != len(manifest["pages"]):
        raise ValueError("selection count")
    for (row, vote, alias, _), item in zip(expected, manifest["pages"], strict=True):
        selected_hash = row["images"]["AB".index(vote["choice"])]
        if (
            item.get("q") != row["q"]
            or item.get("file") != alias
            or type(item.get("source_page")) is not int
            or item["source_page"] != row["page"]
            or item.get("original_render") != selected_hash
            or len(set(row["images"])) != 2
        ):
            raise ValueError("selection mismatch")
    for i, ((project, _), rows) in enumerate(sorted(groups.items()), 1):
        _downloads(dest, f"{project}-{i:02d}", len(rows))
    return sorted(expected, key=lambda e: e[0]["q"])


_CSS = """
*{box-sizing:border-box}body{margin:0;background:#eef2f7;color:#142e4d;font:15px/1.65 system-ui,"Microsoft YaHei",sans-serif}
main,.wrap{max-width:1390px;padding:0 4%;margin:auto}header{background:#102949;color:white;padding:36px 0 31px}
header small{color:#85e8db;letter-spacing:2px}h1{font-size:clamp(25px,4vw,39px);margin:8px 0 4px;line-height:1.3}
p{margin:6px 0}header p{color:#c2d2eb}.metrics{display:flex;flex-wrap:wrap;gap:10px 38px;margin-top:22px}
.metrics b{font-size:25px;margin-right:9px;color:#fff}.metrics span{color:#c2d2eb}
nav,.row,footer,figcaption{display:flex;align-items:center;gap:12px;flex-wrap:wrap}
nav{padding:18px 0;background:#eef2f7;position:sticky;top:0;z-index:1}
select,button,a{font:inherit;color:inherit;background:white;border:1px solid #cdd8e6;border-radius:7px;padding:7px 13px}
button,select{cursor:pointer}a{text-decoration:none;font-weight:650;color:#174bb1}
select:hover,button:hover,a:hover{border-color:#1b55be}output,.push{margin-left:auto}
article{background:white;border:1px solid #d9e1ed;border-radius:13px;padding:22px 24px;margin-bottom:23px;box-shadow:0 5px 22px #112b4e06}
h2{margin:0;font-size:18px}.pair{display:grid;grid-template-columns:1fr 1fr;gap:24px;margin:13px 0 17px}
figure{margin:0;min-width:0}figcaption{padding:7px 0;color:#51647c}figure:first-child b,.same{color:#007462}
.zoom{padding:0;display:block;width:100%;border-radius:5px;overflow:hidden;cursor:zoom-in}
figure:first-child .zoom{border:2px solid #138875}img{display:block;width:100%;aspect-ratio:16/9;object-fit:contain}
.diff{color:#a7470d}.abstain{color:#57647a}footer{font-size:14px;color:#526880}
dialog{width:96vw;max-width:none;border:0;border-radius:9px;padding:12px;color:inherit}
dialog img{max-height:82vh;object-fit:contain}dialog::backdrop{background:#071b34db}
[hidden]{display:none!important}#empty{text-align:center;padding:35px 0}
@media(max-width:760px){.pair{grid-template-columns:1fr;gap:8px}article{padding:15px}nav{position:static;gap:7px}select{max-width:100%}.push{margin-left:0}}
"""
_JS = """
const one=s=>document.querySelector(s), filters=[...document.querySelectorAll('select')];
const cards=[...document.querySelectorAll('article')], popup=one('dialog');
function refresh(){
 let n=0;
 for(const card of cards){
  card.hidden=filters.some(f=>f.value && card.dataset[f.id]!==f.value);
  if(!card.hidden)n++;
 }
 one('output').textContent='显示 '+n+' / '+cards.length+' 题';
 one('#empty').hidden=n!==0;
}
filters.forEach(f=>f.onchange=refresh);
one('#reset').onclick=()=>{filters.forEach(f=>f.value='');refresh()};
for(const b of document.querySelectorAll('.zoom')){
 b.onclick=()=>{
 const image=b.querySelector('img');
 one('dialog img').src=image.getAttribute('src');
 one('dialog img').alt=image.alt;
 one('dialog strong').textContent=image.alt;
 popup.showModal();
 };
}
one('#close').onclick=()=>popup.close();
popup.onclick=e=>{if(e.target===popup)popup.close()};
refresh();
"""


def _hash(value):
    return (
        "'sha256-"
        + base64.b64encode(hashlib.sha256(value.encode()).digest()).decode()
        + "'"
    )


def _filter(key, title, items):
    options = "".join(
        f'<option value="{value}">{text}</option>' for value, text in items.items()
    )
    return f'<select aria-label="{title}" id="{key}"><option value="">{title}</option>{options}</select>'


def _card(entry, prefix, policy):
    row, vote, alias, slot = entry
    q, axis, role = row["q"], row["axis"], row["role"]
    choice, pick = vote["choice"], row["pick"]
    result = "abstain" if pick == "tie" else "same" if pick == choice else "diff"
    model = "未判断" if pick == "tie" else pick
    reason = "、".join(_REASONS[r] for r in vote["reasons"]) or "未知"
    rule = ""
    if policy is not None:
        rule = " · 预注册规则 " + "AB"[policy[axis] ^ row["left"]]
    badge = {"abstain": "模型未判断", "same": "预测一致", "diff": "预测不一致"}[result]
    figures = []
    for tag, label in ((choice, "已选"), ("B" if choice == "A" else "A", "未选")):
        design = _DESIGNS[axis]["AB".index(tag) ^ row["left"]]
        figures.append(f"""<figure><figcaption><b>{label} {tag}</b>{design}</figcaption>
        <button type="button" class="zoom" aria-label="放大 {q} {tag}"><img loading="lazy"
        src="{prefix}/{q}-{tag}.png" alt="{q} · {label} {tag} · {design}"></button></figure>""")
    return f"""<article data-role="{role}" data-axis="{axis}" data-model="{result}">
    <div class="row"><h2>{q}　{_ROLES[role]} · {_AXES[axis]}</h2>
    <span>源稿 {alias}　原第 {row["page"]} 页</span>
    <b class="push {result}">{badge}</b></div>
    <p>选稿 {choice} · 模型 {model}{rule}</p>
    <div class="pair">{"".join(figures)}</div>
    <footer><span>选择原因　{reason}</span><span class="push">选稿第 {slot} 页</span>
    <a href="{alias}/selected.pdf" download="{alias}.pdf">下载 PDF</a>
    <a href="{alias}/selected.pptx" download="{alias}.pptx">下载 PPTX</a></footer></article>"""


def build(root, receipts, dest):
    """Use only the sealed trial and chosen exports. No source Office files are opened."""
    root, dest = Path(root), Path(dest)
    prefix = _directories(root, dest)
    session = verify(root)
    receipt = merge(session, receipts)
    entries = _joined(session, receipt, dest)
    policy = session.get("comparison", {}).get("policy")
    if policy is not None and (
        set(policy) != set(_AXES)
        or any(type(x) is not int or x not in (0, 1) for x in policy.values())
    ):
        raise ValueError("invalid comparison")
    totals = score(session, receipt)["overall"]
    metrics = [
        (len(entries), "已选页"),
        (len({r[2] for r in entries}), "份源稿"),
        (f"{totals['hits']}/{len(entries)}", "模型命中"),
    ]
    if policy is not None:
        metrics.append((f"{totals['policy_hits']}/{len(entries)}", "预注册规则命中"))
    counts = "".join(f"<span><b>{n}</b>{label}</span>" for n, label in metrics)
    filters = (
        _filter("role", "全部场景", _ROLES)
        + _filter("axis", "全部设计维度", _AXES)
        + _filter(
            "model",
            "全部预测",
            {"diff": "预测不一致", "same": "预测一致", "abstain": "模型未判断"},
        )
    )
    cards = "".join(_card(e, prefix, policy) for e in entries)
    csp = f"default-src 'none'; img-src 'self' file:; style-src {_hash(_CSS)}; script-src {_hash(_JS)}; base-uri 'none'; form-action 'none'; object-src 'none'"
    doc = f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
    <meta http-equiv="Content-Security-Policy" content="{csp}">
    <meta name="referrer" content="no-referrer"><meta name="viewport" content="width=device-width, initial-scale=1">
    <title>私有评审回顾</title><style>{_CSS}</style></head><body>
    <header><div class="wrap"><small>内部资料　 /　请勿转发</small><h1>选稿回顾</h1>
    <p>左侧为已选稿，右侧为未选稿。字母沿用盲选时的编号。点击图片放大，下载按来源分开的选稿。</p>
    <div class="metrics">{counts}</div></div></header>
    <main><nav>{filters}<button id="reset">重置</button><output aria-live="polite"></output></nav>
    <div id="empty" hidden>没有符合筛选条件的选稿。</div>{cards}</main>
    <dialog><div class="row"><strong></strong><button id="close" class="push">关闭</button></div><img alt=""></dialog>
    <script>{_JS}</script></body></html>"""
    if (dest / "index.html").is_symlink():
        raise ValueError("unsafe index")
    atomic(dest / "index.html", doc)
    return {
        "selected": len(entries),
        "source_decks": metrics[1][0],
        "hits": totals["hits"],
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("--receipt", action="append", required=True, type=Path)
    p.add_argument("--out", required=True, type=Path)
    a = p.parse_args()
    print(json.dumps(build(a.root, [_read(path, 512000) for path in a.receipt], a.out)))


if __name__ == "__main__":
    main()
