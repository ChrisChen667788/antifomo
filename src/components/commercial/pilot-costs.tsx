"use client";
import { useState } from "react";
import { commercialRequest } from "@/lib/api/commercial";
import { ProjectForm, ProjectField } from "./project-form";
import { useCommercialAction, AuthBoundary } from "./use-commercial-action";
import { Notice, secondaryClass } from "./ui";

const phases = {prepare:"准备",work:"办理",help:"求助",check:"自查",review:"主管复核",reentry:"重录",rework:"返工",wait:"等待"};
const arms = {baseline:"原流程",local:"本地方案",enhanced:"增强方案"};
const labels:Record<string,string> = {sales:"销售",sa:"售前",delivery:"交付",service:"服务"};
const status:Record<string,string> = {qualified:"合格",failed:"失败",abandoned:"放弃",pending:"待核"};
type Summary = {tasks:number;minutes:number;waiting:number;qualified:number;unit_fen:number|null;
  known_fen:number;reason:string|null;unpriced:number;overlap:number;conflicting?:number;first_pass:number|null};
type Costs = {
  digest:string; revision:number; provenance:string; arms:Record<string,Summary>;
  coverage:{active_rows:number;history_rows:number;missing_pairs:number};
  rows:{id:string;actor_id:string;task_ref:string;phase:keyof typeof phases;start:number;end:number;replaces?:string}[];
  tasks:{pair_id:string;arm:keyof typeof arms;task_ref:string;outcome:string;known_fen:number;time_conflict?:boolean;
    people:{role:string;minutes:number;merged:number[][];stages:Record<string,number>}[]}[];
  pairs:{pair_id:string;arm:keyof typeof arms;missing:string|null;released_minutes:number|null}[];
};
interface Props extends AuthBoundary {
  path:string; revision:number; token:string; busy:boolean; editable:boolean;
  start:string; projects:[string,string][]; submit:(value:Record<string,unknown>)=>Promise<boolean>;
}
function amount(fen:number) {return (fen/100).toFixed(2)+" 元";}

