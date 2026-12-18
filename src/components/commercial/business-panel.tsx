"use client";
import { FormEvent, useCallback, useEffect, useRef, useState } from "react";
import { CommercialApi, CommercialSpace } from "@/lib/api/commercial";
import { Assignee, BusinessAccount, BusinessApi, EvidenceRef, Opportunity, OpportunityStage, TodayWork } from "@/lib/api/commercial-business";
import { IntelligenceApi, IntelligenceSignal } from "@/lib/api/intelligence";
import { AuthBoundary, useCommercialAction, useIdempotency } from "./use-commercial-action";
import { buttonClass, canEdit, canReview, Field, fieldClass, Notice, Panel, secondaryClass } from "./ui";
import { EvidencePicker, stageLabels } from "./business-shared";
import { formatTime } from "./source-panels";
import { signalEvidence, SafeSourceLink } from "./intelligence-panel";
import { DiagnosticPanel } from "./diagnostic-panel";
import { ProcurementPanel } from "./procurement-panel";
import { TodayOpportunityRow } from "./today-opportunity-row";
import { CompactWorkQueue } from "./compact-work-queue";
import { isWorkQueueEmpty, WorkQueueEmpty } from "./work-queue-empty";
import { useCommercialRedesign } from "./workbench-edition";
import { RadarProjectSources } from "./radar-work";
import { ProjectTools } from "./project-tools";
import { ProjectHeader } from "./r20-project-nav";
import { CommercialIcon } from "./icons";
import { useWorkspaceNavigation, useReturnState, useWorkspaceUnsaved } from "./workspace-navigation";

