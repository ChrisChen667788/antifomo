"use client";
import { useEffect, useRef, useState } from "react";
import { ChangeFields, fieldName, moveButton, RadarNavigation, type Area } from "./radar-navigation";
import { CommercialIcon } from "./icons";
import styles from "./radar-navigation.module.css";
import { IntelligenceSignal, SignalFact, SignalOutcome } from "@/lib/api/intelligence";
import { SafeSourceLink } from "./source-link";
export { SafeSourceLink } from "./source-link";
import { EvidenceReader } from "./evidence-reader";
import { useReturnState, useWorkspaceNavigation } from "./workspace-navigation";
import { businessApi, type Opportunity, type EvidenceRef } from "@/lib/api/commercial-business";
import { useCommercialAction } from "./use-commercial-action";
import { buttonClass, canReview, Field, fieldClass, Notice, secondaryClass } from "./ui";
import { R12Radar } from "./r12-radar";
import { R11Coverage } from "./r11-coverage";
import { TrackMonitor } from "./track-monitor";
import { RadarWork } from "./radar-work";
import "./track-work.css";
import { RadarSearch } from "./r8-radar-search";
import { R7Coverage } from "./r7-radar";
import { useCommercialRedesign } from "./workbench-edition";
import { RadarOperations } from "./radar-operations";
import { SignalInbox } from "./signal-inbox";
import { formatTime, IntelligenceProps, SourcePanel, WatchlistPanel } from "./source-panels";