export function PilotCosts(props:Props) {
  const [data,setData]=useState<Costs>();
  const action=useCommercialAction(props);
  const fields:ProjectField[]=[
    {key:"opportunity_id",label:"项目",options:props.projects,required:true},
    {key:"task_ref",label:"办理编号",required:true,placeholder:"可沿用字段回执中的任务编号"},
    {key:"pair_id",label:"对照组编号",required:true,placeholder:"同一任务的不同方案用同一组号"},
    {key:"arm",label:"办理方案",options:Object.entries(arms),required:true},
    {key:"proficiency",label:"岗位熟练度",options:[["new","新人"],["experienced","熟练"],["unknown","待核"]],required:true},
    {key:"phase",label:"计时阶段",options:Object.entries(phases),required:true},
    {key:"start",label:"开始分钟",kind:"number",min:0,required:true},
    {key:"end",label:"结束分钟",kind:"number",min:1,required:true},
    {key:"hourly_fen",label:"工时单价（分／小时，未知或等待留空）",kind:"number",min:0},
    {key:"outcome",label:"任务结论",options:Object.entries(status),initial:"pending",required:true},
    {key:"handoff",label:"交接一次读懂",options:[["","未登记"],["yes","是"],["no","否"]]},
    {key:"expense_id",label:"费用凭据编号",placeholder:"有增量开支时填写，重复凭据不重复计费"},
    {key:"category",label:"费用类别",options:[["inference","推理"],["storage","存储"],["operations","运维"],["review","外部审阅"]]},
    {key:"fen",label:"凭据原额（分）",kind:"number",min:0},
    {key:"share_bp",label:"本任务分摊（万分之几）",kind:"number",initial:"10000",min:1,max:10000},
    {key:"replaces",label:"更正本人的记录编号",placeholder:"初次录入留空，补录时重填该行全部字段"},
  ];
  async function load() {
    const result=await action.perform(()=>commercialRequest<Costs>(props.path+"/costs?revision="+props.revision,props.token));
    if(result?.value.revision===props.revision)setData(result.value);
    else setData(undefined);
  }
  function download(snapshot:Costs) {
    const url=URL.createObjectURL(new Blob([JSON.stringify(snapshot,null,2)],{type:"application/json"}));
    const a=document.createElement("a");
    a.href=url;a.download=`pilot-costs-r${snapshot.revision}-${snapshot.digest.slice(0,8)}.json`;a.click();
    setTimeout(()=>URL.revokeObjectURL(url),1000);
  }
  return <details className="my-4 rounded-lg border p-3 text-sm">
    <summary className="cursor-pointer font-medium">工时与每份合格产出成本</summary>
    <p className="my-2 text-xs text-slate-600">从 {props.start} 北京时间零点起按分钟记录。只填本人的区间。人工单价与费用均按人民币分录入。释放工时不等于现金收入。</p>
    {props.editable && <ProjectForm fields={fields} disclosure="新增或更正工时" submit="保存本人工时" busy={props.busy}
      send={async d=>{
        if (Number(d.end)<=Number(d.start)) throw new Error("结束时间必须晚于开始");
        if (!!d.expense_id!==!!d.fen || d.expense_id && !d.category) throw new Error("请补齐凭据编号、类别和原额");
        return props.submit({
          expected_revision:props.revision,opportunity_id:d.opportunity_id,task_ref:d.task_ref,pair_id:d.pair_id,
          arm:d.arm,proficiency:d.proficiency,phase:d.phase,start:Number(d.start),end:Number(d.end),
          hourly_fen:d.hourly_fen?Number(d.hourly_fen):null,outcome:d.outcome,replaces:d.replaces||null,
          handoff_first_pass:d.handoff?d.handoff==="yes":null,
          expense:d.expense_id?{expense_id:d.expense_id,category:d.category,fen:Number(d.fen),share_bp:Number(d.share_bp)}:null,
        });
      }}/>}
    <button className={secondaryClass} disabled={action.busy} onClick={load}>复算第 {props.revision} 版</button>
    <Notice error={action.error} message=""/>
    {data && <div className="mt-3 space-y-3">
      <p>{data.provenance==="rehearsal"?"合成演练":"试点记录"} · 有效记录 {data.coverage.active_rows} / {data.coverage.history_rows} · 未成对 {data.coverage.missing_pairs} 组</p>
      {Object.entries(data.arms).map(([key,s])=><section key={key} className="border-t pt-2">
        <strong>{arms[key as keyof typeof arms]} · {s.qualified} / {s.tasks} 件合格</strong>
        <p>人工 {s.minutes} 人分钟 · 等待 {s.waiting} 分钟 · 已知投入 {amount(s.known_fen)}</p>
        <p>合格件单位成本 {s.unit_fen===null?"待核（"+s.reason+"）":amount(s.unit_fen)}</p>
        {s.conflicting ? <p>同一人跨任务重叠 {s.conflicting} 人分钟，已去重。请更正时段，暂只列增量费用。</p> : null}
        <p>缺价 {s.unpriced} 人分钟 · 跨阶段重叠 {s.overlap} 人分钟 · 一次读懂率 {s.first_pass===null?"未登记":Math.round(s.first_pass*100)+"%"}</p>
      </section>)}
      {data.tasks.map(t=><details key={t.pair_id+t.arm}>
        <summary>{arms[t.arm]} · {t.task_ref} · {status[t.outcome]} · {t.time_conflict?"时段待分摊":amount(t.known_fen)}</summary>
        {t.people.map(p=><p key={p.role}>{labels[p.role]} · {p.minutes} 人分钟 · 区间 {p.merged.map(x=>x.join("–")).join("、")} · 求助 {p.stages.help??0} · 返工 {p.stages.rework??0}</p>)}
      </details>)}
      {data.pairs.map(p=><p key={p.pair_id+p.arm}>{p.pair_id} · {arms[p.arm]} · {p.missing?"缺少对照":p.released_minutes===null?"质量或归因待核":p.released_minutes<0?"额外投入 "+Math.abs(p.released_minutes)+" 人分钟":p.released_minutes===0?"工时持平":"释放 "+p.released_minutes+" 人分钟"}</p>)}
      <details><summary>原始记录与更正编号</summary>
        {data.rows.map(r=><p key={r.id} className="break-all">{labels[r.actor_id]} · {r.task_ref} · {phases[r.phase]} · {r.start}–{r.end} · {r.id}{r.replaces?" 替代 "+r.replaces:""}</p>)}
      </details>
      <button className={secondaryClass} onClick={()=>download(data)}>导出本版明细及分母清单</button>
    </div>}
  </details>;
}
