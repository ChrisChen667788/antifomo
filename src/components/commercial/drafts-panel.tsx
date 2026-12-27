"use client";
import asset from "./asset-workspace.module.css";
import { CommercialIcon } from "./icons";
import { FormEvent, useCallback, useEffect, useRef, useState } from "react";
import { CommercialApi, CommercialDraft, CommercialReview, CommercialSpace, ReviewDecisionInput, ReviewPurpose } from "@/lib/api/commercial";
import type { ExperienceReview } from "@/lib/api/commercial-memory";
import { displayClock } from "./skill-guidance";
import { MemorySources } from "./memory-sources";
import { AuthBoundary, useCommercialAction, useIdempotency } from "./use-commercial-action";
import { useWorkspaceNavigation, useWorkspaceUnsaved } from "./workspace-navigation";
import { buttonClass, canEdit, canReview, Field, fieldClass, Notice, Panel, secondaryClass } from "./ui";

const purposes: Record<ReviewPurpose, string> = { internal: "内部使用", customer_facing: "对客材料审阅", experience_promotion: "经验入库审阅" };
const kinds: Record<string, string> = { discovery_brief: "需求发现提纲", strategy: "策略草稿", capability: "能力说明", experience: "项目经验", report: "研究报告" };
const decisions: Record<string, string> = { pending: "待审阅", approved: "已接受", changes_requested: "需修改", rejected: "已拒绝" };
const text = (value: unknown) => typeof value === "string" ? value : Array.isArray(value) ? value.filter((item) => typeof item === "string").join("\n") : "";
const sections = [["business_question", "决策问题"], ["facts", "事实与出处"], ["hypotheses", "待验证假设"], ["unknowns", "待补资料与反例"], ["next_action", "建议下一步"]] as const;

const isManifest = (draft: CommercialDraft) =>
  draft.kind === "experience" && draft.content.type === "approved_experience_manifest_v1";

function matchesExperience(data: ExperienceReview, review: CommercialReview, draft: CommercialDraft) {
  const record = data.record;
  return data.review_id === review.id && data.draft_digest === review.content_digest &&
    review.purpose === "experience_promotion" && record.space_id === draft.space_id &&
    record.id === draft.content.memory_id && record.content_digest === draft.content.memory_digest &&
    record.revision === draft.content.memory_revision && record.audience === draft.content.audience &&
    record.destination === draft.content.destination && record.status !== "revoked" && !!record.content.trim() &&
    (!record.expires_at || Date.parse(record.expires_at) > Date.now()) &&
    record.source_refs.length > 0 && record.source_refs.length === data.sources.length &&
    record.source_refs.every((ref, index) => {
      const source = data.sources[index];
      return source.resource_id === ref.resource_id && source.revision === ref.revision &&
        source.content_digest === ref.content_digest && !!source.title.trim() && !!source.url.trim();
    });
}

