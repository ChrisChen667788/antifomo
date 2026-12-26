"use client";
import styles from "./radar-navigation.module.css";
import { OfficialSourceCatalog } from "./source-catalog";
import { MaterialIntake } from "./r8-material-intake";
import { FormEvent, useEffect, useRef, useState } from "react";
import { CommercialSpace } from "@/lib/api/commercial";
import { IntelligenceApi, IntelligenceSource, SourceCreate, SourceConfig, SourceHealth, SourceKind, SourceStatus, Watchlist } from "@/lib/api/intelligence";
import { AuthBoundary, useCommercialAction, useIdempotency } from "./use-commercial-action";
import { buttonClass, canEdit, Field, fieldClass, lines, Notice, Panel, secondaryClass } from "./ui";

export type IntelligenceProps = { api: IntelligenceApi; token: string; space: CommercialSpace } & AuthBoundary;
const kinds: Record<SourceKind, string> = { industry: "行业资讯", company: "企业发布", policy: "正式政策", procurement: "采购公告" };
const statuses: Record<SourceStatus, string> = { draft: "待确认", active: "已启用", paused: "已暂停" };
export function formatTime(value?: string | null) { if (!value) return "未知"; const time = new Date(value); return Number.isNaN(time.valueOf()) ? "时间待核" : time.toLocaleString("zh-CN"); }
const receiptNames = new Map([
  ["manual_captured","已人工收录"], ["never_fetched","尚未采集"], ["success","采集成功"],
  ["captured","已收录"], ["failed","采集失败"], ["queued","等待采集"],
  ["running","采集中"], ["partial","部分成功"], ["skipped","已跳过"], ["unchanged","无变化"],
]);
const receipt = (status:string) => receiptNames.get(status) ?? status;

