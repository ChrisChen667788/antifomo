"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { projectApi, projectPath, type Guide, type MeetingRow, type Playbook, type PlanPage, type PlanSummary, summaryQuery } from "@/lib/api/commercial-project";
import { Disclosure, useAuthorizedRead } from "./r8-radar-ui";
import {useVisitAgenda, AgendaReceipt} from "./visit-agenda";
import {useVisitBrief, VisitReceipt} from "./visit-brief";
import { ProjectForm } from "./project-form";
import type { ProjectProps } from "./project-tools";
import {CrmMatch} from "./crm-match";
import { canEdit, canReview, Notice, secondaryClass } from "./ui";
import { useCommercialAction, useIdempotency } from "./use-commercial-action";
import { useWorkspaceNavigation } from "./workspace-navigation";
import { formatTime } from "./source-panels";
import "./first-visit-sheet.css";

export function VisitCardEvidence(props: ProjectProps) {
  const { token, space, opportunity, userId } = props;
  return <VisitPlan key={JSON.stringify([token, space.space_id, space.role, userId, opportunity.id, opportunity.revision])} {...props} />;
}

function VisitPlan(props: ProjectProps) {
  const base = projectPath(props.opportunity.id) + "/playbooks?";
  const query = summaryQuery();
  query.set("limit", "1");
  const read = useAuthorizedRead<PlanPage>(base + query, props.token, props);
  const latest = read.data?.items[0];
  return <><Notice error={read.error}/>
    {read.busy && <p role="status">正在核对行动版本…</p>}
    {read.data && !latest && <p>该商机没有可读的六卡计划。</p>}
    {latest && <CurrentCards key={latest.id} project={props} row={latest} base={base}/>}
  </>;
}

function CurrentCards({project, row, base}: {project:ProjectProps; row:PlanSummary; base:string}) {
  const path=base + new URLSearchParams({revision:String(row.revision)});
  const read=useAuthorizedRead<Playbook>(path,project.token,project);
  const plan=read.data;
  if (!plan) return <><Notice error={read.error}/>{read.busy && <p role="status">正在核对行动依据…</p>}</>;
  if (plan.opportunity_id!==project.opportunity.id || row.id!==plan.id || row.revision!==plan.revision)
    return <p role="alert">行动依据已变化，请重新打开。</p>;
  return <>{plan.cards.map(card => <details key={card.action_type}>
      <summary>{card.title}</summary><p>{card.summary}</p>
      {card.evidence.map((e, i) => <blockquote key={i}>{e}</blockquote>)}
    </details>)}</>;
}

export function OpportunityFirstVisit(props: ProjectProps) {
  const { token, space, userId, opportunity, persona }=props;
  return <FirstVisit key={JSON.stringify([token,space.space_id,space.role,userId,opportunity.id,opportunity.revision,persona])} {...props} />;
}

