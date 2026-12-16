"""Attach local run evidence to the frozen R15 plan, without marking unobserved cases passed."""
from pathlib import Path
from html import escape
import re, csv, hashlib, json
ROOT=Path(__file__).resolve().parents[1]
RUNS=ROOT/"docs/r15/runs"
PLAN=RUNS.parent/"plan"

def sha(file):return hashlib.sha256(file.read_bytes()).hexdigest()
def table(name):
    with (PLAN/name).open(encoding="utf-8-sig") as source:
        return list(csv.DictReader(source))
def collect():
    planned=table("backlog.csv")
    evidence={}
    for line in (RUNS/"README.md").read_text().splitlines():
        cols=[v.strip() for v in line.strip("|").split("|")]
        if len(cols)!=4 or not line.startswith("| "):continue
        for key in re.findall(r"2\.\d{3}\.\d",cols[1]):
            if key in evidence:raise ValueError("duplicate "+key)
            versions=[r for r in planned if r["小版本"]==key]
            if len(versions)!=1 or cols[0]!=versions[0]["批次"]:raise ValueError((key,cols[0],"batch"))
            receipts=re.findall(r"\]\(([^)]+)\)",cols[3])
            if not receipts:raise ValueError("missing evidence "+key)
            for f in receipts:
                if not (RUNS/f).resolve().is_relative_to(RUNS.resolve()):raise ValueError("not local")
            evidence[key]={"result":cols[2],"files":{f:sha(RUNS/f) for f in receipts}}
    jobs=table("tickets.csv")
    checks=table("checks.csv")
    out=[]
    for row in planned:
        key=row["小版本"]
        group=evidence.get(key,{"result":"未登记","files":{}})
        status="待登记" if key not in evidence else "延期" if key=="2.154.2" else "条件未满足" if key in (
            "2.147.2","2.150.2","2.151.1","2.151.2","2.152.1","2.152.2","2.153.2","2.155.1","2.155.2","2.156.1","2.156.2") else "已记录"
        out.append(dict(version=key,batch=row["批次"],goal=row["目标"],status=status,prerequisites=row["前置输入"],
            jobs=[x["工单"] for x in jobs if x["小版本"]==key],
            checks=[x["用例"] for x in checks if x["小版本"]==key],**group))
    if len(out)!=46 or any(len(r["jobs"])!=4 or len(r["checks"])!=3 for r in out):raise ValueError("incomplete plan")
    return out
def details(version):
    tasks = [item for item in table("tickets.csv") if item["小版本"] == version]
    scenarios = [item for item in table("checks.csv") if item["小版本"] == version]
    jobs = "".join(f'<li><b>{escape(x["岗位"])} · {x["工单"][-1]}</b>　{escape(x["具体任务和产物"])}</li>' for x in tasks)
    checks = "".join(f'<li><b>{x["用例"][-2:]}</b>　{escape(x["给定"])}。{escape(x["操作"])}。<br><small>预期　{escape(x["预期"])}</small></li>' for x in scenarios)
    return f'<details><summary>展开岗位工单和计划验收场景</summary><div><div><b>开发分工</b><ol>{jobs}</ol></div><div><b>计划场景 · 实测范围见本版证据</b><ol>{checks}</ol></div></div></details>'