type Props = { onRadarWork?:(id:string)=>void; persona?:string; teamProjects?: boolean; onGoReviews?:()=>void; api: BusinessApi; intelligenceApi: IntelligenceApi; workspaceApi: CommercialApi; token: string; space: CommercialSpace; userId: string; initialOpportunityId?: string; initialAssignmentId?: string; initialCaseId?: string } & AuthBoundary;
export function TodayPanel({ api, token, space, userId, onOpen, onNavigate, onExpired, onForbidden }: { api: BusinessApi; token: string; space: CommercialSpace; userId?: string; onOpen: (id: string, assignmentId?: string) => void; onNavigate?: (target: "intelligence" | "drafts") => void } & AuthBoundary) {
  const candidate = useCommercialRedesign();
  const [today, setToday] = useState<TodayWork | null>(null);
  const [members, setMembers] = useState<Assignee[]>([]);
  const { modern, canLeave } = useWorkspaceNavigation();
  const [selected, setSelected] = useReturnState<"actionable" | "evidence_needed" | "closed">("today-group", "actionable");
  const [selectedId, selectId] = useReturnState<string>("today-record", "");
  const action = useCommercialAction({ onExpired, onForbidden }); const { perform } = action;
  const generation = useRef<symbol|null>(null);
  const refresh = useCallback(async () => {
    const request = Symbol();
    generation.current = request;
    const result = await perform(() => Promise.all([
      api.today(token, space.space_id),
      candidate && canReview(space.role) ? api.assignees(token, space.space_id) : Promise.resolve([]),
    ]));
    if (request === generation.current) {
      setToday(result?.value[0] ?? null);
      setMembers(result?.value[1] ?? []);
    }
  }, [api, token, space.space_id, space.role, candidate, perform]);
  useEffect(() => {
    let active = true;
    void Promise.resolve().then(() => { if (active) void refresh(); });
    const revalidate=()=>{ if(active && !document.hidden) void refresh(); };
    window.addEventListener("focus",revalidate);
    document.addEventListener("visibilitychange",revalidate);
    return () => {
      active = false;
      generation.current = null;
      window.removeEventListener("focus",revalidate);
      document.removeEventListener("visibilitychange",revalidate);
    };
  }, [refresh]);
  function chooseGroup(key: typeof selected) {
    if (key !== selected && !canLeave()) return;
    setSelected(key); selectId("");
  }
  const groups = [
    { key: "actionable", title: "可行动", hint: "有依据的优先跟进", icon: "business" },
    { key: "evidence_needed", title: "待补证", hint: "先确认条件，再决定投入", icon: "review" },
    { key: "closed", title: "已结束或停止推进", hint: "保留历史，不再推荐投标", icon: "check" },
  ] as const;
  const list = today?.[selected] ?? [];
  const showEmptyQueue = !action.error && selected === "actionable" && isWorkQueueEmpty(today);
  const myTasks = (today?.assignments ?? []).filter((task) => task.owner_id === userId && task.status === "open");
  const focus = selectedId ? list.find(item => item.id === selectedId) : list[0];
  const next = focus && list[list.indexOf(focus) + 1];
  if (candidate) return <CompactWorkQueue key={JSON.stringify([space.space_id,userId])} spaceId={space.space_id} today={today} members={members} token={token} userId={userId}
    onOpen={onOpen} onNavigate={onNavigate} onExpired={onExpired} onForbidden={onForbidden}
    canReview={canReview(space.role)} refresh={refresh} busy={action.busy} error={action.error} />;
  return <div><Notice error={action.error} />
    {myTasks.length > 0 && <section className="cu-side-section"><h2>分给我的项目行动</h2>{myTasks.map(t=><button className="cu-exploration" key={t.id} data-return-focus={"assignment-"+t.id} onClick={()=>onOpen(t.opportunity_id, t.id)}><strong>{t.title}</strong><small>{t.due_at?formatTime(t.due_at):"期限待定"}{t.in_focus?" · Focus":""}</small></button>)}</section>}
    {!modern && <div className="cu-stat-grid" aria-label="工作队列统计">{groups.map((group) => <button className="cu-stat" key={group.key} aria-pressed={selected === group.key} onClick={() => chooseGroup(group.key)}><span className="cu-stat-top">{group.title}<CommercialIcon name={group.icon} size={17} /></span><span className="cu-stat-number">{today ? today[group.key].length.toString().padStart(2, "0") : "—"}</span><small>{group.hint}</small></button>)}</div>}
    <div className="cu-dashboard"><section className="cu-list-panel" aria-label="今日行动队列"><div className="cu-list-heading"><h2>{modern ? "商机工作队列" : "把机会推进一步"}</h2><button className={secondaryClass} disabled={action.busy} onClick={() => { if (canLeave()) void refresh(); }}>刷新今日工作</button></div><div className="cu-list-tabs" aria-label="选择工作队列">{groups.map((group) => <button key={group.key} aria-pressed={selected === group.key} onClick={() => chooseGroup(group.key)}>{group.title}{today && <span className="ml-1.5 text-[10px] opacity-70">{today[group.key].length}</span>}</button>)}</div>
      {!today && !action.error && <div role="status" aria-label="正在加载今日工作"><div className="cu-skeleton" /><div className="cu-skeleton" /><p className="cu-empty">正在读取当前可见的工作队列…</p></div>}
      {showEmptyQueue && <WorkQueueEmpty onOpenRadar={onNavigate && (() => onNavigate("intelligence"))} />}
      {today && !action.error && !showEmptyQueue && !list.length && <div className="cu-empty"><CommercialIcon name="check" size={26} style={{ margin: "0 auto 10px", color: "#a1a7bb" }} /><strong>{selected === "actionable" ? "暂时没有满足条件的优先行动" : selected === "closed" ? "暂无已结束条目" : "当前没有待补证条目"}</strong><p>{selected === "actionable" ? "可以先核实待补证机会，或从情报雷达发现新的变化。" : "这里仅统计当前权限下可见的商机。"}</p>{onNavigate && selected === "actionable" && <button className={secondaryClass + " mt-4"} onClick={() => onNavigate("intelligence")}>查看情报雷达<CommercialIcon name="arrow" size={14} /></button>}</div>}
      {list.map(item=><TodayOpportunityRow key={item.id} item={item} modern={modern} group={selected}
        focused={focus?.id===item.id} onSelect={selectId} onOpen={onOpen}
        editable={canReview(space.role) && selected!=="closed"} token={token} refresh={refresh}
        onExpired={onExpired} onForbidden={onForbidden}/>)}
    </section>
    <aside><section className="cu-side-section cu-focus"><h2>{modern ? "当前商机摘要" : "把下一步说清楚"}</h2>{focus ? <><p className="font-medium text-slate-800">{focus.title}</p><p>{focus.next_action}</p><button className={buttonClass + " mt-4 w-full"} data-return-focus={"summary-"+focus.id} onClick={() => onOpen(focus.id)}>查看并处理商机<CommercialIcon name="arrow" size={14} /></button>{modern && next && <button className="cu-text-action" onClick={() => selectId(next.id)}>处理下一条</button>}</> : <><p>{list.length ? "原选中商机已不可见。请选择当前队列中的一条记录。" : "当前分组没有可查看的商机。"}</p>{onNavigate && !showEmptyQueue && <button className={secondaryClass + " mt-4"} onClick={() => onNavigate("intelligence")}>查看情报雷达</button>}</>}</section>
    <section className="cu-side-section"><div className="flex items-center justify-between"><h2>有限探索</h2><span className="cu-pill">{today?.exploration.length ?? "—"}</span></div>{today?.exploration.map((item) => <button key={item.id} className="cu-exploration" data-return-focus={"explore-"+item.id} onClick={() => onOpen(item.id)}><strong>{item.title}</strong><small>条件尚未充分 · 值得一次针对性核实</small></button>)}{today && !today.exploration.length && <p>当前没有探索候选。</p>}<p className="cu-inline-note">探索项目来自待补证队列，不重复计入商机总数。</p></section>
    {onNavigate && <button className={secondaryClass + " w-full justify-between"} onClick={() => onNavigate("drafts")}>查看草稿与审阅<CommercialIcon name="arrow" size={15} /></button>}
    </aside></div>
    <p className="cu-inline-note">同组先按已确认的人工顺序，再按证据支持的优先级下界和投标截止排序。资格待核的商机留在补证队列。</p>
  </div>;
}
async function opportunitiesWithTarget(api: BusinessApi, token: string, spaceId: string, targetId?: string) {
  const list = await api.opportunities(token, spaceId);
  if (!targetId || list.some((item) => item.id === targetId)) return list;
  const target = await api.opportunity(token, targetId);
  return target.space_id === spaceId ? [target, ...list] : list;
}

