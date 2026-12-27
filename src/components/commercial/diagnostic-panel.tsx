"use client";
import { displayClock } from "./skill-guidance";
import { FormEvent, useEffect, useId, useState } from "react";
import { CommercialApi } from "@/lib/api/commercial";
import { AssessmentInput, BusinessApi, BusinessAssessment, EvidenceRef, FactKey, Finding, Opportunity } from "@/lib/api/commercial-business";
import { AuthBoundary, useCommercialAction, useIdempotency } from "./use-commercial-action";
import { buttonClass, Field, fieldClass, Notice, Panel } from "./ui";
import { EvidencePicker, PriorityView } from "./business-shared";

const factLabels: Record<FactKey, string> = { pain_value: "业务痛点与价值已明确", timing: "购买或变化触发已明确", data_ready: "数据质量与范围已就绪", data_authorized: "数据使用已获授权", interface_ready: "系统接口与实施条件已就绪", capability_fit: "组织批准能力与需求适配", stakeholder_path: "负责人及推进路径已明确", qualification: "所需资格已确认满足", multi_step: "存在必要的多步骤编排", hardware_only: "范围仅为硬件" };
const problemTypes: Record<AssessmentInput["problem_type"], string> = { knowledge: "知识问答与服务台", automation: "流程与自动化", document: "单证与文档处理", analytics: "经营分析与数据", migration: "一次性系统迁移", process: "流程改进" };
const emptyFinding = (): Finding => ({ value: "unknown", evidence: [], note: "" });
const factGroups: { title: string; description: string; keys: FactKey[] }[] = [
  { title: "业务价值", description: "先说明要改善什么，以及为什么现在值得推进。", keys: ["pain_value", "timing", "stakeholder_path"] },
  { title: "实施就绪", description: "逐项核对数据、授权和实施条件，缺失项保留待核。", keys: ["data_ready", "data_authorized", "interface_ready", "multi_step"] },
  { title: "供给适配", description: "独立检查组织能力与资格，不因供给未知否定客户需求。", keys: ["capability_fit", "qualification", "hardware_only"] },
];
const findingLabels: Record<Finding["value"], string> = { unknown: "待核", yes: "是", no: "否" };
export function DiagnosticPanel({ api, token, opportunity, evidence, reviews, editable, draftApi, canCreateDraft = false, onSaved, onExpired, onForbidden }: { api: BusinessApi; token: string; opportunity: Opportunity; evidence: EvidenceRef[]; reviews: { id: string; title: string }[]; editable: boolean; draftApi?: CommercialApi; canCreateDraft?: boolean; onSaved: (assessment: BusinessAssessment) => void } & AuthBoundary) {
  const previous = opportunity.latest_assessment;
  const sectionId = useId();
  const [problem, setProblem] = useState(previous?.input.problem ?? "");
  const [baseline, setBaseline] = useState(previous?.input.value_baseline ?? "");
  const [process, setProcess] = useState(previous?.input.current_process ?? "");
  const [type, setType] = useState<AssessmentInput["problem_type"]>(previous?.input.problem_type ?? "knowledge");
  const [oneOff, setOneOff] = useState(previous?.input.one_off ?? false);
  const [facts, setFacts] = useState<Partial<Record<FactKey, Finding>>>(previous?.input.facts ?? {});
  const [selectedReview, setReviewId] = useState(previous?.input.capability_review_id ?? "");
  const reviewId = reviews.some((review) => review.id === selectedReview) ? selectedReview : "";
  const [memory, setMemory] = useState<AssessmentInput["memory_mode"]>("local");
  const [result, setResult] = useState(previous);
  const [deadline, setDeadline] = useState<{scope:string; at:number}|null>(null);
  const currentScope = JSON.stringify([token,opportunity.id]);
  useEffect(()=>{
    if(!deadline)return;
    const hide=()=>setDeadline(null);
    const timer=window.setTimeout(hide, Math.max(0,deadline.at-performance.now()));
    window.addEventListener("offline",hide);
    document.addEventListener("visibilitychange",hide);
    return ()=>{
      window.clearTimeout(timer);
      window.removeEventListener("offline",hide);
      document.removeEventListener("visibilitychange",hide);
    };
  },[deadline]);
  const draftKey = useIdempotency();
  const action = useCommercialAction({ onExpired, onForbidden }); const keyFor = useIdempotency();
  function updateFact(key: FactKey, patch: Partial<Finding>) { setFacts((old) => ({ ...old, [key]: { ...emptyFinding(), ...old[key], ...patch } })); }
  async function save(event: FormEvent) {
    event.preventDefault();
    if (Object.values(facts).some((item) => item && item.value !== "unknown" && !item.evidence.length)) { action.setError("每个明确的是/否判断都需要当前原文证据；无法确认时请选择未知。"); return; }
    const value = { expected_revision: opportunity.revision, problem, value_baseline: baseline, current_process: process, problem_type: type, one_off: oneOff, facts, memory_mode: memory, ...(reviewId ? { capability_review_id: reviewId } : {}) };
    if (memory !== "none" && memory !== "local") setMemory("local");
    const elapsed = displayClock();
    const response = await action.perform(() => api.assess(token, opportunity.id, { ...value, idempotency_key: keyFor(value) }));
    if (response) {
      setResult(response.value);
      const remaining=elapsed(response.value.private_memory_context?.items??[]);
      setDeadline(remaining>0 && !document.hidden && navigator.onLine ? {scope:currentScope,at:performance.now()+remaining}:null);
      onSaved(response.value);
      action.setMessage("业务诊断已保存；路线为待验证判断，不能代替交付或效果承诺。");
      // The parent may remount this panel when the opportunity revision changes.
      // Focus the saved result by its returned ID after that render, rather than
      // retaining a ref to a panel which may already have been unmounted.
      window.requestAnimationFrame(() => {
        document.getElementById(`diagnosis-result-${response.value.id}`)?.focus();
      });
    }
  }
  async function createDraft() {
    if (!result || result.stale || !draftApi || !canCreateDraft) return;
    const facts = result.result.facts ?? result.input.facts;
    const refs = Object.values(facts).flatMap((finding) => finding?.evidence ?? []);
    const evidenceRefs = Array.from(new Map(refs.map((ref) => [`${ref.signal_id}:${ref.revision_id}:${ref.span_id}:${ref.quote}`, ref])).values());
    // Explicit allowlist: private_memory_context and provider recall text never enter the shared draft.
    const content = {
      business_question: result.result.problem,
      facts: Object.entries(facts).map(([key, finding]) => `${factLabels[key as FactKey] ?? key}：${finding?.value === "yes" ? "是" : finding?.value === "no" ? "否" : "待核"}；${finding?.note ?? ""}`).join("\n"),
      diagnostic_facts: facts, evidence_refs: evidenceRefs, routes: result.result.routes,
      hypotheses: result.result.routes.map((route) => `${route.label}：${route.reason}`).join("\n"),
      unknowns: result.result.unknowns.map((key) => factLabels[key as FactKey] ?? key).join("\n"),
      next_action: opportunity.next_action, diagnosis_id: result.id, opportunity_id: opportunity.id,
      diagnosis_revision: result.opportunity_revision,
    };
    const payload = { space_id: opportunity.space_id, title: `${opportunity.title} · 诊断内部审阅`.slice(0, 240), kind: "discovery_brief", content };
    const response = await action.perform(() => draftApi.createDraft(token, { ...payload, idempotency_key: draftKey(payload) }));
    if (response) action.setMessage("诊断已整理为内部草稿，请到草稿与审阅查看并发起审阅。私人记忆参考未复制。");
  }
  const hasUnsavedChanges = result && JSON.stringify({ problem, baseline, process, type, oneOff, facts, reviewId }) !== JSON.stringify({
    problem: result.input.problem, baseline: result.input.value_baseline ?? "", process: result.input.current_process ?? "",
    type: result.input.problem_type, oneOff: result.input.one_off ?? false, facts: result.input.facts ?? {}, reviewId: result.input.capability_review_id ?? "",
  });
  const routes = result ? [...result.result.routes].sort((a, b) => Number(b.key === result.result.recommended_route) - Number(a.key === result.result.recommended_route)) : [];
  function renderFinding(key: FactKey) {
    const label = factLabels[key];
    const finding = facts[key] ?? emptyFinding();
    return <details key={key} className="group rounded-xl border border-slate-200 bg-white open:border-indigo-200">
      <summary className="cursor-pointer px-3.5 py-3 text-sm font-medium text-slate-700 marker:text-slate-400 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-indigo-500">
        {label} · <span className={finding.value === "unknown" ? "text-slate-500" : "text-indigo-700"}>{findingLabels[finding.value]}</span>
      </summary>
      <div className="space-y-3 border-t border-slate-100 px-3.5 py-3">
        <Field label={`${label}判断`}><select className={fieldClass} value={finding.value} onChange={(e) => updateFact(key, { value: e.target.value as Finding["value"], evidence: e.target.value === "unknown" ? [] : finding.evidence })}>
          <option value="unknown">未知/待补证</option><option value="yes">有证据支持：是</option><option value="no">有证据支持：否</option>
        </select></Field>
        <Field label={`${label}说明`}><textarea rows={2} maxLength={2000} className={fieldClass} value={finding.note} onChange={(e) => updateFact(key, { note: e.target.value })} /></Field>
        {finding.value !== "unknown" && <EvidencePicker label={`${label}的原文依据`} options={evidence} value={finding.evidence} onChange={(value) => updateFact(key, { evidence: value })} />}
      </div>
    </details>;
  }
  return <Panel title="业务诊断与路线比较" description="先确认问题、价值与约束，再比较方案。非AI改进和一次性高价值任务都可成立；组织能力未知不代表客户没有需求。">
    <Notice error={action.error} message={action.message} />
    <div className="grid items-start gap-6 xl:grid-cols-[minmax(0,1.15fr)_minmax(300px,.85fr)]">
      <form onSubmit={save} className="min-w-0">
        <fieldset disabled={!editable || action.busy} className="space-y-6">
          <section aria-labelledby={`${sectionId}-problem`} className="space-y-4">
            <div><h3 id={`${sectionId}-problem`} className="text-sm font-semibold text-slate-900">问题与现状</h3><p className="mt-1 text-xs leading-5 text-slate-500">保留现有系统和流程作为比较基线。</p></div>
            <Field label="业务问题与目标"><textarea required maxLength={2000} rows={3} className={fieldClass} value={problem} onChange={(e) => setProblem(e.target.value)} /></Field>
            <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-1 2xl:grid-cols-2">
              <Field label="价值基线（未测量请说明）"><textarea maxLength={2000} rows={3} className={fieldClass} value={baseline} onChange={(e) => setBaseline(e.target.value)} /></Field>
              <Field label="现有流程与ERP/CRM/BI等系统"><textarea maxLength={2000} rows={3} className={fieldClass} value={process} onChange={(e) => setProcess(e.target.value)} /></Field>
            </div>
            <Field label="业务场景"><select className={fieldClass} value={type} onChange={(e) => setType(e.target.value as AssessmentInput["problem_type"])}>{Object.entries(problemTypes).map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select></Field>
            <label className="flex items-start gap-2 text-sm leading-5 text-slate-600"><input type="checkbox" className="mt-1 accent-indigo-600" checked={oneOff} onChange={(e) => setOneOff(e.target.checked)} />这是一次性业务任务（不会因此被排除）</label>
          </section>
          {factGroups.map((group, index) => {
            const supported = group.keys.filter((key) => facts[key]?.value !== "unknown" && !!facts[key]?.evidence.length).length;
            return <section key={group.title} aria-labelledby={`${sectionId}-group-${index}`} className="space-y-3 border-t border-slate-200 pt-5">
              <div className="flex items-center justify-between gap-3">
                <h3 id={`${sectionId}-group-${index}`} className="flex items-center gap-2 text-sm font-semibold text-slate-900"><span aria-hidden="true" className="grid h-6 w-6 place-items-center rounded-lg bg-slate-100 text-xs tabular-nums text-slate-500">{index + 1}</span>{group.title}</h3>
                <span className="text-xs tabular-nums text-slate-500">有原文依据 {supported}/{group.keys.length}</span>
              </div>
              <p className="text-xs leading-5 text-slate-500">{group.description}</p>
              <div className="space-y-2">{group.keys.map(renderFinding)}</div>
              {index === 2 && <Field label="组织能力批准依据（可留空待核）"><select className={fieldClass} value={reviewId} onChange={(e) => setReviewId(e.target.value)}><option value="">尚无批准能力证据</option>{reviews.map((review) => <option key={review.id} value={review.id}>{review.title}</option>)}</select></Field>}
            </section>;
          })}
          <details className="rounded-xl border border-slate-200 bg-slate-50/60 px-3.5 py-3">
            <summary className="cursor-pointer text-sm font-medium text-slate-600">可选经验辅助</summary>
            <div className="mt-3"><Field label="本次记忆辅助方式"><select className={fieldClass} value={memory} onChange={(e) => setMemory(e.target.value as AssessmentInput["memory_mode"])}><option value="local">本项目已审经验（本地）</option><option value="none">本次不查经验</option><option value="memmy">Memmy个人上下文</option><option value="memos">MemOS已审阅经验</option><option value="both">两者结合</option></select></Field><p className="mt-2 text-xs leading-5 text-slate-500">默认只查本项目的已审经验。外部查询仅本次有效，需组织和服务端授权。资格、能力及承诺请查原件。</p></div>
          </details>
          {editable && <div className="border-t border-slate-200 pt-4"><button className={buttonClass}>保存诊断并比较路线</button><p className="mt-2 text-xs leading-5 text-slate-500">明确的是/否判断必须附原文。无法确认的条件可继续保留待核。</p></div>}
        </fieldset>
      </form>
      <aside className="min-w-0 xl:sticky xl:top-6" aria-label="诊断结果摘要">
        {result ? <section id={`diagnosis-result-${result.id}`} tabIndex={-1} className="space-y-4 rounded-xl border border-slate-200 bg-slate-50/60 p-4 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-indigo-500 xl:max-h-[calc(100dvh-8rem)] xl:overflow-y-auto">
          <header className="space-y-2">
            <div className="flex flex-wrap items-center justify-between gap-2"><h3 className="font-semibold text-slate-900">诊断结果{result.stale ? " · 已失效，需复核" : ""}</h3><span className={`rounded-md px-2 py-1 text-xs ${result.stale ? "bg-amber-100 text-amber-800" : "bg-indigo-50 text-indigo-700"}`}>已保存 · 商机第 {result.opportunity_revision} 版</span></div>
            <p className="text-xs leading-5 text-slate-500">依据已保存输入形成的路线判断，仍需按范围验证。</p>
            {hasUnsavedChanges && <p role="status" className="rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-xs leading-5 text-amber-800">当前输入有未保存修改，以下仍是上次保存的诊断。</p>}
            {result.stale && <p className="text-sm text-amber-800">来源、商机或配置已变化，这份诊断不能作为当前有效结论。</p>}
          </header>
          <ul className="space-y-2">{routes.map((route) => <li key={route.key} className={`rounded-xl border bg-white p-3 ${route.key === result.result.recommended_route ? "border-indigo-200" : "border-slate-200"}`}><p className="text-sm font-semibold text-slate-800">{route.label} · {{ candidate: "候选路线", prerequisite: "先补基础条件", baseline: "比较基线" }[route.status]}</p><p className="mt-1 text-sm leading-6 text-slate-600">{route.reason}</p></li>)}</ul>
          <div className="rounded-xl border border-slate-200 bg-white p-3"><h4 className="text-sm font-semibold text-slate-900">下一次沟通最多三个问题</h4>{result.result.discovery_questions.length ? <ol className="mt-2 list-decimal space-y-2 pl-5 text-sm leading-6 text-slate-600">{result.result.discovery_questions.map((question) => <li key={question}>{question}</li>)}</ol> : <p className="mt-2 text-sm text-slate-500">这份诊断尚未提供发现问题。</p>}</div>
          <PriorityView priority={result.stale ? null : result.result.priority} />
          {result.result.unknowns.length > 0 && <div><h4 className="text-sm font-semibold text-slate-900">待补证事项 <span className="ml-1 text-xs font-normal tabular-nums text-slate-500">{result.result.unknowns.length}</span></h4><ul className="mt-2 list-disc space-y-1 pl-5 text-sm leading-6 text-slate-600">{result.result.unknowns.map((unknown) => <li key={unknown}>{factLabels[unknown as FactKey] ?? unknown}</li>)}</ul></div>}
          {canCreateDraft && draftApi && <button type="button" className={`${buttonClass} w-full`} disabled={action.busy || result.stale} onClick={() => void createDraft()}>将诊断整理为内部审阅草稿</button>}
          {result.private_memory_context && <details className="rounded-xl border border-slate-200 bg-white p-3"><summary className="cursor-pointer text-sm font-semibold text-slate-700">当前授权记忆参考</summary><p className="mt-2 text-xs leading-5 text-slate-500">仅自己可见，经验不会写入共享诊断。{!result.private_memory_context.items?.length && (result.private_memory_context.guidance ?? "没有适用的已审经验。")}{result.private_memory_context.status === "local_only" ? "本次仅查本地。" : result.private_memory_context.status === "provider_checked" ? "已核对外部候选。" : ""}</p>{result.private_memory_context.route==="handover" && <p className="text-xs text-amber-800">停止自动建议，交本项目负责人复核。</p>}
            {!!result.private_memory_context.items?.length && deadline?.scope!==currentScope && <p className="text-xs">请在当前项目重新查验经验。</p>}
            {deadline?.scope===currentScope && result.private_memory_context.items?.map((item, index) => <p key={item.id ?? index} className="mt-2 whitespace-pre-wrap text-sm leading-6 text-slate-600">{item.content}</p>)}</details>}
          {!result.private_memory_context && result.input.memory_mode !== "none" && <p className="text-xs text-slate-500">历史诊断不保留经验正文。请在项目经验中重新查询。</p>}
        </section> : <section className="rounded-xl border border-dashed border-slate-300 bg-slate-50/60 p-5">
          <p className="text-xs font-semibold tracking-wide text-indigo-600">诊断摘要</p><h3 className="mt-2 text-base font-semibold text-slate-900">等待首份已保存诊断</h3><p className="mt-3 text-sm leading-6 text-slate-500">填写业务问题并核对三组条件后保存。这里将展示路线比较、发现问题和待补证事项。</p><div className="mt-4 border-t border-slate-200 pt-4 text-xs leading-5 text-slate-500">条件不确定时可以保留待核；当前没有预设路线、优先级或交付结论。</div>
        </section>}
      </aside>
    </div>
  </Panel>;
}