export function SourcePanel(props: IntelligenceProps & { initialSourceId?: string }) {
  const { api, token, space, onExpired, onForbidden } = props;
  const [sources, setSources] = useState<IntelligenceSource[]>([]);
  const [selected, setSelected] = useState<string | null>(props.initialSourceId ?? null);
  const [creating, setCreating] = useState(false);
  const [loaded, setLoaded] = useState(false);
  const action = useCommercialAction({ onExpired, onForbidden });
  const { perform } = action;
  useEffect(() => {
    void perform(() => api.sources(token, space.space_id)).then((result) => { if (result) { setSources(result.value); setLoaded(true); } });
  }, [api, token, space.space_id, perform]);
  async function refresh() { const result = await perform(() => api.sources(token, space.space_id)); if (result) { setSources(result.value); setLoaded(true); } }
  function replace(source: IntelligenceSource) { setSources((old) => [source, ...old.filter((item) => item.id !== source.id)]); setSelected(source.id); setCreating(false); }
  const current = sources.find((source) => source.id === selected);
  const [query,setQuery]=useState("");
  const editor=useRef<HTMLDivElement>(null);
  const list=useRef<HTMLUListElement>(null);
  const search=useRef<HTMLInputElement>(null);
  const matches = sources.filter(source=>{
    const index=[source.name,source.config.entry_url,kinds[source.config.kind],statuses[source.status]].join(" ").normalize("NFKC").toLowerCase();
    return query.normalize("NFKC").trim().toLowerCase().split(/\s+/u).every(word=>index.includes(word));
  });
  function openEditor(id:string|null) {
    setCreating(!id);
    setSelected(id);
    requestAnimationFrame(()=>{
      editor.current?.focus({preventScroll:true});
      editor.current?.scrollIntoView?.({block:"start"});
    });
  }
  return <div className="space-y-5"><Panel title="来源与健康" description="只登记官方或已获授权的来源。启用配置不等于采集成功；最近失败和缺失原文会单独标明。">
    <div className="flex flex-wrap gap-2"><button className={secondaryClass} disabled={action.busy} onClick={() => void refresh()}>刷新来源</button>{space.role === "owner" && <button className={buttonClass} onClick={() => openEditor(null)}>登记来源</button>}</div>
    <OfficialSourceCatalog token={token} space={space} onSaved={replace} onExpired={onExpired} onForbidden={onForbidden} />
    <Notice error={action.error} message={action.message} />
    {loaded && !sources.length && <p className="py-4 text-sm text-slate-500">尚未登记可读来源。</p>}
    {(sources.length>1 || query) && <div className={styles.sourceSearch}>
      <input ref={search} aria-label="筛选来源" type="search" className={fieldClass} value={query}
        placeholder="来源名称、网址、类型或状态"
        onKeyDown={e=>{if(!e.nativeEvent.isComposing && e.key==="ArrowDown" && matches.length){e.preventDefault();list.current?.querySelector("button")?.focus();}}}
        onChange={e=>setQuery(e.target.value)}/>
      <span role="status">{matches.length ? matches.length+" 个来源":"没有匹配的来源"}</span>
      {query && <button type="button" className={secondaryClass} onClick={()=>{setQuery("");search.current?.focus();}}>清除筛选</button>}
    </div>}
    <ul ref={list} className={"mt-4 grid gap-3 md:grid-cols-2 "+styles.sourceList}>{matches.map((source) => <li key={source.id}><button className={`w-full rounded-xl border p-4 text-left ${selected === source.id ? "border-teal-500 bg-teal-50" : "border-slate-200"}`} aria-pressed={selected === source.id} onClick={() => openEditor(source.id)}><span className="font-medium">{source.name}</span><span className="ml-2 text-xs text-slate-500">{statuses[source.status]} · {kinds[source.config.kind]} · 第 {source.revision} 版</span><span className="mt-2 block text-xs text-slate-600">最近状态：{source.health.last_status ? receipt(source.health.last_status) : "尚无采集回执"} · 最近成功：{formatTime(source.health.last_success_at)}</span>{source.health.error_code && <span className="mt-1 block text-sm text-amber-800">失败原因：{source.health.error_code}</span>}{source.access_revoked && <span className="block text-sm text-rose-700">来源访问已撤销</span>}</button></li>)}</ul>
  </Panel>{(creating || current) && <div ref={editor} tabIndex={-1} className={styles.sourceEditor}>
    <button type="button" className={styles.clear} onClick={()=>{
      const back=list.current?.querySelector<HTMLButtonElement>('button[aria-pressed=true]') ?? search.current ?? list.current?.closest("section")?.querySelector("button");
      back?.focus({preventScroll:true});back?.scrollIntoView?.({block:"center"});
    }}>↑ 返回来源列表</button>
    {creating && <SourceEditor {...props} onSaved={replace} />}{current && !creating && <SourceEditor key={`${current.id}:${current.revision}`} {...props} source={current} onSaved={replace} />}</div>}</div>;
}
function SourceEditor({ api, token, space, source, onSaved, onExpired, onForbidden }: IntelligenceProps & { source?: IntelligenceSource; onSaved: (source: IntelligenceSource) => void }) {
  const [health, setHealth] = useState<SourceHealth | null>(null);
  const [name, setName] = useState(source?.name ?? "");
  const [column, setColumn] = useState(source?.config.column_name ?? "");
  const [paths, setPaths] = useState(source?.config.path_prefixes?.join("\n") ?? "");
  const [operator, setOperator] = useState(source?.config.operator_id ?? "");
  const [members, setMembers] = useState<{user_id: string; name: string; role: string}[]>([]);
  const [entry, setEntry] = useState(source?.config.entry_url ?? "");
  const [hosts, setHosts] = useState(source?.config.approved_domains.join("\n") ?? "");
  const [kind, setKind] = useState<SourceKind>(source?.config.kind ?? "policy");
  const [parser, setParser] = useState<SourceConfig["parser_key"]>(source?.config.parser_key ?? "html");
  const [originMode, setOriginMode] = useState<NonNullable<SourceConfig["origin_mode"]>>(source?.config.origin_mode ?? "registered_column");
  const [authorization, setAuthorization] = useState(source?.config.authorization_ref ?? "");
  const [scope, setScope] = useState<NonNullable<SourceConfig["readable_scope"]>>(source?.config.readable_scope ?? "body_only");
  const [method, setMethod] = useState<NonNullable<SourceConfig["collection_method"]>>(source?.config.collection_method ?? "both");
  const [audience, setAudience] = useState<"space" | "owner">(source?.config.audience ?? "space");
  const [status, setStatus] = useState<SourceStatus>(source?.status ?? "draft");
  const [revoked, setRevoked] = useState(source?.access_revoked ?? false);
  const [interval, setInterval] = useState(source?.config.interval_minutes ?? 1440);
  const [pages, setPages] = useState(source?.config.max_pages ?? 1);
  const [items, setItems] = useState(source?.config.max_items ?? 10);
  const [bytes, setBytes] = useState(source?.config.max_bytes ?? 262144);
  const [importTitle, setImportTitle] = useState("");
  const [importUrl, setImportUrl] = useState("");
  const [importBody, setImportBody] = useState("");
  const [importDate, setImportDate] = useState("");
  const [importAuth, setImportAuth] = useState("");
  const action = useCommercialAction({ onExpired, onForbidden });
  const keyFor = useIdempotency();
  const { perform, error: memberError } = useCommercialAction({onExpired, onForbidden});
  useEffect(() => {
    if (space.role === "owner") void perform(() => api.assignees(token, space.space_id)).then(result => {
      if (result) setMembers(result.value);
    });
  }, [api, token, space.space_id, space.role, perform]);
  const importKey = useIdempotency();
  const fetchKey = useIdempotency();
  const [fetchAttempt, setFetchAttempt] = useState(0);
  async function save(event: FormEvent) {
    event.preventDefault();
    const value = { name: name.trim(), column_name: column.trim(), path_prefixes: lines(paths), operator_id: operator || null, entry_url: entry.trim(), approved_domains: lines(hosts), kind, parser_key: parser, authorization_ref: authorization.trim(), readable_scope:scope, collection_method:originMode === "registered_column" ? method : "authorized_import" as const, origin_mode: originMode, audience, status, interval_minutes: interval, max_pages: pages, max_items: items, max_bytes: bytes };
    const result = await action.perform(() => source ? api.updateSource(token, source.id, { ...value, expected_revision: source.revision, access_revoked: revoked }) : api.createSource(token, { ...value, space_id: space.space_id, idempotency_key: keyFor(value) } as SourceCreate));
    if (result) onSaved(result.value);
  }
  async function loadHealth() {
    if (!source) return;
    const result = await action.perform(() => api.health(token, source.id));
    if (result) setHealth(result.value);
  }
  async function fetchNow() {
    if (!source) return;
    const result = await action.perform(() => api.fetchSource(token, source.id, { idempotency_key: fetchKey({ source: source.id, attempt: fetchAttempt }) }));
    if (result) { action.setMessage(`刷新已登记，运行状态：${receipt(result.value.status)}。请到运行记录或刷新来源查看结果。`); setFetchAttempt((old) => old + 1); }
  }
  async function importText(event: FormEvent) {
    event.preventDefault(); if (!source) return;
    const value = { url: importUrl.trim(), title: importTitle.trim(), body: importBody, authorization_ref: importAuth.trim(), ...(importDate ? { published_at: new Date(importDate).toISOString() } : {}) };
    const result = await action.perform(() => api.importSource(token, source.id, { ...value, idempotency_key: importKey(value) }));
    if (result) action.setMessage(`导入回执：收录 ${result.value.captured} 条。请在雷达核对证据与字段；导入不代表业务事实已核实。`);
  }
  return <Panel title={source ? `${source.name} · 来源配置` : "登记来源"} description="批准域名按完整主机名填写；仅保存授权依据或服务端凭据引用，不填写密码和令牌。">
    <Notice error={action.error || memberError} message={action.message} /><form onSubmit={save}><fieldset disabled={space.role !== "owner" || action.busy} className="space-y-4">
      <legend>基本信息</legend>
      <div className="grid gap-4 md:grid-cols-2"><Field label="来源名称"><input required maxLength={120} className={fieldClass} value={name} onChange={(e) => setName(e.target.value)} /></Field><Field label="入口网址"><input required type="url" className={fieldClass} value={entry} onChange={(e) => setEntry(e.target.value)} /></Field><Field label="来源类型"><select className={fieldClass} value={kind} onChange={(e) => setKind(e.target.value as SourceKind)}>{Object.entries(kinds).map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select></Field><Field label="采集方式"><select className={fieldClass} value={parser} onChange={(e) => setParser(e.target.value as typeof parser)}><option value="html">通用静态正文</option><option value="rss">RSS订阅</option><option value="ccgp">中国政府采购网静态模板</option><option value="ggzy">全国公共资源交易静态模板</option><option value="gov_policy">国务院政策静态模板</option><option value="hebut">河北工业大学采购公告</option><option value="tibet_nr">西藏自然资源厅公示公告</option><option value="shenzhen_hsa">深圳医保局政府采购</option></select></Field></div>
      <h4>授权范围与执行人</h4>
      <Field label="批准域名（每行一个完整主机名）"><textarea required rows={2} className={fieldClass} value={hosts} onChange={(e) => setHosts(e.target.value)} placeholder="例如：www.example.gov.cn" /></Field><Field label="授权或公开来源依据"><input required className={fieldClass} value={authorization} onChange={(e) => setAuthorization(e.target.value)} /></Field>
      <div className="grid gap-4 md:grid-cols-2">
        <Field label="获准栏目"><input className={fieldClass} value={column} onChange={e=>setColumn(e.target.value)} placeholder="如交易公告／采购更正" /></Field>
        <Field label="栏目运营负责人"><select className={fieldClass} value={operator} onChange={e=>setOperator(e.target.value)}>
          <option value="">来源登记人</option>{members.filter(m=>(m.role === "owner" || m.role === "editor") && (audience !== "owner" || m.user_id === source?.owner_id)).map(m=><option key={m.user_id} value={m.user_id}>{m.name}</option>)}
        </select></Field>
        <Field label="获准路径（每行一条目录或页面，留空沿用登记域名）"><textarea className={fieldClass} value={paths} onChange={e=>setPaths(e.target.value)} placeholder="/notices" /></Field>
      </div>
      <h4>读者与采集频率</h4>
      <div className="grid gap-4 md:grid-cols-3"><Field label="来源状态"><select className={fieldClass} value={status} onChange={(e) => setStatus(e.target.value as SourceStatus)}>{Object.entries(statuses).map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select></Field><Field label="可读范围"><select className={fieldClass} value={audience} onChange={(e) => setAudience(e.target.value as "space" | "owner")}><option value="space">当前空间成员</option><option value="owner">仅来源负责人</option></select></Field><Field label="刷新间隔（分钟）"><input required type="number" min={5} max={10080} className={fieldClass} value={interval} onChange={(e) => setInterval(Number(e.target.value))} /></Field></div>
      <Field label="材料进入团队的途径"><select className={fieldClass} value={originMode} onChange={e => setOriginMode(e.target.value as typeof originMode)}>
        <option value="registered_column">登记栏目</option><option value="known_link">已知公开链接补录</option>
        <option value="member_submission">成员主动提交</option><option value="authorized_push">获授权的上游接口推送</option>
      </select></Field>
      {originMode === "known_link" && <p>补录时须使用此处登记的同一条原文链接。</p>}
      {originMode === "authorized_push" && <p>由指定执行成员通过已登录的来源导入接口推送。未指定时由来源负责人执行。</p>}
      <div className="grid gap-4 sm:grid-cols-2"><Field label="获准收录的内容"><select className={fieldClass} value={scope} onChange={e=>setScope(e.target.value as typeof scope)}><option value="body_only">仅正文</option><option value="body_and_attachments">正文与附件</option></select></Field><Field label="获准采集方式"><select className={fieldClass} disabled={originMode !== "registered_column"} value={originMode === "registered_column" ? method : "authorized_import"} onChange={e=>setMethod(e.target.value as typeof method)}><option value="both">登记采集和授权导入</option><option value="registered_http">仅登记采集</option><option value="authorized_import">仅授权导入</option></select></Field></div>
      <details><summary className="cursor-pointer text-sm text-slate-500">单次读取上限</summary><div className="mt-3 grid gap-3 md:grid-cols-3"><Field label="最多页面"><input type="number" required min={1} max={5} className={fieldClass} value={pages} onChange={(e) => setPages(Number(e.target.value))} /></Field><Field label="最多条目"><input type="number" required min={1} max={30} className={fieldClass} value={items} onChange={(e) => setItems(Number(e.target.value))} /></Field><Field label="最多字节"><input type="number" required min={1024} max={262144} className={fieldClass} value={bytes} onChange={(e) => setBytes(Number(e.target.value))} /></Field></div></details>
      {source && <label className="flex items-center gap-2 text-sm text-rose-800"><input type="checkbox" checked={revoked} onChange={(e) => setRevoked(e.target.checked)} />撤销此来源及其资料的访问权限</label>}
      {space.role === "owner" && <button type="submit" className={buttonClass}>保存来源配置</button>}
    </fieldset></form>
    {source && <div className="mt-5 border-t border-slate-200 pt-4"><p className="mb-3 text-sm text-slate-600">最近成功：{formatTime(source.health.last_success_at)} · 下次计划：{formatTime(source.health.next_due_at)}</p><button type="button" className={`${secondaryClass} mr-2`} disabled={action.busy} onClick={() => void loadHealth()}>查看采集回执</button>{canEdit(space.role) && <button className={secondaryClass} disabled={action.busy || source.status !== "active" || source.access_revoked || source.config.collection_method === "authorized_import"} onClick={() => void fetchNow()}>请求只读刷新</button>}
      {canEdit(space.role) && source.config.collection_method === "authorized_import" && <p className="mt-2 text-sm text-slate-500">当前来源仅允许授权导入，不能自动刷新。</p>}
      {health && <div className="mt-3 space-y-2 rounded-lg bg-slate-50 p-3 text-sm"><p>来源状态：{health.last_status ? receipt(health.last_status) : "尚无回执"} · 最近成功：{formatTime(health.last_success_at)}</p>{health.last_status && receiptNames.has(health.last_status) && <details><summary>查看回执代码</summary><code>来源状态：{health.last_status}</code></details>}{health.error_code && <p className="text-amber-800">{health.error_code}</p>}{health.attempts?.map((attempt) => <p key={attempt.run_id} className="text-xs text-slate-600">{formatTime(attempt.created_at)} · {receipt(attempt.status)} · 收录 {attempt.captured} 条{attempt.error_code ? ` · ${attempt.error_code}` : ""}</p>)}</div>}
      {canEdit(space.role) && source.status !== "draft" && source.config.collection_method !== "registered_http" && <details className="mt-4"><summary className="cursor-pointer font-medium text-teal-800">人工导入已授权原文</summary><form onSubmit={importText} className="mt-4 space-y-3"><Field label="原文标题"><input required className={fieldClass} value={importTitle} onChange={(e) => setImportTitle(e.target.value)} /></Field><Field label="原文网址"><input required type="url" className={fieldClass} value={importUrl} onChange={(e) => setImportUrl(e.target.value)} /></Field><Field label="发布时间（未知留空，按本机时区录入）"><input type="datetime-local" className={fieldClass} value={importDate} onChange={(e) => setImportDate(e.target.value)} /></Field><Field label="本次导入授权依据"><input required className={fieldClass} value={importAuth} onChange={(e) => setImportAuth(e.target.value)} /></Field><Field label="原文正文"><textarea required rows={8} className={fieldClass} value={importBody} onChange={(e) => setImportBody(e.target.value)} /></Field><button disabled={action.busy || source.access_revoked} className={buttonClass}>导入原文</button></form></details>}
      {canEdit(space.role) && !source.access_revoked && source.status !== "draft" && source.config.collection_method !== "registered_http" &&
        <MaterialIntake key={source.id+":"+source.revision} token={token} sourceId={source.id} spaceId={space.space_id} onExpired={onExpired} onForbidden={onForbidden}/>}
    </div>}
  </Panel>;
}
export function WatchlistPanel({ api, token, space, onExpired, onForbidden }: IntelligenceProps) {
  const [sources, setSources] = useState<IntelligenceSource[]>([]);
  const [lists, setLists] = useState<Watchlist[]>([]); const [editing, setEditing] = useState<Watchlist | null>(null);
  const [name, setName] = useState(""); const [keywords, setKeywords] = useState(""); const [selected, setSelected] = useState<string[]>([]);
  const [loaded, setLoaded] = useState(false);
  const action = useCommercialAction({ onExpired, onForbidden }); const { perform } = action; const keyFor = useIdempotency();
  useEffect(() => { void perform(() => Promise.all([api.sources(token, space.space_id), api.watchlists(token, space.space_id)])).then((result) => { if (result) { setSources(result.value[0]); setLists(result.value[1]); setLoaded(true); } }); }, [api, token, space.space_id, perform]);
  async function create(event: FormEvent) { event.preventDefault(); const value = { space_id: space.space_id, name: name.trim(), keywords: lines(keywords), source_ids: selected, enabled: true }; const result = await perform(() => editing ? api.updateWatchlist(token, editing.id, { expected_revision: editing.revision, name: value.name, keywords: value.keywords, source_ids: value.source_ids, enabled: editing.enabled }) : api.createWatchlist(token, { ...value, idempotency_key: keyFor(value) })); if (result) { setLists((old) => [result.value, ...old.filter((item) => item.id !== result.value.id)]); setName(""); setKeywords(""); setSelected([]); setEditing(null); action.setMessage("订阅已登记，后续执行以采集回执为准。"); } }
  async function toggle(list: Watchlist) { const result = await perform(() => api.updateWatchlist(token, list.id, { expected_revision: list.revision, name: list.name, source_ids: list.source_ids, keywords: list.keywords, enabled: !list.enabled })); if (result) setLists((old) => old.map((item) => item.id === list.id ? result.value : item)); }
  return <Panel title="情报订阅" description="仅从已登记来源中选择。暂停后不再新排任务；历史资料是否可读仍由当前权限决定。"><Notice error={action.error} message={action.message} />
    {loaded && !lists.length && <p className="text-sm text-slate-500">暂无订阅。</p>}<ul className="mb-5 space-y-3">{lists.map((list) => <li key={list.id} className="rounded-xl border border-slate-200 p-4"><div className="flex flex-wrap items-center justify-between gap-3"><span className="font-medium">{list.name} · {list.enabled ? "订阅中" : "已暂停"}</span>{canEdit(space.role) && <div className="flex gap-2"><button className={secondaryClass} disabled={action.busy} onClick={() => { setEditing(list); setName(list.name); setKeywords(list.keywords.join("\n")); setSelected(list.source_ids); }}>修改订阅</button><button className={secondaryClass} disabled={action.busy} onClick={() => void toggle(list)}>{list.enabled ? "暂停订阅" : "恢复订阅"}</button></div>}</div><p className="mt-2 text-sm text-slate-600">来源：{list.source_ids.map((key) => sources.find((source) => source.id === key)?.name ?? "不可见来源").join("、")} · 关键词：{list.keywords.join("、") || "未限定"}</p></li>)}</ul>
    {canEdit(space.role) && <form onSubmit={create} className="space-y-4 border-t border-slate-200 pt-4"><h3 className="font-medium">{editing ? `修改订阅 · 第 ${editing.revision} 版` : "新建订阅"}</h3><Field label="订阅名称"><input required className={fieldClass} value={name} onChange={(e) => setName(e.target.value)} /></Field><Field label="主题关键词（逗号或换行分隔）"><textarea rows={2} className={fieldClass} value={keywords} onChange={(e) => setKeywords(e.target.value)} /></Field><fieldset><legend className="mb-2 text-sm font-medium">选择来源</legend><div className="flex flex-wrap gap-3">{sources.filter((source) => !source.access_revoked).map((source) => <label key={source.id} className="flex items-center gap-2 text-sm"><input type="checkbox" checked={selected.includes(source.id)} onChange={(e) => setSelected((old) => e.target.checked ? [...old, source.id] : old.filter((id) => id !== source.id))} />{source.name}（{statuses[source.status]}）</label>)}</div></fieldset>{!selected.length && <p className="text-sm text-slate-500">请先选择至少一个可读来源。</p>}<button className={buttonClass} disabled={action.busy || !selected.length}>{editing ? "保存订阅修改" : "创建订阅"}</button>{editing && <button type="button" className={`${secondaryClass} ml-2`} onClick={() => { setEditing(null); setName(""); setKeywords(""); setSelected([]); }}>取消修改</button>}</form>}
  </Panel>;
}
