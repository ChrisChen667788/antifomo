"""Rebuild the relative screen tour and an optional single-file local copy."""

import base64
import json
import sys
from pathlib import Path

r22 = Path(__file__).resolve().parents[1]
cards = [
    (
        "r22-queue",
        "我的待办",
        "My worklist",
        "只显示有权处理的项目，在当前页内按风险和时限排序。",
        "See work you can act on, ranked within the current page.",
    ),
    (
        "r22-pin",
        "把重点项目置顶",
        "Pin a project",
        "置顶只影响本人，紧急事项和带教任务优先。",
        "Personal pins leave urgent and coaching tasks at the top.",
    ),
    (
        "r22-lot",
        "按标包核对要求",
        "Check a lot",
        "选择标包，记录材料版本、来源和文本位置。",
        "Identify the lot, source revision and location of the relevant text.",
    ),
    (
        "r22-deal",
        "找到业务发起人",
        "Find a sponsor",
        "从客户的决策角色出发，确认预算与技术判断由谁负责。",
        "Identify the customer roles behind funding and technical decisions.",
    ),
    (
        "r22-service",
        "确认能否开单",
        "Check service readiness",
        "演练项目还没有绑定合同。先补齐签发与范围依据。",
        "This project has no pinned contract. Confirm the signed scope first.",
    ),
    (
        "r22-coach",
        "引用原话作判断",
        "Cite your evidence",
        "新人选岗位，结合商机当前状态说明下一步。",
        "Choose a role and explain the next move against the current project record.",
    ),
    (
        "r22-rewrite",
        "重新判断",
        "Revise a decision",
        "演练故意把早期线索当作已结束的工作。系统要求重新判断。",
        "The exercise tries to close an early lead. The next action needs revision.",
    ),
    (
        "r22-waiting",
        "提交负责人复核",
        "Submit for review",
        "改为核对客户决策日期，等待另一位负责人复核。",
        "A revised decision to verify the customer date awaits independent review.",
    ),
    (
        "r22-return",
        "回到项目",
        "Return to work",
        "练习不会替代业务办理。返回项目指引查看下一步。",
        "Return to the project guide to carry out the work.",
    ),
    (
        "r22-coach-mobile",
        "手机端 · 岗位带教",
        "Mobile · Coaching",
        "切换项目工具时，当前商机保持可见。",
        "The current opportunity stays in view when switching tools.",
    ),
    (
        "r22-lot-mobile",
        "手机端 · 投标核对",
        "Mobile · Bid review",
        "小屏核对标包，正式提交仍由原业务流程办理。",
        "Check lot details here. Formal submission stays separate.",
    ),
    (
        "r22-deal-mobile",
        "手机端 · 客户推进",
        "Mobile · Deal plan",
        "移动端查看决策路径与当前缺口。",
        "Review gaps in the path to a decision.",
    ),
    (
        "r22-service-mobile",
        "手机端 · 验收与服务",
        "Mobile · Service",
        "深色模式下查看当前项目缺少的办理依据。",
        "Check prerequisites in dark mode.",
    ),
]
for pair in """login 团队登录 Team sign-in
opportunities 选择商机 Choose an opportunity
project 项目指引 Project guide
project-zh 中文项目指引 Project guide in Chinese
evidence 核实原文 Review sources
staffing 项目成员 Project roles
restricted 岗位权限限制 Role restriction
assigned 确认分工 Confirm roles
terms 会签与履约 Terms and fulfilment
singapore 新加坡地区配置 Singapore settings
britain 英国地区配置 UK settings
lessons 同岗复盘 Local lessons
transfer 内部移交 Internal handoff
handoff-dark-mobile 手机端交接 Mobile handoff
organisation-dark 组织与排班 Organisation and shifts
intake 商机建档 Opportunity intake
discovery 首访准备 Discovery
first-visit 确认首访 Confirm the visit""".splitlines():
    name, zh, en = pair.split(" ", 2)
    cards.append(
        (
            name,
            zh,
            en,
            "既有团队流程 · 在本轮集成环境重新操作并截图。",
            "Existing workflow captured again on this candidate.",
        )
    )
