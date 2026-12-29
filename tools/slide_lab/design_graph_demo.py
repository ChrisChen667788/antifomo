"""Render a self-contained synthetic replay from the native trial receipt."""

from __future__ import annotations

import argparse
import json
import tempfile
from html import escape
from pathlib import Path

from .design_graph_trial import stages

CAPTIONS = {
    "initial": (
        "初选",
        "两个项目各有一项选择",
        "同一客户、同一受众。试点项目已开放共享，推广项目主动查阅。两项记录都没有提交定稿。",
    ),
    "correction": (
        "改判",
        "改选 B 稿，重排后采用 C 稿",
        "评审改选 B 稿，理由从图标转为视觉平衡与色调。设计师调整布局后提交 C 稿。A 稿的初选记录留作回溯。",
    ),
    "restart": (
        "重启",
        "重启后，定稿与改判依据仍能对上",
        "重新启动数据库与 Python 进程，再从理由节点查找当前决策。查询“图标”只能找到历史事件，不能把它当作当前理由。",
    ),
    "revoke": (
        "收回共享",
        "推广项目只看得到自己的记录",
        "试点项目收回共享权限。即使把查询时间调回到授权期间，也查不到这段历史。",
    ),
    "reconsent": (
        "重新共享",
        "从新授权的选择开始记录",
        "试点项目重新共享一次选择。之前的改判和定稿仍不可见，推广项目只能参考新授权的配色调整。",
    ),
    "withdraw": (
        "撤回",
        "试点项目撤回了新选择",
        "新授权的选择也已失效。先前的版本不会因为撤回操作而重新生效。",
    ),
    "clear": (
        "清空",
        "已无可用的设计经验",
        "推广项目也撤回了自己的选择。两项决策的关联记录全部从实验图库中移除。",
    ),
}

REASONS = {"icon": "图标风格", "balance": "视觉平衡", "tone": "色调"}
ACTIONS = {
    "icon": "调整图标",
    "reflow": "重排布局",
    "palette": "调整配色",
    "contrast": "调整对比度",
}


def _row(row, current, draft_labels):
    state = "当前" if current else "历史"
    reasons = " · ".join(REASONS[k] for k in row["reason"]) or "未记录"
    action = ACTIONS[row["change"]]
    selected = draft_labels[row["selected"]]
    rejected = draft_labels[row["rejected"]]
    final = draft_labels.get(row["final"])
    adopted = f"采用 {final} 稿" if final else "尚未定稿"
    return f"""
    <li class="{"current" if current else "prior"}">
    <div><small>{state}选择</small><strong>保留 {selected} 稿</strong><span>淘汰 {rejected} 稿</span></div>
    <div><small>选择依据</small><strong>{reasons}</strong></div>
    <div><small>修改动作</small><strong>{action}</strong></div>
    <div class="{"adopted" if final else ""}"><small>采用结果</small><strong>{adopted}</strong></div>
    </li>"""


def _body(snapshot, draft_labels):
    panels = []
    by_project = {s["project"]: s["history"] for s in snapshot["stories"]}
    for key, title in (("pilot", "试点项目"), ("rollout", "推广项目")):
        history = by_project.get(key, [])
        if not history:
            continue
        lines = "".join(
            _row(row, i == len(history) - 1, draft_labels)
            for i, row in enumerate(history)
        )
        source = "跨项目共享" if key == "pilot" else "本项目"
        panels.append(
            f"<section><h3>{title}<span>{source}</span></h3><ol>{lines}</ol></section>"
        )
    if not panels:
        return '<section class="empty">没有已授权的选择或定稿</section>'
    return "".join(panels)


def page(receipt, scratch):
    with tempfile.TemporaryDirectory(dir=scratch) as work:
        sequence = dict(stages(Path(work)))
    sequence["restart"] = sequence["correction"]
    if (
        receipt.get("synthetic_only") is not True
        or receipt.get("example") != sequence["correction"]
        or receipt.get("memos") != "2.0.36"
        or receipt.get("tcp") is not False
        or receipt.get("counts", {}).get("reason_queries")
        != len(CAPTIONS) * len(REASONS)
    ):
        raise ValueError("unexpected experiment")
    buttons, views = [], []
    names = {}
    for story in sequence["correction"]["stories"]:
        labels = ("A", "B") if story["project"] == "pilot" else ("D", "E")
        head = story["history"][0]
        names[head["selected"]], names[head["rejected"]] = labels
        if story["adopted"]:
            names[story["adopted"]] = "C"
    for i, (key, (button, title, context)) in enumerate(CAPTIONS.items(), 1):
        snap = sequence[key]
        summary = snap["summary"]
        total_nodes, total_edges = len(snap["nodes"]), len(snap["edges"])
        if receipt["stages"][key] != {
            **summary,
            "nodes": total_nodes,
            "edges": total_edges,
        }:
            raise ValueError("experiment counts differ")
        pressed = "true" if key == "correction" else "false"
        hidden = "" if key == "correction" else "hidden"
        buttons.append(
            f'<button aria-controls="s{i}" aria-pressed="{pressed}"><b>0{i}</b>{button}</button>'
        )
        views.append(f"""<article id="s{i}" {hidden}>
            <h2>{title}</h2><p>{context}</p>
            {_body(snap, names)}
            <footer>本地与 MemOS 逐项核对
            <strong>{total_nodes} 节点</strong><strong>{total_edges} 条关系</strong>
            <strong>{summary["revisions"]} 次选择</strong><strong>{summary["adopted"]} 项定稿</strong>
            </footer></article>""")
    version = escape(
        f"MemOS {receipt['memos']} · PostgreSQL {receipt['postgres']} · pgvector {receipt['pgvector']}"
    )
    return (
        PAGE.replace("@buttons@", "".join(buttons))
        .replace("@views@", "".join(views))
        .replace("@versions@", version)
    )