export function DraftsPanel({ api, token, space, onExpired, onForbidden }: { api: CommercialApi; token: string; space: CommercialSpace } & AuthBoundary) {
  const [drafts, setDrafts] = useState<CommercialDraft[]>([]);
  const [reviews, setReviews] = useState<CommercialReview[]>([]);
  const [filter, setFilter] = useState("");
  const [selected, setSelected] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);
  const [loaded, setLoaded] = useState(false);
  const action = useCommercialAction({ onExpired, onForbidden });
  const { perform } = action;
  const refresh = useCallback(async () => {
    const result = await perform(() => Promise.all([api.drafts(token, space.space_id), api.reviews(token, space.space_id)]));
    if (result) { setDrafts(result.value[0]); setReviews(result.value[1]); setLoaded(true); }
  }, [api, token, space.space_id, perform]);
  useEffect(() => {
    void perform(() => Promise.all([api.drafts(token, space.space_id), api.reviews(token, space.space_id)])).then((result) => {
      if (result) { setDrafts(result.value[0]); setReviews(result.value[1]); setLoaded(true); }
    });
  }, [api, token, space.space_id, perform]);
  const current = drafts.find((item) => item.id === selected);
  function replaceDraft(draft: CommercialDraft) { setDrafts((old) => [draft, ...old.filter((item) => item.id !== draft.id)]); setSelected(draft.id); setCreating(false); }
  function replaceReview(review: CommercialReview) { setReviews((old) => [review, ...old.filter((item) => item.id !== review.id)]); }
  const needle = filter.trim().toLowerCase();
  const visible = drafts.filter(item => [item.title, kinds[item.kind] ?? item.kind].some(value => value.toLowerCase().includes(needle)));
  const pending = reviews.filter(review => review.status === "open");
  const queue = useRef<HTMLDivElement>(null);
  const files = useRef<HTMLElement>(null);
  const editor = useRef<HTMLDivElement>(null);
  const navigation = useWorkspaceNavigation();
  function jump(target: HTMLElement | null | undefined) {
    target?.focus({preventScroll:true});
    target?.scrollIntoView?.({block:"start"});
  }
  function openDraft(id:string|null) {
    if ((creating || current) && selected !== id && !navigation.canLeave()) return;
    setCreating(!id);
    setSelected(id);
    requestAnimationFrame(()=>jump(editor.current));
  }
  function returnToList() {
    jump(files.current?.querySelector<HTMLButtonElement>("li button[aria-pressed=true]") ?? files.current);
  }
  return <div className={asset.drafts}>
    <section ref={files} tabIndex={-1} aria-label="草稿列表" className={asset.draftSection}>
      <div className={asset.toolbar}>
        <h2 className={asset.caption}>
          <CommercialIcon name="review" size={18} />草稿列表
          {loaded && <span>{drafts.length} 份</span>}
        </h2>
        <div className="flex flex-wrap gap-2">
          <button className={secondaryClass} disabled={action.busy} onClick={() => void refresh()}>刷新草稿与审阅</button>
          {canEdit(space.role) && <button className={buttonClass} onClick={() => openDraft(null)}>新建草稿</button>}
        </div>
      </div>
      <p className={asset.count}>分别记录事实、假设和待补材料。审阅仅对指定版本和用途生效，不会自动发送材料或授权外部操作。</p>
      <Notice error={action.error} message={action.message} />
      {loaded && !drafts.length && <p className={asset.empty}>这个空间还没有草稿。可先整理一个业务问题和待验证事项。</p>}
      {loaded && (drafts.length > 1 || filter || reviews.length > 0) && (
        <div className={asset.toolbar}>
          {(drafts.length>1 || filter) && <div className={asset.search}>
            <CommercialIcon name="search" size={17} />
            <input className={fieldClass} type="search" aria-label="筛选已载入的草稿" placeholder="按标题或类型筛选草稿"
              value={filter} onChange={event => setFilter(event.target.value)} />
          </div>}
          {needle && <button className={secondaryClass} onClick={() => setFilter("")}>清除筛选</button>}
          {reviews.length > 0 && <button className={secondaryClass} onClick={() => jump(queue.current)}>前往审阅队列</button>}
        </div>
      )}
      {needle && <p role="status" className={asset.count}>{visible.length ? "匹配 " + visible.length + " 份草稿" : "没有匹配的草稿。"} · 审阅队列不受筛选影响</p>}
      <ul className={asset.files}>{visible.map((draft) => <li key={draft.id}>
        <button type="button" aria-pressed={selected === draft.id} onClick={() => openDraft(draft.id)}>
          <span>{draft.title}</span>
          <span>{kinds[draft.kind] ?? draft.kind} · 第 {draft.revision} 版 · 草稿</span>
          <CommercialIcon name="chevron" size={16}/>
        </button>
      </li>)}</ul>
    </section>
    {(creating || current) && <div className={asset.anchor} tabIndex={-1} ref={editor}>
      <button type="button" className={asset.back} onClick={returnToList}>↑ 返回草稿列表</button>
    {creating && <DraftEditor key="new" api={api} token={token} space={space} onExpired={onExpired} onForbidden={onForbidden} onSaved={replaceDraft} onReview={replaceReview} onReload={refresh} />}
    {current && !creating && isManifest(current) && <Panel title={current.title}>
      <p className="text-sm">此条经验绑定原始版本。请到审阅队列按本人权限核对正文及出处。</p>
      <a className="text-sm text-indigo-700 underline" href={`#experience-${current.id}`}>定位经验审阅</a>
    </Panel>}
    {current && !creating && !isManifest(current) && <DraftEditor key={`${current.id}:${current.revision}`} draft={current} api={api} token={token} space={space} onExpired={onExpired} onForbidden={onForbidden} onSaved={(value) => { replaceDraft(value); setReviews((old) => old.map((review) => review.draft_id === value.id && review.draft_revision !== value.revision ? { ...review, status: "stale", effective: false } : review)); }} onReview={replaceReview} onReload={refresh} />}
    </div>}
    <div ref={queue} tabIndex={-1} className={asset.queue}>
      <div className={asset.toolbar}>
        <h2 className={asset.caption}><CommercialIcon name="quality" size={18} />审阅队列</h2>
        <button type="button" className={asset.back} onClick={returnToList}>↑ 草稿列表</button>
        {pending.length>0 && <button type="button" className={asset.back} onClick={()=>jump(queue.current?.querySelector<HTMLElement>("article[data-pending=true]"))}>定位首条待审阅</button>}
        {loaded && <span className={asset.reviewCounts}>未关闭 {pending.length} · 全部 {reviews.length}</span>}
      </div>
      <p className={asset.count}>版本发生变化时，旧审阅会失效。请先阅读对应版本，再填写接受、退回或拒绝的理由。</p>
      {loaded && !reviews.length && <p className="text-sm text-slate-500">暂无审阅请求。</p>}
      <div className="space-y-4">{reviews.map((review) => <ReviewCard key={JSON.stringify([token, space.space_id, space.role, review.id, review.status, review.content_digest])} review={review} draft={drafts.find((draft) => draft.id === review.draft_id)} api={api} token={token} space={space} onExpired={onExpired} onForbidden={onForbidden} onDecided={replaceReview} />)}</div>
    </div>
  </div>;
}

