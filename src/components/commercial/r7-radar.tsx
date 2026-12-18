"use client";
import { FormEvent, useEffect, useState } from "react";
import {PolicyFollowup, type PolicyTicket, type DueSummary} from "./policy-followup";
import { CommercialApiError, commercialRequest } from "@/lib/api/commercial";
import { projectPath, sendJSON } from "@/lib/api/commercial-project";
import type { ProjectRecord } from "@/lib/api/commercial-project";
import type { ProjectProps } from "./project-tools";
import type { IntelligenceProps } from "./source-panels";
import {
  buttonClass,
  canEdit,
  canReview,
  Field,
  fieldClass,
  Notice,
  Panel,
  secondaryClass,
} from "./ui";
import {
  AuthBoundary,
  useCommercialAction,
  useIdempotency,
} from "./use-commercial-action";

import type { EvidenceRef } from "@/lib/api/commercial-business";
import { EvidenceReader } from "./evidence-reader";
import { useWorkspaceNavigation } from "./workspace-navigation";

import { ManifestActions } from "./manifest-actions";
import { categoryKeys, CoverageGaps, type GapSummary } from "./coverage-gaps";

interface Manifest {
  manifest_complete?: boolean;
  categories?: string[];
  source_id: string;
  start: string;
  end: string;
  manifest_ref: string;
  expected_urls: string[];
}
interface Period extends ProjectRecord<Manifest>, GapSummary {
  source_name: string;
  covered_on_time: number;
  late: number;
  missing: number;
  period_closed: boolean;
}
interface Policy {
  applicant_id?:string;
  check_revision?:number;
  revision_id?:string;
  valid_until?:string;
  window_end_time?:string;
  window_tz?:string;
  check_id: string;
  source_url: string;
  title: string;
  subject: string;
  window_start: string | null;
  window_end: string | null;
  status: "eligible" | "investigate" | "closed" | "recheck" | "ineligible";
  criteria: {
    dimension: string;
    state: string;
    reason: string;
    quote?: string;
  }[];
  decision: ProjectRecord<{
    followup?:PolicyTicket;
    owner_id: string;
    next_step: string;
    disposition: string;
  }> | null;
  action_current: boolean;
  decision_revision: number;
}
export interface BidSource {
  signal_id: string;
  revision_id: string;
  span_id?: string;
  quote?: string;
  title?: string;
  version?: number;
  paragraph?: number | null;
  published_at?: string | null;
}
export interface BidSummary {
  termination_source?: BidSource | null;
  terminated: boolean;
  deadline_status?: string;
  deadline: string | null;
  clock_title: string | null;
  bid_id: string;
  bid_revision: number;
  package_key: string;
  title: string;
  blockers: string[];
  decision_current: boolean;
  recommendation_current: boolean;
  decision_revision: number;
  rows: {
    id: string;
    label: string;
    quote: string;
    owner_id?: string;
    requirement_ref?: EvidenceRef;
    requirement_source?: BidSource;
    proof_ref?: EvidenceRef;
    attachment_id?: string;
    attachment_signal_id?: string;
    page_no?: number;
    proof_quote?: string;
    proof_url?: string;
    requirement_url?: string;
    knowledge_revision?: number;
    gap?: string;
    state: string;
  }[];
  decision: ProjectRecord<{
    owner_id: string;
    outcome: string;
    reason: string;
    failed_row_ids: string[];
  }> | null;
}

const statusNames: Record<string, string> = {
  met: "满足",
  failed: "不满足",
  gap: "待补证",
  unknown: "待核实",
  region: "地域",
  industry: "行业",
  subject: "受益主体",
  materials: "申报材料",
  window: "申报窗口",
  eligible: "可推进",
  investigate: "核实条件",
  closed: "窗口已关闭",
  recheck: "政策已变更",
  ineligible: "条件不符",
  pursue: "推进申报",
  archive: "归档",
  hold: "暂缓",
  decline: "放弃",
  recommend: "建议投标",
  covered: "按期已收录",
  late: "逾期补录",
  missing: "待补采",
};