PAGE = """<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'">
<title>改判之后，哪些经验还能用？ · Anti-FOMO</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#f5f7fa;color:#152845;font:16px/1.6 -apple-system,BlinkMacSystemFont,"PingFang SC",sans-serif}
main{max-width:1080px;margin:auto;padding:3.4vh 32px 28px}
header{display:flex;align-items:center;gap:12px;flex-wrap:wrap;color:#2051af;font-size:14px}
header span{margin-left:auto;color:#536780}
h1,h2,h3,p,ol{margin:0}h1{margin:14px 0 18px;letter-spacing:-.04em;font-size:clamp(25px,3.5vw,36px)}
nav{display:grid;grid-template-columns:repeat(7,1fr);gap:4px;padding:4px;border:1px solid #dbe3ec;background:white;border-radius:12px}
button{border:0;background:white;color:#314769;border-radius:8px;font:inherit;font-size:15px;min-height:46px;cursor:pointer;padding:5px}
button b{font-size:11px;margin-right:7px;font-variant-numeric:tabular-nums}
button:hover{background:#eaf1ff}button[aria-pressed=true]{background:#2256b8;color:white}
button:focus-visible{outline:3px solid #ad490c;outline-offset:1px}
h2{font-size:22px;letter-spacing:-.02em;margin:25px 0 4px}
p{color:#536780;font-size:15px;max-width:57em}
section{background:white;border:1px solid #dae2ec;border-radius:14px;margin-top:18px;overflow:hidden}
h3{font-size:16px;display:flex;align-items:center;gap:9px;padding:12px 22px;border-bottom:1px solid #dfE5ed}
h3 span,aside{font-size:13px;color:#576984;font-weight:400}
ol{list-style:none;padding:0 22px}
li{display:grid;grid-template-columns:1fr 1.44fr 1fr 1fr;gap:32px;padding:14px 0 16px}
li+li{border-top:1px dashed #ced8e8}
li div{position:relative}small,li span{display:block;font-size:13px;color:#596d87;font-weight:400}
li strong{display:block;margin:1px 0;line-height:1.5}
li div+div:before{content:"→";color:#8599b8;position:absolute;left:-32px;top:19px}
.current :first-child strong{color:#1856bf}.prior strong{font-weight:500;color:#536780}
.adopted strong{color:#087455}
footer{display:flex;align-items:baseline;gap:8px 20px;flex-wrap:wrap;padding:21px 0 15px;color:#466084;font-size:14px}
footer strong{color:#1d395c}aside{border-top:1px solid #dae2ec;padding-top:13px}
.empty{padding:40px;text-align:center;color:#536780}
@media(max-width:830px){main{padding:22px 16px}nav{grid-template-columns:repeat(4,1fr)}button{font-size:14px}button b{display:none}
li{grid-template-columns:1fr 1fr;gap:14px}li div+div:before{display:none}header span{margin:0}header{gap:6px 16px}
h3{padding:12px 16px}ol{padding:0 16px}li strong{font-size:15px}h2{font-size:20px}}
@media(max-width:410px){nav{grid-template-columns:repeat(3,1fr)}main{padding:16px 12px}h1{font-size:22px}}
</style>
<main><header><b>Anti-FOMO</b>设计经验回放<span>合成案例 · 零售行业 · 客户 01 · 联合评审</span></header>
<h1>改判之后，哪些经验还能用？</h1>
<nav aria-label="切换验证阶段">@buttons@</nav>
<div aria-live="polite">@views@</div>
<aside>离线演示保留各阶段的合成快照，便于核对实验。实际查询按当前权限回放。21 次固定标签查询仅验证数据一致性。<br>@versions@</aside></main>
<script>
const buttons=[...document.querySelectorAll('button')];
buttons.forEach((el,i)=>el.addEventListener('click',()=>{
  buttons.forEach((b,j)=>{
    b.setAttribute('aria-pressed', String(i===j));
    document.getElementById(b.getAttribute('aria-controls')).hidden=i!==j;
  });
}));
</script></html>"""


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("receipt", "output", "scratch"):
        parser.add_argument("--" + field, type=Path, required=True)
    args = parser.parse_args()
    html = page(json.loads(args.receipt.read_text()), args.scratch)
    with args.output.open("x") as stream:
        stream.write(html)
