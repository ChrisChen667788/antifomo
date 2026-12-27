"use client";

import { useState } from "react";
import type { CommercialSpace } from "@/lib/api/commercial";
import type { FieldReceipt, MemoryApi, MemoryRecord, SkillLedger, SkillVote } from "@/lib/api/commercial-memory";
import { canEdit, fieldClass, Notice, secondaryClass } from "./ui";
import { AuthBoundary, useCommercialAction, useIdempotency } from "./use-commercial-action";

const targets: Record<string,string> = {
  meeting: "会谈下一步", r12_bid_book: "条款内部核对", delivery_project: "移交理由", service_case: "工单首响",
};
const outcomes: Record<SkillVote,string> = {
  useful: "有帮助", irrelevant: "不适用", outdated: "已过期", contradicted: "与原件矛盾",
};
const reasons: Record<string,string> = {
  verified: "已核实可用", handover: "触发停止条件，已转交", mismatch: "场景不匹配",
  missing_proof: "缺少证据", unhelpful: "没有帮助", corrected: "核对原件后改评", abandoned: "最终放弃",
};

type Props = AuthBoundary & {
  token:string; api:MemoryApi; space:CommercialSpace; record?:MemoryRecord;
};

export function SkillActivity(props: Props) {
  const {token, api, record, space} = props;
  const [state, setState] = useState<SkillLedger>();
  const [confirm, setConfirm] = useState("");
  const action = useCommercialAction(props);
  const identify = useIdempotency();
  const card = record?.audience === "project" && record.status === "approved" && record.skill_fields ? record : undefined;
  async function load() {
    if (!api.uses) return;
    const result = await action.perform(() => api.uses!(token));
    setState(result?.value);
    setConfirm("");
  }
  async function change(ref: FieldReceipt, operation: "verify" | "remove" | "replace" | "review") {
    if (!api.reviewUse || (operation === "replace" && !card)) return;
    const data = { action: operation, prev_event_id: ref.event_id, expected_revision: ref.current_revision,
      skill_ref: operation === "replace" && card ? {
        memory_id:card.id, content_digest:card.content_digest, card_revision:card.revision,
      } : undefined };
    const updated = await action.perform(() => api.reviewUse!(token, {...data,event_id:identify(data)}));
    if (updated) await load();
  }
  return <section aria-label="采用与复核" className="rounded-xl border bg-white p-4 text-sm">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <h3 className="font-semibold">本项目的采用与复核</h3>
      <button className={secondaryClass} disabled={action.busy} onClick={load}>{state?"刷新采用记录":"查看采用记录与评价"}</button>
    </div>
    <Notice error={action.error} message="" />
    {state && <>
      <p className="my-3 text-xs text-slate-600" role="status">已采用 {state.counts.adopted_tasks} 项任务 · 待核 {state.counts.pending} 处 · 有效评价 {state.counts.votes} 条 · 按条件转交 {state.counts.handover} 项</p>
      {state.funnel && <p className="my-2 text-xs">关联检索 {state.funnel.queries} 项 · 有候选 {state.funnel.candidates} 项 · 核过原件 {state.funnel.opened} 项 · 采用对应候选 {state.funnel.adopted} 项（首位 {state.funnel.first_adopted} 项） · 放弃 {state.funnel.abandoned} 项 · 未关联检索的采用 {state.funnel.missing_query} 项</p>}
      <ul className="divide-y">{state.references.map(ref=><li key={ref.event_id} className="flex flex-wrap items-center justify-between gap-2 py-2">
        <div><strong>{targets[ref.target_kind]} · {ref.target.slice(0,8)}</strong>
          <p className="text-xs text-slate-600">修订 {ref.revision} · 卡 {ref.memory_id.slice(0,8)} 第 {ref.card_revision} 版 · {ref.edited?"已改写":"原步骤"} · {ref.needs_review?"需要复核":"依据有效"}</p>
          <details className="break-all text-xs text-slate-500"><summary>办理编号</summary>任务 {ref.task_ref}<br/>经办人 {ref.actor_id}<br/>字段 {ref.field} · 对象 {ref.record_id}</details>
        </div>
        {canEdit(space.role) && <div className="flex flex-wrap gap-2">
          {ref.needs_review ? <>
            <button disabled={action.busy} className={secondaryClass} onClick={()=>change(ref,"verify")}>重验原卡</button>
            {card && card.id !== ref.memory_id && <button disabled={action.busy} className={secondaryClass} onClick={()=>change(ref,"replace")}>改用所选卡 {card.id.slice(0,8)}</button>}
            {confirm === ref.event_id ?
              <><button className={secondaryClass} onClick={()=>setConfirm("")}>取消</button>
              <button disabled={action.busy} className={secondaryClass} onClick={()=>change(ref,"remove")}>确认仅解除关联，保留原文</button></> :
              <button className={secondaryClass} onClick={()=>setConfirm(ref.event_id)}>移除关联</button>}
          </> : <button disabled={action.busy} className={secondaryClass} onClick={()=>change(ref,"review")}>发起复核</button>}
        </div>}
      </li>)}</ul>
      {card ? <Vote key={card.id+":"+card.revision} {...props} card={card} data={state} reload={load}/> :
        <p className="mt-3 text-xs">在团队经验中选择一张已审岗位卡后，可按任务评价。查看和评价都不计入采用。</p>}
    </>}
  </section>;
}