function useRegister<T>(props: AuthBoundary & { token: string }, path: string) {
  const { modern } = useWorkspaceNavigation();
  const [items, setItems] = useState<T[] | null>(null);
  const [due,setDue]=useState<DueSummary>();
  const [generation, refresh] = useState(0);
  const action = useCommercialAction(props);
  const { perform } = action;
  const idem = useIdempotency();
  useEffect(() => {
    let active = true;
    void perform(() =>
      commercialRequest<{ items: T[];due?:DueSummary }>(path, props.token),
    ).then((r) => {
      if (active && r) { setItems(r.value.items);setDue(r.value.due); }
    });
    return () => {
      active = false;
    };
  }, [path, props.token, perform, generation]);
  useEffect(() => {
    if (!modern && !path.endsWith("/coverage-periods")&&!path.endsWith("/policy-opportunity-actions")) return;
    const recheck = () => {
      setItems(null);
      refresh((n) => n + 1);
    };
    window.addEventListener("focus", recheck);
    return () => window.removeEventListener("focus", recheck);
  }, [modern, path]);
  async function save(payload: object) {
    const result = await perform(() =>
      commercialRequest(
        path,
        props.token,
        sendJSON({ ...payload, idempotency_key: idem(payload) }),
      ).catch((err: unknown) => {
        if (
          (path.endsWith("/coverage-periods")||path.endsWith("/policy-opportunity-actions")) &&
          err instanceof CommercialApiError &&
          ([401, 403, 404].includes(err.status) ||
            err.code === "source_column_outside_grant")
        ) {
          setItems(null);
        }
        throw err;
      }),
    );
    if (result) reload();
    return Boolean(result);
  }
  function reload() {
    setItems(null);
    refresh((n) => n + 1);
  }
  return {
    items,
    due:items?due:undefined,
    save,
    busy: action.busy,
    error: action.error,
    refresh: reload,
  };
}

