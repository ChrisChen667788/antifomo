"use client";
import { FormEvent, useCallback, useEffect, useState } from "react";
import { Dimension, dimensions, RadarDashboard, RadarInterest, radarOperations } from "@/lib/api/commercial-radar-operations";
import { RadarChangeRegister } from "./radar-change-register";
import { SafeSourceLink } from "./intelligence-panel";
import { formatTime, IntelligenceProps } from "./source-panels";
import { Field, Notice, Panel, buttonClass, fieldClass, lines, secondaryClass } from "./ui";
import { useCommercialAction, useIdempotency } from "./use-commercial-action";

const stateNames: Record<string,string> = {withdrawn:"已终止或撤回",awarded:"已发布采购结果",expired:"已过投标截止",needs_evidence:"需核对依据",matched:"符合关注条件"};
const kinds: Record<string,string> = {invitation:"采购公告",correction:"更正",termination:"终止或撤回",intention:"采购意向",result:"结果",unknown:"公告"};
const clocks: Record<string,string> = {submission:"投标截止",question:"澄清截止",registration:"报名截止",opening:"开标"};
const gaps: Record<string,string> = {current_lot_requires_review:"当前可读原件不足以核定此标包的最新条件",qualification_clause_missing:"未见原文资格条款",bidder_qualification_proof_required:"需另核投标人资质证明",applicant_qualification_proof_required:"需另核申报主体资格",
  attachment_deadline_needs_review:"新版附件涉及截止日期，请与公告核对",attachment_qualification_needs_review:"新版附件涉及资格，请重新核对",
  attachment_evidence_missing:"缺少可读附件依据",submission_deadline_unknown:"投标截止时间待核"};
const keys = Object.keys(dimensions) as Dimension[];
const blank = {industries:"",regions:"",capabilities:"",qualifications:""};

