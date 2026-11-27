"use client";
import { FormEvent, useEffect, useState } from "react";
import { CommercialApi, CommercialReview, CommercialSpace } from "@/lib/api/commercial";
import { IntelligenceApi, IntelligenceSignal } from "@/lib/api/intelligence";
import { MemoryApi, MemoryCandidate, MemoryConfig, MemoryRecord, MemoryReceipt, RecallResult } from "@/lib/api/commercial-memory";
import { AuthBoundary, useCommercialAction, useIdempotency } from "./use-commercial-action";
import { buttonClass, canReview, Field, fieldClass, Notice, Panel, secondaryClass } from "./ui";
import { SignalChoices } from "./business-panel";
import { SafeSourceLink } from "./intelligence-panel";
import { formatTime } from "./source-panels";

type Props = { api: MemoryApi; intelligenceApi: IntelligenceApi; workspaceApi: CommercialApi; token: string; space: CommercialSpace; onGoReviews: () => void } & AuthBoundary;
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
  const { api, intelligenceApi, workspaceApi, token, space, onExpired, onForbidden } = props;
  const [records, setRecords] = useState<MemoryRecord[]>([]);
  const [config, setConfig] = useState<MemoryConfig | null>(null);
  const [signals, setSignals] = useState<IntelligenceSignal[]>([]);
  const [reviews, setReviews] = useState<Record<string, CommercialReview>>({});
  const [selected, setSelected] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [providers, setProviders] = useState(false);
  const [recall, setRecall] = useState<RecallResult | null>(null);
  const [creating, setCreating] = useState(false);
  const [loaded, setLoaded] = useState(false);
  const [scope, setScope] = useState<MemoryRecord["audience"]>("personal");
  const [teamStatus, setTeamStatus] = useState("approved");
  const [nextOffset,setNextOffset]=useState<number|null>(null);
  const [limit, setLimit] = useState(200);
  const action = useCommercialAction({ onExpired, onForbidden });
  const { perform } = action;
  useEffect(() => { void perform(() => Promise.all([api.list(token, space.space_id), api.configuration(token, space.space_id), intelligenceApi.signals(token, space.space_id), workspaceApi.reviews(token, space.space_id), workspaceApi.drafts(token, space.space_id)])).then((result) => { if (result) { const [items, settings, sources, reviewItems, drafts] = result.value; setRecords(items.items); setLimit(items.limit); setNextOffset(items.next_offset??null); setConfig(settings); setSignals(sources); const map: Record<string, CommercialReview> = {}; for (const review of reviewItems) { const draft = drafts.find((draft) => draft.id === review.draft_id); if (draft && typeof draft.content.memory_id === "string") map[draft.content.memory_id] = review; } setReviews(map); setLoaded(true); } }); }, [api, intelligenceApi, workspaceApi, token, space.space_id, perform]);
  async function refresh() { const result = await perform(() => Promise.all([api.list(token, space.space_id), api.configuration(token, space.space_id), workspaceApi.reviews(token, space.space_id), workspaceApi.drafts(token, space.space_id), intelligenceApi.signals(token, space.space_id)])); if (result) { setRecords(result.value[0].items); setLimit(result.value[0].limit); setNextOffset(result.value[0].next_offset??null); setConfig(result.value[1]); if (!result.value[1].configured_providers.length) setProviders(false); setSignals(result.value[4]); setLoaded(true); const map: Record<string, CommercialReview> = {}; for (const review of result.value[2]) { const draft = result.value[3].find((item) => item.id === review.draft_id); if (draft && typeof draft.content.memory_id === "string") map[draft.content.memory_id] = review; } setReviews(map); setRecall(null); } }
  async function recallNow(event: FormEvent) { event.preventDefault(); const result = await perform(() => api.recall(token, space.space_id, { query: query.trim(), limit: 8, use_providers: providers && Boolean(config?.configured_providers.length) })); if (result) setRecall(result.value); }
  function saved(record: MemoryRecord) { setRecords((old) => [record, ...old.filter((item) => item.id !== record.id)]); setSelected(record.id); setScope(record.audience); if (record.audience === "project") setTeamStatus(record.status); setCreating(false); }
  const personal = records.filter((item) => item.audience === "personal");
  const team = records.filter((item) => item.audience === "project");
  const visible = scope === "personal" ? personal : team.filter((item) => item.status === teamStatus);
  const record = visible.find((item) => item.id === selected);
  function changeScope(next: MemoryRecord["audience"]) { setScope(next); setSelected(null); setCreating(false); }
  return <div className="space-y-5">
    <header className="flex flex-wrap items-start justify-between gap-3"><div><h2 className="text-xl font-semibold tracking-tight text-slate-900">上下文与已审阅经验</h2><p className="mt-1.5 max-w-2xl text-sm leading-6 text-slate-500">把个人工作约束与可复用的团队经验分开。经验用于辅助判断，不能替代客户事实或资格证明。</p></div><button className={secondaryClass} disabled={action.busy} onClick={() => void refresh()}>刷新经验与审阅状态</button></header>
    <Notice error={action.error} message={action.message} />
    {nextOffset!==null&&<button disabled={action.busy} className={secondaryClass} onClick={async()=>{const res=await perform(()=>api.list(token,space.space_id,nextOffset));if(res){setRecords(prev=>[...new Map([...prev,...res.value.items].map(r=>[r.id,r])).values()]);setNextOffset(res.value.next_offset??null);}}}>读取更多经验</button>}
    <section aria-label="当前记忆运行配置" className="rounded-xl border border-slate-200 bg-white p-4">
      <div className="flex flex-wrap items-center gap-2"><span className={`h-2 w-2 rounded-full ${config ? "bg-indigo-500" : "bg-slate-300"}`} aria-hidden="true" /><p className="text-sm font-semibold text-slate-800">{config ? config.configured_providers.length ? "本地基线 · 可选外部增强" : "本地经验基线" : action.error ? "当前配置未能读取" : "正在读取当前配置"}</p>{config && <span className="rounded-md bg-slate-100 px-2 py-1 text-[11px] text-slate-600">{config.external_calls_default ? "运行时标记默认外部调用；本页仍需逐次确认" : "外部查询默认关闭"}</span>}</div>
      {config && <p className="mt-2 text-xs leading-6 text-slate-500">外部提供者：{config.configured_providers.length ? `${config.configured_providers.join("、")} 已配置，连接与可召回性未在此验证` : "未配置（使用本地基线）"}。{config.local_source_guard_configured ? "已配置来源权限检查。" : "来源权限检查未配置；请先由管理员核实。"}</p>}
    </section>
    <section className="rounded-xl border border-slate-200 bg-white p-5" aria-label="查找当前可用经验"><form className="space-y-3" onSubmit={recallNow}><div className="grid items-end gap-3 md:grid-cols-[minmax(0,1fr)_auto]"><Field label="需要什么上下文或经验"><input required maxLength={2000} className={fieldClass} placeholder="例如：首次客户访谈需要补齐哪些条件？" value={query} onChange={(e) => setQuery(e.target.value)} /></Field><button className={buttonClass} disabled={action.busy}>检索当前有权使用的经验</button></div><div className="flex flex-wrap items-center justify-between gap-3"><p className="text-xs leading-5 text-slate-500">检索覆盖你有权使用的个人与团队经验。</p><label className="flex items-start gap-2 text-xs leading-5 text-slate-600"><input type="checkbox" className="mt-1 accent-indigo-600" checked={providers} disabled={!config?.configured_providers.length} onChange={(e) => setProviders(e.target.checked)} />本次允许调用已配置提供者辅助排序（仍检查组织授权）</label></div></form>
      {recall && <div className="mt-5 space-y-3 border-t border-slate-100 pt-4"><h3 className="text-sm font-semibold text-slate-800">已审阅经验 · 不属于权威事实证据</h3>{!recall.items.length && <p className="rounded-lg bg-slate-50 p-4 text-sm leading-6 text-slate-500">没有返回当前有权使用的经验；不表示业务问题不存在。</p>}{recall.items.map((item) => <blockquote key={item.id} className="rounded-lg border border-indigo-100 bg-indigo-50/40 p-4"><p className="mb-2 text-[11px] font-medium text-indigo-700">{item.audience === "personal" ? "我的上下文" : "团队经验"}</p><p className="whitespace-pre-wrap text-sm leading-6 text-slate-700">{item.content}</p><span className="mt-2 block text-xs text-slate-500">{item.retrieval_mode === "local_lexical" ? "本地词项匹配" : "提供者排序"} · 匹配分不是事实置信度</span></blockquote>)}<details className="text-xs text-slate-500"><summary className="cursor-pointer py-2">本次检索状态</summary><p className="mt-1 leading-5">提供者回执：{Object.entries(recall.provider_status).map(([key, value]) => `${key}: ${value}`).join("；") || "未调用提供者"}</p></details></div>}
    </section>
    <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200"><nav aria-label="经验使用范围" className="flex gap-1">{([["personal", "我的上下文"], ["project", "团队已审阅经验"]] as const).map(([key, label]) => <button key={key} aria-pressed={scope === key} className={`min-h-11 border-b-2 px-3 pb-3 pt-2 text-sm font-medium transition-colors focus-visible:outline-2 focus-visible:outline-indigo-600 ${scope === key ? "border-indigo-600 text-indigo-700" : "border-transparent text-slate-500 hover:text-slate-900"}`} onClick={() => changeScope(key)}>{label}</button>)}</nav>{canReview(space.role) && <button className={`${secondaryClass} mb-2`} onClick={() => { setCreating(true); setSelected(null); }}>整理经验候选</button>}</div>
    <div className="grid items-start gap-4 xl:grid-cols-[minmax(280px,0.8fr)_minmax(0,1.25fr)]">
      <section aria-label="当前范围经验记录" className="min-w-0 overflow-hidden rounded-xl border border-slate-200 bg-white">
        <div className="space-y-3 border-b border-slate-100 p-4"><div className="flex items-center justify-between gap-2"><h3 className="text-sm font-semibold text-slate-800">{scope === "personal" ? "我的上下文" : teamStatus === "approved" ? "已批准团队经验" : teamStatus === "candidate" ? "团队经验候选" : "已撤销团队经验"}</h3><span className="text-xs text-slate-500">{loaded ? `${visible.length} 条` : "载入中"}</span></div><p className="text-xs leading-5 text-slate-500">{scope === "personal" ? "仅当前账号有权读取的个人记录，不会复制为团队正文。" : "只展示当前可读的空间记录，使用时仍需有效审阅与来源权限。"}</p>{scope === "project" && <div role="group" aria-label="团队经验状态" className="flex flex-wrap gap-1.5">{[["approved", "已批准"], ["candidate", "待审阅候选"], ["revoked", "已撤销"]].map(([key, label]) => <button key={key} aria-pressed={teamStatus === key} className={`min-h-9 rounded-lg px-2.5 text-xs font-medium focus-visible:outline-2 focus-visible:outline-indigo-600 ${teamStatus === key ? "bg-indigo-50 text-indigo-800" : "text-slate-500 hover:bg-slate-100"}`} onClick={() => { setTeamStatus(key); setSelected(null); setCreating(false); }}>{label}</button>)}</div>}</div>
        {!loaded && !action.error && <p role="status" className="p-5 text-sm text-slate-500">正在读取当前可见记录…</p>}
        {loaded && !visible.length && <div className="space-y-2 p-5"><p className="text-sm font-medium text-slate-700">{!records.length ? "暂无当前可读经验记录。" : scope === "personal" ? "当前返回范围内没有个人上下文。" : teamStatus === "approved" ? "当前返回范围内没有已批准的团队经验。" : "当前状态下暂无可读记录。"}</p><p className="text-xs leading-6 text-slate-500">可以先整理有来源的经验候选，完成审阅后再复用。</p></div>}
        {scope === "project" && teamStatus === "revoked" && canReview(space.role) &&
          <RevokedMemOSReceipts key={token + space.space_id} {...props}/>}
        <ul className="max-h-80 divide-y divide-slate-100 overflow-y-auto xl:max-h-[600px]">{visible.map((item) => <li key={item.id}><button aria-pressed={record?.id === item.id} className={`w-full space-y-2 p-4 text-left transition-colors focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-indigo-600 ${record?.id === item.id ? "bg-indigo-50/60" : "hover:bg-slate-50"}`} onClick={() => { setSelected(item.id); setCreating(false); }}><span className="flex flex-wrap items-center justify-between gap-2 text-[11px]"><span className={`rounded-md px-2 py-1 ${item.status === "approved" ? "bg-indigo-50 text-indigo-700" : item.status === "revoked" ? "bg-slate-100 text-slate-500" : "bg-amber-50 text-amber-800"}`}>{statusLabels[item.status] ?? item.status}</span><span className="text-slate-400">第 {item.revision} 版</span></span><span className="line-clamp-3 block text-sm font-medium leading-6 text-slate-800">{item.content.slice(0, 180)}</span><span className="block text-xs text-slate-500">{item.source_refs.length} 条来源依据 · {item.expires_at ? `失效 ${formatTime(item.expires_at)}` : "未设置失效时间"}</span></button></li>)}</ul>
        <p className="border-t border-slate-100 px-4 py-3 text-[11px] leading-5 text-slate-400">范围统计仅针对本次返回的可见记录，最多 {limit} 条；不代表团队全部记忆。</p>
      </section>
      {creating ? <MemoryCreator {...props} signals={signals} initialAudience={scope} onSaved={saved} /> : record ? <MemoryDetail key={`${record.id}:${record.status}:${record.revision}`} {...props} record={record} signals={signals} review={reviews[record.id]} config={config} onSaved={saved} onRefresh={refresh} onReview={(review) => setReviews((old) => ({ ...old, [record.id]: review }))} /> : <section className="flex min-h-64 items-center justify-center rounded-xl border border-dashed border-slate-200 bg-white/60 p-8 text-center"><div><p className="text-sm font-medium text-slate-700">选一条经验，先看适用依据</p><p className="mt-2 max-w-xs text-sm leading-6 text-slate-500">正文、原文修订和有效审阅放在一起核对。选中记录后再查看存放方式与授权详情。</p></div></section>}
    </div>
  </div>;
}
function MemoryCreator({ api, token, space, signals, initialAudience, onSaved, onExpired, onForbidden }: Props & { signals: IntelligenceSignal[]; initialAudience: MemoryCandidate["audience"]; onSaved: (record: MemoryRecord) => void }) {
  const [content, setContent] = useState(""); const [audience, setAudience] = useState<MemoryCandidate["audience"]>(initialAudience); const [destination, setDestination] = useState<MemoryCandidate["destination"]>("local"); const [kind, setKind] = useState<MemoryCandidate["kind"]>("lesson"); const [selected, setSelected] = useState<string[]>([]); const [expiry, setExpiry] = useState(""); const action = useCommercialAction({ onExpired, onForbidden }); const keyFor = useIdempotency();
  async function create(event: FormEvent) { event.preventDefault(); const value = { content, audience, destination, kind, source_refs: signals.filter((signal) => selected.includes(signal.id)).map((signal) => ({ resource_type: "evidence" as const, resource_id: signal.revision_id, revision: signal.version, content_digest: signal.content_sha256 })), ...(expiry ? { expires_at: new Date(expiry).toISOString() } : {}) }; const result = await action.perform(() => api.create(token, space.space_id, { ...value, idempotency_key: keyFor(value) })); if (result) onSaved(result.value); }
  return <Panel title="整理经验候选" description="只选当前有权使用的来源；暂存候选不批准、不外传。来源修订或撤权后，派生经验会重新检查资格。"><Notice error={action.error} /><form className="space-y-4" onSubmit={create}><Field label="经验内容"><textarea required maxLength={8000} rows={5} className={fieldClass} value={content} onChange={(e) => setContent(e.target.value)} /></Field><div className="grid gap-3 md:grid-cols-3"><Field label="经验范围"><select className={fieldClass} value={audience} onChange={(e) => { setAudience(e.target.value as MemoryCandidate["audience"]); setDestination("local"); }}><option value="personal">个人上下文</option><option value="project">项目/空间经验</option></select></Field><Field label="候选类型"><select className={fieldClass} value={kind} onChange={(e) => setKind(e.target.value as MemoryCandidate["kind"])}><option value="lesson">项目经验</option><option value="procedure">处理流程</option><option value="working_context">工作上下文</option><option value="preference">明确偏好</option></select></Field><Field label="计划存放方式"><select className={fieldClass} value={destination} onChange={(e) => setDestination(e.target.value as MemoryCandidate["destination"])}><option value="local">仅本地</option>{audience === "personal" ? <option value="memmy">可选 Memmy（另需授权与显式发布）</option> : <option value="memos">可选 MemOS（另需授权与显式发布）</option>}</select></Field></div><SignalChoices signals={signals} value={selected} onChange={setSelected} label="经验所依据的当前来源" /><Field label="失效时间（可选，按本机时区）"><input type="datetime-local" className={fieldClass} value={expiry} onChange={(e) => setExpiry(e.target.value)} /></Field><button className={buttonClass} disabled={action.busy || !selected.length}>保存为经验候选</button></form></Panel>;
}
function MemoryDetail({ api, token, space, record, signals, review, config, onSaved, onRefresh, onReview, onGoReviews, onExpired, onForbidden }: Props & { record: MemoryRecord; signals: IntelligenceSignal[]; review?: CommercialReview; config: MemoryConfig | null; onSaved: (record: MemoryRecord) => void; onRefresh: () => Promise<void>; onReview: (review: CommercialReview) => void }) {
  const [receipt, setReceipt] = useState<MemoryReceipt | null>(null); const [confirmed, setConfirmed] = useState(false); const [reason, setReason] = useState(""); const action = useCommercialAction({ onExpired, onForbidden }); const { perform } = action;
  useEffect(() => { if (canReview(space.role)) void perform(() => api.receipt(token, space.space_id, record.id)).then((result) => { if (result) setReceipt(result.value); }); }, [api, token, space.space_id, space.role, record.id, perform]);
  async function requestReview() { const result = await perform(() => api.requestReview(token, space.space_id, record.id)); if (result) { onReview(result.value); action.setMessage("已发起版本绑定审阅；请到草稿与审阅核对并处理，再返回刷新状态。"); } }
  async function approve() { if (!review?.effective) return; const result = await perform(() => api.approve(token, space.space_id, record.id, { review_id: review.id, expected_digest: record.content_digest, expected_revision: record.revision })); if (result) onSaved(result.value); }
  async function publish() { if (!confirmed) return; const result = await perform(() => api.publish(token, space.space_id, record.id)); if (result) { setReceipt(result.value); setConfirmed(false); } }
  async function revoke() { const result = await perform(() => api.revoke(token, space.space_id, record.id, reason.trim())); if (result) await onRefresh(); }
  async function removeRemote() { const result = await perform(() => api.deleteProjection(token, space.space_id, record.id)); if (result) setReceipt(result.value); }
  const uncertain = receipt && ["unknown", "dispatching", "delete_unknown", "deleting"].includes(displayReceiptStatus(receipt));
  return <Panel title="经验记录与授权状态" description="本地批准、外部写入、提供者处理、可召回和远端删除是不同状态。"><Notice error={action.error} message={action.message} /><p className="whitespace-pre-wrap text-sm">{record.content}</p><ul className="mt-3 space-y-2">{record.source_refs.map((ref) => { const signal = signals.find((item) => item.revision_id === ref.resource_id); return <li key={ref.resource_id} className="text-sm">{signal ? <SafeSourceLink url={signal.url} label={`${signal.title} · 第 ${ref.revision} 版`} /> : "来源当前不可见或需要刷新"}</li>; })}</ul><p className="mt-3 text-xs text-slate-500">请先核对本页经验正文及来源。共享审阅队列只展示版本清单，不包含个人正文；接受审阅不自动触发外部发布。</p><p className="mt-3 text-xs text-slate-500">{record.audience === "personal" ? "个人范围" : "项目/空间范围"} · {record.destination === "local" ? "仅本地存放" : `计划提供者：${record.destination}`} · {statusLabels[record.status] ?? record.status} · 第 {record.revision} 版 · 失效时间：{formatTime(record.expires_at)}</p><p className="mt-2 text-sm">审阅：{review ? review.effective ? "当前版本与用途已接受" : review.status === "stale" ? "已失效，需重新审阅" : "待处理/尚未有效接受" : "尚无审阅"}</p>
    <div className="mt-4 flex flex-wrap gap-2">{canReview(space.role) && record.status === "candidate" && <button className={secondaryClass} disabled={action.busy} onClick={() => void requestReview()}>发起经验审阅</button>}{review && <button className={secondaryClass} onClick={onGoReviews}>前往草稿与审阅</button>}{canReview(space.role) && record.status === "candidate" && <button className={buttonClass} disabled={action.busy || !review?.effective} onClick={() => void approve()}>依据有效审阅批准本地经验</button>}</div>
    {receipt && <div className="mt-4 rounded-lg bg-slate-50 p-3 text-sm"><p>外部回执：{statusLabels[displayReceiptStatus(receipt)] ?? displayReceiptStatus(receipt)}</p><p className="mt-1 text-xs text-slate-500">可召回性尚未验证；写入回执不是已可召回。远端对象数：{receipt.remote_id_count}</p>{receipt.last_error_code && <p className="mt-2 text-amber-800">回执原因：{receipt.last_error_code}</p>}{uncertain && <p className="mt-2 text-rose-700">结果不明确，已禁止直接重试。请由管理员完成服务端核验与对账。</p>}</div>}
    {canReview(space.role) && record.destination !== "local" && record.status === "approved" && <div className="mt-4 space-y-3"><label className="flex items-start gap-2 text-sm"><input type="checkbox" checked={confirmed} onChange={(e) => setConfirmed(e.target.checked)} />明确请求把本条已批准内容发布到 {record.destination}；服务端仍检查组织策略、绑定和处理授权。</label><button className={secondaryClass} disabled={action.busy || !confirmed || !config?.configured_providers.includes(record.destination) || !receipt || !["not_published", "pending"].includes(receipt.status)} onClick={() => void publish()}>发布这条已批准经验</button></div>}
    {canReview(space.role) && record.status !== "revoked" && <div className="mt-5 space-y-3 border-t border-slate-200 pt-4"><Field label="撤销经验的理由"><textarea maxLength={200} rows={2} className={fieldClass} value={reason} onChange={(e) => setReason(e.target.value)} /></Field><button className={secondaryClass} disabled={action.busy || !reason.trim()} onClick={() => void revoke()}>撤销本地使用资格</button><p className="text-xs text-slate-500">本地撤销立即停止召回，远端删除需单独回执。</p></div>}
    {canReview(space.role) && record.status === "revoked" && receipt?.status === "delete_pending" && <button className={`${secondaryClass} mt-4`} disabled={action.busy} onClick={() => void removeRemote()}>执行已撤销内容的远端删除</button>}
  </Panel>;
}