function Dates({ start, end }: { start: string | null; end: string | null }) {
  return (
    <span>
      {start || "开始待核"} 至 {end || "截止待核"}
    </span>
  );
}
function Assignee({
  props,
  initial,
}: {
  props: ProjectProps;
  initial?: string;
}) {
  return (
    <Field label="负责人">
      <select
        name="owner"
        className={fieldClass}
        required
        defaultValue={initial ?? props.userId}
      >
        <option value="">请选择</option>
        {props.assignees.map((a) => (
          <option key={a.user_id} value={a.user_id}>
            {a.name}
          </option>
        ))}
      </select>
    </Field>
  );
}
function field(form: FormData, name: string) {
  return String(form.get(name) ?? "").trim();
}
export function R7Coverage(props: IntelligenceProps) {
  return <Coverage key={props.space.space_id + props.token} {...props} />;
}
function Coverage(props: IntelligenceProps) {
  const { modern } = useWorkspaceNavigation();
  const [editing, setEditing] = useState(false);
  const path =
    "/api/commercial/spaces/" +
    encodeURIComponent(props.space.space_id) +
    "/coverage-periods";
  const reg = useRegister<Period>(props, path);
  const [sourceRows, setSources] = useState<{ id: string; name: string }[]>([]);
  const { perform, error } = useCommercialAction(props);
  const [selected, select] = useState("");
  useEffect(() => {
    let active = true;
    void perform(() =>
      props.api.sources(props.token, props.space.space_id),
    ).then((r) => {
      if (active && r) setSources(r.value.filter((s) => !s.access_revoked));
    });
    return () => {
      active = false;
    };
  }, [perform, props.api, props.token, props.space.space_id]);
  const ordered = [...(reg.items ?? [])].sort(
    (a, b) =>
      b.missing - a.missing ||
      b.late - a.late ||
      b.data.end.localeCompare(a.data.end),
  );
  const item =
    reg.items?.find((r) => r.id === selected) ??
    (modern && !editing ? ordered[0] : undefined);
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const source_id = field(form, "source"),
      start = field(form, "start"),
      end = field(form, "end");
    const text = field(form, "urls")
      .split(/\r?\n/)
      .map((s) => s.trim())
      .filter(Boolean);
    const entries = text.map((line) => {
      const [name, ...url] = line.split(/\s+/);
      return categoryKeys[name] && url.length
        ? { url: url.join(" "), category: categoryKeys[name] }
        : { url: line, category: "unknown" };
    });
    const saved = await reg.save({
      source_id,
      start,
      end,
      manifest_ref: field(form, "manifest"),
      expected_urls: entries.map((entry) => entry.url),
      categories: entries.map((entry) => entry.category),
      manifest_complete: form.has("complete"),
      expected_revision: item?.revision ?? 0,
    });
    if (saved) setEditing(false);
  }
  return (
    <Panel
      title="栏目覆盖台账"
      description="按公告目录登记应收录的网址。按期覆盖和逾期补录依据北京时间及首次入库时间计算。"
    >
      <Notice error={reg.error || error} />
      <button
        type="button"
        className={secondaryClass}
        disabled={reg.busy}
        onClick={reg.refresh}
      >
        刷新覆盖结果
      </button>
      {reg.items && !reg.items.length && (
        <p className="my-3">尚未登记核查周期。</p>
      )}
      <ul className="my-3 space-y-2">
        {(modern ? ordered : reg.items)?.map((r) => (
          <li key={r.id}>
            <button
              className={secondaryClass}
              onClick={() => {
                select(r.id);
                setEditing(false);
              }}
            >
              {r.source_name} · <Dates {...r.data} />
            </button>
            <p>
              {r.period_closed ? "已结束" : "周期内"} · 按期 {r.covered_on_time}{" "}
              · 补录 {r.late} · 待补 {r.missing}
            </p>
          </li>
        ))}
      </ul>
      {item && (
        <section className="mb-4">
          <p>目录依据 · {item.data.manifest_ref}</p>
          <ManifestActions key={"manifest:" + item.id + ":" + item.revision} auth={props} item={item} source={item.data.source_id} refresh={reg.refresh} />
          <CoverageGaps
            key={"gaps:" + item.id + ":" + item.revision}
            item={item}
            complete={item.data.manifest_complete !== false}
          />
        </section>
      )}
      {canEdit(props.space.role) && reg.items && (
        <>
          <button
            type="button"
            className={secondaryClass}
            onClick={() => {
              select("");
              setEditing(true);
            }}
          >
            登记新周期
          </button>
          {modern && item && !editing && (
            <button
              className={secondaryClass}
              onClick={() => {
                select(item.id);
                setEditing(true);
              }}
            >
              修订核查清单
            </button>
          )}
          {modern && editing && (
            <button
              className={secondaryClass}
              onClick={() => setEditing(false)}
            >
              取消编辑
            </button>
          )}
          {(!modern || editing) && (
            <form
              key={item?.id + ":" + item?.revision}
              className="mt-3 space-y-3"
              onSubmit={submit}
            >
              <Field label="来源栏目">
                <select
                  className={fieldClass}
                  name="source"
                  required
                  defaultValue={item?.data.source_id ?? ""}
                >
                  {item ? (
                    <option value={item.data.source_id}>
                      {item.source_name}
                    </option>
                  ) : (
                    <>
                      <option value="">请选择</option>
                      {sourceRows.map((s) => (
                        <option key={s.id} value={s.id}>
                          {s.name}
                        </option>
                      ))}
                    </>
                  )}
                </select>
              </Field>
              <div className="grid gap-3 sm:grid-cols-2">
                <Field label="开始日期">
                  <input
                    className={fieldClass}
                    type="date"
                    name="start"
                    required
                    readOnly={!!item}
                    defaultValue={item?.data.start}
                  />
                </Field>
                <Field label="结束日期">
                  <input
                    className={fieldClass}
                    type="date"
                    name="end"
                    required
                    readOnly={!!item}
                    defaultValue={item?.data.end}
                  />
                </Field>
              </div>
              <Field label="清单依据">
                <input
                  name="manifest"
                  className={fieldClass}
                  defaultValue={item?.data.manifest_ref}
                  maxLength={400}
                  required
                  placeholder="例如 栏目本周公告目录"
                />
              </Field>
              <label className="flex items-center gap-2">
                <input
                  type="checkbox"
                  name="complete"
                  defaultChecked={
                    !!item && item.data.manifest_complete !== false
                  }
                />
                已核全本期目录，可计算覆盖率
              </label>
              <p>
                每行可在网址前加上“政策”“采购意向”或“招标”和一个空格。不确定时只写网址。
              </p>
              <Field label="应收录公告网址（每行一个；零公告留空）">
                <textarea
                  name="urls"
                  rows={4}
                  className={fieldClass}
                  defaultValue={item?.data.expected_urls
                    .map((url, index) => {
                      const key = item.data.categories?.[index];
                      const label = Object.keys(categoryKeys).find(
                        (name) => categoryKeys[name] === key,
                      );
                      return label && key !== "unknown"
                        ? label + " " + url
                        : url;
                    })
                    .join("\n")}
                />
              </Field>
              <button
                disabled={reg.busy || !sourceRows.length}
                className={buttonClass}
              >
                保存核查周期
              </button>
            </form>
          )}
        </>
      )}
    </Panel>
  );
}

