"use client";
import { FormEvent, useCallback, useEffect, useState } from "react";
import { CommercialApi, CommercialDraft, CommercialReview, CommercialSpace, ReviewDecisionInput, ReviewPurpose } from "@/lib/api/commercial";
import { AuthBoundary, useCommercialAction, useIdempotency } from "./use-commercial-action";
import { useWorkspaceUnsaved } from "./workspace-navigation";
import { buttonClass, canEdit, canReview, Field, fieldClass, Notice, Panel, secondaryClass } from "./ui";

const purposes: Record<ReviewPurpose, string> = { internal: "内部使用", customer_facing: "对客材料审阅", experience_promotion: "经验入库审阅" };
const kinds: Record<string, string> = { discovery_brief: "需求发现提纲", strategy: "策略草稿", capability: "能力说明", experience: "项目经验", report: "研究报告" };
const decisions: Record<string, string> = { pending: "待审阅", approved: "已接受", changes_requested: "需修改", rejected: "已拒绝" };
const text = (value: unknown) => typeof value === "string" ? value : Array.isArray(value) ? value.filter((item) => typeof item === "string").join("\n") : "";
const sections = [["business_question", "决策问题"], ["facts", "事实与出处"], ["hypotheses", "待验证假设"], ["unknowns", "待补资料与反例"], ["next_action", "建议下一步"]] as const;

export function DraftsPanel({ api, token, space, onExpired, onForbidden }: { api: CommercialApi; token: string; space: CommercialSpace } & AuthBoundary) {
  const [drafts, setDrafts] = useState<CommercialDraft[]>([]);
  const [reviews, setReviews] = useState<CommercialReview[]>([]);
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
  return <div className="space-y-5">
    <Panel title="草稿与审阅" description="先保留事实、假设和未知项。审阅绑定具体版本与用途；接受审阅不会自动发送材料或授权外部操作。">
      <div className="flex flex-wrap gap-2"><button className={secondaryClass} disabled={action.busy} onClick={() => void refresh()}>刷新草稿与审阅</button>{canEdit(space.role) && <button className={buttonClass} onClick={() => { setCreating(true); setSelected(null); }}>新建草稿</button>}</div>
      <Notice error={action.error} message={action.message} />
      {loaded && !drafts.length && <p className="py-6 text-sm text-slate-500">这个空间还没有草稿。可先整理一个业务问题和待验证事项。</p>}
      <ul className="mt-4 grid gap-2 md:grid-cols-2">{drafts.map((draft) => <li key={draft.id}><button className={`w-full rounded-xl border p-4 text-left ${selected === draft.id ? "border-teal-500 bg-teal-50" : "border-slate-200 hover:bg-slate-50"}`} onClick={() => { setCreating(false); setSelected(draft.id); }}><span className="block font-medium text-slate-900">{draft.title}</span><span className="mt-1 block text-xs text-slate-500">{kinds[draft.kind] ?? draft.kind} · 第 {draft.revision} 版 · 草稿</span></button></li>)}</ul>
    </Panel>
    {creating && <DraftEditor key="new" api={api} token={token} space={space} onExpired={onExpired} onForbidden={onForbidden} onSaved={replaceDraft} onReview={replaceReview} onReload={refresh} />}
    {current && !creating && <DraftEditor key={`${current.id}:${current.revision}`} draft={current} api={api} token={token} space={space} onExpired={onExpired} onForbidden={onForbidden} onSaved={(value) => { replaceDraft(value); setReviews((old) => old.map((review) => review.draft_id === value.id && review.draft_revision !== value.revision ? { ...review, status: "stale", effective: false } : review)); }} onReview={replaceReview} onReload={refresh} />}
    <Panel title="审阅队列" description="版本发生变化时，旧审阅会失效。审阅人应阅读相应草稿，并说明接受、退回或拒绝的理由。">
      {loaded && !reviews.length && <p className="text-sm text-slate-500">暂无审阅请求。</p>}
      <div className="space-y-4">{reviews.map((review) => <ReviewCard key={`${review.id}:${review.status}`} review={review} draft={drafts.find((draft) => draft.id === review.draft_id)} api={api} token={token} space={space} onExpired={onExpired} onForbidden={onForbidden} onDecided={replaceReview} />)}</div>
    </Panel>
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
  const enabled = canReview(space.role) && review.status === "open" && !stale && !!current && read && !!reason.trim() && !action.busy;
  async function decide(decision: ReviewDecisionInput["decision"]) {
    if (!enabled) return;
    const result = await action.perform(() => api.decideReview(token, review.id, { expected_revision: review.draft_revision, expected_digest: review.content_digest, decision, reason: reason.trim() }));
    if (result) onDecided(result.value);
  }
  return <article className="rounded-xl border border-slate-200 p-4">
    <div className="flex flex-wrap items-center justify-between gap-2"><h3 className="font-semibold text-slate-900">{review.title}</h3><span className={`rounded-full px-3 py-1 text-xs ${stale ? "bg-amber-100 text-amber-800" : review.effective ? "bg-teal-100 text-teal-800" : "bg-slate-100 text-slate-700"}`}>{stale ? "已失效 · 需要新版本审阅" : review.effective ? "当前版本已接受" : decisions[review.decision] ?? review.status}</span></div>
    <p className="mt-2 text-sm text-slate-600">{purposes[review.purpose]} · 第 {review.draft_revision} 版 · {review.effective && !stale ? "在该用途下有效" : "尚无有效接受结论"}</p>
    {review.reason && <p className="mt-2 whitespace-pre-wrap text-sm">处理理由：{review.reason}</p>}
    {current && <details className="mt-3" onToggle={(e) => { if (e.currentTarget.open) setRead(true); }}><summary className="cursor-pointer text-sm font-medium text-teal-800">阅读待审内容</summary><dl className="mt-3 space-y-3 rounded-lg bg-slate-50 p-3">{sections.map(([key, label]) => <div key={key}><dt className="text-xs text-slate-500">{label}</dt><dd className="whitespace-pre-wrap text-sm">{text(draft.content[key]) || "未填写"}</dd></div>)}</dl><details className="mt-2"><summary className="cursor-pointer text-xs text-slate-500">完整草稿内容（含附加字段）</summary><pre className="mt-2 max-h-72 overflow-auto rounded bg-slate-50 p-3 text-xs">{JSON.stringify(draft.content, null, 2)}</pre></details></details>}
    {!current && !stale && <p className="mt-2 text-sm text-amber-700">当前列表未包含对应版本，请刷新或打开草稿核对；此处暂不可处理。</p>}
    <p className="mt-3 text-xs text-slate-500">仅记录内容审阅，不授权对外发送、报价、投标或其他外部动作。</p>
    <Notice error={action.error} />
    {canReview(space.role) && review.status === "open" && !stale && <div className="mt-3 space-y-3"><Field label={`审阅理由：${review.title}`}><textarea rows={2} maxLength={2000} className={fieldClass} value={reason} onChange={(e) => setReason(e.target.value)} /></Field><p className="text-xs text-slate-500">先展开阅读内容，并填写理由。</p><div className="flex flex-wrap gap-2"><button className={buttonClass} disabled={!enabled} onClick={() => void decide("approved")}>接受</button><button className={secondaryClass} disabled={!enabled} onClick={() => void decide("changes_requested")}>退回修改</button><button className={secondaryClass} disabled={!enabled} onClick={() => void decide("rejected")}>拒绝</button></div></div>}
  </article>;
}
