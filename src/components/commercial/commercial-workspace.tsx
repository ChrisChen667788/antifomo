"use client";
import { FormEvent, useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";
import { commercialApi, CommercialApi, CommercialApiError, commercialErrorMessage, CommercialMe } from "@/lib/api/commercial";
import { intelligenceApi as defaultIntelligenceApi, IntelligenceApi } from "@/lib/api/intelligence";
import { businessApi as defaultBusinessApi, BusinessApi } from "@/lib/api/commercial-business";
import { memoryApi as defaultMemoryApi, MemoryApi } from "@/lib/api/commercial-memory";
import { IntelligencePanel } from "./intelligence-panel";
import { BusinessPanel, TodayPanel } from "./business-panel";
import { MemoryPanel } from "./memory-panel";
import { DraftsPanel } from "./drafts-panel";
import { MembersPanel, RunsPanel } from "./operations-panels";
import { ConnectorPanel } from "./connector-panel";
import { ServiceQueue } from "./service-queue";
import { QualityPanel } from "./quality-panel";
import { PortfolioPanel } from "./portfolio-panel";
import { R7Outcomes } from "./r7-outcomes";
import { PilotPanel } from "./pilot-panel";
import { MigrationPanel } from "./migration-panel";
import { ProfilePanel } from "./profile-panel";
import { canReview, Field, fieldClass, Notice, roleLabel } from "./ui";

import { isNewLayoutEnabled, preferredSpace, useNavigationSession, useWorkspaceNavigation, WorkspaceNavigationProvider } from "./workspace-navigation";
import Image from "next/image";
import { CommercialIcon, CommercialIconName } from "./icons";
import { WorkbenchEditionProvider, redesignEnabled } from "./workbench-edition";
import { EvidenceDirectory } from "./evidence-directory";
import "./commercial.css";
import "./workspace-tokens.css";
import "./workbench-edition.css";
import { TeamLogin } from "./r20-login";
import { Launcher } from "./r20-launcher";
import { R20DutyInbox } from "./r20-duty-inbox";
import "./r20-shell.css";
import "./r21.css";
import "./workspace-polish.css";
import "./workspace-refinement.css";
import "./workspace-finish.css";
import "./workspace-mobile.css";
import { RailToggle } from "./workspace-controls";
import { FollowupSession } from "./use-followup-session";
import { TeamDesk } from "./r21-desk";

type SessionState = { token: string; me: CommercialMe };
const mobileQuery = "(max-width: 800px)";
const mobileSnapshot = () => typeof window !== "undefined" && typeof window.matchMedia === "function" && window.matchMedia(mobileQuery).matches;
const serverMobileSnapshot = () => false;
function subscribeMobile(notify: () => void) {
  if (typeof window.matchMedia !== "function") return () => undefined;
  const query = window.matchMedia(mobileQuery);
  query.addEventListener("change", notify);
  return () => query.removeEventListener("change", notify);
}
const navigation = [
  { group: "业务工作", items: [
    { key: "today", label: "今日工作", icon: "today" },
    { key: "intelligence", label: "情报雷达", icon: "radar" },
    { key: "business", label: "客户与商机", icon: "business" },
    { key: "evidence", label: "依据目录", icon: "certificate", teamOnly: true },
    { key: "collaboration", label: "项目协同", icon: "people", teamOnly: true },
    { key: "service", label: "服务队列", icon: "ticket", teamOnly: true },
  ] },
  { group: "协作资产", items: [
    { key: "drafts", label: "草稿与审阅", icon: "review" },
    { key: "memory", label: "上下文与经验", icon: "memory" },
  ] },
  { group: "空间管理", items: [
    { key: "profile", label: "组织配置", icon: "settings" },
    { key: "members", label: "成员权限", icon: "members" },
    { key: "runs", label: "运行状态", icon: "runs" },
    { key: "migration", label: "旧资料迁移", icon: "import", teamOnly: true },
    { key: "quality", label: "质量与成本", icon: "quality", teamOnly: true },
    { key: "portfolio", label: "产品与商机复盘", icon: "portfolio", teamOnly: true },
    { key: "outcomes", label: "岗位成效", icon: "outcomes", teamOnly: true },
    { key: "pilot", label: "试点与交接", icon: "handoff", teamOnly: true },
  ] },
] as const satisfies ReadonlyArray<{ group: string; items: ReadonlyArray<{ key: string; label: string; icon: CommercialIconName; teamOnly?: boolean }> }>;
type NavItem = (typeof navigation)[number]["items"][number];
type Tab = NavItem["key"];
const ownerTab = (tab: string) => tab === "outcomes" || tab === "portfolio";
const tabs: NavItem[] = navigation.flatMap<NavItem>((section) => [...section.items]);
type WorkspaceProps = { api?: CommercialApi; intelligenceApi?: IntelligenceApi; businessApi?: BusinessApi; memoryApi?: MemoryApi; initialSession?: SessionState; previewMode?: boolean };
export function CommercialWorkspace(props:WorkspaceProps) {
  return <WorkspaceNavigationProvider><WorkspaceBody {...props}/></WorkspaceNavigationProvider>;
}
function WorkspaceBody({ api = commercialApi, intelligenceApi = defaultIntelligenceApi, businessApi = defaultBusinessApi, memoryApi = defaultMemoryApi, initialSession, previewMode = false }:WorkspaceProps) {
  const history = useNavigationSession();
  const nav = useWorkspaceNavigation();
  const modernLayout = useCallback((space:string) => isNewLayoutEnabled(space,previewMode || process.env.NEXT_PUBLIC_COMMERCIAL_LAYOUT === "classic" || new URL(window.location.href).searchParams.get("layout") === "classic",process.env.NEXT_PUBLIC_COMMERCIAL_PILOT_SPACES), [previewMode]);
  const [manageOpen,setManageOpen] = useState(false);
  useEffect(()=>{
    if(initialSession){const space=preferredSpace(initialSession.me.spaces.map(s=>s.space_id));history.reset(space,modernLayout(space),true);}
  },[history,initialSession,modernLayout]);
  // Intentionally memory-only. Reloading/unmounting requires authentication again.
  const [session, setSession] = useState<SessionState | null>(initialSession ?? null);
  const [spaceId, setSpaceId] = useState(()=>preferredSpace(initialSession?.me.spaces.map(s=>s.space_id) ?? []));
  const [classicRadar,setClassicRadar]=useState<{space:string;signal:string}>();
  const [classicTarget, setProjectTarget] = useState<{ opportunityId: string; assignmentId?: string; caseId?: string }>();
  const [classicTab, setTab] = useState<Tab>("today");
  const candidate = redesignEnabled(nav.modern && !previewMode, spaceId,
    process.env.NEXT_PUBLIC_COMMERCIAL_REDESIGN_SPACES,
    typeof window === "undefined" ? null : new URL(window.location.href).searchParams.get("layout"));
  const currentTab = nav.modern ? nav.route.tab : classicTab;
  const tab = (currentTab === "evidence" && !candidate ? "intelligence" : currentTab) as Tab;
  const projectTarget=nav.modern ? nav.route : classicTarget;
  const [deskLanguage, setDeskLanguage] = useState<"zh"|"en">("zh");
  const [narrow, toggleRail] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [blocked, setBlocked] = useState(false);
  const [sourceNotice, setSourceNotice] = useState("");
  const [generation, setGeneration] = useState(0);
  const authGeneration = useRef(0);
  const navigationRef = useRef<HTMLElement>(null);
  const navigationToggleRef = useRef<HTMLButtonElement>(null);
  const isMobile = useSyncExternalStore(subscribeMobile, mobileSnapshot, serverMobileSnapshot);
  const drawerOpen = !!session && menuOpen && isMobile;
  useEffect(() => {
    if (!drawerOpen || !navigationRef.current) return;
    const navigation = navigationRef.current;
    const focusable = () => Array.from(navigation.querySelectorAll<HTMLElement>('a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]')).filter((element) => element.tabIndex >= 0 && element.getClientRects().length > 0);
    const frame = requestAnimationFrame(() => (navigation.querySelector<HTMLButtonElement>('nav button[aria-current="page"]') ?? navigation.querySelector<HTMLButtonElement>("nav button") ?? focusable()[0] ?? navigation).focus());
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const keydown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.preventDefault(); event.stopPropagation(); setMenuOpen(false);
        requestAnimationFrame(() => navigationToggleRef.current?.focus());
      } else if (event.key === "Tab") {
        const elements = focusable(); const first = elements[0]; const last = elements[elements.length - 1];
        if (!first || !last) { event.preventDefault(); navigation.focus(); return; }
        const outside = !navigation.contains(document.activeElement);
        if (event.shiftKey && (document.activeElement === first || outside)) { event.preventDefault(); last.focus(); }
        else if (!event.shiftKey && (document.activeElement === last || outside)) { event.preventDefault(); first.focus(); }
      }
    };
    document.addEventListener("keydown", keydown, true);
    return () => {
      cancelAnimationFrame(frame);
      document.removeEventListener("keydown", keydown, true);
      document.body.style.overflow = previousOverflow;
    };
  }, [drawerOpen]);
  const expired = useCallback(() => {
    authGeneration.current += 1;
    history.reset("",false); setManageOpen(false);
    setSession(null); setSpaceId(""); setProjectTarget(undefined); setPassword(""); setSourceNotice(""); setBlocked(false); setError("登录已失效，请重新登录。当前空间内容已清空。");
  }, [history]);
  const forbidden = useCallback((scope?: "source") => {
    setProjectTarget(undefined);
    history.reset(spaceId,modernLayout(spaceId),false,{tab:scope === "source" ? "business" : "today"}); setManageOpen(false);
    if (scope === "source") {
      setSourceNotice("资料来源的阅读权限已变化，已关闭相关内容。可继续办理其他获准商机。");
      setTab("business"); setMenuOpen(false);
      // Remount to discard the previous project's forms, quotes, lists and in-flight reads.
      setGeneration(value => value + 1);
      return;
    }
    authGeneration.current += 1;
    setSourceNotice(""); setBusy(false); setBlocked(true); setError("当前权限不足或已被撤销。空间内容已隐藏，请刷新权限后继续。");
  }, [history,spaceId,modernLayout]);
  async function login(event: FormEvent) {
    event.preventDefault(); setBusy(true); setError("");
    const attempt = ++authGeneration.current;
    try {
      const result = await api.login(username.trim(), password);
      const me = await api.me(result.access_token);
      if (attempt !== authGeneration.current) return;
      const authorizedSpace=preferredSpace(me.spaces.map(s=>s.space_id));
      history.reset(authorizedSpace,modernLayout(authorizedSpace),true);
      if(deskLanguage==="en" && !previewMode && history.entry.route.tab!=="collaboration")
        history.reset(authorizedSpace,modernLayout(authorizedSpace),false,{tab:"collaboration"});
      if(ownerTab(history.entry.route.tab) && me.spaces.find(s=>s.space_id===authorizedSpace)?.role!=="owner") history.reset(authorizedSpace,modernLayout(authorizedSpace));
      setManageOpen(navigation[2].items.some(item=>item.key===history.entry.route.tab));
      setTab(deskLanguage==="en" ? "collaboration" : "today"); setSession({ token: result.access_token, me }); setSpaceId(authorizedSpace); setPassword(""); setSourceNotice(""); setBlocked(false); setGeneration((value) => value + 1);
    } catch (failure) {
      if (attempt === authGeneration.current) { setSession(null); setPassword(""); setError(failure instanceof CommercialApiError && failure.status === 401 ? "账号或密码无效、账号暂被锁定，或会话已过期。请确认后重试。" : commercialErrorMessage(failure)); }
    } finally { if (attempt === authGeneration.current) setBusy(false); }
  }
  const followupGuard = useRef<(() => boolean) | null>(null);
  const sessionKey = JSON.stringify([session?.me.user_id, spaceId, generation, blocked]);
  function confirmSessionChange() {
    if (!history.canLeave()) return false;
    return !followupGuard.current?.() || window.confirm(deskLanguage === "en"
      ? "This will clear unsaved follow-up drafts in this tab. Continue?"
      : "本次操作会清除当前标签页内未保存的跟进草稿。确定继续？");
  }
  async function logout() {
    if(!confirmSessionChange()) return;
    const previous = session;
    history.reset("",false); setManageOpen(false);
    authGeneration.current += 1;
    setSession(null); setSpaceId(""); setProjectTarget(undefined); setPassword(""); setSourceNotice(""); setBlocked(false); setError("");
    if (previous) {
      try { await api.logout(previous.token); } catch { setError("本页已退出并清空凭据，但服务器撤销未确认；该会话将按服务器期限失效。"); }
    }
  }
  async function refreshPermissions() {
    if (!session || !confirmSessionChange()) return;
    const attempt = authGeneration.current;
    setBusy(true); setError("");
    try {
      const me = await api.me(session.token);
      if (attempt !== authGeneration.current) return;
      const location=me.spaces.some(s=>s.space_id===spaceId)?spaceId:me.spaces[0]?.space_id??"";
      const nextTab=tab==="collaboration" ? "collaboration" : "today";
      history.reset(location,modernLayout(location),false,{tab:nextTab}); setTab(nextTab); setProjectTarget(undefined); setManageOpen(false);
      setSourceNotice(""); setSession({ token: session.token, me }); setSpaceId(location); setBlocked(false); setGeneration((value) => value + 1);
    } catch (failure) {
      if (attempt !== authGeneration.current) return;
      if (failure instanceof CommercialApiError && failure.status === 401) expired();
      else { setError(commercialErrorMessage(failure)); setBlocked(true); }
    } finally { setBusy(false); }
  }
  const space = session?.me.spaces.find((value) => value.space_id === spaceId);
  const props = session && space ? { api, token: session.token, space, onExpired: expired, onForbidden: forbidden } : null;
  const descriptions: Record<Tab, string> = {
    collaboration: "在同一商机中协同处理团队、报价、交付和伙伴请求。",
    service: "按负责人和合同时限跟进工单，回查上次处理与验证记录。",
    evidence: "按公告、发布单位和标包查找可读依据。",
    quality: "核对任务样本、耗时、失败原因及费用来源。",
    portfolio: "从商机缺口核对产品优先级，按同一批商机跟踪进展。",
    outcomes: "按岗位回查试点观察、成对用时和实际费用。",
    pilot: "登记试点范围、岗位反馈、扩大决定与空间退出。",
    today: "先看业务价值与下一步，再决定把时间投入哪里。",
    intelligence: "发现值得跟进的变化，让每个判断都有出处。",
    business: "从需求发现到方案验证，持续保留人工决策。",
    drafts: "让事实、假设与建议在对外使用前得到复核。",
    memory: "个人上下文与团队经验，各自保留清晰的使用范围。",
    profile: "定义研究范围与供给能力，形成团队共同的判断基线。",
    members: "为每位协作者设置明确的工作范围与权限。",
    migration: "将获准使用的旧资料迁入当前空间，并核对批次记录。",
    runs: "查看处理进展、失败原因和需要人工核对的任务。",
  };
  const personaLabel = ({ sales: "销售", sa: "方案架构师", product: "商业化产品", delivery: "交付", service: "服务" } as Record<string, string>)[session?.me.persona ?? ""] ?? "团队成员";
  const workbenchLabels: Partial<Record<Tab,string>> = { today: "工作队列", business: "商机档案", service: "交付与服务" };
  const activeTab = tabs.find(item => item.key === tab);
  const title = (candidate && workbenchLabels[tab]) || activeTab?.label || "今日工作";
  function navigate(next: Tab) {
    if (blocked || (!nav.modern && !history.canLeave())) return;
    setClassicRadar(undefined);
    if(nav.modern) nav.go({tab:next,radarWorkId:undefined,opportunityId:next==="collaboration"?nav.route.opportunityId:undefined,signalId:undefined});
    else {setTab(next);setProjectTarget(undefined);}
    setSourceNotice(""); setMenuOpen(false);
    if(!nav.modern) requestAnimationFrame(() => document.getElementById("commercial-content")?.focus({ preventScroll: true }));
  }
  function openRadarWork(signalId:string) {
    if (blocked || (!nav.modern && !history.canLeave())) return;
    if(nav.modern) nav.go({tab:"intelligence",radarWorkId:signalId,signalId:undefined});
    else if(space) {setClassicRadar({space:space.space_id,signal:signalId});setTab("intelligence");}
    setMenuOpen(false);setSourceNotice("");
  }
  function openProject(opportunityId:string,assignmentId?:string,caseId?:string) {
    if (blocked || (!nav.modern && !history.canLeave())) return;
    if(nav.modern) nav.go({tab:"business",opportunityId,assignmentId,caseId,section:caseId ? "delivery" : "overview",tool:caseId ? (candidate ? "fulfillment" : "service") : undefined});
    else { setProjectTarget({opportunityId,assignmentId,caseId}); setTab("business"); }
    setMenuOpen(false); setSourceNotice("");
  }
  function toggleNavigation() {
    setMenuOpen(!menuOpen);

  }
  function closeNavigation() {
    setMenuOpen(false);
    requestAnimationFrame(() => navigationToggleRef.current?.focus());
  }
  const destinations = navigation.flatMap(section => section.items
    .filter(item => (item.key !== "evidence" || candidate) && !(previewMode && "teamOnly" in item) && (!ownerTab(item.key) || space?.role === "owner"))
    .map(item => ({...item, label:(candidate && workbenchLabels[item.key]) || item.label, group:section.group})));
  const brand = <><Image src="/icon.svg" width={32} height={32} alt="" aria-hidden="true" className="shrink-0" unoptimized /><span>Anti-FOMO</span></>;
  if(session && !previewMode && (tab==="collaboration" || (deskLanguage==="en" && (blocked || !space)))) {
    return <FollowupSession key={sessionKey} api={api} hasDrafts={followupGuard}><TeamDesk key={spaceId+":"+generation} token={session.token} me={session.me} space={space} busy={busy} blocked={blocked} lang={deskLanguage}
      onLanguage={setDeskLanguage} onExpired={expired} onForbidden={forbidden}
      initialProject={classicTarget?.opportunityId}
      onExit={() => {
        if (nav.modern && !blocked && space) {
          if (!nav.go({ tab: "today" })) return;
        } else {
          if (!history.canLeave()) return;
          history.reset(spaceId,modernLayout(spaceId));
        }
        setDeskLanguage("zh");
        setProjectTarget(undefined);
        setTab("today");
      }}
      onLogout={logout} onRefresh={refreshPermissions}
      onSwitch={(id)=>{if(!blocked && !busy && confirmSessionChange() && session.me.spaces.some(s=>s.space_id===id)){
        history.reset(id,modernLayout(id),false,{tab:"collaboration"});setSpaceId(id);setProjectTarget(undefined);setTab("collaboration");setSourceNotice("");
      }}}/></FollowupSession>;
  }
  return <FollowupSession key={sessionKey} api={api} hasDrafts={followupGuard}><WorkbenchEditionProvider value={candidate}><div className="commercial-shell" data-commercial-milestone={session && space && !blocked && !previewMode ? "2.126" : undefined} data-workbench={candidate ? "2.36.2" : nav.modern ? "2.36.1" : undefined}>
    <a className="cu-skip" href="#commercial-content" tabIndex={drawerOpen ? -1 : undefined}>跳到主要内容</a>
    {previewMode && <div className="cu-preview-bar" inert={drawerOpen}><span><strong>R3 · 交互预览</strong>　合成资料 · 操作仅保留在当前页面 · 不连接外部服务</span><div className="flex gap-2"><button onClick={() => window.location.reload()}>重置预览</button><a href="/commercial">进入真实工作台</a></div></div>}
    {!session ? <TeamLogin lang={deskLanguage} switchLanguage={previewMode?undefined:()=>{setDeskLanguage(deskLanguage==="zh"?"en":"zh");setError("");}} brand={brand} user={username} setUser={setUsername} password={password} setPassword={setPassword} busy={busy} error={error} onLogin={login}/> : <div className="cu-frame" data-narrow={narrow || undefined}>
      {drawerOpen && <button tabIndex={-1} className="cu-nav-overlay" aria-label="关闭导航遮罩" onClick={closeNavigation} />}
      <aside ref={navigationRef} tabIndex={-1} role={drawerOpen ? "dialog" : undefined} aria-modal={drawerOpen || undefined} aria-label={drawerOpen ? "工作台导航" : undefined} className="cu-sidebar" id="commercial-navigation" data-open={menuOpen} onKeyDown={(event) => { if (event.key === "Escape") closeNavigation(); }}><button className="cu-mobile-close" aria-label="收起工作台导航" onClick={closeNavigation}>收起导航<CommercialIcon name="chevron" size={14} /></button><button type="button" className="cu-brand" aria-label="Anti-FOMO 返回首页" onClick={()=>navigate("today")}>{brand}</button>{!nav.modern && <p className="cu-brand-sub">COMMERCIAL INTELLIGENCE</p>}
        <div className="cu-space"><Field label="当前工作空间"><select className={fieldClass} value={spaceId} disabled={busy || blocked} onChange={(e) => { if(busy || blocked || !confirmSessionChange()) return; const nextTab=ownerTab(tab) && session.me.spaces.find(s=>s.space_id===e.target.value)?.role!=="owner"?"today":tab; history.reset(e.target.value,modernLayout(e.target.value),false,{tab:nextTab}); setTab(nextTab); setManageOpen(false); setSpaceId(e.target.value); setProjectTarget(undefined); setSourceNotice(""); setBlocked(false); setError(""); }}>{session.me.spaces.map((item) => <option key={item.space_id} value={item.space_id}>{item.name}</option>)}</select></Field></div>
        {space && !blocked && <nav aria-label="商业工作台功能">{navigation.map((group) => <div key={group.group} className="cu-nav-group">{nav.modern && group.group==="空间管理" ? <button className="cu-nav-button cu-admin-toggle" title="空间管理" aria-label="空间管理" aria-expanded={manageOpen} onClick={()=>setManageOpen(v=>!v)}><CommercialIcon name="settings" /><span>{group.group}</span><CommercialIcon name="chevron" size={14}/></button> : <p>{group.group}</p>}{(!nav.modern || group.group!=="空间管理" || manageOpen) && group.items.filter((item) => (item.key !== "evidence" || candidate) && !(previewMode && "teamOnly" in item) && (!ownerTab(item.key) || space.role === "owner")).map(({key, label, icon}) => <button key={key} title={(candidate && workbenchLabels[key]) || label} aria-pressed={tab === key} aria-current={tab === key ? "page" : undefined} className="cu-nav-button" onClick={() => navigate(key)}><CommercialIcon name={icon} /><span>{(candidate && workbenchLabels[key]) || label}</span></button>)}</div>)}</nav>}
        <div className="cu-user"><div className="cu-user-line"><span className="cu-avatar">{personaLabel.slice(0,1)}</span><div><p className="text-xs font-semibold">{personaLabel}</p><small>{previewMode ? "演示身份 · 合成空间" : "团队工作空间"}</small></div></div><div className="cu-user-actions"><button disabled={busy} onClick={() => void refreshPermissions()}><CommercialIcon name="refresh" size={15}/>刷新空间权限</button><button onClick={() => void logout()}><CommercialIcon name="logout" size={15}/>退出登录</button></div></div>
      </aside>
      <div className="cu-main" inert={drawerOpen}><header className="cu-topbar"><div className="cu-breadcrumb"><RailToggle narrow={narrow} onChange={()=>toggleRail(v=>!v)}/><button ref={navigationToggleRef} aria-label={menuOpen ? "收起工作台导航" : "展开工作台导航"} aria-expanded={menuOpen} aria-controls="commercial-navigation" className="cu-mobile-toggle" onClick={toggleNavigation}><CommercialIcon name="menu" /></button><span>{nav.modern ? space?.name : "工作空间"}</span><CommercialIcon name="chevron" size={12} /><strong>{title}</strong></div><div className="cu-topbar-meta">
      {space && !blocked && nav.modern && !previewMode && <Launcher<Tab> key={spaceId} entries={destinations} go={key=>{navigate(key);if(navigation[2].items.some(item=>item.key===key))setManageOpen(true);}}/>}
      {!nav.modern && <span>AI 行业 / 企业数字化</span>}{space && <span className="cu-pill">当前权限：{roleLabel[space.role]}</span>}</div></header>
      <main id="commercial-content" tabIndex={-1} className="cu-content" data-page={tab}>{!(nav.modern && tab==="business" && projectTarget?.opportunityId) && <div className="cu-page-heading"><div><h1>{nav.modern && activeTab && <span className="cu-heading-mark" aria-hidden="true"><CommercialIcon name={activeTab.icon} size={21} /></span>}{title}</h1>{!nav.modern && <p>{descriptions[tab]}</p>}</div></div>}<Notice error={error} message={blocked ? "" : sourceNotice} />
        {!space && <p className="rounded-xl bg-amber-50 p-4 text-sm text-amber-800">当前账号尚无可访问空间，请联系空间负责人分配权限。</p>}
        {space && !blocked && <div key={spaceId + ":" + generation + ":" + tab}>
          {props && tab === "today" && !previewMode && canReview(props.space.role) &&
            <R20DutyInbox token={props.token} spaceId={props.space.space_id} userId={session.me.user_id} onExpired={expired} onForbidden={forbidden}/>}
          {props && tab === "today" && <TodayPanel {...props} api={businessApi} userId={session.me.user_id} onOpen={openProject} onNavigate={(target) => navigate(target)} />}
          {props && tab === "intelligence" && <IntelligencePanel {...props} initialWork={nav.modern?nav.route.radarWorkId:(classicRadar?.space===props.space.space_id?classicRadar.signal:undefined)} openOpportunity={openProject} userId={session.me.user_id} persona={session.me.persona} api={intelligenceApi} teamRadar={!previewMode} />}
          {props && tab === "business" && <BusinessPanel {...props} onRadarWork={openRadarWork} persona={session.me.persona} teamProjects={!previewMode} onGoReviews={()=>navigate("drafts")} api={businessApi} intelligenceApi={intelligenceApi} workspaceApi={api} userId={session.me.user_id} initialOpportunityId={projectTarget?.opportunityId} initialAssignmentId={projectTarget?.assignmentId} initialCaseId={projectTarget?.caseId} />}
          {props && candidate && tab === "evidence" && <EvidenceDirectory {...props} spaceId={spaceId} api={intelligenceApi} />}
          {props && tab === "memory" && !previewMode && <ConnectorPanel {...props} />}
          {props && tab === "memory" && <MemoryPanel {...props} api={memoryApi} intelligenceApi={intelligenceApi} workspaceApi={api} onGoReviews={() => navigate("drafts")} />}
          {props && !previewMode && tab === "service" && <ServiceQueue {...props} userId={session.me.user_id} onOpen={(opportunityId, caseId) => openProject(opportunityId,undefined,caseId)} />}
          {props && !previewMode && tab === "quality" && <QualityPanel {...props} />}
          {props && !previewMode && tab === "portfolio" && space?.role === "owner" && <PortfolioPanel {...props} onOpen={openProject} />}
          {props && !previewMode && tab === "outcomes" && space?.role === "owner" && <R7Outcomes {...props} onOpen={opportunityId => openProject(opportunityId)} />}
          {props && !previewMode && tab === "pilot" && <PilotPanel {...props} persona={session.me.persona} userId={session.me.user_id} />}
          {props && tab === "drafts" && <DraftsPanel {...props} />}
          {props && tab === "profile" && <ProfilePanel {...props} />}
          {props && tab === "members" && <MembersPanel {...props} />}
          {props && tab === "migration" && !previewMode && <MigrationPanel {...props} userId={session.me.user_id} />}
          {props && tab === "runs" && <RunsPanel {...props} />}
        </div>}
      </main></div>
    </div>}
  </div></WorkbenchEditionProvider></FollowupSession>;
}