type PolicyActionProps = ProjectProps & { initialCheck?: string; onSaved?: () => void };
export function R7PolicyAction(props: PolicyActionProps) {
  return <PolicyActions key={props.opportunity.id + props.token} {...props} />;
}
function PolicyActions(props: PolicyActionProps) {
  const reg = useRegister<Policy>(
    props,
    projectPath(props.opportunity.id) + "/policy-opportunity-actions",
  );
  const [selected, select] = useState("");
  const item =
    reg.items?.find((r) => r.check_id === (props.initialCheck ?? selected)) ?? (props.initialCheck ? undefined : reg.items?.[0]);
  const decision = item?.decision;
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!item) return;
    const form = new FormData(event.currentTarget);
    await reg.save({
      check_id: item.check_id,
      check_revision:item.check_revision,
      owner_id: field(form, "owner"),
      disposition: field(form, "outcome"),
      next_step: field(form, "reason"),
      expected_revision: item.decision_revision,
    });
  }
  return (
    <Panel
      title="政策机会研判"
      description="结合申报主体和原文条件，登记要采取的行动与负责人。"
    >
      <Notice error={reg.error} />
      <button
        type="button"
        className={secondaryClass}
        disabled={reg.busy}
        onClick={reg.refresh}
      >
        刷新政策条件
      </button>
      {reg.due&&<p>我的到期回访 {reg.due.due} 项 · 按时 {reg.due.on_time} · 逾期完成 {reg.due.late} · 放弃 {reg.due.abandoned} · 补证 {reg.due.supplement} · 待办 {reg.due.pending}</p>}
      {reg.items && !item && (
        <p className="my-3">请先为当前项目完成一份政策适用性核对。</p>
      )}
      {item && (
        <div className="mt-3 space-y-3">
          <Field label="政策与申报主体">
            <select
              className={fieldClass}
              value={item.check_id}
              disabled={!!props.initialCheck||reg.busy}
              onChange={(e) => select(e.target.value)}
            >
              {reg.items?.map((r) => (
                <option key={r.check_id} value={r.check_id}>
                  {r.title} · {r.subject}
                </option>
              ))}
            </select>
          </Field>
          <p>
            {statusNames[item.status]} ·{" "}
            <Dates start={item.window_start} end={item.window_end} />
            {item.window_end_time} {item.window_tz} · 政策有效至 {item.valid_until||"未注明"}
          </p>
          {item.source_url && (
            <a
              href={item.source_url}
              className="underline"
              target="_blank"
              rel="noreferrer"
            >
              查看政策原文
            </a>
          )}
          <ul className="space-y-2">
            {item.criteria.map((c) => (
              <li key={c.dimension}>
                <strong>
                  {statusNames[c.dimension]} · {statusNames[c.state]}
                </strong>
                <p>{c.reason}</p>
                {c.quote && <blockquote>「{c.quote}」</blockquote>}
              </li>
            ))}
          </ul>
          {decision && (
            <p>
              第 {decision.revision} 次决议 ·{" "}
              {statusNames[decision.data.disposition]} ·{" "}
              {item.action_current ? "当前有效" : "需重新研判"}
              <br />
              {decision.data.next_step}
            </p>
          )}
          {item.applicant_id&&<PolicyFollowup key={item.check_id+":"+item.check_revision+":"+item.decision_revision}
             props={props} item={item} ticket={decision?.data.followup} save={async data=>{const ok=await reg.save(data);if(ok)props.onSaved?.();return ok;}} busy={reg.busy}/>}
          {canReview(props.space.role) && !decision?.data.followup && (
            <form
              key={item.check_id + ":" + decision?.revision}
              className="space-y-3"
              onSubmit={submit}
            >
              <Assignee props={props} initial={decision?.data.owner_id} />
              <Field label="机会处置">
                <select
                  className={fieldClass}
                  name="outcome"
                  defaultValue={
                    item.status === "eligible"
                      ? (decision?.data.disposition ?? "investigate")
                      : "investigate"
                  }
                >
                  <option value="investigate">核实条件</option>
                  <option value="pursue" disabled={item.status !== "eligible"}>
                    推进申报
                  </option>
                  <option value="archive">归档</option>
                </select>
              </Field>
              <Field label="下一步动作">
                <textarea
                  className={fieldClass}
                  name="reason"
                  required
                  maxLength={400}
                  defaultValue={decision?.data.next_step}
                />
              </Field>
              <button className={buttonClass} disabled={reg.busy}>
                保存政策研判
              </button>
            </form>
          )}
        </div>
      )}
    </Panel>
  );
}