export function RadarOperations(props: IntelligenceProps & {openSource:(id:string)=>void;mode?:"settings"|"operations"|"changes";openInbox?:()=>void;initialRevision?:string}) {
  const {token, space, openSource} = props;
  const {perform,busy,error,message,setMessage} = useCommercialAction(props);
  const [data,setData] = useState<RadarDashboard|null>(null);
  const [opened,setOpened] = useState<string|null>(null);
  const [editing,setEditing] = useState<RadarInterest|null>(null);
  const [name,setName] = useState("");
  const [terms,setTerms] = useState(blank);
  const [sources,setSources] = useState<string[]>([]);
  const keyFor = useIdempotency();
  const read = useCallback(async () => {
    const result = await perform(() => radarOperations.read(token,space.space_id));
    setData(result?.value ?? null);
  },[perform,token,space.space_id]);
  useEffect(() => {
    let live = true;
    let generation = 0;
    const update = () => {
      const current = ++generation;
      void perform(() => radarOperations.read(token, space.space_id)).then(result => {
        if (live && generation === current) setData(result?.value ?? null);
      });
    };
    const recheck = () => {setData(null);update();};
    update();
    if (props.mode === "changes") window.addEventListener("focus", recheck);
    return () => {live = false;window.removeEventListener("focus", recheck);};
  },[perform, token, space.space_id, props.mode]);
  function start(item: RadarInterest|null) {
    setEditing(item);setName(item?.name ?? "");setSources(item?.source_ids ?? []);
    setTerms({industries:item?.industries.join("，") ?? "",regions:item?.regions.join("，") ?? "",
      capabilities:item?.capabilities.join("，") ?? "",qualifications:item?.qualifications.join("，") ?? ""});
  }
  async function save(event: FormEvent) {
    event.preventDefault();
    const value = {name, source_ids:sources, enabled:editing?.enabled ?? true,
      industries:lines(terms.industries), regions:lines(terms.regions), capabilities:lines(terms.capabilities),
      qualifications:lines(terms.qualifications), ...(editing?{expected_revision:editing.revision}:{})};
    const result=await perform(()=>radarOperations.save(token,space.space_id,{...value,idempotency_key:keyFor(value)},editing?.id));
    if(result){start(null);await read();setMessage("个人关注条件已保存。");}
  }
  async function toggle(item:RadarInterest) {
    const value={name:item.name,source_ids:item.source_ids,enabled:!item.enabled,expected_revision:item.revision,
      industries:item.industries,regions:item.regions,capabilities:item.capabilities,qualifications:item.qualifications};
    const result=await perform(()=>radarOperations.save(token,space.space_id,{...value,idempotency_key:keyFor(value)},item.id));
    if(result) await read();
  }
  async function receive(item:RadarInterest) {
    const result=await perform(()=>radarOperations.refresh(token,space.space_id,item.id,item.revision,keyFor([item.id,item.revision])));
    if(result){await read();setMessage("新增 "+result.value.new+" 条站内提醒，已收过 "+result.value.repeated+" 条。");}
  }
  if (props.mode === "changes") return <><Notice error={error}/>{data ?
    <RadarChangeRegister {...props} data={data} initialRevision={props.initialRevision}/> :
    busy ? <p role="status">正在读取可见公告…</p> : <button className={secondaryClass} onClick={()=>void read()}>重新读取公告</button>}</>;
  const group=data?.groups.find(g=>g.key===opened);
  return <div className="space-y-4">
    <Notice error={error} message={message}/>
    {props.mode!=="settings" && <><Panel title="栏目运营" description="每列数字统计本工作区已登记的采集任务。人工补录单独计数。">
      <button className={secondaryClass} disabled={busy} onClick={()=>void read()}>刷新运营记录</button>
      {data && !data.sources.length && <p>当前没有可读来源。</p>}
      <div className="mt-3 grid gap-3 md:grid-cols-2">{data?.sources.map(s=><article key={s.id} className="rounded-lg border p-3 text-sm">
        <h3 className="font-semibold">{s.name}{s.column_name ? " · "+s.column_name : ""}</h3><p>运营负责人 {s.operator_name ?? "待核"} · 最近采集成功 {formatTime(s.metrics.last_http_success)}</p>
        <p>成功 {s.metrics.success}/{s.metrics.finished}（其中空结果 {s.metrics.empty}），失败 {s.metrics.failed}/{s.metrics.finished}，待完成 {s.metrics.pending}/{s.metrics.runs}</p>
        <p>排队至结束中位 {s.metrics.median_queue_to_finish_seconds?.toFixed(1) ?? "—"} 秒（{s.metrics.latency_n} 次）；重复文档 {s.metrics.duplicates}/{s.metrics.documents}</p>
        <p>从发布到收录超过当时采集间隔 {s.metrics.late_documents}/{s.metrics.measured_publications} 条，另有 {s.metrics.unknown_publication_lag} 条缺时间依据。</p>
        {s.metrics.unknown_document_runs>0 && <p>另有 {s.metrics.unknown_document_runs} 次缺文档分母。</p>}
        <p>补录请求 {s.metrics.manual_requests} 次，其中重复修订 {s.metrics.manual_repeated_revisions} 次</p>
        <button className={secondaryClass} onClick={()=>openSource(s.id)}>查看来源与补录入口</button>
      </article>)}</div>
    </Panel>
    <Panel title="项目变更与原件" description="同一采购主体、项目编号、包号均能核实时，才自动关联跨页公告。">
      {data?.my_updates.map(i=><button key={i.opportunity_id} className={secondaryClass} onClick={()=>setOpened(i.group)}>{i.title} · 查看分配给我的变更</button>)}
      <Field label="公告或标包"><select className={fieldClass} value={opened??""} onChange={e=>setOpened(e.target.value)}>
        <option value="">选择查看修订记录</option>{data?.groups.map(g=>{const e=g.events[g.events.length-1];return <option key={g.key} value={g.key}>{e.project_number ?? e.title} · {e.package_number ? "包 "+e.package_number : "独立公告"} · {e.title}</option>;})}
      </select></Field>
      <ol className="divide-y">{group?.events.map(e=><li key={e.revision_id} className="space-y-1 py-3 text-sm">
        <h3 className="font-medium">{e.title} · {kinds[e.kind]} · 来源第 {e.version} 版{e.is_current ? "" : "（历史修订）"}</h3>
        <p>发布于 {formatTime(e.published_at)} · <SafeSourceLink url={e.url}/></p>
        {Object.entries(e.deadlines).map(([k,v])=><p key={k}>{clocks[k] ?? k}　{v.raw_text}{!v.at && "（时间待核）"}</p>)}
        {e.eligibility && <p>原文资格条件　{e.eligibility}</p>}
        {e.attachment_files.map(f=><div key={f.id}><p>附件 {f.filename} · 第 {f.version} 版{f.page_no ? " · 第 "+f.page_no+" 页":""} · 摘要 {f.sha256.slice(0,12)}</p>
          {Object.entries(f.fields).filter(([k])=>["deadline","clarification_deadline","eligibility"].includes(k)).map(([k,v])=><p key={k}>附件{({deadline:"投标截止",clarification_deadline:"澄清截止",eligibility:"资格条件"} as Record<string,string>)[k]}　{v}</p>)}
        </div>)}
        {e.missing_attachments.map(url=><p key={url}>公告列出附件，暂缺可核原件　<SafeSourceLink url={url} label="附件出处"/></p>)}
        {!e.attachments_authorized && <p>当前登记范围仅允许读取正文。</p>}
      </li>)}</ol>
    </Panel>
    </>}
    {props.mode!=="operations" && <Panel title="我的销售关注" description="同一栏的词满足任意一个即可，不同栏同时匹配。硬资格只核公告中的原文，投标人须另交证明。">
      <form onSubmit={save} className="grid gap-3 rounded-lg border p-3 md:grid-cols-2">
        <Field label="关注名称"><input required className={fieldClass} value={name} onChange={e=>setName(e.target.value)}/></Field>
        <fieldset><legend>关注来源</legend>{data?.sources.map(s=><label className="mr-3 block" key={s.id}><input type="checkbox" checked={sources.includes(s.id)} onChange={e=>setSources(e.target.checked?[...sources,s.id]:sources.filter(v=>v!==s.id))}/> {s.name}</label>)}</fieldset>
        {keys.map(key=><Field key={key} label={dimensions[key]+"（多个词用逗号分隔）"}><input className={fieldClass} value={terms[key]} onChange={e=>setTerms({...terms,[key]:e.target.value})}/></Field>)}
        <div><button disabled={busy || !sources.length || !Object.values(terms).some(v=>v.trim())} className={buttonClass}>{editing?"保存修改":"建立关注"}</button>
          {editing && <button type="button" className={secondaryClass} onClick={()=>start(null)}>取消编辑</button>}</div>
      </form>
      {data?.subscriptions.map(item=><article key={item.id} className="mt-4 space-y-2 rounded-lg border p-3">
        <h3 className="font-semibold">{item.name} · {item.enabled?"接收中":"已暂停"}</h3>
        {item.unavailable_source_count>0 && <p>其中 {item.unavailable_source_count} 个来源的权限已变更。</p>}
        <div className="flex flex-wrap gap-2"><button disabled={busy || !item.enabled} className={secondaryClass} onClick={()=>void receive(item)}>接收本次提醒</button>
          <button disabled={busy} className={secondaryClass} onClick={()=>start(item)}>修改条件</button>
          <button disabled={busy || !item.source_ids.length} className={secondaryClass} onClick={()=>void toggle(item)}>{item.enabled?"暂停关注":"恢复关注"}</button></div>
        {item.last_refresh.at && <p className="text-sm">上次 {formatTime(item.last_refresh.at)}，新增 {item.last_refresh.new}/{item.last_refresh.matches}，重复 {item.last_refresh.repeated}/{item.last_refresh.matches}，合并同文副本 {item.last_refresh.suppressed_copies ?? 0} 条，缺证 {item.last_refresh.needs_evidence} 条。</p>}
        {item.enabled && !item.matches.length && <p className="text-sm">当前没有符合条件的可读公告。</p>}
        <ul className="divide-y">{item.matches.map(m=><li key={m.group} className="py-2 text-sm">
          <button className="font-medium underline" onClick={()=>setOpened(m.group)}>{m.title}</button> · {stateNames[m.state]} · {m.delivered?"已收":"新增"}
          {[...Object.entries(m.reasons),...m.qualifications.map(q=>["qualifications",q] as const)].map(([k,q])=><p key={k+q.term}>{dimensions[k as Dimension]}「{q.term}」　{q.quote}</p>)}
          {m.gaps.map(g=><p key={g}>{gaps[g]??g.replace("qualification_unconfirmed:","原文未核实的资格要求　")}</p>)}
          {m.submission && <p>投标截止　{m.submission.raw_text}</p>}<SafeSourceLink url={m.url} label="核对最新公告"/>
        </li>)}</ul></article>)}
    </Panel>}
  </div>;
}
