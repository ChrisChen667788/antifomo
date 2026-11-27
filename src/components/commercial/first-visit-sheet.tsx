"use client";
import { useEffect, useRef, useState } from "react";
import { commercialRequest } from "@/lib/api/commercial";
import type { EvidenceRef } from "@/lib/api/commercial-business";
import { projectPath, sendJSON, type ProjectRecord } from "@/lib/api/commercial-project";
import { useWorkspaceNavigation } from "./workspace-navigation";
import { EvidenceReader } from "./evidence-reader";
import { ProjectForm } from "./project-form";
import type { ProjectProps } from "./project-tools";
import { canReview, Notice, secondaryClass } from "./ui";
import { useCommercialAction, useIdempotency } from "./use-commercial-action";

import "./first-visit-sheet.css";

type Role = "sales" | "sa";
interface Visit {
  role: Role;
  working_note: string;
  question: string;
  next_action: string;
  owner_id: string;
  due_at: string;
  assignment_id: string;
  bid_context_ref: { revision: number };
}
interface Sheet {
  revision: number;
  clause: {
    package: string; label: string; quote: string; ended: boolean; gap?: string;
    requirement_ref?: EvidenceRef; attachment_id?: string; attachment_signal_id?: string;
  };
  questions: string[];
  follow_up: string;
  items: ProjectRecord<Visit>[];
}
const roleNames = {sales: "销售", sa: "售前"};

export function FirstVisitSheet(props: ProjectProps & {bidId: string; rowId: string}) {
  const { bidId, rowId, opportunity, token, space } = props;
  const {go} = useWorkspaceNavigation();
  const [role, setRole] = useState<Role>(props.persona === "sa" ? "sa" : "sales");
  const [sheets, setSheets] = useState<Partial<Record<Role,Sheet>>>({});
  const [refresh, setRefresh] = useState(0);
  const [checking, setChecking] = useState(true);
  const {perform, busy, error, message, setMessage} = useCommercialAction(props);
  const idem = useIdempotency();
  const pendingFocus = useRef("");
  useEffect(() => {
    if(!checking && pendingFocus.current){
      document.getElementById("visit-"+pendingFocus.current)?.focus();
      pendingFocus.current = "";
    }
  }, [checking, sheets]);
  const path = projectPath(opportunity.id) + "/coaching/first-visits";
  useEffect(() => {
    const update = () => { setChecking(true); setRefresh(v => v + 1); };
    window.addEventListener("focus", update);
    return () => window.removeEventListener("focus", update);
  }, []);
  useEffect(() => {
    let active = true;
    const query = new URLSearchParams({bid_id: bidId, row_id: rowId, role});
    void perform(() => commercialRequest<Sheet>(path + "?" + query, token)).then(result => {
      if (!active) return;
      if (result) {
        setSheets(prev => {
          const compatible = Object.values(prev).every(old => old.revision === result.value.revision);
          return {...(compatible ? prev : {}), [role]: result.value};
        });
      } else {
        setSheets({});
      }
      setChecking(false);
    });
    return () => {active = false;};
  }, [bidId, rowId, path, role, token, refresh, perform]);
  const sheet = sheets[role];
  const clause = sheet?.clause;
  const ref = clause?.requirement_ref;
  return <section className="r7-first-visit" aria-label="首访准备"><h2>首访准备</h2>
    <Notice error={error} message={message}/>
    {error && sheet && !checking && <button className={secondaryClass} onClick={()=>{setChecking(true);setRefresh(v=>v+1);}}>重新读取本包修订</button>}
    <div className="r7-visit-role">
      {(["sales","sa"] as const).map(k => <button key={k} type="button" className={secondaryClass}
        aria-pressed={role === k} onClick={() => {if(k !== role) {setChecking(true);setRole(k);}}}>{roleNames[k]}首访</button>)}
      <button type="button" className={secondaryClass} onClick={() => go({section:"presales",tool:"bid",bidId,rowId})}>返回本包条款</button>
    </div>
    {(!sheet || checking) && <p role="status">{checking ? "正在核对本包条款…" : "当前无法读取这份工作单。"}
      {!checking && <button type="button" className={secondaryClass} onClick={()=>{setChecking(true);setRefresh(v=>v+1);}}>重新核对</button>}</p>}
    {sheet && clause && !checking && <header className="my-3 space-y-1">
      <h3 className="font-semibold">{clause.package} · {clause.label}</h3>
      <blockquote className="border-l-2 pl-3">{ref?.quote || clause.quote}</blockquote>
      {(ref || (clause.attachment_id && clause.attachment_signal_id)) && <EvidenceReader {...props} spaceId={space.space_id}
        signalId={ref?.signal_id ?? clause.attachment_signal_id!} revisionId={ref?.revision_id} spanId={ref?.span_id}
        attachmentId={clause.attachment_id} context={clause.package + " · " + clause.label} label="核对本包首访原文"/>}
      {clause.gap && <p>待核事项 · {clause.gap}</p>}
      {clause.ended && <p>本包已终止，可查阅历史事项。</p>}
    </header>}
    {Object.entries(sheets).map(([key,v]) => <div key={key + v.revision} hidden={checking || key !== role || !sheet}>
      {canReview(space.role) && props.persona === key && !v.clause.ended ?
        <ProjectForm busy={busy || checking} submit="登记跟进事项" fields={[
          {key:"working_note",label:"工作摘记",kind:"textarea"},
          {key:"question",label:"需当面确认",kind:"textarea",initial:v.questions[0],required:true},
          {key:"next_action",label:"下一步",initial:v.follow_up,required:true},
          {key:"owner_id",label:"跟进经办人",options:props.assignees.map(p=>[p.user_id,p.name]),required:true},
          {key:"due_at",label:"办理期限（北京时间）",kind:"datetime-local",required:true},
        ]} send={async fields=>{
          const payload = {bid_id:bidId,row_id:rowId,bid_revision:v.revision,role:key,...fields,due_at:new Date(fields.due_at + "+08:00").toISOString()};
          const saved = await perform(()=>commercialRequest<ProjectRecord<Visit>>(path,token,sendJSON({...payload,idempotency_key:idem({path,...payload})})));
          if(saved){ pendingFocus.current=saved.value.id; setMessage("已登记首访事项并分派给经办人。"); setChecking(true);setRefresh(n=>n+1); }
          return !!saved;
        }}/> : <p>{v.questions[0]}</p>}
      <details><summary>其他可问的问题</summary><ul>{v.questions.slice(1).map(q=><li key={q}>{q}</li>)}</ul></details>
    </div>)}
    {sheet && !checking && sheet.items.length>0 && <section className="mt-4"><h3>已登记的首访事项</h3>
      <ul className="divide-y">{sheet.items.map(record=><li key={record.id} id={"visit-"+record.id} tabIndex={-1} className="py-2">
        <strong>{roleNames[record.data.role]} · {record.data.question}</strong>
        <p>{record.data.next_action} · {props.assignees.find(p=>p.user_id===record.data.owner_id)?.name ?? "经办人待核"} · {new Date(record.data.due_at).toLocaleString("zh-CN",{timeZone:"Asia/Shanghai"})+" 北京时间"}</p>
        <small>登记时标包第 {record.data.bid_context_ref.revision} 版{record.data.bid_context_ref.revision !== sheet.revision && " · 当前标包已修订，需重新核对"}</small>
        {record.data.working_note && <p>工作摘记 · {record.data.working_note}</p>}</li>)}</ul></section>}
  </section>;
}