export function R7BidDecision(props: ProjectProps) {
  return <BidDecisions key={props.opportunity.id + props.token} {...props} />;
}
function BidDecisions(props: ProjectProps) {
  const nav = useWorkspaceNavigation();
  const reg = useRegister<BidSummary>(
    props,
    projectPath(props.opportunity.id) + "/bid-qualification-decisions",
  );
  const [selected, select] = useState("");
  const requested = nav.modern ? nav.route.bidId : selected;
  const item = requested
    ? reg.items?.find((r) => r.bid_id === requested)
    : reg.items?.[0];
  return (
    <Panel
      title="标包投标决策"
      description="逐项核对投标硬资格、责任人和供方证明，再登记本包结论。"
    >
      <Notice error={reg.error} />
      <button
        type="button"
        disabled={reg.busy}
        className={secondaryClass}
        onClick={reg.refresh}
      >
        刷新标包资格
      </button>
      {nav.modern && !!reg.items?.length && (
        <ul aria-label="各标包核查状态" className="cu-lot-list mt-4">
          {reg.items.map((b) => (
            <li key={b.bid_id}>
              <button
                type="button"
                className="flex min-h-11 w-full flex-wrap items-center justify-between gap-2 px-2 text-left"
                aria-pressed={item?.bid_id === b.bid_id}
                onClick={() => nav.go({ bidId: b.bid_id, rowId: undefined })}
              >
                <strong>
                  {b.package_key} · {b.title}
                </strong>
                <span>
                  {b.terminated
                    ? "已终止"
                    : b.deadline_status === "ended"
                      ? "采购已结束"
                      : b.recommendation_current
                        ? "已建议投标"
                        : b.rows.some((r) => r.state === "gap")
                          ? "待补证"
                          : b.rows.some((r) => r.state !== "met")
                            ? "资格待核"
                            : "待确认投标结论"}
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}
      {reg.items && !item && (
        <p className="my-3">
          {requested
            ? "指定标包当前不可读。"
            : "请先在标包应答矩阵登记标包及资格条款。"}
        </p>
      )}
      {item && (
        <div className="mt-3 space-y-3">
          {!nav.modern && (
            <Field label="核查标包">
              <select
                className={fieldClass}
                value={item.bid_id}
                onChange={(e) => select(e.target.value)}
              >
                {reg.items?.map((r) => (
                  <option key={r.bid_id} value={r.bid_id}>
                    {r.package_key} · {r.title}
                  </option>
                ))}
              </select>
            </Field>
          )}
          <p>
            投标截止（北京时间） ·{" "}
            {item.deadline
              ? new Date(item.deadline).toLocaleString("zh-CN", {
                  timeZone: "Asia/Shanghai",
                })
              : "暂无可用时钟"}
            {item.clock_title && " · " + item.clock_title}
          </p>
          <BidForm
            key={[item.bid_id, item.bid_revision, item.decision_revision].join(
              ":",
            )}
            item={item}
            props={props}
            save={reg.save}
            busy={reg.busy}
          />
        </div>
      )}
    </Panel>
  );
}
function BidForm({
  item,
  props,
  save,
  busy,
}: {
  item: BidSummary;
  props: ProjectProps;
  save: (payload: object) => Promise<boolean>;
  busy: boolean;
}) {
  const nav = useWorkspaceNavigation();
  const decision = item.decision;
  const [editingDecision, setEditingDecision] = useState(false);
  const rows =
    nav.modern && nav.route.rowId
      ? [...item.rows].sort(
          (a, b) =>
            Number(b.id === nav.route.rowId) - Number(a.id === nav.route.rowId),
        )
      : item.rows;
  const [failed, setFailed] = useState<string[]>(
    item.decision_current ? (decision?.data.failed_row_ids ?? []) : [],
  );
  const initial = item.decision_current ? decision?.data.outcome : "hold";
  const [outcome, setOutcome] = useState(initial ?? "hold");
  const blocked = item.blockers.length > 0 || failed.length > 0;
  const roleAllows = canEdit(props.space.role);
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    await save({
      bid_id: item.bid_id,
      bid_revision: item.bid_revision,
      expected_revision: item.decision_revision,
      owner_id: field(form, "owner"),
      reason: field(form, "reason"),
      outcome,
      failed_row_ids: failed,
    });
  }
  return (
    <>
      {item.blockers.length > 0 && (
        <ul className="list-inside list-disc">
          {item.blockers.map((b) => (
            <li key={b}>{b}</li>
          ))}
        </ul>
      )}
      {nav.modern &&
        nav.route.rowId &&
        !item.rows.some((r) => r.id === nav.route.rowId) && (
          <p role="status">指定资格条款当前不可读或不属于本包。</p>
        )}
      <ul className="space-y-3">
        {rows.map((row) => (
          <li
            key={row.id}
            className={nav.modern ? "border-b pb-3" : undefined}
            data-selected={
              (nav.modern && nav.route.rowId === row.id) || undefined
            }
          >
            <strong>
              {row.label} · {statusNames[row.state]}
            </strong>
            {!nav.modern && (
              <p>
                条款 · {row.quote}{" "}
                {row.requirement_url && (
                  <a
                    className="underline"
                    href={row.requirement_url}
                    target="_blank"
                    rel="noreferrer"
                  >
                    查看公告
                  </a>
                )}
              </p>
            )}
            <p>
              负责人 ·{" "}
              {props.assignees.find((a) => a.user_id === row.owner_id)?.name ??
                (row.owner_id ? "已分派" : "待分派")}
            </p>
            <p>
              证明 ·{" "}
              {row.proof_quote ??
                (row.knowledge_revision
                  ? "知识记录第 " + row.knowledge_revision + " 版"
                  : row.gap || "待补证")}{" "}
              {row.proof_url && (
                <a
                  className="underline"
                  href={row.proof_url}
                  target="_blank"
                  rel="noreferrer"
                >
                  查看证明
                </a>
              )}
            </p>
            {nav.modern && (
              <div className="my-2 flex flex-wrap items-start gap-2">
                <ClauseEvidence props={props} item={item} row={row} />
                {row.proof_ref && (
                  <EvidenceReader
                    {...props}
                    spaceId={props.space.space_id}
                    context={item.package_key + " · 供方证明"}
                    label="核对供方证明"
                    signalId={row.proof_ref.signal_id}
                    revisionId={row.proof_ref.revision_id}
                    spanId={row.proof_ref.span_id}
                  />
                )}
                <button
                  type="button"
                  className={secondaryClass}
                  data-return-focus={"coach-" + row.id}
                  onClick={() =>
                    nav.go({
                      section: "presales",
                      tool: "coaching",
                      bidId: item.bid_id,
                      rowId: row.id,
                    })
                  }
                >
                  用这条要求准备首访
                </button>
                {roleAllows &&
                  (!row.owner_id ||
                    row.owner_id === props.userId ||
                    props.space.role === "owner") &&
                  !item.terminated &&
                  row.state !== "met" && (
                    <button
                      type="button"
                      className={secondaryClass}
                      onClick={() => {
                        nav.go({ bidId: item.bid_id, rowId: row.id });
                        requestAnimationFrame(() => {
                          const target = document.getElementById(
                            "matrix-" + row.id,
                          ) as HTMLDetailsElement | null;
                          if (target) {
                            target.open = true;
                            target.querySelector("summary")?.focus();
                            target.scrollIntoView?.({ block: "center" });
                          }
                        });
                      }}
                    >
                      办理补证
                    </button>
                  )}
              </div>
            )}
            {roleAllows && (!nav.modern || editingDecision) && (
              <label>
                <input
                  type="checkbox"
                  checked={failed.includes(row.id)}
                  onChange={(e) =>
                    setFailed(
                      e.target.checked
                        ? [...failed, row.id]
                        : failed.filter((id) => id !== row.id),
                    )
                  }
                />{" "}
                核定「{row.label}」不满足
              </label>
            )}
          </li>
        ))}
      </ul>
      {decision && (
        <p>
          第 {decision.revision} 次决策 · {statusNames[decision.data.outcome]} ·{" "}
          {item.decision_current &&
          (decision.data.outcome !== "recommend" || item.recommendation_current)
            ? "当前有效"
            : "需重新核查"}
          <br />
          {decision.data.reason}
        </p>
      )}
      {roleAllows && nav.modern && (
        <button
          type="button"
          className={secondaryClass}
          aria-expanded={editingDecision}
          onClick={() => setEditingDecision(!editingDecision)}
        >
          {editingDecision ? "收起决策表单" : "登记本包决策"}
        </button>
      )}
      {roleAllows && (!nav.modern || editingDecision) && (
        <form className="space-y-3" onSubmit={submit}>
          <Assignee props={props} initial={decision?.data.owner_id} />
          <Field label="投标结论">
            <select
              className={fieldClass}
              value={outcome}
              onChange={(e) => setOutcome(e.target.value)}
            >
              <option value="hold">暂缓</option>
              <option value="decline">放弃</option>
              <option disabled={blocked} value="recommend">
                建议投标
              </option>
            </select>
          </Field>
          <Field label="本包决策理由">
            <textarea
              name="reason"
              className={fieldClass}
              required
              maxLength={400}
              defaultValue={decision?.data.reason}
            />
          </Field>
          <button
            className={buttonClass}
            disabled={busy || (blocked && outcome === "recommend")}
          >
            保存投标决策
          </button>
        </form>
      )}
    </>
  );
}

function ClauseEvidence({
  props,
  item,
  row,
}: {
  props: ProjectProps;
  item: BidSummary;
  row: BidSummary["rows"][number];
}) {
  const ref = row.requirement_ref;
  if (!ref && !(row.attachment_id && row.attachment_signal_id))
    return <span>条款原文位置待核。</span>;
  return (
    <EvidenceReader
      {...props}
      spaceId={props.space.space_id}
      label="核对条款原文"
      context={item.package_key + " · " + row.label}
      signalId={ref?.signal_id ?? row.attachment_signal_id!}
      revisionId={ref?.revision_id}
      spanId={ref?.span_id}
      attachmentId={row.attachment_id}
    />
  );
}

export function CoachingClause(props: ProjectProps) {
  const { route, go } = useWorkspaceNavigation();
  const register = useRegister<BidSummary>(
    props,
    projectPath(props.opportunity.id) + "/bid-qualification-decisions",
  );
  const item = register.items?.find((b) => b.bid_id === route.bidId);
  const row = item?.rows.find((r) => r.id === route.rowId);
  if (!row || !item)
    return (
      <p role="status">
        {register.error ||
          (register.items
            ? "本次引用的标包或条款当前不可读。"
            : "正在核对本次演练的条款…")}
      </p>
    );
  const owner = props.assignees.find((a) => a.user_id === row.owner_id)?.name;
  const sourceQuote = row.requirement_ref?.quote;
  const excerpt =
    sourceQuote && sourceQuote.includes(row.quote) ? sourceQuote : row.quote;
  return (
    <section
      aria-label="本次首访的依据"
      className="my-3 space-y-2 border-l-2 pl-3"
    >
      <h3 className="font-semibold">
        {item.package_key} · {row.label}
      </h3>
      {excerpt && excerpt.trim() !== row.label.trim() && (
        <blockquote>原文 · {excerpt}</blockquote>
      )}
      <p>
        资格状态 · {statusNames[row.state]}　责任人 · {owner || "待核对"}
      </p>
      <p>
        待核 ·{" "}
        {row.gap ||
          (row.state === "met"
            ? "向客户确认本条的适用边界"
            : "请经办人核对供方证明及适用范围")}
      </p>
      <ClauseEvidence props={props} item={item} row={row} />
      <button
        type="button"
        className={secondaryClass}
        onClick={() =>
          go({
            section: "presales",
            tool: "bid",
            bidId: item.bid_id,
            rowId: row.id,
          })
        }
      >
        返回本包条款
      </button>
    </section>
  );
}
