"use client";
import { ClaimDispatch, DispatchNotices, type DispatchData, type DispatchNotice } from "./claim-dispatch";
import { ClaimComparison, type ClaimComparisonData } from "./claim-comparison";
import { EvidenceReader } from "./evidence-reader";
import { useEffect, useRef, useState } from "react";
import { formatTime, type IntelligenceProps } from "./source-panels";
import { Disclosure, useAuthorizedRead, post } from "./r8-radar-ui";
import { useIdempotency, useCommercialAction } from "./use-commercial-action";
import {
  Field,
  Notice,
  WorkStatus,
  buttonClass,
  canReview,
  fieldClass,
  secondaryClass,
} from "./ui";

const columnLabels = {
  title: "公告名称",
  lot: "标包",
  status: "办理状态",
  next_role: "岗位",
  owner: "负责人",
  revision: "公告修订",
  source: "来源栏目",
};
type Column = keyof typeof columnLabels;
const baseColumns: Column[] = ["title", "status", "next_role", "revision"];
const orderLabels = {
  recent: "近期优先",
  title: "按公告名称",
  status: "按办理状态",
};
type Sort = keyof typeof orderLabels;
const roles = {
  sales: "销售",
  presales: "售前",
  delivery: "交付",
  service: "服务",
};
const statuses = {
  all: "全部状态",
  new: "待认领",
  claimed: "已认领",
  handed_off: "待接手",
  accepted: "已接手",
  returned: "已退回",
};
const verdicts = { relevant: "相关", irrelevant: "误报", missed: "已知漏报" };
const checks: Record<string, string> = {
  qualification: "资格条件",
  scope: "实施范围",
  clarification: "澄清点",
  delivery_risk: "交付风险",
};
const actions = {
  claim: "认领",
  return: "退回",
  handoff: "移交",
  accept: "接收",
  ack_change: "确认更正",
  review: "记录样本判断",
  annotate: "记录岗位核查",
};
type Role = keyof typeof roles;
type State = keyof typeof statuses;
type Action = keyof typeof actions;
type View = {
  id: string;
  name: string;
  scope: "personal" | "team";
  role: Role;
  status: State;
  revision?: number;
  columns?: Column[];
  sort?: Sort;
};
type Row = {
  signal_id: string;
  title: string;
  source_id: string;
  project_number?: string;
  lot?: string;
  revision: number;
  work_revision: number;
  owner_id: string | null;
  owner_name?: string | null;
  source_name?: string | null;
  status: State;
  next_role: Role | null;
  evidence_id: string;
  change_pending: boolean;
  change_token?: string;
};
type Quality = {
  assigned: number;
  handed_off: number;
  accepted: number;
  adoption_rate: number | null;
  median_first_claim_minutes?: number | null;
  sources?: {
    source_id: string;
    name?: string | null;
    claimed?: number;
    assigned?: number;
    handed_off: number;
    accepted: number;
    median_first_claim_minutes: number | null;
  }[];
  tracks: {
    track: string;
    reviewed: number;
    relevant: number;
    irrelevant: number;
    missed: number;
    independent: number;
    disputed: number;
    pending?: number;
    precision: number | null;
    recall: number | null;
  }[];
};
type Board = {
  assignment_notices?: DispatchNotice[];
  rows: Row[];
  views: View[];
  metrics: Quality;
  columns?: Column[];
  sort?: Sort;
  notifications?: {
    signal_id: string;
    title: string;
    change_token: string;
    changes: {
      signal_id: string;
      title: string;
      stage: string;
      revision: number;
    }[];
  }[];
};
type Package = {
  lot?: string;
  stage: string;
  fields: { field: string; value: unknown; span_id: string; excerpt: string }[];
};
type Detail = Row & {
  identity_match?: ClaimComparisonData;
  dispatch?: DispatchData;
  changes?: {
    kind: string;
    old?: string;
    new?: string;
    excerpt?: string;
    scope?: string;
  }[];
  opportunities?: { id: string; title: string; stage: string }[];
  packages?: Package[];
  versions: {
    revision: number;
    title: string;
    project_number?: string;
    lot?: string;
    evidence_id?: string;
    packages?: Package[];
  }[];
  related: {
    signal_id: string;
    title: string;
    relation: string;
    lots?: string[];
  }[];
  history: {
    action: Action;
    actor_id: string;
    blind_pending?: boolean;
    actor_name?: string | null;
    recipient_name?: string | null;
    role?: Role;
    revision: number;
    note?: string;
    created_at: string;
    recipient_id?: string;
    track?: string;
    check?: string;
    span_id?: string;
    verdict?: keyof typeof verdicts;
  }[];
};
type Member = { user_id: string; name: string; role: string; persona?: string };
type Props = IntelligenceProps & {
  userId?: string;
  persona?: string;
  openSignal: (id: string) => void;
  openOpportunity?: (id: string) => void;
  initialSignal?: string;
};
const enc = encodeURIComponent;
const percent = (v: number | null) =>
  v == null
    ? "待积累样本"
    : new Intl.NumberFormat("zh-CN", {
        style: "percent",
        maximumFractionDigits: 1,
      }).format(v);