const kindLabels = { industry: "行业", company: "企业", policy: "政策", procurement: "采购" };
const noticeLabels: Record<string, string> = { intention: "采购意向", invitation: "采购公告", correction: "更正", result: "结果", termination: "终止", unknown: "公告阶段待核" };
export const factLabels: Record<string, string> = { buyer: "采购主体", buyer_identifier: "主体强标识", project_number: "项目编号", package_number: "包号", notice_number: "公告编号", budget: "原文金额", ceiling: "最高限价", award_amount: "成交金额", contract_amount: "合同金额", deadline: "原文截止说明", registration_deadline: "报名截止", clarification_deadline: "答疑截止", opening_time: "开标时间", published_date: "原文发布日期", effective_date: "生效时间", eligibility: "资格条款" };
export const signalEvidence = (signal?: IntelligenceSignal): EvidenceRef[] => signal?.spans.filter((span) => span.text.trim()).map((span) => ({ signal_id: signal.id, revision_id: signal.revision_id, span_id: span.id, quote: span.text.slice(0, 2000) })) ?? [];
export function IntelligencePanel({ teamRadar = false, userId, persona, openOpportunity, initialWork, ...props }: IntelligenceProps & {teamRadar?: boolean; initialWork?:string; userId?:string; persona?:string; openOpportunity?:(id:string)=>void}) {
  const nav=useWorkspaceNavigation();
  const redesign = useCommercialRedesign();
  const [revision, setRevision] = useReturnState("radar-change-revision","");
  const [section, setSection] = useReturnState<Area>("radar-section",() => teamRadar && initialWork ? "work" : teamRadar && typeof window !== "undefined" && new URL(window.location.href).searchParams.has("radar_view") ? "inbox" : "signals");
  const [workSignal,setWorkSignal] = useReturnState("radar-work-signal",initialWork??"");
  const [sourceId, setSourceId] = useState<string>();
  const [legacySignal, setLegacySignal] = useState<string>();
  const openSignal=(signalId:string)=>{setSection("signals");if(nav.modern)nav.go({tab:"intelligence",signalId,radarWorkId:undefined});else setLegacySignal(signalId);};
  const radarRoot = useRef<HTMLDivElement>(null);
  function goToArea(next: Area, focus = false) {
    if (next === section || !nav.canLeave()) return;
    if (next === "changes") setRevision("");
    setSection(next);
    if (focus) requestAnimationFrame(() => {
      radarRoot.current?.querySelector<HTMLButtonElement>(".cu-radar-destinations button[aria-pressed=true]")?.focus();
    });
  }
  return <div ref={radarRoot} className={"space-y-5 " + styles.root}>
    <RadarNavigation teamRadar={teamRadar} redesign={redesign} modern={nav.modern}
      current={section} choose={next=>goToArea(next)}/>
    {teamRadar && section==="cycles" && <R12Radar openTracks={()=>goToArea("tracks",true)} key={props.space.space_id} {...props}/>}
    {teamRadar && section==="coverage" && <R11Coverage openTracks={()=>goToArea("tracks",true)} key={props.space.space_id} {...props}/>}
    {teamRadar && section==="tracks" && <TrackMonitor key={props.space.space_id} {...props} openSignal={openSignal} openWork={id=>{setWorkSignal(id);setSection("work");}}/>}
    {teamRadar && section==="work" && <RadarWork key={props.space.space_id} {...props} userId={userId} persona={persona} openOpportunity={openOpportunity} initialSignal={workSignal} openSignal={openSignal}/>}
    {teamRadar && section === "search" && <RadarSearch {...props} openSources={()=>goToArea("sources",true)} openSignal={openSignal}/>}
    {teamRadar && section === "inbox" && <SignalInbox {...props} />}
    {section === "signals" && <SignalsPanel {...props} legacySignal={legacySignal} openChange={teamRadar && redesign ? id=>{setRevision(id);setSection("changes");} : undefined}/>}
    {teamRadar && redesign && section === "changes" && <RadarOperations {...props} mode="changes" openInbox={()=>goToArea("signals",true)} initialRevision={revision} openSource={id=>{setSourceId(id);setSection("sources");}}/>}
    {section === "sources" && <SourcePanel {...props} initialSourceId={sourceId} />}
    {teamRadar && nav.modern && section === "operations" && <R7Coverage {...props} />}
    {teamRadar && (section === "operations" || section==="settings") && <RadarOperations key={section} mode={nav.modern?(section==="settings"?"settings":"operations"):undefined} {...props} openSource={id => {setSourceId(id);setSection("sources");}} />}
    {teamRadar && !nav.modern && section === "operations" && <R7Coverage {...props} />}
    {section === "watchlists" && <WatchlistPanel {...props} />}
  </div>;
}
function SignalsPanel({ api, token, space, onExpired, onForbidden, legacySignal, openChange }: IntelligenceProps & {legacySignal?:string;openChange?:(id:string)=>void}) {
  const nav=useWorkspaceNavigation();
  const [linkedSignal,setLinkedSignal]=useState<IntelligenceSignal|null>(null);
  const [signals, setSignals] = useState<IntelligenceSignal[]>([]);
  const [loaded, setLoaded] = useState(false);
  const [selected, setSelected] = useState<string | null>(null);
  const [filter, setFilter] = useReturnState("radar-filter","");
  const [kind, setKind] = useReturnState("radar-kind","");
  const action = useCommercialAction({ onExpired, onForbidden });
  const { perform } = action;
  useEffect(() => { void perform(() => api.signals(token, space.space_id)).then((result) => { if (result) { setSignals(result.value); setLoaded(true); } }); }, [api, token, space.space_id, perform]);
  async function refresh() { const result = await perform(() => api.signals(token, space.space_id)); if (result) { setSignals(result.value); setLoaded(true); } }
  const search = useRef<HTMLInputElement>(null);
  const listing = useRef<HTMLUListElement>(null);
  const terms = filter.normalize("NFKC").trim().toLocaleLowerCase().split(/\s+/u);
  const visible = signals.filter((signal) => {
    if(kind && signal.kind !== kind)return false;
    const text=[signal.title,signal.entity?.name,signal.publisher,signal.project?.number,signal.project?.package_number].join(" ").normalize("NFKC").toLocaleLowerCase();
    return terms.every(term=>text.includes(term));
  });
  const clear = () => {setFilter("");setKind("");search.current?.focus();};
  const [showList,setShowList]=useReturnState("radar-list",false);
  function returnToList() {
    setShowList(true);
    requestAnimationFrame(()=>{
      const button=listing.current?.querySelector<HTMLButtonElement>('button[aria-pressed=true]') ?? search.current;
      button?.focus({preventScroll:true});
      button?.scrollIntoView?.({block:"nearest"});
    });
  }
  function readSignal(id:string) {
    if (nav.modern) {
      if(nav.route.signalId !== id && !nav.go({signalId:id}))return;
      if (nav.route.signalId === id) setShowList(false);
    } else {setSelected(id);setShowList(false);}
    requestAnimationFrame(()=>{
      const detail=document.getElementById("commercial-signal-detail");
      if(!detail || !listing.current) return;
      // A single visible pane on narrow screens. Keep the desktop split stationary.
      if (!listing.current.getClientRects().length) {
        detail.focus({preventScroll:true});
        detail.scrollIntoView?.({block:"start"});
      }
    });
  }
  const requested=nav.modern?nav.route.signalId:(selected??legacySignal);
  const shown=visible.find(s=>s.id===requested);
  const known=signals.some(s=>s.id===requested);
  useEffect(()=>{
    if(!requested || known || !loaded)return;
    let live=true;void perform(()=>api.signal(token,requested)).then(r=>{
      if(live)setLinkedSignal(r && r.value.id===requested && r.value.space_id===space.space_id?r.value:null);
    });return ()=>{live=false;};
  },[requested,known,loaded,space.space_id,token,api,perform]);
  const current=requested?(shown??(!known && linkedSignal?.id===requested?linkedSignal:undefined)):(visible.find(s=>s.id===selected)??visible[0]);
  return <div className={"space-y-4 "+styles.inbox} data-reading={!!requested && !!current && !showList}>
    <div className="flex flex-wrap items-start justify-between gap-3">
      <div><h2 className="text-xl font-semibold tracking-tight text-slate-900">雷达收件箱</h2><p className="mt-1.5 text-sm leading-6 text-slate-500">核对来源和原文，再记录跟进判断。</p></div>
      <button className={secondaryClass} disabled={action.busy} onClick={() => void refresh()}>刷新情报</button>
    </div>
    <Notice error={action.error} />
    <div className={styles.split}>
      <section aria-label="情报事件列表" aria-busy={!loaded && !action.error} className={styles.list}>
        <div className="space-y-3 border-b border-slate-100 p-4">
          <Field label="筛选事件或主体"><span className={styles.search}>
            <CommercialIcon name="search" size={16}/>
            <input type="search" ref={search} className={fieldClass} placeholder="关键词、来源、项目编号或包号" value={filter}
              onChange={(e) => setFilter(e.target.value)} onKeyDown={e=>{
                if(e.nativeEvent.isComposing || e.altKey || e.metaKey || e.ctrlKey || e.shiftKey) return;
                if(e.key==="ArrowDown" && visible.length){e.preventDefault(); listing.current?.querySelector("button")?.focus();}
              }}/>
          </span></Field>
          <div role="group" aria-label="情报类型" onKeyDown={e=>moveButton(e,"horizontal")} className={styles.kinds}>
            {[["", "全部"], ...Object.entries(kindLabels)].map(([key, label]) => <button key={key} aria-pressed={kind === key} className={`min-h-9 rounded-lg px-3 text-xs font-medium transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-indigo-600 ${kind === key ? "bg-indigo-50 text-indigo-800" : "text-slate-600 hover:bg-slate-100"}`} onClick={() => setKind(key)}>{label}</button>)}
          </div>
        </div>
        <div className="flex items-center justify-between border-b border-slate-100 px-4 py-2.5 text-xs text-slate-500"><span aria-live="polite">{loaded ? `${visible.length} 条可读事件` : action.error ? "未能载入情报" : "正在读取情报"}</span>{(filter || kind) && visible.length>0 ? <button type="button" onClick={clear} className={styles.clear}>清除筛选</button> : <span>按来源保留修订</span>}</div>
        {!loaded && !action.error && <div role="status" className="space-y-4 p-5"><span className="text-sm text-slate-500">正在读取当前有权访问的情报…</span>{[1, 2, 3].map((item) => <div key={item} aria-hidden="true" className="space-y-2 rounded-lg bg-slate-50 p-4"><div className="h-3 w-3/4 rounded bg-slate-200" /><div className="h-3 w-1/2 rounded bg-slate-100" /></div>)}</div>}
        {loaded && !signals.length && <div className="space-y-2 p-6"><p className="text-sm font-medium text-slate-800">当前没有可读信号</p><p className="text-sm leading-6 text-slate-500">请结合来源健康确认是尚未收录还是采集失败，不能据此判断需求不存在。</p></div>}
        {loaded && !!signals.length && !visible.length && <div className="space-y-3 p-6"><p className="text-sm font-medium text-slate-800">没有符合当前筛选的情报</p><p className="text-sm leading-6 text-slate-500">调整关键词或类型即可继续查看已收录内容。</p><button className={secondaryClass} onClick={clear}>清除筛选</button></div>}
        <ul ref={listing} className={styles.events} onKeyDown={e=>{
          if(e.key==="Escape") search.current?.focus();
          else moveButton(e,"vertical");
        }}>
          {visible.map((signal) => <li key={signal.id}>
            <button aria-controls="commercial-signal-detail" aria-pressed={current?.id === signal.id} className={`relative w-full space-y-2.5 px-4 py-4 text-left transition-colors focus-visible:z-10 focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-indigo-600 ${current?.id === signal.id ? "bg-indigo-50/60 before:absolute before:inset-y-0 before:left-0 before:w-[3px] before:bg-indigo-600" : "hover:bg-slate-50"}`} data-return-focus={"signal-"+signal.id} onClick={() => readSignal(signal.id)}>
              <span className="flex flex-wrap items-center gap-2 text-xs"><span className="rounded bg-white px-2 py-1 font-semibold text-slate-700 ring-1 ring-slate-200">{kindLabels[signal.kind]}</span>{["result", "termination"].includes(signal.notice_kind) ? <span className="font-medium text-amber-800">已结束 · 不推荐投标</span> : <span className="text-slate-500">{signal.kind === "procurement" ? noticeLabels[signal.notice_kind] ?? "公告阶段待核" : "待业务判断"}</span>}</span>
              <span className="block text-sm font-semibold leading-6 text-slate-900">{signal.title}</span>
              <span className="block text-xs leading-5 text-slate-500">{signal.entity?.name ?? "主体待核"} · 第 {signal.version} 版</span>
              <span className="flex flex-wrap justify-between gap-x-2 gap-y-1 text-xs text-slate-500"><span className="break-all">{signal.publisher || "来源待核"}</span><span>发布：{formatTime(signal.published_at)}</span></span>
              {!!signal.duplicate_signal_ids?.length && <span className="block text-xs text-slate-500">相同正文另有 {signal.duplicate_signal_ids.length} 个来源，不增加独立证据</span>}
              {signal.verification_status === "authorized_manual_source_unverified" && <span className="block text-xs text-amber-800">人工导入 · 来源待核</span>}
              {!signal.spans.length && <span className="block text-xs text-amber-800">缺少原文证据片段</span>}
              {signal.source_health === "failed" && <span className="block text-xs text-amber-800">来源最近刷新失败 · 历史内容仍需核查</span>}
            </button>
          </li>)}
        </ul>
      </section>
      {current ? <SignalDetail key={`${current.id}:${current.version}`} signal={current} returnToList={returnToList} openChange={openChange} api={api} token={token} space={space} onExpired={onExpired} onForbidden={onForbidden} /> : <section className="flex min-h-72 items-center justify-center rounded-xl border border-dashed border-slate-200 bg-white/60 p-8 text-center"><div><p className="text-sm font-medium text-slate-600">{requested?"指定情报未出现在当前可读结果或筛选内":"在这里核对情报依据"}</p><p className="mt-2 max-w-xs text-sm leading-6 text-slate-500">选择一条事件，查看原文、字段出处和变化，再记录跟进判断。</p></div></section>}
    </div>
  </div>;
}
function FactValue({ fact }: { fact?: SignalFact }) {
  return <>{fact?.value === null || fact?.value === undefined ? "未明确" : typeof fact.value === "string" ? fact.value : JSON.stringify(fact.value)}</>;
}
function SignalDetail({ signal, returnToList, api, token, space, onExpired, onForbidden, openChange }: IntelligenceProps & { signal: IntelligenceSignal;returnToList:()=>void;openChange?:(id:string)=>void }) {
  const nav=useWorkspaceNavigation();
  const [linked,setLinked]=useState<Opportunity[]|null>(null);
  const [members, setMembers] = useState<{ user_id: string; name: string }[]>([]);
  const [target, setTarget] = useState("");
  const [outcome, setOutcome] = useState<SignalOutcome>("needs_evidence");
  const [reason, setReason] = useState("");
  const [revisions, setRevisions] = useState<IntelligenceSignal[]>([]);
  const action = useCommercialAction({ onExpired, onForbidden });
  const primaryKeys = signal.kind === "policy" ? ["published_date", "effective_date", "eligibility"] : signal.kind === "procurement" ? ["buyer", "budget", "deadline"] : ["buyer", "published_date", "project_number"];
  const secondaryFacts = Object.entries(signal.facts).filter(([key]) => !primaryKeys.includes(key));
  async function feedback() { const result = await action.perform(() => api.feedback(token, signal.id, { revision_id: signal.revision_id, outcome, reason: reason.trim(), ...(outcome === "handoff" ? { target_user_id: target } : {}) })); if (result) action.setMessage("已记录对当前版本的明确反馈；转交仅为本地记录，没有向外发送消息。"); }
  async function history() { const result = await action.perform(() => api.signalRevisions(token, signal.id)); if (result) setRevisions(result.value); }
  return <section id="commercial-signal-detail" tabIndex={-1} aria-label="情报证据详情" className={styles.reader} onKeyDown={e=>{
    if(e.key==="Escape" && !e.defaultPrevented && !e.nativeEvent.isComposing && e.target instanceof HTMLElement && !e.target.closest("input, textarea, select, dialog, [role=dialog]") && e.currentTarget.querySelector("button")?.getClientRects().length) {
      e.preventDefault();returnToList();
    }
  }}>
    <button type="button" className={styles.back} onClick={returnToList}><CommercialIcon name="arrow" size={16}/>返回事件列表</button>
    <header className="space-y-3 border-b border-slate-100 p-5">
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs"><span className="font-semibold text-indigo-700">{kindLabels[signal.kind]}情报 · 第 {signal.version} 版</span><span className="rounded-md bg-amber-50 px-2.5 py-1 text-amber-900">{signal.verification_status === "authorized_manual_source_unverified" ? "人工导入，来源仍待核" : "原文陈述 · 待业务判断"}</span></div>
      <h3 className="text-lg font-semibold leading-7 tracking-tight text-slate-900">{signal.title}</h3>
      <div className="flex flex-wrap items-center justify-between gap-2"><span className="text-xs text-slate-500">来源：{signal.publisher || "待核"}</span><SafeSourceLink url={signal.url} /></div>
      <dl className="grid grid-cols-2 gap-3 text-xs"><div><dt className="text-slate-400">发布日期</dt><dd className="mt-1 text-slate-600">{formatTime(signal.published_at)}</dd></div><div><dt className="text-slate-400">收录时间</dt><dd className="mt-1 text-slate-600">{formatTime(signal.fetched_at)}</dd></div></dl>
      {["result", "termination"].includes(signal.notice_kind) && <p className="rounded-lg bg-amber-50 p-3 text-sm text-amber-900">历史/已结束信号，不推荐当前投标。</p>}
    </header>
    <div className="space-y-5 p-5">
      <Notice error={action.error} message={action.message} />
      <section aria-label="优先核对字段" className={styles.review}>
        <div className={styles.reviewTitle}>
          <h4>先核对这三项</h4>
          <span>有原文定位的字段仍需业务确认</span>
        </div>
        <dl className={styles.reviewFields}>
          {primaryKeys.map((key) => {
            const fact = signal.facts[key];
            const located = fact?.status === "supported";
            return (
              <div key={key}>
                <dt>{fieldName(factLabels, key)}</dt>
                <dd><FactValue fact={fact} /></dd>
                <dd data-located={located}>
                  <CommercialIcon name={located ? "source" : "clock"} size={14} />
                  {located ? "有原文定位" : "未知/待核"}
                </dd>
              </div>
            );
          })}
        </dl>
      </section>
      <ChangeFields signal={signal} labels={factLabels}/>
      {openChange && (signal.notice_kind==="correction" || signal.version>1) && <button className={secondaryClass} onClick={()=>openChange(signal.revision_id)}>核对本版变更事项</button>}
      {nav.modern && <div className={styles.commands}><EvidenceReader revisionApi={api} token={token} spaceId={space.space_id} signalId={signal.id} revisionId={signal.revision_id} context={signal.title} label="核对公告原文" onExpired={onExpired} onForbidden={onForbidden}/>
        <button type="button" className={secondaryClass} disabled={action.busy} onClick={async()=>{const r=await action.perform(()=>businessApi.opportunities(token,space.space_id));setLinked(r?r.value.filter(o=>o.space_id===space.space_id && o.signal_id===signal.id):null);}}>查找关联商机</button>
        {linked && !linked.length && <p>当前没有源自这条公告的可读商机。</p>}
        {linked?.map(o=><div key={o.id}><strong>{o.title}</strong> <button className={secondaryClass} data-return-focus={"coach-"+o.id} onClick={()=>nav.go({tab:"business",opportunityId:o.id,section:"presales",tool:"coaching"})}>准备首访</button> <button className={secondaryClass} onClick={()=>nav.go({tab:"business",opportunityId:o.id,section:"presales",tool:"bid"})}>核查标包</button></div>)}</div>}
      <details open={!nav.modern} className="rounded-lg border border-slate-200">
        <summary className="min-h-11 cursor-pointer px-3 py-3 text-sm font-semibold text-slate-800 focus-visible:outline-2 focus-visible:outline-indigo-600">阅读原文片段（{signal.spans.length}）</summary>
        <div className="max-h-64 space-y-4 overflow-y-auto border-t border-slate-100 p-4">{signal.spans.length ? signal.spans.map((span, index) => <blockquote key={span.id} className="border-l-2 border-indigo-200 pl-3"><p className="mb-1 text-[10px] font-medium uppercase tracking-wider text-slate-400">片段 {String(index + 1).padStart(2, "0")}{span.page_no !== null ? ` · 第 ${span.page_no} 页` : ""}</p><p className="whitespace-pre-wrap break-words text-sm leading-6 text-slate-600">{span.text}</p></blockquote>) : <p className="text-sm text-amber-800">缺少原文证据片段，先补齐资料后再判断。</p>}</div>
      </details>
      {!!secondaryFacts.length && <details className="border-b border-slate-100 pb-4"><summary className="min-h-10 cursor-pointer py-2 text-sm font-medium text-slate-600">其余原文字段（{secondaryFacts.length}）</summary><dl className="mt-2 grid gap-3 sm:grid-cols-2">{secondaryFacts.map(([key, fact]) => <div key={key} className="rounded-lg bg-slate-50 p-3"><dt className="text-xs text-slate-500">{fieldName(factLabels,key)} · {fact.status === "supported" ? "有原文定位" : "未知/待核"}</dt><dd className="mt-1 whitespace-pre-wrap break-words text-sm leading-6 text-slate-700"><FactValue fact={fact} /></dd></div>)}</dl></details>}
      {signal.attachments.length > 0 && <div className="space-y-2 rounded-lg bg-amber-50/60 p-3"><p className="text-xs font-medium text-amber-900">附件链接 · 尚未下载或解析</p><ul className="space-y-2">{signal.attachments.map((attachment) => <li key={attachment.url}><SafeSourceLink url={attachment.url} label={attachment.url} /></li>)}</ul></div>}
      {!nav.modern && <div><button className={secondaryClass} disabled={action.busy} onClick={() => void history()}>查看来源修订</button>{revisions.map((item) => <p key={item.signal_revision_id} className="mt-2 text-xs leading-5 text-slate-500">第 {item.version} 版 · 收录 {formatTime(item.fetched_at)} · {item.changed_fields?.map((key) => fieldName(factLabels,key)).join("、") || "初始或无字段变化"}</p>)}</div>}
      {canReview(space.role) && <section className="space-y-3 border-t border-slate-100 pt-5"><div><h4 className="text-sm font-semibold text-slate-900">记录你的判断</h4><p className="mt-1 text-xs leading-5 text-slate-500">反馈绑定当前原文版本；未点击不会被当作负反馈。</p></div><Field label="对这条信号的反馈"><select className={fieldClass} value={outcome} onChange={(e) => { setOutcome(e.target.value as SignalOutcome); if (e.target.value === "handoff") void action.perform(() => api.assignees(token, space.space_id)).then((result) => { if (result) setMembers(result.value); }); }}><option value="needs_evidence">待补证/继续研究</option><option value="useful">有帮助</option><option value="not_relevant">与当前范围无关</option><option value="duplicate">重复信号</option><option value="expired">已过期</option><option value="research_only">仅研究</option><option value="handoff">转交空间成员（仅本地记录）</option></select></Field>{outcome === "handoff" && <Field label="转交给"><select className={fieldClass} value={target} onChange={(e) => setTarget(e.target.value)}><option value="">请选择成员</option>{members.map((member) => <option key={member.user_id} value={member.user_id}>{member.name}</option>)}</select></Field>}<Field label="反馈理由"><textarea className={fieldClass} placeholder="说明接受、暂缓或补证的依据" maxLength={1000} rows={2} value={reason} onChange={(e) => setReason(e.target.value)} /></Field><div className={styles.feedback}><span aria-live="polite">{outcome === "handoff" && !target ? "请先选择接收成员" : !reason.trim() ? "请填写反馈理由" : "记录到当前原文版本"}</span><span>{reason.length} / 1000</span></div><button className={buttonClass} disabled={action.busy || !reason.trim() || (outcome === "handoff" && !target)} onClick={() => void feedback()}>记录反馈</button></section>}
    </div>
  </section>;
}
