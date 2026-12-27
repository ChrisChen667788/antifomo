"use client";
import asset from "./asset-workspace.module.css";
import { CommercialIcon } from "./icons";
import { FormEvent, useCallback, useEffect, useRef, useState } from "react";
import { CommercialApi, CommercialReview, CommercialSpace } from "@/lib/api/commercial";
import { IntelligenceApi, IntelligenceSignal } from "@/lib/api/intelligence";
import { MemoryApi, MemoryCandidate, MemoryConfig, MemoryRecord, MemoryReceipt, RecallResult, MethodChoice } from "@/lib/api/commercial-memory";
import { AuthBoundary, useCommercialAction, useIdempotency } from "./use-commercial-action";
import { buttonClass, canReview, Field, fieldClass, Notice, Panel, secondaryClass } from "./ui";
import { SignalChoices } from "./business-panel";
import { displayClock, SkillGuidance } from "./skill-guidance";
import { MethodCopies } from "./method-copies";
import { SkillActivity } from "./skill-activity";
import { SafeSourceLink } from "./source-link";
import { MethodTools, MatchReview } from "./r18-memory";
import { MethodFollowup, RoleTransfer } from "./r19-memory";
import { MemorySources } from "./memory-sources";
import { formatTime } from "./source-panels";

type Props = { primarySignalId?: string; api: MemoryApi; intelligenceApi: IntelligenceApi; workspaceApi: CommercialApi; token: string; space: CommercialSpace; onGoReviews: () => void } & AuthBoundary;
const statusLabels: Record<string, string> = { candidate: "待审阅候选", approved: "本地已批准", revoked: "已撤销", not_published: "尚未投影到外部", pending: "待处理", dispatching: "处理中", unknown: "结果未知，需对账", written: "已取得写入回执", stored_processing_required: "已存入，仍需提供者处理", delete_pending: "等待远端删除", deleting: "删除处理中", delete_unknown: "删除结果未知，需对账", deleted: "远端已确认删除", cancelled: "已取消" };
function displayReceiptStatus(receipt: MemoryReceipt) {
  // Older servers returned "deleted" for a single upstream acknowledgement.
  return receipt.provider === "memos" && receipt.status === "deleted" && !receipt.cross_store_absence_verified
    ? "delete_unknown" : receipt.status;
}

function RevokedMemOSReceipts(props: Props) {
  const { api, token, space } = props;
  const action = useCommercialAction(props);
  const { perform } = action;
  const [offset, setOffset] = useState(0);
  const [page, setPage] = useState<{items: MemoryReceipt[]; next_offset: number | null} | null>(null);
  const [proofs, setProofs] = useState<Record<string, string>>({});
  useEffect(() => {
    let active = true;
    void perform(() => api.revokedProjections(token, space.space_id, offset)).then(result => {
      if (active && result) setPage(result.value);
    });
    return () => { active = false; };
  }, [api, token, space.space_id, offset, perform]);
  async function apply(id: string, remove: boolean) {
    const result = await perform(() => remove ? api.deleteProjection(token, space.space_id, id)
      : api.reconcileAbsent(token, space.space_id, id, proofs[id].trim()));
    if (result) setPage(old => old && ({...old, items: old.items.map(r => r.memory_id === id ? result.value : r)}));
  }
  return <section className="space-y-3 p-4" aria-label="已撤权项目投影">
    <h4 className="font-semibold">已撤权的 MemOS 投影</h4>
    <Notice error={action.error} />
    {page && !page.items.length && <p>当前范围没有已撤权的外部投影。</p>}
    {page?.items.map(receipt => {
      const id = receipt.memory_id;
      if (!id) return null;
      const state = displayReceiptStatus(receipt);
      return <article key={id} className="space-y-2 border-t pt-2">
        <p className="break-all">记录 {id} · {statusLabels[state] ?? state}</p>
        {state === "delete_pending" && <button className={secondaryClass} disabled={action.busy}
          onClick={() => void apply(id, true)}>按原对象编号请求远端删除</button>}
        {(["deleting", "delete_unknown", "unknown", "dispatching"].includes(state)) && <>
          <p>本地已撤权。图存储和向量存储须分别核查。核验前保持待对账。</p>
          {(space.role === "owner" || space.role === "editor") && <>
            <Field label="已获授权的跨存储核查凭证编号"><input className={fieldClass} value={proofs[id] ?? ""}
              maxLength={120} onChange={e => setProofs({...proofs, [id]: e.target.value})}/></Field>
            <button className={secondaryClass} disabled={action.busy || !proofs[id]?.trim()}
              onClick={() => void apply(id, false)}>按凭证核对清除结果</button>
          </>}
        </>}
      </article>;
    })}
    {offset > 0 && <button className={secondaryClass} onClick={() => setOffset(Math.max(0, offset - 50))}>上一页回执</button>}
    {page?.next_offset != null && <button className={secondaryClass} onClick={() => setOffset(page.next_offset!)}>下一页回执</button>}
  </section>;
}

export function MemoryPanel(props: Props) {
  const { space, primarySignalId, token, api } = props;
  return <MemorySession {...props} key={JSON.stringify([token, space.space_id, space.role, api.projectId, primarySignalId])} />;
}