export function BusinessPanel(props: Props) {
  const { api, intelligenceApi, workspaceApi, token, space, userId, onExpired, onForbidden } = props;
  const candidate = useCommercialRedesign();
  const { modern, route, go, back, backToQueue, canBack, canLeave } = useWorkspaceNavigation();
  const target = modern ? route.opportunityId : props.initialOpportunityId;
  const [assignees, setAssignees] = useState<Assignee[]>([]);
  const [accounts, setAccounts] = useState<BusinessAccount[]>([]); const [opportunities, setOpportunities] = useState<Opportunity[]>([]); const [signals, setSignals] = useState<IntelligenceSignal[]>([]); const [reviews, setReviews] = useState<{ id: string; title: string }[]>([]);
  const [section, setSection] = useState<"accounts" | "opportunities">("opportunities"); const [localSelection, setLocalSelection] = useState<string | null>(props.initialOpportunityId ?? null);
  const selected = modern ? target : localSelection;
  function setSelected(id: string | null) {
    if (modern) return go({tab:"business", opportunityId:id ?? undefined, section:undefined, tool:undefined, assignmentId:undefined, caseId:undefined, bidId:undefined, rowId:undefined});
    if (!canLeave()) return;
    setLocalSelection(id);
    return true;
  }
  const [selectedAccount, setSelectedAccount] = useState<string | null>(null); const [creating, setCreating] = useState(false); const [loaded, setLoaded] = useState(false);
  const action = useCommercialAction({ onExpired, onForbidden }); const { perform } = action;
  const pendingRead = useRef<symbol|null>(null);
  const refresh = useCallback(async () => {
    const read = Symbol();
    pendingRead.current = read;
    setSignals([]);
    const result = await perform(() => Promise.all([
      api.accounts(token, space.space_id),
      opportunitiesWithTarget(api, token, space.space_id, target),
      intelligenceApi.signals(token, space.space_id),
      workspaceApi.reviews(token, space.space_id),
      workspaceApi.drafts(token, space.space_id),
      canReview(space.role) ? api.assignees(token, space.space_id) : Promise.resolve([]),
    ]));
    if (read !== pendingRead.current) return;
    if (!result) {
      setReviews([]); setAssignees([]); setAccounts([]); setOpportunities([]); setSignals([]); setLoaded(false);
      return;
    }
    const [accounts, opportunities, signals, reviews, drafts, members] = result.value;
    const capabilities = new Set(drafts.filter((draft) => draft.kind === "capability").map((draft) => draft.id));
    setReviews(reviews.filter((review) => review.effective && capabilities.has(review.draft_id))
      .map((review) => ({ id: review.id, title: review.title })));
    setAssignees(members); setAccounts(accounts); setOpportunities(opportunities); setSignals(signals); setLoaded(true);
  }, [api, intelligenceApi, workspaceApi, token, space.space_id, space.role, target, perform]);
  useEffect(() => {
    let active = true;
    void Promise.resolve().then(() => { if (active) return refresh(); });
    return () => { active = false; pendingRead.current = null; };
  }, [refresh]);
  useEffect(() => {
    if (!selected || section !== "opportunities" || creating) return;
    let frame = 0;
    const checkVisibleProject = () => {
      // Evidence pickers can contain titles from sources other than the open
      // opportunity. Retire those options before waiting for the next frame.
      pendingRead.current = null;
      setSignals([]);
      cancelAnimationFrame(frame);
      if (!navigator.onLine || document.visibilityState !== "visible") return;
      frame = requestAnimationFrame(() => { void refresh(); });
    };
    window.addEventListener("focus", checkVisibleProject);
    document.addEventListener("visibilitychange", checkVisibleProject);
    return () => {
      cancelAnimationFrame(frame);
      window.removeEventListener("focus", checkVisibleProject);
      document.removeEventListener("visibilitychange", checkVisibleProject);
    };
  }, [selected, section, creating, refresh]);
  function replaceOpportunity(value: Opportunity) { setOpportunities((old) => [value, ...old.filter((item) => item.id !== value.id)]); if (selected !== value.id) setSelected(value.id); setCreating(false); }
  function replaceAccount(value: BusinessAccount) { setAccounts((old) => [value, ...old.filter((item) => item.id !== value.id)]); setSelectedAccount(value.id); setCreating(false); }
  const current = opportunities.find((item) => item.id === selected); const currentAccount = accounts.find((item) => item.id === selectedAccount);
  const showingOpportunity = section === "opportunities" && !!current && !creating;
  if (modern && target) {
    const backToList = () => setSelected(null);
    if (!current) return <div className="cu-panel">
      <button className="cu-text-action" onClick={backToQueue}>{canBack?"返回来源":"返回商机列表"}</button>
      <Notice error={action.error}/>
      <p role="status">{action.error || loaded ? "当前商机不可用，请返回选择可见记录。" : "正在读取商机…"}</p>
    </div>;
    const owner = assignees.find(member => member.user_id === current.owner_id)?.name ?? (current.owner_id === userId ? "本人" : "其他空间成员");
    return <div className="cu-project space-y-4">
      {candidate ? <ProjectHeader
        key={"header:"+current.id}
        id={current.id}
        title={current.title}
        account={accounts.find(account => account.id === current.account_id)?.name ?? "客户主体待核"}
        stage={stageLabels[current.stage]}
        owner={owner}
        canBack={canBack}
        back={canBack ? back : backToList}
      /> : <header className="cu-project-header">
        <button className="cu-text-action" onClick={canBack?back:backToList}><span aria-hidden="true">←</span>{canBack?"返回上一页":"返回商机列表"}</button>
        <h1>{current.title}</h1>
        <div className="cu-project-meta">
          <span><CommercialIcon name="business" size={16}/>{accounts.find(account=>account.id===current.account_id)?.name ?? "客户主体待核"}</span>
          <span>商机阶段 <strong>{stageLabels[current.stage]}</strong></span>
          <span>负责人 <strong>{owner}</strong></span>
        </div>
      </header>}
      <Notice error={action.error}/>
      {props.teamProjects && (!route.section || route.section==="overview") && !route.tool && <RadarProjectSources {...props} opportunityId={current.id} onSelect={props.onRadarWork}/>}
      <ProjectTools {...props} onRecheckSources={refresh} key={current.id} opportunity={current} assignees={assignees}
        initialCaseId={route.caseId} initialAssignmentId={route.assignmentId}/>
      {(!route.section || route.section === "overview") && !route.tool && <RecordDisclosure key={"record-"+current.id}>
        <OpportunityDetail key={current.id + current.revision} {...props} opportunity={current} assignees={assignees}
          accounts={accounts} signals={signals} reviews={reviews} onSaved={replaceOpportunity}/>
      </RecordDisclosure>}
    </div>;
  }
  return <div className="space-y-4"><Panel title="客户与商机" description={showingOpportunity ? undefined : "公开信号是研究入口，不自动成为已确认客户。阶段与诊断保留人工证据及修订，不覆盖历史决策。"}><div className="flex flex-wrap gap-2">{([["opportunities", "商机"], ["accounts", "客户主体"]] as const).map(([key, label]) => <button key={key} className={section === key ? buttonClass : secondaryClass} onClick={() => { if ((key !== section || creating) && canLeave()) { setSection(key); setCreating(false); } }}>{label}</button>)}<button className={secondaryClass} disabled={action.busy} onClick={() => { if (canLeave()) void refresh(); }}>刷新客户与商机</button>{canReview(space.role) && <button className={secondaryClass} disabled={!loaded || action.busy} onClick={() => { if (creating || !canLeave()) return; setCreating(true); setLocalSelection(null); setSelectedAccount(null); }}>{section === "accounts" ? "新建客户主体" : "接受线索为商机"}</button>}</div><Notice error={action.error} />
    {loaded && !(section === "accounts" ? accounts : opportunities).length && <p className="py-4 text-sm text-slate-500">尚无{section === "accounts" ? "客户主体" : "商机"}记录。</p>}
    {showingOpportunity ? <div className="mt-4 flex flex-wrap items-end gap-3 border-t border-slate-100 pt-3">
      <div className="min-w-0 flex-1 sm:min-w-64"><Field label="切换当前商机"><select className={fieldClass} value={current?.id ?? ""} onChange={(e) => { if (setSelected(e.target.value)) setCreating(false); }}>{opportunities.map((item) => <option key={item.id} value={item.id}>{item.title}</option>)}</select></Field></div>
      <button type="button" className={secondaryClass} onClick={() => { if (setSelected(null)) setCreating(false); }}>返回商机列表</button>
    </div> : (<ul className="mt-4 grid gap-3 md:grid-cols-2">{section === "accounts" ? accounts.map((account) => <li key={account.id}><button className="w-full rounded-xl border border-slate-200 p-4 text-left" onClick={() => { if ((account.id !== selectedAccount || creating) && canLeave()) { setSelectedAccount(account.id); setCreating(false); } }}><span className="font-medium">{account.name}</span><span className="mt-1 block text-xs text-slate-500">{account.identity_status === "strong" ? "有强标识" : "主体候选，仍需核对"}{account.merged_into_id ? " · 已合并" : ""} · 第 {account.revision} 版</span></button></li>) : opportunities.map((item) => <li key={item.id}><button data-return-focus={"open-"+item.id} className="w-full rounded-xl border border-slate-200 p-4 text-left" onClick={() => { if (setSelected(item.id)) setCreating(false); }}><span className="font-medium">{item.title}</span><span className="mt-1 block text-xs text-slate-500">{accounts.find((account) => account.id === item.account_id)?.name ?? "主体待核"} · {stageLabels[item.stage]} · 第 {item.revision} 版</span><span className="mt-2 block text-sm text-slate-600">下一步：{item.next_action}</span></button></li>)}</ul>)}</Panel>
    {creating && section === "accounts" && <AccountEditor {...props} accounts={accounts} signals={signals} onSaved={replaceAccount} />}
    {currentAccount && !creating && section === "accounts" && <AccountDetail key={`${currentAccount.id}:${currentAccount.revision}`} {...props} account={currentAccount} accounts={accounts} signals={signals} onChanged={refresh} />}
    {creating && section === "opportunities" && <OpportunityCreator {...props} assignees={assignees} accounts={accounts} signals={signals} onSaved={replaceOpportunity} />}
    {props.teamProjects && current && !creating && section==="opportunities" && <RadarProjectSources {...props} opportunityId={current.id} onSelect={props.onRadarWork}/>}
    {props.teamProjects && current && !creating && section === "opportunities" && <ProjectTools key={current.id} {...props} onRecheckSources={refresh} initialCaseId={current.id === props.initialOpportunityId ? props.initialCaseId : undefined} initialAssignmentId={current.id === props.initialOpportunityId ? props.initialAssignmentId : undefined} opportunity={current} assignees={assignees} />}
    {current && !creating && section === "opportunities" && <OpportunityDetail assignees={assignees} key={`${current.id}:${current.revision}`} {...props} opportunity={current} accounts={accounts} signals={signals} reviews={reviews} onSaved={replaceOpportunity} />}
  </div>;
}
function RecordDisclosure({children}:{children:React.ReactNode}) {
  const [expanded,setExpanded] = useState(false);
  // Lazy mount once. Collapsing a disclosure must not delete an in-progress edit.
  return <details className="cu-panel" onToggle={event=>{ if (event.currentTarget.open) setExpanded(true); }}>
    <summary className="cursor-pointer font-medium">跟进安排、阶段与诊断</summary>{expanded && children}
  </details>;
}
function AccountEditor({ api, token, space, accounts, signals, onSaved, onExpired, onForbidden }: Props & { accounts: BusinessAccount[]; signals: IntelligenceSignal[]; onSaved: (account: BusinessAccount) => void }) {
  const [name, setName] = useState(""); const [parent, setParent] = useState(""); const [scheme, setScheme] = useState(""); const [identifier, setIdentifier] = useState(""); const [signalIds, setSignalIds] = useState<string[]>([]); const action = useCommercialAction({ onExpired, onForbidden }); const keyFor = useIdempotency();
  useWorkspaceUnsaved(Boolean(name || parent || scheme || identifier || signalIds.length));
  async function create(event: FormEvent) { event.preventDefault(); const value = { space_id: space.space_id, name: name.trim(), signal_ids: signalIds, ...(parent ? { parent_id: parent } : {}), ...(scheme ? { identifier_scheme: scheme as "uscc" | "registration" | "official_uri", identifier_value: identifier.trim() } : {}) }; const result = await action.perform(() => api.createAccount(token, { ...value, idempotency_key: keyFor(value) })); if (result) onSaved(result.value); }
  return <Panel title="新建客户主体" description="名称相似不会自动合并；集团和子公司分别登记。没有强标识时保留候选状态。"><Notice error={action.error} /><form className="space-y-4" onSubmit={create}><Field label="主体名称"><input required maxLength={240} className={fieldClass} value={name} onChange={(e) => setName(e.target.value)} /></Field><Field label="所属集团/上级主体（可选）"><select className={fieldClass} value={parent} onChange={(e) => setParent(e.target.value)}><option value="">未确认关系</option>{accounts.filter((item) => !item.merged_into_id).map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}</select></Field><div className="grid gap-3 md:grid-cols-2"><Field label="强标识类型"><select className={fieldClass} value={scheme} onChange={(e) => setScheme(e.target.value)}><option value="">未知，先登记候选</option><option value="uscc">统一社会信用代码</option><option value="registration">登记注册编号</option><option value="official_uri">官方主体网址</option></select></Field>{scheme && <Field label="强标识值"><input required className={fieldClass} value={identifier} onChange={(e) => setIdentifier(e.target.value)} /></Field>}</div><SignalChoices signals={signals} value={signalIds} onChange={setSignalIds} label="关联来源信号" /><button className={buttonClass} disabled={action.busy}>保存客户主体</button></form></Panel>;
}
function AccountDetail({ api, token, space, account, accounts, signals, onChanged, onExpired, onForbidden }: Props & { account: BusinessAccount; accounts: BusinessAccount[]; signals: IntelligenceSignal[]; onChanged: () => Promise<void> }) {
  const [target, setTarget] = useState(""); const [reason, setReason] = useState(""); const action = useCommercialAction({ onExpired, onForbidden }); const keyFor = useIdempotency();
  useWorkspaceUnsaved(Boolean(target || reason));
  async function merge(event: FormEvent) { event.preventDefault(); const value = { target_id: target, expected_revision: account.revision, reason: reason.trim() }; const result = await action.perform(() => api.mergeAccount(token, account.id, { ...value, idempotency_key: keyFor(value) })); if (result) { setTarget(""); setReason(""); await onChanged(); } }
  async function undo(id: string) { const result = await action.perform(() => api.undoMerge(token, id, reason.trim())); if (result) { setTarget(""); setReason(""); await onChanged(); } }
  return <Panel title={account.name} description="主体关系与合并是人工确认记录；同名不是同一主体的证据。"><Notice error={action.error} /><p className="text-sm">标识：{account.identifier_value ?? "未知"} · 状态：{account.identity_status === "strong" ? "有强标识" : "候选"}</p><p className="mt-2 text-sm">上级主体：{accounts.find((item) => item.id === account.parent_id)?.name ?? "未确认"}</p><ul className="mt-3 space-y-2">{account.signal_ids.map((id) => { const signal = signals.find((item) => item.id === id); return <li key={id} className="text-sm">{signal ? <SafeSourceLink url={signal.url} label={signal.title} /> : "来源当前不可读或待载入"}</li>; })}</ul>{account.aliases.length > 0 && <p className="mt-3 text-sm text-slate-500">候选别名：{account.aliases.map((item) => `${item.value}（${item.status}）`).join("、")}</p>}
    {canEdit(space.role) && <form className="mt-5 space-y-3 border-t border-slate-200 pt-4" onSubmit={merge}><h3 className="font-medium">主体合并与撤销</h3><Field label="合并到已确认的主体"><select className={fieldClass} required value={target} onChange={(e) => setTarget(e.target.value)}><option value="">请选择目标主体</option>{accounts.filter((item) => item.id !== account.id && !item.merged_into_id).map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}</select></Field><Field label="合并或撤销依据"><textarea required rows={2} className={fieldClass} value={reason} onChange={(e) => setReason(e.target.value)} /></Field><button disabled={action.busy || !target || !reason.trim() || !!account.merged_into_id} className={secondaryClass}>确认合并主体</button><div className="space-y-2">{account.merges.map((merge) => <div key={merge.id} className="rounded-lg bg-slate-50 p-3 text-sm"><p>{merge.reason} · {merge.undone_at ? "已撤销" : "合并有效"}</p>{!merge.undone_at && <button type="button" className={`${secondaryClass} mt-2`} disabled={action.busy || !reason.trim()} onClick={() => void undo(merge.id)}>按上述理由撤销合并</button>}</div>)}</div></form>}
  </Panel>;
}
function OpportunityCreator({ api, token, space, userId, assignees, accounts, signals, onSaved, onExpired, onForbidden }: Props & { assignees: Assignee[]; accounts: BusinessAccount[]; signals: IntelligenceSignal[]; onSaved: (opportunity: Opportunity) => void }) {
  const [owner, setOwner] = useState(userId); const [account, setAccount] = useState(""); const [signal, setSignal] = useState(""); const [title, setTitle] = useState(""); const [next, setNext] = useState(""); const [reason, setReason] = useState(""); const [deadline, setDeadline] = useState(""); const action = useCommercialAction({ onExpired, onForbidden }); const keyFor = useIdempotency();
  const releaseSaved = useWorkspaceUnsaved(Boolean(owner !== userId || account || signal || title || next || reason || deadline));
  async function create(event: FormEvent) { event.preventDefault(); const value = { space_id: space.space_id, account_id: account, signal_id: signal, title: title.trim(), owner_id: owner, next_action: next.trim(), reason: reason.trim(), ...(deadline ? { deadline: new Date(deadline).toISOString() } : {}) }; const result = await action.perform(() => api.createOpportunity(token, { ...value, idempotency_key: keyFor(value) })); if (result) { releaseSaved(); onSaved(result.value); } }
  return <Panel title="接受线索为商机" description="人工接受并记录理由。负责人须为可处理商机的当前空间成员；源信号不会自动推进商机阶段。"><Notice error={action.error} /><form onSubmit={create} className="space-y-4"><Field label="客户主体"><select required className={fieldClass} value={account} onChange={(e) => setAccount(e.target.value)}><option value="">请选择客户主体</option>{accounts.filter((item) => !item.merged_into_id).map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}</select></Field><Field label="触发信号"><select required className={fieldClass} value={signal} onChange={(e) => setSignal(e.target.value)}><option value="">请选择当前可读信号</option>{signals.map((item) => <option key={item.id} value={item.id}>{item.title}</option>)}</select></Field><Field label="商机负责人"><select className={fieldClass} value={owner} onChange={(e) => setOwner(e.target.value)}>{assignees.map((member) => <option key={member.user_id} value={member.user_id}>{member.name}{member.user_id === userId ? "（本人）" : ""}</option>)}</select></Field><Field label="商机标题"><input required maxLength={240} className={fieldClass} value={title} onChange={(e) => setTitle(e.target.value)} /></Field><Field label="接受线索的理由"><textarea required rows={2} className={fieldClass} value={reason} onChange={(e) => setReason(e.target.value)} /></Field><Field label="明确下一步动作"><textarea required rows={2} className={fieldClass} value={next} onChange={(e) => setNext(e.target.value)} /></Field><Field label="跟进期限（未知留空，不等于投标截止）"><input type="datetime-local" className={fieldClass} value={deadline} onChange={(e) => setDeadline(e.target.value)} /></Field><button className={buttonClass} disabled={action.busy}>确认接受线索</button></form></Panel>;
}
function OpportunityDetail({ api, intelligenceApi, workspaceApi, token, space, userId, assignees, opportunity, accounts, signals, reviews, onSaved, onExpired, onForbidden }: Props & { assignees: Assignee[]; opportunity: Opportunity; accounts: BusinessAccount[]; signals: IntelligenceSignal[]; reviews: { id: string; title: string }[]; onSaved: (opportunity: Opportunity) => void }) {
  const [currentSignal, setCurrentSignal] = useState<IntelligenceSignal | null>(null);
  const initialDue = opportunity.deadline ? new Date(new Date(opportunity.deadline).getTime() - new Date(opportunity.deadline).getTimezoneOffset() * 60000).toISOString().slice(0, 16) : "";
  const [owner, setOwner] = useState(opportunity.owner_id); const [due, setDue] = useState(initialDue); const [next, setNext] = useState(opportunity.next_action); const [reason, setReason] = useState(""); const [evidence, setEvidence] = useState<EvidenceRef[]>([]); const [stage, setStage] = useState<OpportunityStage | "">(""); const action = useCommercialAction({ onExpired, onForbidden }); const keyFor = useIdempotency(); const signal = currentSignal ?? signals.find((item) => item.id === opportunity.signal_id); const availableSignals = signal ? [...signals.filter((item) => item.id !== signal.id), signal] : signals; const evidenceOptions = availableSignals.flatMap(signalEvidence); const flow: OpportunityStage[] = ["lead", "discovery", "qualified", "solution", "proposal", "won"]; const nextStage = flow[flow.indexOf(opportunity.stage) + 1];
  const { perform } = action;
  useEffect(() => { void perform(() => intelligenceApi.signal(token, opportunity.signal_id)).then((response) => { if (response) setCurrentSignal(response.value); }); }, [intelligenceApi, token, opportunity.signal_id, perform]);
  async function update(event: FormEvent) { event.preventDefault(); const result = await action.perform(() => api.updateOpportunity(token, opportunity.id, { expected_revision: opportunity.revision, next_action: next.trim(), owner_id: owner, deadline: due ? new Date(due).toISOString() : null })); if (result) onSaved(result.value); }
  async function advance(event: FormEvent) { event.preventDefault(); if (!stage) return; const value = { expected_revision: opportunity.revision, stage, reason: reason.trim(), exit_evidence: evidence }; const result = await action.perform(() => api.changeStage(token, opportunity.id, { ...value, idempotency_key: keyFor(value) })); if (result) onSaved(result.value); }
  useWorkspaceUnsaved(owner!==opportunity.owner_id || due!==initialDue || next!==opportunity.next_action || Boolean(reason || stage || evidence.length));
  const canUpdateFollowup = canEdit(space.role) || (canReview(space.role) && opportunity.owner_id === userId);
  const ownerName = assignees.find((member) => member.user_id === opportunity.owner_id)?.name ?? (opportunity.owner_id === userId ? "当前账号" : "其他空间成员");
  return <div className="space-y-4"><Panel title={opportunity.title} description={`${accounts.find((item) => item.id === opportunity.account_id)?.name ?? "客户主体待核"} · ${stageLabels[opportunity.stage]} · 第 ${opportunity.revision} 版`}>
    <Notice error={action.error} />
    <div className="flex flex-wrap items-center gap-x-6 gap-y-2 text-xs text-slate-500"><p>负责人：<span className="font-medium text-slate-700">{ownerName}{opportunity.owner_id === userId ? "（本人）" : ""}</span></p><p>跟进期限：<span className="font-medium text-slate-700">{formatTime(opportunity.deadline)}</span></p></div>
    <div className="mt-3 flex items-start gap-2 rounded-xl border border-indigo-100 bg-indigo-50/40 px-3.5 py-3"><span className="shrink-0 pt-0.5 text-xs font-semibold text-indigo-600">下一步</span><p className="min-w-0 text-sm leading-6 text-slate-700">{opportunity.next_action}</p></div>
    {signal && <div className="mt-2 min-w-0 [&_a]:line-clamp-1 [&_a]:text-xs"><SafeSourceLink url={signal.url} label={signal.title} /></div>}
    <details open={!opportunity.latest_assessment && canUpdateFollowup} className="mt-3 rounded-xl border border-slate-200 px-3.5 py-2.5">
      <summary className="cursor-pointer text-sm font-medium text-slate-600">{canUpdateFollowup ? "编辑跟进安排" : "查看跟进安排"}</summary>
      <form onSubmit={update} className="mt-3 space-y-3 border-t border-slate-100 pt-3">
        <Field label="下一步跟进动作"><textarea required disabled={!canUpdateFollowup || action.busy} className={fieldClass} value={next} onChange={(e) => setNext(e.target.value)} /></Field>
        <div className="grid gap-3 md:grid-cols-2">
          {canEdit(space.role) && <Field label="调整商机负责人"><select className={fieldClass} disabled={action.busy} value={owner} onChange={(e) => setOwner(e.target.value)}>{assignees.map((member) => <option key={member.user_id} value={member.user_id}>{member.name}{member.user_id === userId ? "（本人）" : ""}</option>)}</select></Field>}
          {canUpdateFollowup && <Field label="更新跟进期限（不是投标截止）"><input type="datetime-local" className={fieldClass} disabled={action.busy} value={due} onChange={(e) => setDue(e.target.value)} /></Field>}
        </div>
        {canUpdateFollowup && <button className={secondaryClass} disabled={action.busy}>保存跟进动作</button>}
      </form>
    </details>
    <div className="mt-3 grid items-start gap-3 lg:grid-cols-2">
      {canReview(space.role) && opportunity.owner_id === userId && !["won", "lost"].includes(opportunity.stage) && <details className="rounded-xl border border-slate-200 px-3.5 py-2.5"><summary className="cursor-pointer text-sm font-medium text-indigo-700">负责人确认阶段</summary><form onSubmit={advance} className="mt-3 space-y-3 border-t border-slate-100 pt-3"><Field label="目标阶段"><select className={fieldClass} value={stage} onChange={(e) => setStage(e.target.value as OpportunityStage)}><option value="">请选择阶段操作</option><option value="lost">明确关闭/丢单</option>{nextStage && <option value={nextStage}>进入{stageLabels[nextStage]}</option>}</select></Field><Field label="阶段变更理由"><textarea required className={fieldClass} value={reason} onChange={(e) => setReason(e.target.value)} /></Field><EvidencePicker label="阶段退出证据" options={evidenceOptions} value={evidence} onChange={setEvidence} /><p className="text-xs leading-5 text-slate-500">服务端检查当前诊断及退出条件；模型建议不能替代负责人确认，不能跳过阶段。</p><button className={buttonClass} disabled={action.busy || !reason.trim() || !evidence.length || !stage}>确认阶段变更</button></form></details>}
      <details className="rounded-xl border border-slate-200 px-3.5 py-2.5"><summary className="cursor-pointer text-sm font-medium text-slate-600">历史阶段与动作</summary><ol className="mt-3 space-y-3">{opportunity.stage_events.map((event) => <li key={event.id} className="rounded-lg bg-slate-50 p-3 text-sm">{stageLabels[event.to_stage as OpportunityStage] ?? event.to_stage} · {event.reason}<span className="mt-1 block text-xs text-slate-500">{formatTime(event.created_at)}</span></li>)}</ol><ul className="mt-3 space-y-2">{opportunity.actions.map((item) => <li key={item.id} className="text-sm">{item.current ? "当前" : "历史"}：{item.summary}</li>)}</ul></details>
    </div>
  </Panel>
    <DiagnosticPanel api={api} token={token} opportunity={opportunity} evidence={evidenceOptions} reviews={reviews} editable={canReview(space.role)} draftApi={workspaceApi} canCreateDraft={canEdit(space.role)} onSaved={(assessment) => onSaved({ ...opportunity, revision: assessment.opportunity_revision, latest_assessment: assessment })} onExpired={onExpired} onForbidden={onForbidden} />
    {signal?.kind === "procurement" && <ProcurementPanel api={api} token={token} opportunity={opportunity} signals={availableSignals} editable={canReview(space.role)} onExpired={onExpired} onForbidden={onForbidden} />}
  </div>;
}
export function SignalChoices({ signals, value, onChange, label }: { signals: IntelligenceSignal[]; value: string[]; onChange: (ids: string[]) => void; label: string }) { return <fieldset><legend className="mb-2 text-sm font-medium">{label}</legend><div className="max-h-48 space-y-2 overflow-auto">{signals.map((signal) => <label key={signal.id} className="flex items-start gap-2 text-sm"><input className="mt-1" type="checkbox" checked={value.includes(signal.id)} onChange={(e) => onChange(e.target.checked ? [...value, signal.id] : value.filter((id) => id !== signal.id))} />{signal.title}</label>)}</div>{!signals.length && <p className="text-sm text-slate-500">暂无可读信号，请先收录来源资料。</p>}</fieldset>; }
