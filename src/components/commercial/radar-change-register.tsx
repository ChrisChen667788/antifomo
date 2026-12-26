"use client";
import { RadarHint } from "./radar-navigation";
import { useState } from "react";
import { IntentLinks } from "./intent-links";
import type { RadarDashboard } from "@/lib/api/commercial-radar-operations";
import { EvidenceReader } from "./evidence-reader";
import { SafeSourceLink } from "./intelligence-panel";
import type { IntelligenceProps } from "./source-panels";
import { Field, Panel, fieldClass, secondaryClass } from "./ui";
import "./radar-change-register.css";

const names: Record<string, string> = {
  bond:"纸质保函送达", deposit:"保证金缴纳", submission:"投标截止", opening:"开标时间",
  question:"澄清截止", registration:"报名截止", technical:"技术与实施要求", format:"投标文件格式",
  qualification:"资格条件",
};
const checks: Record<string, [string, string]> = {
  bond:["确认保证金形式、纸质件送达地点与取回回执的人。","确认供方是否采用纸质保函，向商务交接所需附件。"],
  technical:["向方案负责人确认材料、人员和可对接的采购经办人。","对照本项更正，核实接口范围、联调条件和交付承诺。"],
  format:["落实签章、装订与递交材料各自的经办人。","逐项核对响应文件章节、技术依据与附件。"],
  qualification:["联系供方核实取件人和可提供证明的时间。","查验签发主体、适用范围及资格有效期。"],
};
export function RadarChangeRegister({data, initialRevision, openInbox, ...props}: IntelligenceProps & {data: RadarDashboard; openInbox?:()=>void; initialRevision?:string}) {
  const [selected, select] = useState(initialRevision ?? "");
  const [role, setRole] = useState<"sales"|"sa">("sales");
  const changes = data.groups.flatMap(g => g.events.filter(e => e.kind === "correction" || e.version > 1))
    .sort((a,b) => (b.published_at ?? "").localeCompare(a.published_at ?? "") || b.version-a.version || a.revision_id.localeCompare(b.revision_id));
  const event = selected ? changes.find(e => e.revision_id === selected) : changes[0];
  return <Panel title="公告变更">
    {data.groups.some(g => g.events.some(e=>e.kind==="intention" && e.is_current)) &&
      <IntentLinks key={props.space.space_id+props.token} {...props}/>}
    {event ? <><Field label="更正或修订公告"><select className={fieldClass} value={event.revision_id} onChange={e=>select(e.target.value)}>
      {changes.map(e=><option key={e.revision_id} value={e.revision_id}>{e.title} · {e.package_number ? e.package_number+" 包" : "包范围待核"} · 第 {e.version} 版</option>)}
    </select></Field>
    <p className="my-2">{event.project_number || "项目编号待核"} · 来源第 {event.version} 版{!event.is_current && " · 历史修订"}　<SafeSourceLink url={event.url} label="查看公告出处"/></p>
    {event.current_lot_requires_review && <p>现有可读资料不足以确认本包最新条件。以下内容对应所选修订。</p>}
    <div className="r7-change-roles" aria-label="岗位核对提示">
      <span>核对岗位</span>{(["sales","sa"] as const).map(k=><button key={k} type="button" aria-pressed={role===k}
        className={secondaryClass} onClick={()=>setRole(k)}>{k==="sales"?"销售":"售前"}</button>)}
    </div>
    {!!event.obligations?.length ? <table className="r7-obligations"><caption className="sr-only">公告涉及的义务与原文</caption>
      <thead><tr><th>办理事项</th><th>原安排</th><th>更正后</th><th>依据</th></tr></thead>
      <tbody>{event.obligations.map(item=><tr key={event.revision_id+item.span_id+item.kind}>
        <th scope="row">{names[item.kind] ?? "待核事项"}<small>{item.scope ?? (item.package ? item.package+" 包" : "适用范围待核")}</small></th>
        <td data-label="原安排">{item.old ?? "原值待核"}</td>
        <td data-label="更正后">{item.new ?? "需核原文"}{!item.new && <small>{item.excerpt}</small>}</td>
        <td>{event.signal_id && <EvidenceReader token={props.token} onExpired={props.onExpired} onForbidden={props.onForbidden}
          spaceId={props.space.space_id} context={event.title+" · "+(names[item.kind] ?? "条款")} signalId={event.signal_id}
          revisionId={event.revision_id} spanId={item.span_id} label={"核对第 "+item.paragraph+" 段"}/>}
          <details><summary>{role==="sales"?"销售":"售前"}核对建议</summary>
            <p>{(checks[item.kind] ?? ["与经办人核对调整后的时间、递交方式和内部截止。","按新安排复核材料冻结和复验时间，核实依赖项。"])[role==="sales"?0:1]}</p>
          </details></td></tr>)}</tbody>
    </table> : <p>正文已更新，具体影响待核。{event.signal_id && <EvidenceReader {...props} spaceId={props.space.space_id}
      context={event.title} signalId={event.signal_id} revisionId={event.revision_id} label="读取该版公告"/>}</p>}</> :
    selected ? <p>指定的公告修订当前不可读。<button className={secondaryClass} onClick={()=>select("")}>返回可见公告</button></p> :
    <RadarHint title="暂无可见更正" action="查看雷达收件箱" onAction={openInbox}>当前可见的公告中没有更正或后续修订。</RadarHint>}
  </Panel>;
}