function MemorySession(props: Props) {
  const { api, intelligenceApi, workspaceApi, token, space, onExpired, onForbidden, primarySignalId } = props;
  const [records, setRecords] = useState<MemoryRecord[]>([]);
  const [config, setConfig] = useState<MemoryConfig | null>(null);
  const [signals, setSignals] = useState<IntelligenceSignal[]>([]);
  const [reviews, setReviews] = useState<Record<string, CommercialReview>>({});
  const [selected, setSelected] = useState<Pick<MemoryRecord, "id" | "revision" | "content_digest"> | null>(null);
  const [query, setQuery] = useState("");
  const queryRef = useRef<HTMLInputElement>(null);
  const results = useRef<HTMLDivElement>(null);
  const detail = useRef<HTMLDivElement>(null);
  const list = useRef<HTMLElement>(null);
  function focusSection(node: HTMLElement | null) {
    node?.focus({preventScroll:true});
    node?.scrollIntoView?.({block:"start"});
  }
  function focusDetail() {
    requestAnimationFrame(()=>focusSection(detail.current));
  }
  const [task, setTask] = useState("");
  const [stage, setStage] = useState("");
  const [searchState, setSearchState] = useState<"idle" | "loading" | "failed">("idle");
  const [providers, setProviders] = useState(false);
  const [recall, setRecall] = useState<RecallResult | null>(null);
  const [creating, setCreating] = useState(false);
  const [loaded, setLoaded] = useState(false);
  const [scope, setScope] = useState<MemoryRecord["audience"]>(primarySignalId ? "project" : "personal");
  const [teamStatus, setTeamStatus] = useState("approved");
  const [nextOffset,setNextOffset]=useState<number|null>(null);
  const [limit, setLimit] = useState(200);
  const action = useCommercialAction({ onExpired, onForbidden });
  const { perform } = action;
  const epoch = useRef(0);
  const [masked, setMasked] = useState(false);
  const [until, setUntil] = useState<number | null>(null);
  const refreshButton = useRef<HTMLButtonElement>(null);
  const mask = useCallback(() => {
    ++epoch.current;
    setUntil(null);
    setRecords([]); setSignals([]); setReviews({}); setRecall(null);
    setNextOffset(null); setProviders(false); setLoaded(false); setMasked(true); setSearchState("idle");
  }, []);
  const permit = useCallback((remaining: number, replace = false) => {
    if (remaining <= 0 || !navigator.onLine || document.hidden) return false;
    const deadline = performance.now() + remaining;
    setUntil(old => replace || old === null ? deadline : Math.min(old, deadline));
    return true;
  }, []);
  const refresh = useCallback(async () => {
    if (!navigator.onLine || document.hidden) { mask(); return; }
    const request = ++epoch.current;
    const elapsed = displayClock();
    const result = await perform(() => Promise.all([
      api.list(token, space.space_id), api.configuration(token, space.space_id),
      primarySignalId
        ? intelligenceApi.signal(token, primarySignalId).then(signal =>
          signal.space_id === space.space_id && signal.id === primarySignalId ? [signal] : [])
        : intelligenceApi.signals(token, space.space_id),
      workspaceApi.reviews(token, space.space_id), workspaceApi.drafts(token, space.space_id),
    ]));
    if (request !== epoch.current) return;
    setRecall(null);
    setSearchState("idle");
    setProviders(false);
    if (!result) {
      mask(); setConfig(null);
      return;
    }
    const [items, settings, sources, reviewItems, drafts] = result.value;
    if (!permit(elapsed(items.items, !!api.requireLease), true)) { mask(); return; }
    setMasked(false);
    setRecords(items.items);
    setLimit(items.limit);
    setNextOffset(items.next_offset ?? null);
    setConfig(settings);
    setSignals(sources);
    const map: Record<string, CommercialReview> = {};
    const draftById = new Map(drafts.map(draft => [draft.id, draft]));
    for (const review of reviewItems) {
      const draft = draftById.get(review.draft_id);
      if (draft && draft.content.type === "approved_experience_manifest_v1" &&
          review.purpose === "experience_promotion" && draft.content_digest === review.content_digest &&
          typeof draft.content.memory_id === "string") map[draft.content.memory_id] = review;
    }
    setReviews(map); setLoaded(true);
  }, [api, intelligenceApi, workspaceApi, token, space.space_id, primarySignalId, perform, mask, permit]);

  useEffect(() => {
    if (until === null) return;
    const timer = window.setTimeout(() => {
      mask();
      if (!document.hidden && navigator.onLine) void refresh();
    }, Math.max(0, until - performance.now()));
    return () => window.clearTimeout(timer);
  }, [until, mask, refresh]);
  useEffect(() => {
    function revalidate() {
      if (document.hidden || !navigator.onLine) mask();
      else void refresh();
    }
    let active = true;
    queueMicrotask(() => { if (active) revalidate(); });
    document.addEventListener("visibilitychange", revalidate);
    window.addEventListener("focus", revalidate);
    window.addEventListener("online", revalidate);
    window.addEventListener("offline", mask);
    window.addEventListener("pagehide", mask);
    window.addEventListener("pageshow", revalidate);
    return () => {
      active = false;
      document.removeEventListener("visibilitychange", revalidate);
      window.removeEventListener("focus", revalidate);
      window.removeEventListener("online", revalidate);
      window.removeEventListener("offline", mask);
      window.removeEventListener("pagehide", mask);
      window.removeEventListener("pageshow", revalidate);
    };
  }, [refresh, mask]);

  async function more() {
    if (nextOffset === null) return;
    const request = epoch.current, elapsed = displayClock();
    const result = await perform(() => api.list(token, space.space_id, nextOffset));
    if (!result || request !== epoch.current || !permit(elapsed(result.value.items, !!api.requireLease))) return;
    setRecords(prev => [...new Map([...prev, ...result.value.items].map(r => [r.id, r])).values()]);
    setNextOffset(result.value.next_offset ?? null);
  }
  async function recallNow(event?: FormEvent, followup?: "supplement" | "submission" | "acceptance" | "task" | "hybrid", methodChoice?: MethodChoice) {
    event?.preventDefault();
    if (!query.trim() || action.busy) return;
    const request = epoch.current;
    const elapsed = displayClock();
    const requested = [stage, query.trim()].filter(Boolean).join(" ");
    if (requested.length > 2000) {
      action.setError("问题加阶段提示超过 2000 字，请精简后再提交。");
      return;
    }
    const useProviders = !followup && providers && Boolean(config?.configured_providers.length);
    setProviders(false);
    setRecall(null);
    setSearchState("loading");
    const result = await perform(() => api.recall(token, space.space_id, {
      ...(task.trim() ? {task_ref:task.trim()} : {}),
      ...(methodChoice ? {method_choice:methodChoice} : {}),
      ...(followup==="task" || followup==="hybrid" ? {method_mode:followup} :
        followup==="supplement" ? {supplement_local:true} : followup ? {clarify_answer:followup} : {}),
      query: requested, limit: 8, use_providers: useProviders,
    }));
    if (result && request === epoch.current && permit(elapsed(result.value.items, !!api.requireLease))) {
      setRecall(result.value);
      requestAnimationFrame(()=>{
        if(request===epoch.current && results.current && results.current.getBoundingClientRect().top>window.innerHeight * 0.65)
          focusSection(results.current);
      });
      setSearchState("idle");
    } else if (request === epoch.current) setSearchState("failed");
  }
  function saved(record: MemoryRecord, remaining: number) {
    if (!permit(remaining)) { void refresh(); return; }
    ++epoch.current;
    setSelected({ id: record.id, revision: record.revision, content_digest: record.content_digest });
    setScope(record.audience);
    if (record.audience === "project") setTeamStatus(record.status);
    setCreating(false);
    // Late write receipts only select the identifier. Read the body again under live ACLs.
    if (api.requireLease) { void refresh(); return; }
    setRecords((old) => [record, ...old.filter((item) => item.id !== record.id)]);
  }
  const personal = records.filter((item) => item.audience === "personal");
  const team = records.filter((item) => item.audience === "project");
  const visible = scope === "personal" ? personal : team.filter((item) => item.status === teamStatus);
  const record = visible.find((item) => item.id === selected?.id &&
    item.revision === selected.revision && item.content_digest === selected.content_digest);
  const unavailable = loaded && selected !== null && !record && !creating;
  useEffect(() => {
    if (unavailable) refreshButton.current?.focus({preventScroll: true});
  }, [unavailable]);
  function changeScope(next: MemoryRecord["audience"]) { setScope(next); setSelected(null); setCreating(false); }
  return <div className={asset.memory}>
    <header className={asset.toolbar}><div><h2 className={asset.caption}><CommercialIcon name="memory" size={18} />上下文与已审阅经验</h2><p className="mt-1.5 max-w-2xl text-sm leading-6 text-slate-500">个人记录与团队经验分开管理。经验不能替代客户事实或资格证明。</p></div><button className={secondaryClass} disabled={action.busy} ref={refreshButton} onClick={() => void refresh()}>刷新经验与审阅状态</button></header>
    <Notice error={action.error} message={action.message} />
    {masked && <p role="status" className="text-sm text-amber-800">已隐藏过期内容，重新核对权限后才能查看。</p>}
    {unavailable && <p role="status" className="text-sm text-amber-800">原经验已不可用，请重新核对依据。</p>}
    <section className={asset.lookup} aria-label="查找当前可用经验"><form className="space-y-3" onSubmit={recallNow}><div className="grid items-end gap-3 md:grid-cols-[minmax(0,1fr)_auto]"><Field label="需要什么上下文或经验"><input required maxLength={2000} className={fieldClass} ref={queryRef} placeholder="例如：首次客户访谈需要补齐哪些条件？" value={query} disabled={action.busy} onChange={(e) => { setQuery(e.target.value); setRecall(null); setSearchState("idle"); }} /></Field><button className={buttonClass} disabled={action.busy}><CommercialIcon name="search" size={16} />检索当前有权使用的经验</button></div><div className="flex flex-wrap items-center justify-between gap-3"><p className="text-xs leading-5 text-slate-500">默认只查本地已审经验。{config && !config.configured_providers.length ? "当前未配置外部提供者。" : "外部辅助仅对本次提问有效。"}</p><label className="flex items-start gap-2 text-xs leading-5 text-slate-600"><input type="checkbox" className="mt-1 accent-indigo-600" checked={providers} disabled={action.busy || !config?.configured_providers.length} onChange={(e) => setProviders(e.target.checked)} />本次允许调用已配置提供者辅助排序（仍检查组织授权）</label></div></form>
      <div className="mt-3 flex flex-wrap items-center gap-3 text-xs text-slate-600">
        {api.projectId && canReview(space.role) && <label>关联办理编号
          <input className="ml-2 rounded border p-1.5" value={task} maxLength={120} disabled={action.busy}
            placeholder="可选，只填任务编号" onChange={e=>{setTask(e.target.value);setRecall(null);}}/></label>}
        <label>检索阶段提示 <select className="rounded border p-1.5" disabled={action.busy} value={stage}
          onChange={e=>{setStage(e.target.value);setRecall(null);setSearchState("idle");}}>
          <option value="">不限阶段</option>
          {["首访","投标","验证","交付","服务"].map(x=><option key={x}>{x}</option>)}
        </select></label>
        <span role="status">{api.projectId ? "本项目" : "当前空间"} · {searchState === "loading" ? "正在核实来源与授权" :
          searchState === "failed" ? "未能完成检索，已保留问题。请缩小范围后重试。" :
          recall ? `已返回 ${recall.items.length} 条，最多 8 条` : "可指定阶段缩小问题范围"}</span>
      </div>
      <MethodTools
        busy={action.busy}
        project={Boolean(api.projectId)}
        query={query}
        recall={recall}
        run={(mode) => void recallNow(undefined, mode)}
        fill={(prompt) => {
          setQuery(prompt);
          setStage("");
          setRecall(null);
          setProviders(false);
          setSearchState("idle");
          queryRef.current?.focus();
        }}
      />
      {recall && <div ref={results} tabIndex={-1} className={"mt-5 space-y-3 border-t border-slate-100 pt-4 "+asset.anchor}>
        <div className={asset.toolbar}>
          <h3 className="text-sm font-semibold text-slate-800">已审阅经验 · 不属于权威事实证据</h3>
          <button type="button" className={asset.back} onClick={()=>focusSection(queryRef.current)}>修改问题</button>
        </div>
        {!recall.items.length && <p className="rounded-lg bg-slate-50 p-4 text-sm leading-6 text-slate-500">
          {recall.guidance || "没有返回当前有权使用的经验。请补充具体任务和项目阶段，或打开当前项目的业务原件。"}
        </p>}
        <MethodFollowup busy={action.busy} result={recall}
          choose={(choice) => void recallNow(undefined, "task", choice)}
          reset={() => {
            setRecall(null);
            setProviders(false);
            setSearchState("idle");
            queryRef.current?.focus();
          }} />
        {recall.source_guide && <section aria-label="原件核对指引"
          className="rounded-lg border border-slate-200 px-4 py-3 text-sm leading-6 text-slate-700">
          <h4 className="font-medium text-slate-900">{recall.source_guide.title}</h4>
          <p className="my-1">{recall.source_guide.question}</p>
          <dl className="grid gap-x-3 gap-y-1 sm:grid-cols-[auto_minmax(0,1fr)]">
            <dt className="font-medium">去哪查</dt><dd>{recall.source_guide.source}</dd>
            <dt className="font-medium">何时暂停</dt><dd>{recall.source_guide.stop}</dd>
          </dl>
          {!recall.items.length && <div className="mt-3 flex flex-wrap items-center gap-2">
            <button type="button" disabled={action.busy} className={secondaryClass} onClick={() => {
              if (!recall.source_guide) return;
              setQuery(recall.source_guide.prompt);
              setRecall(null);
              setSearchState("idle");
              setProviders(false);
              queryRef.current?.focus();
            }}>改问核对方法</button>
            <span className="text-xs text-slate-500">只填写问题，由你确认后再查。</span>
          </div>}
        </section>}
        {recall.clarify_key==="object" && <div className="flex flex-wrap gap-2">
          <button className={secondaryClass} disabled={action.busy} onClick={()=>recallNow(undefined,"submission")}>交投标文件</button>
          <button className={secondaryClass} disabled={action.busy} onClick={()=>recallNow(undefined,"acceptance")}>请客户验收</button>
        </div>}
        {api.projectId && (!recall.method_mode || recall.method_mode==="baseline") && !recall.items.length && !recall.clarify_key && recall.route!=="handover" && recall.route!=="outside" &&
          recall.choice!=="source_required" && !recall.semantic_status &&
          <button className={secondaryClass} disabled={action.busy} onClick={()=>recallNow(undefined,"supplement")}>在本项目补查相似做法</button>}
        {recall.semantic_status && recall.semantic_status!=="matched" && <p role="status" className="text-sm">
          {recall.semantic_status==="timeout"?"本地补查超时。":recall.semantic_status==="not_installed"?"未启用本地向量模型。":"未取得可核实的相似做法。"}仍可查本单原件或交由负责人复核。
        </p>}
        {!recall.items.length && primarySignalId && signals.filter(s=>s.id===primarySignalId).map(s=>
          <SafeSourceLink key={s.id} url={s.url} label="打开本项目主公告"/>)}
        {recall.items.map(item => <blockquote key={item.id} className="rounded-lg border border-indigo-100 bg-indigo-50/40 p-4">
          <p className="mb-2 text-[11px] font-medium text-indigo-700">{item.audience === "personal" ? "我的上下文" : "团队经验"}</p>
          <RoleTransfer item={item} />
          <MatchReview item={item} />
          <SkillGuidance fields={item.skill_fields} kind={item.kind} content={item.content} />
          <MemorySources markers={item.method_evidence?.markers} lookupId={item.audience==="project" && item.skill_fields ? recall.lookup_id : undefined} memoryId={item.id} refs={item.source_refs} signals={signals} token={token} spaceId={space.space_id}
            onExpired={onExpired} onForbidden={onForbidden} />
          <span className="mt-2 block text-xs text-slate-500">
            {item.method_evidence ? "本地任务匹配 · 已重新核验权限" : recall.route==="local_bge" ? "本项目相似做法 · 已重新核验权限" : item.retrieval_mode === "provider_ranked" ? "外部候选参与匹配" : "本地匹配"} · 先核对当前原件，再决定是否采用
          </span>
        </blockquote>)}
        <details className="text-xs text-slate-500"><summary className="cursor-pointer py-2">本次检索状态</summary>
          <p className="mt-1 leading-5">提供者回执 · {Object.entries(recall.provider_status).map(([key, value]) => {
            const status: Record<string,string> = {
              unavailable_local_fallback: "增强未完成，已回本地",
              external_query_not_authorized: "许可不足，已回本地",
              ranked_registered_ids_only: "仅按已登记编号辅助排序",
            };
            return `${key} · ${status[value] ?? "状态待核"}（${value}）`;
          }).join("；") || "未调用提供者"}</p>
        </details>
      </div>}
    </section>
    <section aria-label="当前记忆运行配置" className={asset.runtime}>
      <div className="flex flex-wrap items-center gap-2"><span className={`h-2 w-2 rounded-full ${config ? "bg-indigo-500" : "bg-slate-300"}`} aria-hidden="true" /><p className="text-sm font-semibold text-slate-800">{config ? config.configured_providers.length ? "本地基线 · 可选外部增强" : "本地经验基线" : action.error ? "当前配置未能读取" : "正在读取当前配置"}</p>{config && <span className="rounded-md bg-slate-100 px-2 py-1 text-[11px] text-slate-600">{config.external_calls_default ? "运行时标记默认外部调用；本页仍需逐次确认" : "外部查询默认关闭"}</span>}</div>
      {config && <p className="mt-2 text-xs leading-6 text-slate-500">外部提供者：{config.configured_providers.length ? `${config.configured_providers.join("、")} 已配置，连接与可召回性未在此验证` : "未配置（使用本地基线）"}。{config.local_source_guard_configured ? "已配置来源权限检查。" : "来源权限检查未配置；请先由管理员核实。"}</p>}
    </section>
    {api.uses && canReview(space.role) && !masked && <SkillActivity token={token} api={api} space={space}
      record={record} onExpired={onExpired} onForbidden={onForbidden} />}
    {nextOffset !== null && <button disabled={action.busy} className={secondaryClass} onClick={() => void more()}>读取更多经验</button>}
    <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200"><nav aria-label="经验使用范围" className="flex gap-1">{([["personal", "我的上下文"], ["project", "团队已审阅经验"]] as const).map(([key, label]) => <button key={key} aria-pressed={scope === key} className={`min-h-11 border-b-2 px-3 pb-3 pt-2 text-sm font-medium transition-colors focus-visible:outline-2 focus-visible:outline-indigo-600 ${scope === key ? "border-indigo-600 text-indigo-700" : "border-transparent text-slate-500 hover:text-slate-900"}`} onClick={() => changeScope(key)}>{label}</button>)}</nav>{canReview(space.role) && <button className={`${secondaryClass} mb-2`} onClick={() => { setCreating(true); setSelected(null);focusDetail(); }}>整理经验候选</button>}</div>
    <div className="grid items-start gap-4 xl:grid-cols-[minmax(280px,0.8fr)_minmax(0,1.25fr)]">
      <section ref={list} tabIndex={-1} aria-label="当前范围经验记录" className="min-w-0 overflow-hidden rounded-xl border border-slate-200 bg-white">
        <div className="space-y-3 border-b border-slate-100 p-4"><div className="flex items-center justify-between gap-2"><h3 className="text-sm font-semibold text-slate-800">{scope === "personal" ? "我的上下文" : teamStatus === "approved" ? "已批准团队经验" : teamStatus === "candidate" ? "团队经验候选" : "已撤销团队经验"}</h3><span className="text-xs text-slate-500">{loaded ? `${visible.length} 条` : "载入中"}</span></div><p className="text-xs leading-5 text-slate-500">{scope === "personal" ? "仅当前账号有权读取的个人记录，不会复制为团队正文。" : "只展示当前可读的空间记录，使用时仍需有效审阅与来源权限。"}</p>{scope === "project" && <div role="group" aria-label="团队经验状态" className="flex flex-wrap gap-1.5">{[["approved", "已批准"], ["candidate", "待审阅候选"], ["revoked", "已撤销"]].map(([key, label]) => <button key={key} aria-pressed={teamStatus === key} className={`min-h-9 rounded-lg px-2.5 text-xs font-medium focus-visible:outline-2 focus-visible:outline-indigo-600 ${teamStatus === key ? "bg-indigo-50 text-indigo-800" : "text-slate-500 hover:bg-slate-100"}`} onClick={() => { setTeamStatus(key); setSelected(null); setCreating(false); }}>{label}</button>)}</div>}</div>
        {!loaded && !masked && !action.error && <p role="status" className="p-5 text-sm text-slate-500">正在读取当前可见记录…</p>}
        {loaded && !visible.length && <div className="space-y-2 p-5"><p className="text-sm font-medium text-slate-700">{!records.length ? "暂无当前可读经验记录。" : scope === "personal" ? "当前返回范围内没有个人上下文。" : teamStatus === "approved" ? "当前返回范围内没有已批准的团队经验。" : "当前状态下暂无可读记录。"}</p><p className="text-xs leading-6 text-slate-500">可以先整理有来源的经验候选，完成审阅后再复用。</p></div>}
        {scope === "project" && teamStatus === "revoked" && canReview(space.role) &&
          <RevokedMemOSReceipts key={token + space.space_id} {...props}/>}
        <ul className="max-h-80 divide-y divide-slate-100 overflow-y-auto xl:max-h-[600px]">{visible.map((item) => <li key={item.id}><button aria-pressed={record?.id === item.id} className={`w-full space-y-2 p-4 text-left transition-colors focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-indigo-600 ${record?.id === item.id ? "bg-indigo-50/60" : "hover:bg-slate-50"}`} onClick={() => { setSelected({ id: item.id, revision: item.revision, content_digest: item.content_digest }); setCreating(false); focusDetail(); }}><span className="flex flex-wrap items-center justify-between gap-2 text-[11px]"><span className={`rounded-md px-2 py-1 ${item.status === "approved" ? "bg-indigo-50 text-indigo-700" : item.status === "revoked" ? "bg-slate-100 text-slate-500" : "bg-amber-50 text-amber-800"}`}>{statusLabels[item.status] ?? item.status}</span><span className="text-slate-400">第 {item.revision} 版</span></span><span className="line-clamp-3 block text-sm font-medium leading-6 text-slate-800">{item.content.slice(0, 180)}</span><span className="block text-xs text-slate-500">{item.source_refs.length} 条来源依据 · {item.expires_at ? `失效 ${formatTime(item.expires_at)}` : "未设置失效时间"}</span></button></li>)}</ul>
        <p className="border-t border-slate-100 px-4 py-3 text-[11px] leading-5 text-slate-400">范围统计仅针对本次返回的可见记录，最多 {limit} 条；不代表团队全部记忆。</p>
      </section>
      <div ref={detail} tabIndex={-1} className={asset.anchor} data-empty={!creating && !record}>
        {(creating || record) && <button type="button" className={asset.back} onClick={()=>focusSection(list.current?.querySelector<HTMLButtonElement>("li button[aria-pressed=true]") ?? list.current)}>↑ 返回经验列表</button>}
      {creating ? <MemoryCreator {...props} signals={signals} initialAudience={scope} onSaved={saved} /> : record ? <MemoryDetail key={`${record.id}:${record.status}:${record.revision}`} {...props} record={record} signals={signals} review={reviews[record.id]} config={config} onSaved={saved} onRefresh={refresh} onReview={(review) => setReviews((old) => ({ ...old, [record.id]: review }))} /> : <section className="flex min-h-64 items-center justify-center rounded-xl border border-dashed border-slate-200 bg-white/60 p-8 text-center"><div><p className="text-sm font-medium text-slate-700">选一条经验，先看适用依据</p><p className="mt-2 max-w-xs text-sm leading-6 text-slate-500">正文、原文修订和有效审阅放在一起核对。选中记录后再查看存放方式与授权详情。</p></div></section>}
      </div>
    </div>
    {!api.projectId && !masked && <MethodCopies {...props} signals={signals} key={space.space_id} />}
  </div>;
}
function MemoryCreator({
  api, token, space, signals, initialAudience, onSaved, onExpired, onForbidden, primarySignalId,
}: Props & { signals: IntelligenceSignal[]; initialAudience: MemoryCandidate["audience"]; onSaved: (record: MemoryRecord, remaining: number) => void }) {
  const [content, setContent] = useState("");
  const [audience, setAudience] = useState<MemoryCandidate["audience"]>(initialAudience);
  const [destination, setDestination] = useState<MemoryCandidate["destination"]>("local");
  const [kind, setKind] = useState<MemoryCandidate["kind"] | "role_skill">("lesson");
  const [role, setRole] = useState("销售");
  const [applies, setApplies] = useState("");
  const [exception, setException] = useState("");
  const [coach, setCoach] = useState({ question: "", counterexample: "", alternative: "", verify: "" });
  const prompts = {question: "先问一句", counterexample: "不适用反例", alternative: "替代动作", verify: "复核问题"};
  const coaching = Object.keys(prompts) as (keyof typeof prompts)[];
  const [deliverable, setDeliverable] = useState("");
  const [selectedRevisions, setSelectedRevisions] = useState<string[]>([]);
  const selected = signals.filter(signal => selectedRevisions.includes(signal.revision_id)).map(signal => signal.id);
  const [expiry, setExpiry] = useState("");
  const action = useCommercialAction({ onExpired, onForbidden });
  const keyFor = useIdempotency();
  const skill = kind === "role_skill";
  const body = skill ? [
    `适用岗位：${role}`, `适用情形：${applies.trim()}`, `停止或转人工的条件：${exception.trim()}`,
    `办理步骤：\n${content.trim()}`, `交给下一岗的产物：${deliverable.trim()}`,
    ...coaching.filter(k => coach[k].trim()).map(k => `${prompts[k]}：${coach[k].trim()}`),
  ].join("\n") : content;
  const incomplete = !content.trim() || (skill && (!applies.trim() || !exception.trim() || !deliverable.trim()));

  async function create(event: FormEvent) {
    event.preventDefault();
    if (incomplete || body.length > 8000 || !selected.length) return;
    const value: Omit<MemoryCandidate, "idempotency_key"> = {
      content: body, audience, destination, kind: kind === "role_skill" ? "procedure" : kind,
      source_refs: signals.filter(signal => selected.includes(signal.id)).map(signal => ({
        resource_type: "evidence", resource_id: signal.revision_id, revision: signal.version, content_digest: signal.content_sha256,
      })),
      ...(expiry ? { expires_at: new Date(expiry).toISOString() } : {}),
    };
    const elapsed = displayClock();
    const result = await action.perform(() => api.create(token, space.space_id, { ...value, idempotency_key: keyFor(value) }));
    if (result) onSaved(result.value, elapsed([result.value], !!api.requireLease));
  }
  return <Panel title="整理经验候选" description="选择可复核的来源。保存后可提交审阅，再决定是否发布到已配置的记忆服务。">
    <Notice error={action.error} />
    <form className="space-y-4" onSubmit={create}>
      <Field label="候选类型"><select className={fieldClass} value={kind} onChange={e => setKind(e.target.value as typeof kind)}>
        <option value="lesson">项目经验</option><option value="procedure">处理流程</option>
        <option value="role_skill">岗位技能卡</option><option value="working_context">工作上下文</option><option value="preference">明确偏好</option>
      </select></Field>
      {skill && <>
        <Field label="适用岗位"><select className={fieldClass} value={role} onChange={e => setRole(e.target.value)}>
          {["销售", "售前", "交付", "服务", "跨岗"].map(label => <option key={label}>{label}</option>)}
        </select></Field>
        <Field label="适用情形"><input required className={fieldClass} value={applies} onChange={e => setApplies(e.target.value)} /></Field>
        <Field label="停止或转人工的条件"><input required className={fieldClass} value={exception} onChange={e => setException(e.target.value)} /></Field>
      </>}
      <Field label={skill ? "办理步骤（可粘贴已获准的 SKILL.md 节选）" : "经验内容"}>
        <textarea required maxLength={8000} rows={5} className={fieldClass} value={content} onChange={e => setContent(e.target.value)} />
      </Field>
      {skill && <Field label="交给下一岗的产物"><input required className={fieldClass} value={deliverable} onChange={e => setDeliverable(e.target.value)} /></Field>}
      {skill && <details className="rounded-lg border p-3">
        <summary className="cursor-pointer text-sm font-medium">补充给新人的判断提示（可选）</summary>
        <div className="mt-3 grid gap-3 sm:grid-cols-2">{coaching.map(k =>
          <Field label={prompts[k]} key={k}><input className={fieldClass} maxLength={400} value={coach[k]}
            onChange={e => setCoach({ ...coach, [k]: e.target.value })} /></Field>)}</div>
      </details>}
      {body.length > 8000 && <p role="alert">整份经验超过 8,000 字符，请缩短正文或适用条件。</p>}
      <div className="grid gap-3 md:grid-cols-2">
        <Field label="经验范围"><select className={fieldClass} value={audience} onChange={e => { setAudience(e.target.value as MemoryCandidate["audience"]); setDestination("local"); }}>
          <option value="personal">个人上下文</option><option value="project">项目/空间经验</option>
        </select></Field>
        <Field label="计划存放方式"><select className={fieldClass} value={destination} onChange={e => setDestination(e.target.value as MemoryCandidate["destination"])}>
          <option value="local">仅本地</option>{audience === "personal"
            ? <option value="memmy">可选 Memmy（另需授权与显式发布）</option>
            : <option value="memos">可选 MemOS（另需授权与显式发布）</option>}
        </select></Field>
      </div>
      {primarySignalId && <p className="text-xs text-slate-500">仅可引用本项目主公告的当前版本。原文发生修订后，请重新核对并勾选。</p>}
      <SignalChoices signals={signals} value={selected}
        onChange={ids => setSelectedRevisions(signals.filter(signal => ids.includes(signal.id)).map(signal => signal.revision_id))}
        label="经验所依据的当前来源" />
      <Field label="失效时间（可选，按本机时区）"><input type="datetime-local" className={fieldClass} value={expiry} onChange={e => setExpiry(e.target.value)} /></Field>
      <button className={buttonClass} disabled={action.busy || incomplete || body.length > 8000 || !selected.length}>保存为经验候选</button>
    </form>
  </Panel>;
}
function MemoryDetail({ api, token, space, record, signals, review, config, onSaved, onRefresh, onReview, onGoReviews, onExpired, onForbidden }: Props & { record: MemoryRecord; signals: IntelligenceSignal[]; review?: CommercialReview; config: MemoryConfig | null; onSaved: (record: MemoryRecord, remaining: number) => void; onRefresh: () => Promise<void>; onReview: (review: CommercialReview) => void }) {
  const [receipt, setReceipt] = useState<MemoryReceipt | null>(null); const [confirmed, setConfirmed] = useState(false); const [reason, setReason] = useState(""); const action = useCommercialAction({ onExpired, onForbidden }); const { perform } = action;
  useEffect(() => { if (canReview(space.role)) void perform(() => api.receipt(token, space.space_id, record.id)).then((result) => { if (result) setReceipt(result.value); }); }, [api, token, space.space_id, space.role, record.id, perform]);
  async function requestReview() { const result = await perform(() => api.requestReview(token, space.space_id, record.id)); if (result) { onReview(result.value); action.setMessage("已发起版本绑定审阅；请到草稿与审阅核对并处理，再返回刷新状态。"); } }
  async function approve() { if (!review?.effective) return; const elapsed = displayClock(); const result = await perform(() => api.approve(token, space.space_id, record.id, { review_id: review.id, expected_digest: record.content_digest, expected_revision: record.revision })); if (result) onSaved(result.value, elapsed([result.value], !!api.requireLease)); }
  async function publish() { if (!confirmed) return; const result = await perform(() => api.publish(token, space.space_id, record.id)); if (result) { setReceipt(result.value); setConfirmed(false); } }
  async function revoke() { const result = await perform(() => api.revoke(token, space.space_id, record.id, reason.trim())); if (result) await onRefresh(); }
  async function removeRemote() { const result = await perform(() => api.deleteProjection(token, space.space_id, record.id)); if (result) setReceipt(result.value); }
  const uncertain = receipt && ["unknown", "dispatching", "delete_unknown", "deleting"].includes(displayReceiptStatus(receipt));
  return <Panel title="经验记录与授权状态" description="本地批准、外部写入、提供者处理、可召回和远端删除是不同状态。"><Notice error={action.error} message={action.message} /><SkillGuidance fields={record.skill_fields} kind={record.kind} content={record.content} /><MemorySources memoryId={record.id} refs={record.source_refs} signals={signals} token={token} spaceId={space.space_id}
      onExpired={onExpired} onForbidden={onForbidden} />
    <p className="mt-3 text-xs text-slate-500">审阅人展开后，系统会按其当前权限读取同版正文和出处。个人正文仅本人可见，接受审阅不会自动发布到外部。</p><p className="mt-3 text-xs text-slate-500">{record.audience === "personal" ? "个人范围" : "项目/空间范围"} · {record.destination === "local" ? "仅本地存放" : `计划提供者：${record.destination}`} · {statusLabels[record.status] ?? record.status} · 第 {record.revision} 版 · 失效时间：{formatTime(record.expires_at)}</p><p className="mt-2 text-sm">审阅：{review ? review.effective ? "当前版本与用途已接受" : review.status === "stale" ? "已失效，需重新审阅" : "待处理/尚未有效接受" : "尚无审阅"}</p>
    {record.review_hold && <p role="alert">请退回重写。办理步骤与禁止事项冲突，不能批准或用于客户答复。</p>}
    <div className="mt-4 flex flex-wrap gap-2">{canReview(space.role) && !record.review_hold && record.status === "candidate" && <button className={secondaryClass} disabled={action.busy} onClick={() => void requestReview()}>发起经验审阅</button>}{review && <button className={secondaryClass} onClick={onGoReviews}>前往草稿与审阅</button>}{canReview(space.role) && record.status === "candidate" && <button className={buttonClass} disabled={action.busy || !!record.review_hold || !review?.effective} onClick={() => void approve()}>依据有效审阅批准本地经验</button>}</div>
    {receipt && <div className="mt-4 rounded-lg bg-slate-50 p-3 text-sm"><p>外部回执：{statusLabels[displayReceiptStatus(receipt)] ?? displayReceiptStatus(receipt)}</p><p className="mt-1 text-xs text-slate-500">可召回性尚未验证；写入回执不是已可召回。远端对象数：{receipt.remote_id_count}</p>{receipt.last_error_code && <p className="mt-2 text-amber-800">回执原因：{receipt.last_error_code}</p>}{uncertain && <p className="mt-2 text-rose-700">结果不明确，已禁止直接重试。请由管理员完成服务端核验与对账。</p>}</div>}
    {canReview(space.role) && record.destination !== "local" && record.status === "approved" && <div className="mt-4 space-y-3"><label className="flex items-start gap-2 text-sm"><input type="checkbox" checked={confirmed} onChange={(e) => setConfirmed(e.target.checked)} />明确请求把本条已批准内容发布到 {record.destination}；服务端仍检查组织策略、绑定和处理授权。</label><button className={secondaryClass} disabled={action.busy || !confirmed || !config?.configured_providers.includes(record.destination) || !receipt || !["not_published", "pending"].includes(receipt.status)} onClick={() => void publish()}>发布这条已批准经验</button></div>}
    {canReview(space.role) && record.status !== "revoked" && <div className="mt-5 space-y-3 border-t border-slate-200 pt-4"><Field label="撤销经验的理由"><textarea maxLength={200} rows={2} className={fieldClass} value={reason} onChange={(e) => setReason(e.target.value)} /></Field><button className={secondaryClass} disabled={action.busy || !reason.trim()} onClick={() => void revoke()}>撤销本地使用资格</button><p className="text-xs text-slate-500">本地撤销立即停止召回，远端删除需单独回执。</p></div>}
    {canReview(space.role) && record.status === "revoked" && receipt?.status === "delete_pending" && <button className={`${secondaryClass} mt-4`} disabled={action.busy} onClick={() => void removeRemote()}>执行已撤销内容的远端删除</button>}
  </Panel>;
}