def render(rows):
    receipts=sum(bool(r["files"]) for r in rows)
    html="""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Anti-FOMO · R15 开发与验证</title>
<style>
:root{color-scheme:light dark;--paper:#f6f8fb;--card:white;--ink:#172740;--muted:#495e7b;--line:#dbe2ee;--blue:#154ec1;--warm:#994d00}
@media(prefers-color-scheme:dark){:root{--paper:#101319;--card:#171d26;--ink:#e9f1ff;--muted:#afbed5;--line:#30405a;--blue:#90b6ff;--warm:#fcbb79}}
*{box-sizing:border-box}body{background:var(--paper);color:var(--ink);font:15px/1.6 system-ui,sans-serif;max-width:1180px;margin:0 auto;padding:28px}h1{font-size:clamp(23px,3vw,32px);line-height:1.25;margin:8px 0}p{color:var(--muted)}a{color:var(--blue);text-underline-offset:4px}
header{border-bottom:1px solid var(--line)}small{color:var(--muted)}form{display:flex;flex-wrap:wrap;gap:10px;padding:15px 0;align-items:center}input,select{font:inherit;border:1px solid var(--line);border-radius:6px;padding:8px 12px;background:var(--card);color:inherit}input{max-width:100%;width:310px}section{border-radius:8px;background:var(--card)}article{display:grid;grid-template-columns:110px 1.1fr 1fr 105px;gap:16px;border-bottom:1px solid var(--line);padding:16px}article[hidden]{display:none}b,strong{font-weight:600}article p{margin:0;color:var(--ink)}em{display:block;font-size:13px;font-style:normal;color:var(--warm)}.normal{color:var(--muted)}
details{grid-column:1/-1;min-width:0;overflow-wrap:anywhere}summary{cursor:pointer;color:var(--blue);font-size:14px;width:fit-content}details>div{display:grid;grid-template-columns:1fr 1fr;gap:18px;margin-top:12px}li{padding:4px}ol{margin:6px 0;padding-left:21px}article{overflow-wrap:anywhere}
@media(max-width:720px){details>div{grid-template-columns:1fr}body{padding:14px}article{grid-template-columns:1fr;gap:6px;padding:14px}article em{display:inline;margin-left:12px}}
</style><header><small>ANTI-FOMO　/　商业工作台　/　R15</small><h1>逐版开发与验证</h1>
<p>工程记录覆盖 <b>OVERALL / 46</b> 个小版本。每个版本有四张工单、三个验收场景。记录数不代表逐条验收通过数。数据来自本地隔离环境。</p>
<p><a href="README.md">工程记录</a>　<a href="../plan/index.html">计划看板</a>　<a href="progress.csv">下载逐版清单</a>　<a href="2.151.2/README.md">查看检索实验</a></p></header>
<form onsubmit="return false"><input type="search" aria-label="搜索" placeholder="搜索版本、岗位、功能或现象"><select aria-label="验证状态"><option value="">全部状态</option><option>条件未满足</option><option>延期</option><option>待登记</option><option>已记录</option></select><select aria-label="排序"><option>按执行批次</option><option>按版本号</option></select><output aria-live="polite"></output></form><section>""".replace("OVERALL",str(receipts))
    for i,r in enumerate(rows):
        links="　".join(f'<a href="{escape(f)}">证据{j+1}</a>' for j,f in enumerate(r["files"]))
        state=escape(r["status"])
        css="normal" if state=="已记录" else "hold"
        key=r["version"]
        anchor="v"+key.replace(".","")
        html+=f'<article data-rank="{i}" data-key="{key}" data-status="{state}"><div><strong>{key}</strong><em class="{css}">{state}</em></div><div><b>{escape(r["goal"])}</b><br><small>批次 {r["batch"]}　前置 {escape(r["prerequisites"])}</small></div><p>{escape(r["result"])}</p><div><a href="../plan/execution.md#{anchor}">任务</a>　{links}</div>{details(key)}</article>'
    return html+"""</section><script>
const field=document.querySelector('input'),[statusField,order]=document.querySelectorAll('select'),list=document.querySelector('section'),items=[...list.children];
function filterRows(){let count=0;for(const row of items.sort((a,b)=>order.selectedIndex?a.dataset.key.localeCompare(b.dataset.key):a.dataset.rank-b.dataset.rank)){
row.hidden=(statusField.value&&statusField.value!==row.dataset.status)||!row.textContent.toLowerCase().includes(field.value.trim().toLowerCase());if(!row.hidden)count++;if(order.value!==list.dataset.order)list.append(row)}
list.dataset.order=order.value;document.querySelector('output').value=count+' 项'}
document.querySelector('form').addEventListener('input',filterRows);filterRows()</script></html>"""
def build():
    rows=collect()
    (RUNS/"progress.json").write_text(json.dumps(dict(plan_sha256=sha(PLAN/"backlog.csv"),releases=rows),ensure_ascii=False,indent=2)+"\n")
    with (RUNS/"progress.csv").open("w",encoding="utf-8-sig",newline="") as f:
        w=csv.writer(f)
        w.writerow(["版本","批次","目标","前置版本","工程记录","实测范围与限制","证据","工单","计划用例"])
        for r in rows:w.writerow([r["version"],r["batch"],r["goal"],r["prerequisites"],r["status"],r["result"]," ".join(r["files"])," ".join(r["jobs"])," ".join(r["checks"])])
    (RUNS/"index.html").write_text(render(rows))
    print("records",len([r for r in rows if r["files"]]),"unregistered",[r["version"] for r in rows if not r["files"]])
if __name__=="__main__":build()