function Vote(props: Props & {card: MemoryRecord; data:SkillLedger; reload:()=>Promise<void>}) {
  const {api, token, card, data, reload} = props;
  const [task, setTask] = useState("");
  const [vote, setVote] = useState<SkillVote>("useful");
  const [why, setWhy] = useState("");
  const [to, setTo] = useState("sa");
  const [stop, setStop] = useState("permission");
  const action = useCommercialAction(props);
  const identify = useIdempotency();
  const matching = data.references.filter(r=>r.memory_id===card.id && r.card_revision===card.revision);
  const ref = matching.find(r=>r.task_ref===task.trim() && r.actor_id===data.viewer_id && r.kind==="adopt");
  const previous = data.votes.find(v=>v.memory_id===card.id && v.card_revision===card.revision &&
    v.task_ref===task.trim() && v.actor_id===data.viewer_id);
  async function save() {
    const value = {task_ref:task.trim(), outcome:vote, reason:why, prev_event_id:previous?.event_id,
      content_digest:card.content_digest, card_revision:card.revision, reference_id:ref?.event_id,
      ...(why==="handover"?{handover_to:to,stop_reason:stop}:{})};
    const result = await action.perform(()=>api.feedback(token,card.space_id,card.id,{...value,event_id:identify(value)}));
    if (result) action.setMessage("评价已保存，采用数只依据业务字段的回执。");
    await reload();
  }
  return <div className="mt-3 space-y-2 border-t pt-3">
    <strong>评价所选卡 · 第 {card.revision} 版</strong>
    <label className="block">任务编号<input className={fieldClass} value={task} maxLength={120}
      onChange={e=>setTask(e.target.value)} placeholder="填写办理编号，或从下方选取"/></label>
    {matching.map(r=><button key={r.event_id} className={secondaryClass} onClick={()=>setTask(r.task_ref)}>
      {targets[r.target_kind]} · {r.target.slice(0,8)}</button>)}
    {previous && <p>上次评价为{outcomes[previous.outcome]}，原因为{reasons[previous.reason]}。</p>}
    <div className="grid gap-2 sm:grid-cols-2">
      <select aria-label="任务评价" className={fieldClass} value={vote} onChange={e=>{setVote(e.target.value as SkillVote);setWhy("");}}>
        {Object.entries(outcomes).map(([v,label])=><option value={v} key={v}>{label}</option>)}
      </select>
      <select aria-label="本次理由" className={fieldClass} value={why} onChange={e=>setWhy(e.target.value)}>
        <option value="">请选择理由</option>
        {Object.entries(reasons).filter(([v])=>v==="corrected" || (vote==="useful")===(v==="verified")).map(([v,label])=>
          <option value={v} key={v}>{label}</option>)}
      </select>
      {why==="handover" && <>
        <select aria-label="停止条件" className={fieldClass} value={stop} onChange={e=>setStop(e.target.value)}>
          <option value="permission">权限不足</option><option value="condition">前提不成立</option><option value="evidence">依据不全</option>
        </select>
        <select aria-label="接手岗位" className={fieldClass} value={to} onChange={e=>setTo(e.target.value)}>
          {Object.entries({sales:"销售",sa:"售前",product:"产品",delivery:"交付",service:"服务",manager:"主管"}).map(([v,label])=>
            <option value={v} key={v}>{label}</option>)}
        </select>
      </>}
    </div>
    <Notice error={action.error} message={action.message}/>
    <button className={secondaryClass} onClick={save} disabled={!why || !task.trim() || action.busy}>{previous?"确认改评":"提交评价"}</button>
  </div>;
}