report = json.loads((r22 / "ui/report.json").read_text())
assert sorted(c[0] for c in cards) == sorted(report["checks"]) and not report["errors"]
page = """<!doctype html>
<html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data: 'self' file:; script-src 'unsafe-inline'; style-src 'unsafe-inline'">
<title>Anti-FOMO · 2.302.2</title>
<style>
:root{color-scheme:light dark;--bg:#f5f7fb;--card:white;--ink:#182742;--muted:#516582;--line:#d9e1ed;--brand:#1657d5;--tint:#edf4ff}
@media(prefers-color-scheme:dark){:root{--bg:#12151c;--card:#1c222c;--ink:#eef4ff;--muted:#b0c1dd;--line:#394354;--brand:#95bcff;--tint:#273856}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.55 system-ui,sans-serif}
main{max-width:1660px;margin:auto;padding:0 3vw 16px}header,nav,section{display:flex;align-items:center;gap:12px}
header{padding:14px 0;border-bottom:1px solid var(--line)}b{letter-spacing:-.5px;font-size:19px}small,span,p,footer{color:var(--muted)}
button,select{font:inherit;background:var(--card);border:1px solid var(--line);border-radius:7px;padding:6px 12px;color:inherit;cursor:pointer}
button:hover,select:hover{color:var(--brand);background:var(--tint)}:focus-visible{outline:3px solid var(--brand);outline-offset:1px}
#language,nav{margin-left:auto}section{padding:15px 0}h1{font-size:22px;letter-spacing:-.5px;margin:0}p{margin:3px 0 0;font-size:14px}
nav{gap:7px;flex-shrink:0}select{width:235px}button{min-width:39px;min-height:38px}
figure{height:calc(100dvh - 205px);min-height:345px;margin:0;display:grid;place-items:center;overflow:auto;background:var(--card);border:1px solid var(--line);border-radius:12px}
img{width:100%;height:100%;min-height:0;min-width:0;object-fit:contain;cursor:zoom-in}figure.zoom{display:block}figure.zoom img{display:block;width:auto;height:auto;cursor:zoom-out}
footer{display:flex;gap:12px;margin-top:10px;font-size:13px}footer span{margin-left:auto}
@media(max-width:1010px){section{display:block}nav{margin-top:10px}select{flex:1;min-width:0}figure{height:calc(100dvh - 260px)}footer{flex-wrap:wrap;gap:4px}h1{font-size:20px}}
@media(max-width:545px){small{display:none}nav{gap:4px}button,select{padding-inline:7px}footer span{margin:0}p{font-size:13px}}
</style>
<main><header><b>Anti-FOMO</b><span>2.302.2</span><small id="badge"></small><button id="language"></button></header>
<section><div aria-live="polite"><h1></h1><p></p></div><nav>
<button id="prev">←</button><select></select><button id="next">→</button><button id="zoom"></button>
</nav></section><figure><img alt=""></figure><footer><strong></strong><span></span></footer></main>
<script>
const cards=CARDS_JSON, $=s=>document.querySelector(s), pic=$('img'), menu=$('select'), frame=$('figure');
let i=0, en=false;
const t=(zh,english)=>en?english:zh;
function zoomed(active){frame.classList.toggle('zoom',active);frame.scrollTo(0,0);$('#zoom').textContent=active?t('适应','Fit'):t('原图','1:1');$('#zoom').setAttribute('aria-pressed',active)}
function show(n){
 i=(n+cards.length)%cards.length; const c=cards[i]; menu.selectedIndex=i;
 $('h1').textContent=c[en?2:1];$('p').textContent=c[en?4:3];pic.alt=$('h1').textContent;
 $('footer strong').textContent=(i+1)+' / '+cards.length;
 pic.onload=()=>{$('footer strong').textContent+='　'+pic.naturalWidth+' × '+pic.naturalHeight};
 pic.src=c[0];zoomed(false);
}
function localise(){
 document.documentElement.lang=en?'en':'zh-CN';$('#language').textContent=t('English','简体中文');
 $('#badge').textContent=t('商业工作台　/　实机图集','Commercial Workbench　/　Screen tour');
 menu.setAttribute('aria-label',t('选择画面','Select capture'));$('#prev').ariaLabel=t('上一张','Previous');$('#next').ariaLabel=t('下一张','Next');
 $('footer span').textContent=t('本机隔离环境 · 合成项目 · 原始截图　　← → 切换，单击查看原图','Isolated local build · Synthetic projects · Original captures　　← → to navigate, click for full size');
 menu.replaceChildren(...cards.map((c,j)=>new Option(String(j+1).padStart(2,'0')+'　'+c[en?2:1],j)));
 show(i);
}
$('#prev').onclick=()=>show(i-1);$('#next').onclick=()=>show(i+1);menu.onchange=()=>show(menu.selectedIndex);
$('#zoom').onclick=pic.onclick=()=>zoomed(!frame.classList.contains('zoom'));
$('#language').onclick=()=>{en=!en;localise()};
document.onkeydown=e=>{if(e.key==='Escape')zoomed(false);else if(e.target!==menu&&!e.altKey&&!e.metaKey&&!e.ctrlKey&&!frame.classList.contains('zoom')&&['ArrowLeft','ArrowRight'].includes(e.key)){e.preventDefault();show(i+(e.key==='ArrowRight'?1:-1))}};
localise()
</script></html>"""


def render(path, embed):
    data = []
    for key, *copy in cards:
        src = "ui/" + key + ".png"
        if embed:
            src = (
                "data:image/png;base64,"
                + base64.b64encode((r22 / src).read_bytes()).decode()
            )
        data.append([src, *copy])
    path.write_text(page.replace("CARDS_JSON", json.dumps(data, ensure_ascii=False)))


render(r22 / "showcase.html", False)
if len(sys.argv) > 1:
    render(Path(sys.argv[1]), True)