function DraftEditor({ api, token, space, draft, onSaved, onReview, onReload, onExpired, onForbidden }: { api: CommercialApi; token: string; space: CommercialSpace; draft?: CommercialDraft; onSaved: (value: CommercialDraft) => void; onReview: (value: CommercialReview) => void; onReload: () => Promise<void> } & AuthBoundary) {
  const [title, setTitle] = useState(draft?.title ?? "");
  const [kind, setKind] = useState(draft?.kind ?? "discovery_brief");
  const [content, setContent] = useState<Record<string, unknown>>(draft?.content ?? {});
  const [purpose, setPurpose] = useState<ReviewPurpose>("internal");
  const [comment, setComment] = useState("");
  const action = useCommercialAction({ onExpired, onForbidden });
  const keyFor = useIdempotency();
  const dirty = JSON.stringify(content) !== JSON.stringify(draft?.content ?? {});
  useWorkspaceUnsaved(canEdit(space.role) && (dirty || (!draft && !!title.trim())));
  async function save(event: FormEvent) {
    event.preventDefault();
    const value = { space_id: space.space_id, title: title.trim(), kind, content };
    const result = await action.perform(() => draft ? api.updateDraft(token, draft.id, { expected_revision: draft.revision, content }) : api.createDraft(token, { ...value, idempotency_key: keyFor(value) }));
    if (result) onSaved(result.value);
  }
  async function submitReview() {
    if (!draft || dirty) return;
    const result = await action.perform(() => api.requestReview(token, { draft_id: draft.id, expected_revision: draft.revision, purpose, comment }));
    if (result) { onReview(result.value); action.setMessage("已提交当前版本的审阅请求。"); }
  }
  return <Panel title={draft ? `${draft.title} · 第 ${draft.revision} 版` : "新建业务草稿"} description="这是人工整理草稿，不会自动核实输入事实；出处与证据仍需核对。">
    <Notice error={action.error} message={action.message} />
    <p className="mb-2 text-sm text-slate-500">未保存的输入仅留在当前页面。切换设备或离开页面前，请先保存当前修订。</p>
    {action.error && <button className={secondaryClass} onClick={() => void onReload()}>重新载入草稿（替换本地输入）</button>}
    <form onSubmit={save} className="space-y-4">
      <fieldset disabled={action.busy || !canEdit(space.role)} className="space-y-4">
        {!draft && <div className="grid gap-3 md:grid-cols-2"><Field label="草稿标题"><input required maxLength={240} className={fieldClass} value={title} onChange={(e) => setTitle(e.target.value)} /></Field><Field label="草稿类型"><select className={fieldClass} value={kind} onChange={(e) => setKind(e.target.value)}>{Object.entries(kinds).map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select></Field></div>}
        {sections.map(([key, label]) => <Field key={key} label={label}><textarea className={fieldClass} rows={key === "facts" ? 4 : 2} value={text(content[key])} onChange={(e) => setContent({ ...content, [key]: e.target.value })} /></Field>)}
        {canEdit(space.role) && <button type="submit" className={buttonClass} disabled={draft ? !dirty : !title.trim()}>{draft ? "保存新版本" : "保存草稿"}</button>}
      </fieldset>
    </form>
    {draft && canEdit(space.role) && <div className="mt-5 space-y-3 border-t border-slate-200 pt-4"><h3 className="font-medium">请求审阅</h3>{dirty && <p className="text-sm text-amber-700">请先保存新版本，再提交审阅。</p>}<Field label="审阅用途"><select className={fieldClass} value={purpose} onChange={(e) => setPurpose(e.target.value as ReviewPurpose)}>{Object.entries(purposes).map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select></Field><Field label="审阅说明"><textarea maxLength={2000} rows={2} className={fieldClass} value={comment} onChange={(e) => setComment(e.target.value)} /></Field><button className={secondaryClass} disabled={action.busy || dirty} onClick={() => void submitReview()}>提交审阅</button></div>}
    <details className="mt-4"><summary className="cursor-pointer text-sm text-slate-500">查看草稿结构</summary><pre className="mt-2 max-h-72 overflow-auto rounded bg-slate-50 p-3 text-xs">{JSON.stringify(content, null, 2)}</pre></details>
  </Panel>;
}

function ReviewCard({ review, draft, api, token, space, onExpired, onForbidden, onDecided }: { review: CommercialReview; draft?: CommercialDraft; api: CommercialApi; token: string; space: CommercialSpace; onDecided: (value: CommercialReview) => void } & AuthBoundary) {
  const [reason, setReason] = useState("");
  const [read, setRead] = useState(false);
  const action = useCommercialAction({ onExpired, onForbidden });
  const current = draft && draft.revision === review.draft_revision && draft.content_digest === review.content_digest;
  const stale = review.status === "stale" || (draft && !current);
  const manifest = !!draft && isManifest(draft);
  const [experience, setExperience] = useState<ExperienceReview | null>(null);
  const detail = useRef<HTMLDetailsElement>(null);
  const requestNumber = useRef(0);
  const expiry = useRef<number | undefined>(undefined);
  useEffect(() => {
    if (!manifest) return;
    function hide() {
      window.clearTimeout(expiry.current);
      ++requestNumber.current;
      setExperience(null);
      if (detail.current) detail.current.open = false;
    }
    function visibility() { if (document.hidden) hide(); }
    document.addEventListener("visibilitychange", visibility);
    window.addEventListener("offline", hide);
    window.addEventListener("pagehide", hide);
    return () => {
      window.clearTimeout(expiry.current);
      document.removeEventListener("visibilitychange", visibility);
      window.removeEventListener("offline", hide);
      window.removeEventListener("pagehide", hide);
    };
  }, [manifest]);
  async function openExperience(open: boolean) {
    const request = ++requestNumber.current;
    const elapsed = displayClock();
    window.clearTimeout(expiry.current);
    setExperience(null);
    if (!open || !draft || !canReview(space.role)) return;
    const result = await action.perform(async () => {
      if (!api.reviewExperience) throw new Error("Experience review unavailable");
      const value = await api.reviewExperience(token, review.id);
      if (!matchesExperience(value, review, draft)) throw new Error("Experience revision unavailable");
      return value;
    });
    if (request !== requestNumber.current || !detail.current?.open || !result) return;
    const remaining = elapsed([result.value.record]);
    if (remaining <= 0 || !navigator.onLine || document.hidden) {
      detail.current.open = false;
      action.setError("审阅内容已过期，请重新打开原件。");
      return;
    }
    setExperience(result.value);
    expiry.current = window.setTimeout(() => {
      ++requestNumber.current;
      setExperience(null);
      if (detail.current) {
        const focus = detail.current.contains(document.activeElement);
        detail.current.open = false;
        if (focus) detail.current.querySelector("summary")?.focus();
      }
      action.setError("为保护原件，已收起内容。请重新打开核对。");
    }, remaining);
  }
  const contentReady = manifest ? !!experience && !!draft && matchesExperience(experience, review, draft) : read;
  const enabled = canReview(space.role) && review.status === "open" && !stale && !!current &&
    contentReady && !!reason.trim() && !action.busy;
  async function decide(decision: ReviewDecisionInput["decision"]) {
    if (!enabled || (manifest && (!detail.current?.open || !experience || !draft ||
        !matchesExperience(experience, review, draft)))) return;
    const result = await action.perform(() => api.decideReview(token, review.id, { expected_revision: review.draft_revision, expected_digest: review.content_digest, decision, reason: reason.trim() }));
    if (result) onDecided(result.value);
    else if (manifest) setExperience(null);
  }
  return <article tabIndex={-1} data-pending={review.status==="open"} id={manifest ? `experience-${review.draft_id}` : undefined} className={asset.review}>
    <div className="flex flex-wrap items-center justify-between gap-2"><h3 className="font-semibold text-slate-900">{review.title}</h3><span className={`rounded-full px-3 py-1 text-xs ${stale ? "bg-amber-100 text-amber-800" : review.effective ? "bg-teal-100 text-teal-800" : "bg-slate-100 text-slate-700"}`}>{stale ? "已失效 · 需要新版本审阅" : review.effective ? "当前版本已接受" : decisions[review.decision] ?? review.status}</span></div>
    <p className="mt-2 text-sm text-slate-600">{purposes[review.purpose]} · 第 {review.draft_revision} 版 · {review.effective && !stale ? "在该用途下有效" : "尚无有效接受结论"}</p>
    {review.reason && <p className="mt-2 whitespace-pre-wrap text-sm">处理理由：{review.reason}</p>}
    {current && manifest && canReview(space.role) && <details className="mt-3" ref={detail}
      onToggle={event => void openExperience(event.currentTarget.open)}>
      <summary className="cursor-pointer text-sm font-medium text-teal-800">阅读待审内容</summary>
      {experience ? <div className="mt-3 grid gap-3 rounded-lg bg-slate-50 p-3 lg:grid-cols-2">
        <div className="min-w-0"><h4 className="text-xs font-semibold text-slate-600">
          {experience.record.audience === "project" ? "团队经验" : "个人经验"} · 第 {experience.record.revision} 版
          {experience.record.destination !== "local" ? " · 可另行申请外部发布" : " · 仅本地"}
        </h4>
        <p className="my-2 whitespace-pre-wrap break-words text-sm leading-6">{experience.record.content}</p>
        </div><div className="min-w-0"><h4 className="text-xs font-semibold text-slate-600">核对引用的原件</h4>
        {experience.can_accept === false && <p role="status">请由另一位有权审阅的同事核对并接受此岗位经验。</p>}
        <MemorySources memoryId={experience.record.id} refs={experience.sources} token={token} spaceId={space.space_id}
          onExpired={onExpired} onForbidden={onForbidden} />
        </div></div> : <p role="status" className="mt-2 text-sm">
        {action.busy ? "正在核对正文、来源和权限…" : "暂时无法核对当前版本。请检查授权，或收起后重新打开。"}
      </p>}
    </details>}
    {current && !manifest && <details className="mt-3" onToggle={(e) => { if (e.currentTarget.open) setRead(true); }}><summary className="cursor-pointer text-sm font-medium text-teal-800">阅读待审内容</summary><dl className="mt-3 space-y-3 rounded-lg bg-slate-50 p-3">{sections.map(([key, label]) => <div key={key}><dt className="text-xs text-slate-500">{label}</dt><dd className="whitespace-pre-wrap text-sm">{text(draft.content[key]) || "未填写"}</dd></div>)}</dl><details className="mt-2"><summary className="cursor-pointer text-xs text-slate-500">完整草稿内容（含附加字段）</summary><pre className="mt-2 max-h-72 overflow-auto rounded bg-slate-50 p-3 text-xs">{JSON.stringify(draft.content, null, 2)}</pre></details></details>}
    {!current && !stale && <p className="mt-2 text-sm text-amber-700">当前列表未包含对应版本，请刷新或打开草稿核对；此处暂不可处理。</p>}
    <p className="mt-3 text-xs text-slate-500">仅记录内容审阅，不授权对外发送、报价、投标或其他外部动作。</p>
    <Notice error={action.error} />
    {canReview(space.role) && review.status === "open" && !stale && <div className="mt-3 space-y-3"><Field label={`审阅理由：${review.title}`}><textarea rows={2} maxLength={2000} className={fieldClass} value={reason} onChange={(e) => setReason(e.target.value)} /></Field><p className="text-xs text-slate-500" aria-live="polite">{!contentReady?"先展开阅读内容，并填写理由。": !reason.trim()?"请填写本次审阅理由。":"操作将绑定当前版本与审阅用途。"}</p><div className="flex flex-wrap gap-2"><button className={buttonClass} disabled={!enabled || experience?.can_accept === false} onClick={() => void decide("approved")}>接受</button><button className={secondaryClass} disabled={!enabled} onClick={() => void decide("changes_requested")}>退回修改</button><button className={secondaryClass} disabled={!enabled} onClick={() => void decide("rejected")}>拒绝</button></div></div>}
  </article>;
}