function FirstVisit(props: ProjectProps) {
  const { opportunity, token, assignees, space } = props;
  const nav = useWorkspaceNavigation();
  const role = props.persona === "sa" ? "sa" : "sales";
  const brief=useVisitBrief(assignees);
  const agenda=useVisitAgenda(props,role,brief.values);
  const path = projectPath(opportunity.id);
  const basis = useCallback((g: Guide) => JSON.stringify([g.guide_mode, g.questions, g.source_refs]), []);
  const guide = useAuthorizedRead<Guide>(path + "/meeting-guide?role=" + role, token, props, basis);
  const meetings = useAuthorizedRead<{items: MeetingRow[]}>(path + "/meetings", token, props);
  const action = useCommercialAction(props);
  const idem = useIdempotency();
  const [draft, setDraft] = useState<{basis: string | null; fields: Record<string,string>}>({basis:null, fields:{}});
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => { heading.current?.focus(); }, []);
  const current = guide.data;
  const firstSource = current?.source_refs?.find(ref => ref.quote);
  const gaps = current?.preparation?.pending ?? [];
  return <section className="r7-first-visit" aria-label="商机首访单">
    <h2 tabIndex={-1} ref={heading}>商机首访单</h2>
    <p>{opportunity.title} · {role === "sa" ? "售前" : "销售"}</p>
    {canReview(space.role)&&<CrmMatch key={opportunity.revision} path={path} token={token} operator={canEdit(space.role)}
      assignees={assignees} onExpired={props.onExpired} onForbidden={props.onForbidden}/>}
    <Notice error={guide.error || action.error} message={action.message}/>
    {!current && <button className={secondaryClass} disabled={guide.busy} onClick={()=>void guide.reload()}>重新核对会前资料</button>}
    {current && <>
      <p><strong>拜访对象　</strong>{current.people.join("、") || "联系人待确认"}</p>
      <p><strong>待核事项　</strong>{gaps[0]?.question || current.materials[0] || "会前确认所需资料"}</p>
      {firstSource?.quote && <details><summary>本次商机的来源原句</summary><blockquote>{firstSource.quote}</blockquote></details>}
      <ol className="list-inside list-decimal">{current.questions.slice(0,3).map(q => <li key={q}>{q}</li>)}</ol>
      {canReview(space.role) && <ProjectForm
        beforeFields={<>{agenda.fields}{brief.fields}</>}
        skill={{project:props,opportunity:opportunity.id,target:[role,opportunity.revision,guide.basis].join("/"),field:"next_action",label:"首访下一步"}}
        draft={{values: draft.basis === guide.basis ? draft.fields : {}, change: fields => setDraft({basis: guide.basis, fields})}}
        busy={action.busy} submit="保存首访并分派" fields={[
          {key:"customer_facts",label:"客户答复",kind:"textarea",required:true},
          {key:"unconfirmed",label:"待核假设",kind:"textarea"},
          {key:"next_contact",label:"下次接触对象"},
          {key:"next_action",label:"下一步",kind:"textarea",required:true,initial:opportunity.next_action || ""},
          {key:"owner_id",label:"接手经办人",options:assignees.map(m=>[m.user_id,m.name]),required:true},
          {key:"due_at",label:"跟进期限（北京时间）",kind:"datetime-local",required:true},
        ]} send={async (data,skill_ref) => {
          const plan=brief.command(data.owner_id);
          if (!plan) return false;
          const pin=agenda.command();
          if(pin===null)return false;
          const command = {...data, role, ...plan, ...(pin?{brief:{...plan.brief,agenda:pin}}:{}), ...(skill_ref?{skill_ref}:{}),due_at:new Date(data.due_at + "+08:00").toISOString()};
          const result = await action.perform(()=>projectApi.visit(token, opportunity.id,
            {...command, idempotency_key:idem([path,command])}));
          if (!result) return false;
          brief.reset();agenda.clear();
          action.setMessage(plan.brief?.partner_id?"已保存首访，主行动与联访行动已分别派发。":"已保存首访，下一步已分派给经办人。");
          void meetings.reload(); return true;
        }}/>}
      <Disclosure title="六卡与行动依据"><VisitCardEvidence {...props}/></Disclosure>
    </>}
    <Notice error={meetings.error}/>
    {meetings.data && meetings.data.items.length > 0 && <section><h3>已登记的拜访与分派</h3>
      {meetings.data.items.map(item=><details key={item.id}><summary>{item.data.next_action} · {assignees.find(m=>m.user_id === item.data.owner_id)?.name || "空间成员"}</summary>
        <AgendaReceipt data={item.data} project={props}/>
        {!("visit_sheet" in item.data)&&<p>{item.data.customer_facts}</p>}
        {item.data.unconfirmed && <p>待核假设　{item.data.unconfirmed}</p>}
        {item.data.next_contact && <p>下次接触对象　{item.data.next_contact}</p>}
        <VisitReceipt data={item.data} members={assignees}/>
        <p>跟进期限　{item.data.due_at ? formatTime(item.data.due_at) : "待确认"}</p>
      </details>)}</section>}
    <button type="button" className={secondaryClass} disabled={action.busy} onClick={()=> nav.canBack ? nav.back() : nav.go({section:"overview",tool:undefined,bidId:undefined,rowId:undefined})}>返回商机</button>
  </section>;
}