const roleOf = (v?: string): Role =>
  v === "sa" || v === "product"
    ? "presales"
    : v && Object.prototype.hasOwnProperty.call(roles, v)
      ? (v as Role)
      : "sales";
const labels: Record<string, string> = {
  subject: "采购标的",
  purchase_month: "预计采购月",
  budget: "预算",
  ceiling: "最高限价",
  eligibility: "资格要求",
  deadline: "响应截止",
  performance_period: "履约期",
  registration_deadline: "报名截止",
};
const stages: Record<string, string> = {
  invitation: "采购公告",
  correction: "更正",
  termination: "终止",
  result: "结果",
  intention: "采购意向",
  unknown: "阶段待核",
  policy: "政策",
};

export function RadarWork(props: Props) {
  const base = `/api/commercial/spaces/${enc(props.space.space_id)}/radar-work`;
  const [view, setView] = useState("");
  const [current, setCurrent] = useState(props.initialSignal ?? "");
  const [creating, setCreating] = useState(false);
  const [editing, setEditing] = useState<View>();
  const board = useAuthorizedRead<Board>(
    base + "/board" + (view ? "?view_id=" + enc(view) : ""),
    props.token,
    props,
  );
  const rows = board.data?.rows ?? [];
  const columns = board.data?.columns ?? baseColumns;
  const picked = board.data?.views.find((v) => v.id === view);
  return (
    <section className="af-monitor" aria-label="岗位协作">
      <header className="af-monitor-header">
        <div>
          <h2>岗位协作</h2>
          <p>从销售认领到交付接手，按项目核对标包、更正与办理记录。</p>
        </div>
        <div className="af-monitor-actions">
          <button
            className={secondaryClass}
            disabled={board.busy}
            onClick={() => void board.reload()}
          >
            刷新队列
          </button>
          <button
            className={buttonClass}
            onClick={() => {
              setEditing(undefined);
              setCreating(!creating);
            }}
            aria-expanded={creating}
          >
            保存视图
          </button>
        </div>
      </header>
      <Notice error={board.error} />
      {creating && (
        <ViewForm
          {...props}
          base={base}
          key={editing?.id ?? "new"}
          saved={editing}
          onCancel={() => setCreating(false)}
          onSaved={async (id) => {
            setCreating(false);
            setView(id);
            setCurrent("");
            await board.reload();
          }}
        />
      )}
      <div className="af-monitor-actions">
        <Field label="岗位视图">
          <select
            className={fieldClass}
            value={view}
            onChange={(e) => {
              setView(e.target.value);
              setCurrent("");
            }}
          >
            <option value="">全部信号</option>
            {board.data?.views.map((v) => (
              <option key={v.id} value={v.id}>
                {v.name} · {v.scope === "team" ? "团队" : "个人"} ·{" "}
                {roles[v.role]}
              </option>
            ))}
          </select>
        </Field>
        {picked &&
          (picked.scope === "personal" || canReview(props.space.role)) && (
            <button
              className={secondaryClass}
              onClick={() => {
                setEditing(picked);
                setCreating(true);
              }}
            >
              编辑岗位视图
            </button>
          )}
      </div>
      {board.data ? (
        <>
          {!!board.data.assignment_notices?.length && <DispatchNotices items={board.data.assignment_notices} open={setCurrent}/>}
          {!!board.data.notifications?.length && (
            <section className="af-monitor-card af-monitor-pad">
              <h3>待我核对的更正</h3>
              {board.data.notifications.map((n) => (
                <button
                  key={n.signal_id}
                  className="af-monitor-link"
                  onClick={() => setCurrent(n.signal_id)}
                >
                  {n.title} · {n.changes.length} 项修订
                </button>
              ))}
            </section>
          )}
          <div className="af-monitor-card">
            <div className="af-monitor-subhead af-monitor-pad-sm">
              <h3>项目队列</h3>
              <small>{rows.length} 条</small>
            </div>
            {rows.length ? (
              <div
                className="af-monitor-scroll"
                role="region"
                aria-label="可横向滚动的项目队列"
                tabIndex={0}
              >
                <table>
                  <thead>
                    <tr>
                      {columns.map((c) => (
                        <th key={c} scope="col">
                          {columnLabels[c]}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {rows.map((r) => (
                      <tr
                        key={r.signal_id}
                        data-selected={current === r.signal_id}
                      >
                        {columns.map((col) => (
                          <td key={col}>
                            <QueueCell
                              row={r}
                              column={col}
                              selected={current === r.signal_id}
                              select={setCurrent}
                              userId={props.userId}
                            />
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <p className="af-monitor-empty">当前视图没有可处理的信号。</p>
            )}
          </div>
          {current && (
            <WorkDetail
              key={current}
              {...props}
              base={base}
              signal={current}
              onSelect={setCurrent}
              close={() => {
                setCurrent("");
                document.getElementById("radar-row-" + current)?.focus();
              }}
              onSaved={async () => {
                await board.reload();
              }}
            />
          )}
          <QualityPanel metrics={board.data.metrics} />
        </>
      ) : (
        !board.error && <p role="status">正在读取岗位队列…</p>
      )}
    </section>
  );
}

function QueueCell({
  row,
  column,
  selected,
  select,
  userId,
}: {
  row: Row;
  column: Column;
  selected: boolean;
  select: (id: string) => void;
  userId?: string;
}) {
  switch (column) {
    case "title":
      return (
        <button
          id={"radar-row-" + row.signal_id}
          className="af-monitor-link"
          aria-pressed={selected}
          onClick={() => select(row.signal_id)}
        >
          {row.title}
        </button>
      );
    case "status":
      return statuses[row.status];
    case "next_role":
      return row.next_role ? roles[row.next_role] : "待分派";
    case "lot":
      return (
        [row.project_number, row.lot && "包 " + row.lot]
          .filter(Boolean)
          .join(" · ") || "待核"
      );
    case "owner":
      if (row.owner_name) return row.owner_name;
      if (!row.owner_id) return "待认领";
      return row.owner_id === userId ? "本人" : "团队成员";
    case "source":
      return row.source_name ?? "登记栏目";
    case "revision":
      return row.change_pending ? (
        <WorkStatus tone="attention">更正待确认</WorkStatus>
      ) : (
        `第 ${row.revision} 版`
      );
  }
}

function ViewForm(
  props: Props & {
    base: string;
    saved?: View;
    onSaved: (id: string) => Promise<void>;
    onCancel: () => void;
  },
) {
  const [name, setName] = useState(props.saved?.name ?? "");
  const [role, setRole] = useState<Role>(
    props.saved?.role ?? roleOf(props.persona),
  );
  const [scope, setScope] = useState(props.saved?.scope ?? "personal");
  const [status, setStatus] = useState<State>(props.saved?.status ?? "all");
  const [columns, setColumns] = useState<Column[]>(
    props.saved?.columns ?? baseColumns,
  );
  const [sort, setSort] = useState<Sort>(props.saved?.sort ?? "recent");
  const command = useCommercialAction(props);
  const key = useIdempotency();
  return (
    <form
      className="af-monitor-card af-monitor-pad"
      onSubmit={async (e) => {
        e.preventDefault();
        const value = {
          name: name.trim(),
          role,
          scope,
          status,
          columns,
          sort,
          expected_revision: props.saved?.revision ?? 0,
        };
        const response = await command.perform(() =>
          post<View>(props.base + "/views", props.token, {
            ...value,
            idempotency_key: key(value),
          }),
        );
        if (response) await props.onSaved(response.value.id);
      }}
    >
      <h3>保存岗位视图</h3>
      <div className="af-monitor-fields">
        <Field label="视图名称">
          <input
            className={fieldClass}
            value={name}
            onChange={(e) => setName(e.target.value)}
            maxLength={80}
            required
            disabled={!!props.saved}
          />
        </Field>
        <Field label="使用范围">
          <select
            className={fieldClass}
            disabled={!!props.saved}
            value={scope}
            onChange={(e) => setScope(e.target.value as View["scope"])}
          >
            <option value="personal">仅自己</option>
            {canReview(props.space.role) && (
              <option value="team">团队共享</option>
            )}
          </select>
        </Field>
        <RoleField label="筛选岗位" role={role} setRole={setRole} />
        <Field label="筛选状态">
          <select
            className={fieldClass}
            value={status}
            onChange={(e) => setStatus(e.target.value as State)}
          >
            {Object.entries(statuses).map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </select>
        </Field>
      </div>
      <fieldset>
        <legend>显示字段</legend>
        {(Object.keys(columnLabels) as Column[]).map((col) => (
          <label key={col} className="af-monitor-check">
            <input
              type="checkbox"
              disabled={col === "title"}
              checked={columns.includes(col)}
              onChange={(e) =>
                setColumns(
                  e.target.checked
                    ? [...columns, col]
                    : columns.filter((c) => c !== col),
                )
              }
            />
            {columnLabels[col]}
          </label>
        ))}
      </fieldset>
      <Field label="默认排序">
        <select
          className={fieldClass}
          value={sort}
          onChange={(e) => setSort(e.target.value as Sort)}
        >
          {Object.entries(orderLabels).map(([k, v]) => (
            <option key={k} value={k}>
              {v}
            </option>
          ))}
        </select>
      </Field>
      <Notice error={command.error} />
      <div className="af-monitor-actions">
        <button className={buttonClass} disabled={command.busy}>
          保存当前视图
        </button>
        <button
          type="button"
          className={secondaryClass}
          onClick={props.onCancel}
        >
          取消
        </button>
      </div>
    </form>
  );
}

function QualityPanel({ metrics: m }: { metrics: Quality }) {
  return (
    <details className="af-monitor-card af-monitor-pad">
      <summary>跟进与样本质量</summary>
      <div className="af-monitor-record-body">
        <p>
          已认领 {m.assigned} · 已移交 {m.handed_off} · 已接收 {m.accepted} ·
          交接接收率 {percent(m.adoption_rate)}
        </p>
        {m.median_first_claim_minutes != null && (
          <p>
            首次认领中位耗时 {Math.round(m.median_first_claim_minutes)} 分钟
          </p>
        )}
        {m.sources?.map((s) => (
          <p key={s.source_id}>
            来源 {s.name ?? "登记栏目"} · 已认领 {s.assigned ?? s.claimed ?? 0}{" "}
            · 移交 {s.handed_off} · 接收 {s.accepted}
          </p>
        ))}
        {m.tracks.length ? (
          <div className="af-monitor-scroll">
            <p>准确率和检出率按销售、售前独立复核且结论一致的样本计算。</p>
            <table>
              <thead>
                <tr>
                  <th>赛道</th>
                  <th>已评审</th>
                  <th>相关</th>
                  <th>误报</th>
                  <th>已知漏报</th>
                  <th>双岗复核</th>
                  <th>待双岗复核</th>
                  <th>有分歧</th>
                  <th>准确率</th>
                  <th>检出率</th>
                </tr>
              </thead>
              <tbody>
                {m.tracks.map((t) => (
                  <tr key={t.track}>
                    <th>{t.track}</th>
                    <td>{t.reviewed}</td>
                    <td>{t.relevant}</td>
                    <td>{t.irrelevant}</td>
                    <td>{t.missed}</td>
                    <td>{t.independent}</td>
                    <td>{t.pending ?? 0}</td>
                    <td>{t.disputed}</td>
                    <td>{percent(t.precision)}</td>
                    <td>{percent(t.recall)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <p>尚无赛道样本，打开具体项目可登记判断。</p>
        )}
      </div>
    </details>
  );
}

function RoleField({
  label,
  role,
  setRole,
}: {
  label: string;
  role: Role;
  setRole: (v: Role) => void;
}) {
  return (
    <Field label={label}>
      <select
        className={fieldClass}
        value={role}
        onChange={(e) => setRole(e.target.value as Role)}
      >
        {Object.entries(roles).map(([k, v]) => (
          <option key={k} value={k}>
            {v}
          </option>
        ))}
      </select>
    </Field>
  );
}

function WorkDetail(
  props: Props & {
    base: string;
    signal: string;
    onSelect: (v: string) => void;
    onSaved: () => Promise<void>;
    close: () => void;
  },
) {
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    heading.current?.focus();
  }, [props.signal]);
  const path = props.base + "/signals/" + enc(props.signal);
  const detail = useAuthorizedRead<Detail>(path, props.token, props);
  const d = detail.data;
  return (
    <article
      aria-label="项目办理详情"
      className="af-monitor-card af-monitor-pad"
    >
      <Notice error={detail.error} />
      <div className="af-monitor-header">
        <div>
          <h3 tabIndex={-1} ref={heading}>
            {d?.title ?? "项目办理详情"}
          </h3>
          {d && (
            <p>
              {statuses[d.status]} · 公告第 {d.revision} 版
              {d.owner_id &&
                " · 负责人 " +
                  (d.owner_name ??
                    (d.owner_id === props.userId ? "本人" : "团队成员"))}
            </p>
          )}
        </div>
        <div className="af-monitor-actions">
          {d && (
            <button
              className={secondaryClass}
              onClick={() => props.openSignal(d.signal_id)}
            >
              查看原文与商机
            </button>
          )}
          <button className={secondaryClass} onClick={props.close}>
            关闭详情
          </button>
        </div>
      </div>
      {d && (
        <>
          <Evidence {...props} d={d} select={props.onSelect} />
          {d.identity_match && <ClaimComparison auth={props} path={path} data={d.identity_match} refresh={detail.reload} />}
          {canReview(props.space.role) && d.identity_match && d.dispatch &&
            (d.dispatch.items.length>0 || d.identity_match.lots.some(l=>l.selection && l.selection.action!=="verify")) &&
            <ClaimDispatch {...props} path={path} data={d.dispatch} scope={d.identity_match} refresh={async()=>{await Promise.all([detail.reload(),props.onSaved()])}}/>}
          {canReview(props.space.role) && (
            <ActionForm
              key={d.work_revision}
              {...props}
              row={d}
              path={path}
              refresh={async () => {
                await Promise.all([detail.reload(), props.onSaved()]);
              }}
            />
          )}
          <h4>办理记录</h4>
          {!d.history.length && <p>暂无人工办理记录。</p>}
          <ol className="af-monitor-receipts">
            {d.history.map((h, i) => (
              <li key={i}>
                <strong>
                  {actions[h.action]}
                  {h.role && " · " + roles[h.role]}
                  {h.blind_pending && " · 待双岗复核"}
                  {h.verdict && " · " + verdicts[h.verdict]}
                  {h.check && " · " + checks[h.check]}
                </strong>
                <span>
                  {h.track && h.track + " · "}
                  {h.note}
                  {h.note && " · "}
                  {formatTime(h.created_at)} · 操作人{" "}
                  {h.actor_name ??
                    (h.actor_id === props.userId ? "本人" : "团队成员")}
                  {h.recipient_name && " · 接手人 " + h.recipient_name}
                </span>
              </li>
            ))}
          </ol>
        </>
      )}
    </article>
  );
}
function Evidence({
  d,
  select,
  ...props
}: Props & { d: Detail; select: (id: string) => void }) {
  return (
    <>
      <details
        className="af-monitor-record"
        open={d.change_pending || undefined}
      >
        <summary>标包、修订与关联公告</summary>
        <div className="af-monitor-record-body">
          {d.versions.map((v) => (
            <div key={v.evidence_id ?? v.revision}>
              <strong>
                第 {v.revision} 版 · {v.title}
              </strong>
              {(v.packages ?? []).map((p, i) => (
                <PackageFields
                  key={i}
                  item={p}
                  readField={(span, label) => (
                    <EvidenceReader
                      {...props}
                      revisionApi={props.api}
                      signalId={d.signal_id}
                      spaceId={props.space.space_id}
                      revisionId={v.evidence_id}
                      spanId={span}
                      context={label}
                      label={"定位" + label + "原文"}
                    />
                  )}
                />
              ))}
            </div>
          ))}
          {d.changes?.map((c, i) => (
            <div key={i}>
              <h4>{c.scope || "公告更正"}</h4>
              <p>
                {c.old || "原值待核"} → {c.new || "新值待核"}
              </p>
              {c.excerpt && <blockquote>{c.excerpt}</blockquote>}
            </div>
          ))}
          {d.opportunities?.map((o) => (
            <p key={o.id}>
              关联商机　
              {props.openOpportunity ? (
                <button
                  className="af-monitor-link"
                  onClick={() => props.openOpportunity?.(o.id)}
                >
                  {o.title}
                </button>
              ) : (
                o.title
              )}
            </p>
          ))}
          {d.related.map((r) => (
            <button
              className="af-monitor-link"
              key={r.signal_id}
              onClick={() => select(r.signal_id)}
            >
              {stages[r.relation] ?? r.relation} · {r.title}
              {r.lots?.length ? " · 包 " + r.lots.join(" / ") : ""}
            </button>
          ))}
        </div>
      </details>
    </>
  );
}
function PackageFields({
  item,
  readField,
}: {
  item: Package;
  readField: (span: string, label: string) => React.ReactNode;
}) {
  return (
    <div>
      <h4>
        {item.lot ? "标包 " + item.lot : "公告级字段"} ·{" "}
        {stages[item.stage] ?? item.stage}
      </h4>
      {item.fields.map((f, i) => (
        <div key={i}>
          <strong>{labels[f.field] ?? f.field}</strong>　
          {typeof f.value === "object" ? f.excerpt : String(f.value)}
          <blockquote>{f.excerpt}</blockquote>
          {readField(f.span_id, labels[f.field] ?? f.field)}
        </div>
      ))}
    </div>
  );
}

function ActionForm(
  props: Props & { row: Detail; path: string; refresh: () => Promise<void> },
) {
  const d = props.row;
  const owned = d.owner_id === props.userId;
  const available: Action[] = [];
  if (["new", "returned"].includes(d.status)) available.push("claim");
  if (d.status === "new" && roleOf(props.persona) === "sales")
    available.push("return");
  if (owned && ["claimed", "accepted"].includes(d.status))
    available.push("handoff", "return");
  if (owned && d.status === "handed_off") available.push("accept", "return");
  if (owned && d.change_pending) available.push("ack_change");
  if (d.dispatch?.items.length) available.length = 0;
  available.push("annotate", "review");
  const [action, setAction] = useState<Action>(available[0]);
  const [role, setRole] = useState<Role>(roleOf(props.persona));
  const [check, setCheck] = useState("scope");
  const [span, setSpan] = useState("");
  const fields = (d.packages ?? []).flatMap((p) => p.fields);
  const [recipient, setRecipient] = useState("");
  const [note, setNote] = useState("");
  const [track, setTrack] = useState("");
  const [verdict, setVerdict] = useState<keyof typeof verdicts>("relevant");
  const command = useCommercialAction(props);
  const key = useIdempotency();
  const effective = available.includes(action) ? action : available[0];
  return (
    <form
      className="af-monitor-record-body"
      onSubmit={async (e) => {
        e.preventDefault();
        const value = {
          action: effective,
          expected_revision: d.work_revision,
          evidence_id: d.evidence_id,
          ...(effective === "annotate"
            ? { check, ...(span ? { span_id: span } : {}) }
            : {}),
          ...(["handoff", "review", "annotate", "claim"].includes(effective)
            ? { role: effective === "handoff" ? role : roleOf(props.persona) }
            : {}),
          ...(effective === "handoff" ? { recipient_id: recipient } : {}),
          ...(effective === "review" ? { track: track.trim(), verdict } : {}),
          ...(effective === "ack_change"
            ? { change_token: d.change_token }
            : {}),
          ...(note.trim() ? { note: note.trim() } : {}),
        };
        const r = await command.perform(() =>
          post(props.path + "/actions", props.token, {
            ...value,
            idempotency_key: key([d.signal_id, value]),
          }),
        );
        if (r) await props.refresh();
      }}
    >
      <h4>办理项目</h4>
      <div className="af-monitor-fields">
        <Field label="办理动作">
          <select
            className={fieldClass}
            value={effective}
            onChange={(e) => setAction(e.target.value as Action)}
          >
            {available.map((a) => (
              <option key={a} value={a}>
                {actions[a]}
              </option>
            ))}
          </select>
        </Field>
        {effective === "handoff" && (
          <RoleField
            label="接手岗位"
            role={role}
            setRole={(value) => {
              setRole(value);
              setRecipient("");
            }}
          />
        )}
        {effective === "handoff" && (
          <Recipient
            {...props}
            role={role}
            value={recipient}
            setRecipient={setRecipient}
          />
        )}
        {effective === "annotate" && (
          <>
            <Field label="核查事项">
              <select
                className={fieldClass}
                value={check}
                onChange={(e) => setCheck(e.target.value)}
              >
                {Object.entries(checks).map(([k, v]) => (
                  <option key={k} value={k}>
                    {v}
                  </option>
                ))}
              </select>
            </Field>
            <Field label="关联原文">
              <select
                className={fieldClass}
                value={span}
                onChange={(e) => setSpan(e.target.value)}
              >
                <option value="">整份公告</option>
                {fields.map((f, i) => (
                  <option value={f.span_id} key={i}>
                    {f.excerpt}
                  </option>
                ))}
              </select>
            </Field>
          </>
        )}
        {effective === "review" && (
          <>
            <Field label="评审赛道">
              <input
                required
                className={fieldClass}
                maxLength={120}
                value={track}
                onChange={(e) => setTrack(e.target.value)}
              />
            </Field>
            <Field label="样本判断">
              <select
                className={fieldClass}
                value={verdict}
                onChange={(e) =>
                  setVerdict(e.target.value as keyof typeof verdicts)
                }
              >
                {Object.entries(verdicts).map(([k, v]) => (
                  <option key={k} value={k}>
                    {v}
                  </option>
                ))}
              </select>
            </Field>
          </>
        )}
      </div>
      <Field
        label={
          effective === "return"
            ? "退回原因"
            : effective === "annotate"
              ? "岗位核查意见"
              : "办理说明"
        }
      >
        <textarea
          className={fieldClass}
          required={["return", "annotate"].includes(effective)}
          value={note}
          maxLength={1000}
          onChange={(e) => setNote(e.target.value)}
        />
      </Field>
      <Notice error={command.error} />
      <div className="af-monitor-actions">
        <button className={buttonClass} disabled={command.busy}>
          {actions[effective]}
        </button>
      </div>
    </form>
  );
}

function Recipient(
  props: Props & {
    role: Role;
    value: string;
    setRecipient: (id: string) => void;
  },
) {
  const read = useAuthorizedRead<Member[]>(
    `/api/commercial/spaces/${enc(props.space.space_id)}/assignees`,
    props.token,
    props,
  );
  return (
    <div>
      <Field label="接手人">
        <select
          className={fieldClass}
          required
          value={props.value}
          onChange={(e) => props.setRecipient(e.target.value)}
        >
          <option value="">请选择团队成员</option>
          {read.data
            ?.filter(
              (m) =>
                m.user_id !== props.userId && roleOf(m.persona) === props.role,
            )
            .map((m) => (
              <option key={m.user_id} value={m.user_id}>
                {m.name}
              </option>
            ))}
        </select>
      </Field>
      <Notice error={read.error} />
    </div>
  );
}

type SourcesProps = Pick<
  IntelligenceProps,
  "token" | "space" | "onExpired" | "onForbidden"
> & { opportunityId: string; onSelect?: (id: string) => void };
export function RadarProjectSources(props: SourcesProps) {
  return (
    <Disclosure title="雷达标包原文">
      <ProjectSourceList {...props} />
    </Disclosure>
  );
}
function ProjectSourceList(props: SourcesProps) {
  const read = useAuthorizedRead<{
    items: {
      signal_id: string;
      title: string;
      revision: number;
      evidence_id: string;
      lots: Package[];
      relation: string;
      source_url: string;
    }[];
  }>(
    `/api/commercial/spaces/${enc(props.space.space_id)}/radar-work/opportunities/${enc(props.opportunityId)}/sources`,
    props.token,
    props,
  );
  return (
    <div className="af-monitor">
      <Notice error={read.error} />
      {read.data?.items.length === 0 && <p>尚无可见的项目原文。</p>}
      {read.data?.items.map((row) => (
        <section key={row.signal_id} className="af-monitor-record">
          <h4>
            {row.title} · 第 {row.revision} 版
          </h4>
          {row.lots.map((p, i) => (
            <PackageFields
              key={i}
              item={p}
              readField={(span, label) => (
                <EvidenceReader
                  {...props}
                  spaceId={props.space.space_id}
                  signalId={row.signal_id}
                  revisionId={row.evidence_id}
                  spanId={span}
                  context={row.title}
                  label={"定位" + label + "原文"}
                />
              )}
            />
          ))}
          {props.onSelect && (
            <button
              className={secondaryClass}
              onClick={() => props.onSelect?.(row.signal_id)}
            >
              查看岗位办理记录
            </button>
          )}
        </section>
      ))}
    </div>
  );
}
