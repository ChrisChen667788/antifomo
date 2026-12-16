"use client";
import { DemandSubmission } from "./demand-events";
import { RenewalResults } from "./renewal-results";
import { useCallback, useEffect, useRef, useState } from "react";
import { CommercialApiError, commercialRequest } from "@/lib/api/commercial";
import { projectPath, sendJSON } from "@/lib/api/commercial-project";
import {
  serviceDuration,
  caseStates,
  type ServiceCase,
} from "@/lib/api/commercial-service-cases";
import {
  intelligenceApi,
  type IntelligenceSignal,
} from "@/lib/api/intelligence";
import { useCommercialRedesign } from "./workbench-edition";
import {
  ContractClock,
  NextVisit,
  RenewalReceipts,
  memberName,
} from "./fulfillment-record";
import styles from "./fulfillment-record.module.css";
import { CaseExpansions } from "./service-case-followup";
import { useReturnState, useWorkspaceNavigation } from "./workspace-navigation";
import { makeEvidence } from "./project-delivery-data";
import { ProjectForm } from "./project-form";
import type { ProjectProps } from "./project-tools";
import {
  canReview,
  Field,
  fieldClass,
  Notice,
  Panel,
  secondaryClass,
} from "./ui";
import { useCommercialAction, useIdempotency } from "./use-commercial-action";

type Pin = {
  delivery_id: string;
  revision: number;
  purpose: string;
  item_id: string;
  title: string;
  criteria: string;
  owner_id: string;
};
type Metric = {
  sample_current: boolean;
  id: string;
  revision: number;
  owner_id: string;
  commitment: string;
  criteria: string;
  data: {
    scope?: Pick<Pin, "purpose" | "revision" | "delivery_id" | "item_id">;
    metric: string;
    target: number;
    comparison: string;
    unit: string;
    state: string;
    sample?: {
      observed: number;
      delta: number;
      author: string;
      environment: string;
      at: string;
      evidence: { quote: string };
    };
    review?: { reason: string; actor?: string; at?: string };
  };
};
type Ticket = ServiceCase & {
  diagnosis: {
    state: string;
    due_at: string | null;
    remaining_minutes: number | null;
    waiting_minutes: number;
    followup_status?: string | null;
  };
  data: {
    r7_followup?: {
      reason: string;
      action: string;
      due_on: string;
      status: string;
    };
    r7_followup_history?: {
      reason: string;
      action: string;
      due_on: string;
      reply_id?: string;
      at?: string;
      status?: string;
    }[];
    r7_replies?: { id: string; conversation: string; feedback: string }[];
  };
};
type Board = {
  scopes: Pin[];
  metrics: Metric[];
  cases: Ticket[];
  funnel: {
    accepted: number;
    returned: number;
    proposed: number;
    won: number;
    lost: number;
    won_per_accepted: number | null;
  };
};
type Save = (
  path: string,
  rev: number,
  values: Record<string, unknown>,
) => Promise<boolean>;
const states: Record<string, string> = {
  awaiting_sample: "待实测",
  retest: "待复验",
  awaiting_review: "待独立核实",
  confirmed: "内部核实通过",
  no_terms: "未登记时限",
  closed_late: "超时关闭",
  overdue: "已超时",
  closed_on_time: "按时关闭",
  paused: "按约暂停",
  running: "计时中",
  review: "计时依据待核",
  no_future_window: "后续无可排工作时段",
};
const ops: Record<string, string> = { at_least: "≥", at_most: "≤", equal: "=" };
const scopeKey = (
  s: Pick<Pin, "purpose" | "revision" | "delivery_id" | "item_id">,
) => [s.delivery_id, s.revision, s.purpose, s.item_id].join("/");
const deadline = (text: string) =>
  new Date(text).toLocaleString("zh-CN", {
    timeZone: "Asia/Shanghai",
    hour12: false,
  });

function MetricCard({
  metric,
  props,
  save,
  busy,
}: {
  metric: Metric;
  props: ProjectProps;
  save: Save;
  busy: boolean;
}) {
  const candidate = useCommercialRedesign();
  const [history, setHistory] = useState<{
    metric: Metric;
    rows: Metric[];
  } | null>(null);
  const {
    perform,
    error: historyError,
    busy: loadingHistory,
  } = useCommercialAction(props);
  const [sources, setSources] = useState<IntelligenceSignal[]>([]);
  const [sourceError, setSourceError] = useState("");
  const [signal, setSignal] = useState("");
  const d = metric.data,
    s = d.sample;
  const selected = sources.find((v) => v.id === signal);
  const canMeasure =
    canReview(props.space.role) &&
    (metric.owner_id === props.userId || props.space.role === "owner");
  const path = "metrics/" + metric.id + "/";
  return (
    <article className={candidate ? styles.item : "my-3 border-l-2 pl-3"}>
      {candidate ? (
        <>
          <h3>{metric.commitment}</h3>
          <dl className={styles.facts}>
            <div>
              <dt>冻结范围</dt>
              <dd>
                {d.scope
                  ? (d.scope.purpose === "service" ? "服务" : "内部") +
                    "范围 · 第 " +
                    d.scope.revision +
                    " 版"
                  : "冻结版本待核"}
              </dd>
            </div>
            <div>
              <dt>验收条件</dt>
              <dd>{metric.criteria}</dd>
            </div>
            <div>
              <dt>约定指标</dt>
              <dd>
                {d.metric} {ops[d.comparison]} {d.target} {d.unit}
              </dd>
            </div>
            <div>
              <dt>承诺责任人</dt>
              <dd>{memberName(props.assignees, metric.owner_id)}</dd>
            </div>
            <div>
              <dt>实测与偏差</dt>
              <dd>
                {s
                  ? s.observed +
                    " " +
                    d.unit +
                    " · 差值 " +
                    s.delta +
                    " " +
                    d.unit
                  : "待登记"}
              </dd>
            </div>
            <div>
              <dt>独立复验</dt>
              <dd>
                {metric.sample_current === false
                  ? "来源已更新，须重新实测"
                  : states[d.state] || "状态待核"}
                {d.review &&
                  " · " + memberName(props.assignees, d.review.actor)}
              </dd>
            </div>
          </dl>
          {s && (
            <details>
              <summary>查看实测条件与依据</summary>
              <p>
                {memberName(props.assignees, s.author)} · {s.environment} ·{" "}
                {deadline(s.at)}（北京）
              </p>
              <blockquote className={styles.evidence}>
                {s.evidence.quote}
              </blockquote>
            </details>
          )}
          {d.review && <p>复验意见 · {d.review.reason}</p>}
        </>
      ) : (
        <>
          <h3>
            {metric.commitment} · {d.metric} {ops[d.comparison]} {d.target}{" "}
            {d.unit}
          </h3>
          <p>
            {metric.sample_current === false
              ? "实测来源已更新，须重新实测"
              : d.state === "awaiting_review" && s?.author === props.userId
                ? "已提交，待另一人复验"
                : states[d.state]}{" "}
            · {metric.criteria}
          </p>
          {s && (
            <p>
              实测 {s.observed} {d.unit}，差值 {s.delta} {d.unit} ·{" "}
              {s.environment} · {deadline(s.at)}（北京）
              <br />
              原文：{s.evidence.quote}
            </p>
          )}
          {d.review && <p>核实意见：{d.review.reason}</p>}
        </>
      )}
      {metric.revision > 1 && (
        <button
          type="button"
          className={secondaryClass}
          disabled={loadingHistory}
          onClick={async () => {
            const got = await perform(() =>
              commercialRequest<{ items: Metric[] }>(
                projectPath(props.opportunity.id) +
                  "/fulfillment/metrics/" +
                  metric.id +
                  "/history",
                props.token,
              ),
            );
            setHistory(got ? { metric, rows: got.value.items } : null);
          }}
        >
          查看实测与复验历史
        </button>
      )}
      {historyError && <p role="alert">{historyError}</p>}
      {history?.metric === metric && (
        <ol>
          {history.rows.map((r) => (
            <li key={r.revision}>
              修订 {r.revision} · {states[r.data.state]}
              {r.data.sample && (
                <>
                  {" "}
                  · 实测 {r.data.sample.observed} {r.data.unit} · 差值{" "}
                  {r.data.sample.delta} {r.data.unit} ·{" "}
                  {r.data.sample.environment}
                </>
              )}
              {r.sample_current === false && " · 历史来源版本"}
              {r.data.review && " · " + r.data.review.reason}
            </li>
          ))}
        </ol>
      )}
      {canMeasure &&
        (["awaiting_sample", "retest"].includes(d.state) ||
          metric.sample_current === false) && (
          <details>
            <summary>登记实测</summary>
            <button
              type="button"
              className={secondaryClass}
              onClick={async () => {
                try {
                  setSources(
                    await intelligenceApi.signals(
                      props.token,
                      props.space.space_id,
                    ),
                  );
                  setSourceError("");
                } catch {
                  setSources([]);
                  setSignal("");
                  setSourceError("读取实测依据失败，请重新载入。");
                }
              }}
            >
              载入可引用材料
            </button>
            {sourceError && <p role="alert">{sourceError}</p>}
            <Field label="实测原件">
              <select
                className={fieldClass}
                value={signal}
                onChange={(e) => setSignal(e.target.value)}
              >
                <option value="">选择原件</option>
                {sources.map((v) => (
                  <option key={v.id} value={v.id}>
                    {v.title}
                  </option>
                ))}
              </select>
            </Field>
            {selected && (
              <ProjectForm
                key={signal}
                busy={busy}
                submit="提交实测"
                fields={[
                  {
                    key: "observed",
                    label: "实测值（" + d.unit + "）",
                    required: true,
                  },
                  { key: "environment", label: "测试环境", required: true },
                  {
                    key: "measured_at",
                    label: "测试时间（本地时间）",
                    kind: "datetime-local",
                    required: true,
                  },
                  {
                    key: "span",
                    label: "依据段落",
                    options: selected.spans.map((v) => [v.id, v.text]),
                    required: true,
                  },
                ]}
                send={(f) => {
                  const observed = Number(f.observed),
                    evidence = makeEvidence(selected, f.span);
                  if (!Number.isFinite(observed) || !evidence) {
                    setSourceError("请输入有效数值并选择原文。");
                    return Promise.resolve(false);
                  }
                  return save(path + "measurements", metric.revision, {
                    observed,
                    evidence,
                    measured_at: new Date(f.measured_at).toISOString(),
                    environment: f.environment,
                  });
                }}
              />
            )}
          </details>
        )}
      {canReview(props.space.role) &&
        d.state === "awaiting_review" &&
        metric.sample_current !== false &&
        s?.author !== props.userId && (
          <ProjectForm
            busy={busy}
            disclosure="办理独立复核"
            submit="保存核实意见"
            fields={[
              {
                key: "decision",
                label: "核实结果",
                options: [
                  ["confirm", "核实通过"],
                  ["retest", "退回实测"],
                ],
                required: true,
              },
              { key: "reason", label: "核实依据", required: true },
            ]}
            send={(f) => save(path + "verification", metric.revision, f)}
          />
        )}
    </article>
  );
}

export function R7ServicePanel(props: ProjectProps) {
  const { route } = useWorkspaceNavigation();
  return (
    <BoardView
      key={[
        props.token,
        props.space.space_id,
        props.opportunity.id,
        route.caseId,
        props.initialCaseId,
      ].join(":")}
      {...props}
    />
  );
}
function BoardView(props: ProjectProps) {
  const { token, opportunity, space, userId } = props,
    base = projectPath(opportunity.id) + "/fulfillment";
  const [board, setBoard] = useState<Board | null>(null);
  const candidate = useCommercialRedesign();
  const { modern, route, canLeave, go } = useWorkspaceNavigation();
  const target = (modern && route.caseId) || props.initialCaseId || "";
  const [tab, setTab] = useReturnState(
    "fulfillment-tab-" + opportunity.id,
    target ? "sla" : "metrics",
  );
  const [chosen, setChosen] = useReturnState(
    "fulfillment-case-" + opportunity.id,
    target,
  );
  const [conflict, setConflict] = useState<number | null>(null);
  const [replyKey, setReplyKey] = useState("");
  const { busy, error, message, perform, setError, setMessage } =
      useCommercialAction(props),
    idem = useIdempotency();
  const loadRevision = useRef(0);
  const load = useCallback(async () => {
    const expected = ++loadRevision.current;
    const got = await perform(() => commercialRequest<Board>(base, token));
    if (expected !== loadRevision.current) return false;
    setBoard(got?.value ?? null);
    if (got) setConflict(null);
    return Boolean(got);
  }, [perform, base, token]);
  useEffect(() => {
    let active = true;
    void Promise.resolve().then(() => {
      if (active) void load();
    });
    return () => {
      active = false;
    };
  }, [load]);
  async function save(
    path: string,
    rev: number,
    values: Record<string, unknown>,
  ) {
    const body = { ...values, expected_revision: rev };
    const request = sendJSON({
      ...body,
      idempotency_key: idem([base, path, body]),
    });
    let failureStatus = 0;
    let revisionChanged = false;
    const url = base + "/" + path;
    const write = () =>
      commercialRequest<{ revision?: number }>(url, token, request);
    const got = await perform(async () => {
      const readReceipt = () =>
        write().catch((failure: unknown) => {
          if (failure instanceof CommercialApiError) {
            failureStatus = failure.status;
            revisionChanged =
              failure.status === 409 &&
              typeof failure.detail === "string" &&
              /record changed|concurrent revision|concurrent save|revision conflict/i.test(
                failure.detail,
              );
          }
          throw failure;
        });
      try {
        return await readReceipt();
      } catch (failure) {
        // A network interruption may lose the receipt after the server accepted the write.
        if (!(failure instanceof TypeError)) throw failure;
        return readReceipt();
      }
    });
    if (!got) {
      if ([401, 403, 404, 410].includes(failureStatus)) {
        ++loadRevision.current;
        setBoard(null);
      }
      if (failureStatus === 409) {
        setConflict(rev);
        if (revisionChanged)
          setError("原记录已更新，请重新读取后核对本次修改。");
      }
      return false;
    }
    if (!(await load())) return false;
    setMessage(
      "办理记录已保存。" +
        (got.value?.revision ? "当前修订 " + got.value.revision + "。" : ""),
    );
    return true;
  }
  const c = chosen
    ? board?.cases.find((t) => t.id === chosen)
    : board?.cases[0];
  const pauseNote = c?.data.events
    ?.filter((event) => event.action === "wait")
    .at(-1)?.note;
  const follow = c?.data.r7_followup,
    replies = c?.data.r7_replies ?? [];
  const linkedReply = replies.find((r) => r.id === replyKey);
  const mayHandle =
    c &&
    canReview(space.role) &&
    (space.role === "owner" || c.data.owner_id === userId);
  const prefix = "cases/" + c?.id + "/";
  const usedScopes = new Set(
    board?.metrics.flatMap((m) =>
      m.data.scope ? [scopeKey(m.data.scope)] : [],
    ),
  );
  const unmeasuredScopes =
    board?.scopes.filter((s) => !usedScopes.has(scopeKey(s))) ?? [];
  const editableScopes =
    board?.scopes.filter(
      (v) => v.owner_id === userId || space.role === "owner",
    ) ?? [];
  return (
    <Panel title="履约与续约">
      <nav
        aria-label="履约办理"
        className={
          candidate ? styles.tabs : "cu-filter-bar flex flex-wrap gap-2"
        }
      >
        {[
          ["metrics", "交付承诺"],
          ["sla", "合同履约"],
          ["renewal", "续约结果"],
        ].map(([v, label]) => (
          <button
            type="button"
            key={v}
            aria-pressed={v === tab}
            className={secondaryClass}
            onClick={() => {
              if (v !== tab && canLeave()) setTab(v);
            }}
          >
            {label}
          </button>
        ))}
        <button
          type="button"
          className={secondaryClass}
          disabled={busy}
          onClick={() => void load()}
        >
          刷新履约记录
        </button>
      </nav>
      <Notice error={error} message={message} />
      {conflict !== null && (
        <div className="cu-state-line">
          <span>
            {conflict > 0 && "本次根据修订 " + conflict + " 提交。"}
            请核对当前记录与办理条件，已填写的内容仍可编辑。
          </span>
          <button
            type="button"
            className={secondaryClass}
            disabled={busy}
            onClick={() => void load()}
          >
            重新读取并比对记录
          </button>
        </div>
      )}
      {!board && !error && (
        <p role="status" className="cu-state-line">
          正在读取履约记录…
        </p>
      )}
      {board && tab === "metrics" && (
        <>
          {!board.metrics.length && (
            <p className="cu-state-line">
              暂无已登记的交付指标。
              {editableScopes.length
                ? "可从冻结承诺中选择一项登记目标。"
                : "已分派且冻结的承诺可用于登记指标。"}
            </p>
          )}
          {candidate && unmeasuredScopes.length > 0 && (
            <section className={styles.block} aria-label="待登记指标的冻结承诺">
              <h3>待登记指标的冻结承诺</h3>
              {unmeasuredScopes.map((s) => (
                <article className={styles.item} key={scopeKey(s)}>
                  <h4>{s.title}</h4>
                  <p>
                    {s.purpose === "service" ? "服务" : "内部"}范围 · 第{" "}
                    {s.revision} 版 · {memberName(props.assignees, s.owner_id)}
                  </p>
                  <p>验收条件 · {s.criteria}</p>
                </article>
              ))}
            </section>
          )}
          {board.metrics.map((m) => (
            <MetricCard
              key={m.id}
              metric={m}
              props={props}
              busy={busy}
              save={save}
            />
          ))}
          {board.scopes.length === 0 && (
            <p>请先在交付与服务移交中冻结内部或服务范围。</p>
          )}
          {canReview(space.role) && editableScopes.length > 0 && (
            <details>
              <summary>为冻结承诺登记指标</summary>
              <ProjectForm
                busy={busy}
                submit="登记目标"
                fields={[
                  {
                    key: "scope",
                    label: "冻结范围",
                    required: true,
                    options: editableScopes.map((s) => [
                      scopeKey(s),
                      s.title +
                        " · " +
                        (s.purpose === "service" ? "服务" : "内部") +
                        "修订 " +
                        s.revision +
                        " · " +
                        s.criteria,
                    ]),
                  },
                  { key: "metric", label: "指标名称", required: true },
                  {
                    key: "comparison",
                    label: "判定条件",
                    required: true,
                    options: [
                      ["at_least", "至少达到"],
                      ["at_most", "至多为"],
                      ["equal", "等于"],
                    ],
                  },
                  { key: "target", label: "目标值", required: true },
                  { key: "unit", label: "计量单位", required: true },
                ]}
                send={(f) => {
                  const s = board.scopes.find((v) => scopeKey(v) === f.scope);
                  const target = Number(f.target);
                  if (!s || !Number.isFinite(target)) {
                    setError("请选择冻结范围并填写有效数值。");
                    return Promise.resolve(false);
                  }
                  const { delivery_id, revision, item_id, purpose } = s;
                  return save("metrics", 0, {
                    scope: { delivery_id, revision, item_id, purpose },
                    target,
                    metric: f.metric,
                    unit: f.unit,
                    comparison: f.comparison,
                  });
                }}
              />
            </details>
          )}
        </>
      )}
      {board && tab !== "metrics" && (
        <>
          {tab === "renewal" && <RenewalResults props={props} />}
          {tab === "renewal" && (
            <p>
              当前商机可见的续约与扩展候选 · 待接 {board.funnel.proposed} ·
              销售已接 {board.funnel.accepted} · 退回 {board.funnel.returned} ·
              成交 {board.funnel.won} · 失单 {board.funnel.lost} · 接手后成交率{" "}
              {board.funnel.won_per_accepted === null
                ? "暂无分母"
                : (board.funnel.won_per_accepted * 100).toFixed(1) + "%"}
            </p>
          )}
          {chosen && !c && (
            <p role="status" className="cu-state-line">
              所选工单已不可用，请从当前列表重新选择。
            </p>
          )}
          {candidate ? (
            board.cases.length ? (
              <table className={styles.table} aria-label="本项目服务工单">
                <thead>
                  <tr>
                    {["工单", "处理状态", "合同计时", "下次回访"].map(
                      (label) => (
                        <th scope="col" key={label}>
                          {label}
                        </th>
                      ),
                    )}
                  </tr>
                </thead>
                <tbody>
                  {board.cases.map((t) => (
                    <tr key={t.id} aria-current={t.id === c?.id || undefined}>
                      <td>
                        <button
                          type="button"
                          aria-pressed={t.id === c?.id}
                          onClick={() => {
                            if (t.id !== c?.id && canLeave()) {
                              setReplyKey("");
                              setChosen(t.id);
                            }
                          }}
                        >
                          {t.data.title}
                        </button>
                      </td>
                      <td data-label="处理状态">
                        {caseStates[t.data.state] || "状态待核"}
                      </td>
                      <td data-label="合同计时">
                        <ContractClock {...t} />
                      </td>
                      <td data-label="下次回访">
                        <NextVisit
                          data={t.data}
                          overdue={t.diagnosis.followup_status === "overdue"}
                        />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            ) : (
              <p className="cu-state-line">当前项目没有获准查看的服务工单。</p>
            )
          ) : (
            <Field label="服务工单">
              <select
                className={fieldClass}
                value={c?.id ?? ""}
                onChange={(e) => {
                  if (canLeave()) {
                    setReplyKey("");
                    setChosen(e.target.value);
                  }
                }}
              >
                {!c && (
                  <option value="">
                    {board.cases.length ? "选择工单" : "暂无获准的工单"}
                  </option>
                )}
                {board.cases.map((t) => (
                  <option key={t.id} value={t.id}>
                    {t.data.title}
                  </option>
                ))}
              </select>
            </Field>
          )}
          {c && (
            <div key={c.id + ":" + tab}>
              {tab === "sla" && <DemandSubmission props={props} kind="service_case" id={c.id} revision={c.revision} />}
              <p className="cu-meta">当前工单修订 {c.revision}</p>
              {tab === "sla" && (
                <>
                  {candidate ? (
                    <section className={styles.block} aria-label="当前工单详情">
                      <h3>{c.data.title}</h3>
                      <dl className={styles.facts}>
                        <div>
                          <dt>合同计时</dt>
                          <dd>
                            <ContractClock {...c} />
                          </dd>
                        </div>
                        <div>
                          <dt>下次主动回访</dt>
                          <dd>
                            <NextVisit
                              data={c.data}
                              overdue={
                                c.diagnosis.followup_status === "overdue"
                              }
                            />
                          </dd>
                        </div>
                        <div>
                          <dt>工单负责人</dt>
                          <dd>
                            {memberName(props.assignees, c.data.owner_id)}
                          </dd>
                        </div>
                        <div>
                          <dt>回访经办</dt>
                          <dd>
                            {follow?.status === "pending"
                              ? memberName(
                                  props.assignees,
                                  follow.owner_id || c.data.owner_id,
                                )
                              : "待安排"}
                          </dd>
                        </div>
                        <div>
                          <dt>适用合同</dt>
                          <dd>
                            {c.data.contract
                              ? (c.data.contract_ref || "已登记合同") +
                                " · 第 " +
                                c.data.contract.revision +
                                " 版"
                              : "未关联适用合同版本"}
                          </dd>
                        </div>
                        {c.data.contract && (
                          <div>
                            <dt>履约截止（北京）</dt>
                            <dd>
                              {c.diagnosis.due_at
                                ? deadline(c.diagnosis.due_at)
                                : c.diagnosis.state === "paused"
                                  ? "恢复后排期"
                                  : "待核"}
                            </dd>
                          </div>
                        )}
                      </dl>
                      {c.data.state === "waiting" && (
                        <p>等待客户 · {pauseNote || "待核实等待原因"}</p>
                      )}
                      {follow?.status === "pending" && (
                        <p>回访原因 · {follow.reason}</p>
                      )}
                      {c.baseline && (
                        <details>
                          <summary>查看交付与合同依据</summary>
                          <p>
                            {c.baseline.title} · 第 {c.baseline.revision} 版 ·{" "}
                            {c.baseline.item}
                          </p>
                          <p>验收条件 · {c.baseline.acceptance}</p>
                          {c.data.contract && (
                            <p>
                              {c.data.calendar === "24x7"
                                ? "全天计时"
                                : "按约定工作时段"}{" "}
                              ·{" "}
                              {c.data.pause_while_waiting
                                ? "等待客户期间暂停计时"
                                : "等待计入时限"}{" "}
                              · 约定时长 {serviceDuration(c.data.sla_minutes)}
                            </p>
                          )}
                        </details>
                      )}
                      <button
                        type="button"
                        data-return-focus={"handle-case-" + c.id}
                        className={styles.link}
                        onClick={() =>
                          go({
                            tab: "business",
                            opportunityId: opportunity.id,
                            section: "delivery",
                            tool: "service",
                            caseId: c.id,
                          })
                        }
                      >
                        {c.data.contract
                          ? "打开工单处置"
                          : "核对工单与合同规则"}
                      </button>
                    </section>
                  ) : (
                    <>
                      <p>
                        {c.data.contract_ref || "未登记合同"} ·{" "}
                        {c.data.contract
                          ? "固定修订 " + c.data.contract.revision
                          : "手工登记"}{" "}
                        · {states[c.diagnosis.state]}
                      </p>
                      <p>
                        {!c.data.contract && <strong>合同计时待核 · </strong>}
                        {c.data.contract ? "合同剩余" : "人工登记剩余"}{" "}
                        {serviceDuration(c.diagnosis.remaining_minutes)} · 等待{" "}
                        {serviceDuration(c.diagnosis.waiting_minutes)} ·
                        {c.data.contract ? "履约截止" : "登记截止"}（北京时间）
                        {c.diagnosis.due_at
                          ? deadline(c.diagnosis.due_at)
                          : c.diagnosis.state === "paused"
                            ? "恢复后排期"
                            : "待核"}
                      </p>
                      {c.data.state === "waiting" &&
                        c.data.pause_while_waiting && (
                          <p className="cu-state-line">
                            暂停 · 等待客户反馈
                            {pauseNote && " · " + pauseNote}
                          </p>
                        )}
                      {follow && (
                        <p>
                          {c.diagnosis.followup_status === "overdue"
                            ? "回访已逾期"
                            : follow.status === "pending"
                              ? "待回访"
                              : "已回访"}{" "}
                          · {follow.due_on} · {follow.reason} · {follow.action}
                        </p>
                      )}
                    </>
                  )}
                  {c.data.r7_followup_history?.map((h) => (
                    <p key={h.reply_id || h.at}>
                      {h.status === "rescheduled"
                        ? "原回访安排已调整"
                        : "已回访"}{" "}
                      · {h.due_on} · {h.reason} · {h.action}
                    </p>
                  ))}
                  {mayHandle &&
                    (candidate ||
                      (c.data.contract && follow?.status !== "pending")) && (
                      <ProjectForm
                        busy={busy}
                        disclosure={
                          candidate
                            ? follow?.status === "pending"
                              ? "调整回访安排"
                              : "安排主动回访"
                            : "登记履约跟进"
                        }
                        submit={candidate ? "保存回访安排" : "登记履约跟进"}
                        fields={[
                          {
                            key: "reason",
                            label: candidate ? "回访原因" : "履约原因",
                            required: true,
                            initial:
                              candidate && follow?.status === "pending"
                                ? follow.reason
                                : undefined,
                          },
                          {
                            key: "action",
                            label: "处理及回访动作",
                            initial:
                              candidate && follow?.status === "pending"
                                ? follow.action
                                : undefined,
                            required: true,
                          },
                          {
                            key: "due_on",
                            label: "回访日期",
                            initial:
                              candidate && follow?.status === "pending"
                                ? follow.due_on
                                : undefined,
                            kind: "date",
                            required: true,
                          },
                        ]}
                        send={(f) =>
                          save(
                            prefix + "followups",
                            c.revision,
                            candidate
                              ? {
                                  ...f,
                                  plan:
                                    follow?.status === "pending"
                                      ? "reschedule"
                                      : "schedule",
                                }
                              : f,
                          )
                        }
                      />
                    )}
                </>
              )}
              {replies.map((v) => (
                <p key={v.id}>
                  {v.conversation} · {v.feedback}
                </p>
              ))}
              {mayHandle && (
                <ProjectForm
                  busy={busy}
                  disclosure="登记客户回访"
                  submit="保存客户回访"
                  fields={[
                    {
                      key: "conversation",
                      label: "回访场次或记录编号",
                      required: true,
                    },
                    { key: "feedback", label: "客户实际反馈", required: true },
                  ]}
                  send={(f) => save(prefix + "replies", c.revision, f)}
                />
              )}
              {tab === "renewal" && (
                <>
                  {candidate && (
                    <RenewalReceipts
                      candidates={c.data.expansions}
                      members={props.assignees}
                      replies={replies}
                      sourceTitle={c.data.title}
                      openOpportunity={(id) =>
                        go({
                          tab: "business",
                          opportunityId: id,
                          section: "overview",
                          tool: undefined,
                          caseId: undefined,
                        })
                      }
                    />
                  )}
                  {canReview(space.role) && (
                    <Field label="提交新线索所凭的客户回访">
                      <select
                        className={fieldClass}
                        value={linkedReply?.id ?? ""}
                        onChange={(e) => setReplyKey(e.target.value)}
                      >
                        <option value="">选择本工单的客户回访</option>
                        {replies.map((r) => (
                          <option key={r.id} value={r.id}>
                            {r.conversation} · {r.feedback}
                          </option>
                        ))}
                      </select>
                    </Field>
                  )}
                  {canReview(space.role) && (
                    <CaseExpansions
                      {...props}
                      showReceipts={!candidate}
                      row={c}
                      busy={busy}
                      reload={async () => {
                        await load();
                      }}
                      save={(endpoint, body) => {
                        if (body.action === "suggest" && !linkedReply) {
                          setError("先登记并选择本工单的客户实际反馈。");
                          return Promise.resolve(false);
                        }
                        return save(
                          prefix + endpoint,
                          c.revision,
                          body.action === "suggest"
                            ? { ...body, reply_id: linkedReply!.id }
                            : body,
                        );
                      }}
                    />
                  )}
                  {!candidate &&
                    !canReview(space.role) &&
                    c.data.expansions.map((item) => (
                      <p key={item.id}>
                        {item.department} · {item.value} ·{" "}
                        {
                          {
                            accepted: "销售已接",
                            returned: "已退回",
                            proposed: "待销售接手",
                          }[item.status]
                        }
                      </p>
                    ))}
                  {c.data.expansions.map((candidate) => {
                    const outcome = (
                      candidate as typeof candidate & {
                        r7_outcome?: { outcome: string; reason: string };
                      }
                    ).r7_outcome;
                    if (outcome)
                      return (
                        <p key={candidate.id}>
                          {candidate.department} ·{" "}
                          {outcome.outcome === "won" ? "成交" : "失单"} ·{" "}
                          {outcome.reason}
                        </p>
                      );
                    if (
                      !canReview(space.role) ||
                      candidate.status !== "accepted" ||
                      candidate.owner_id !== userId ||
                      props.persona !== "sales"
                    )
                      return null;
                    return (
                      <div key={candidate.id}>
                        <h3>{candidate.department} · 登记关联商机结果</h3>
                        <ProjectForm
                          busy={busy}
                          disclosure="登记商机结案"
                          submit="核对阶段并结案"
                          fields={[
                            {
                              key: "reply_id",
                              label: "客户回访依据",
                              options: replies.map((r) => [
                                r.id,
                                r.conversation + " · " + r.feedback,
                              ]),
                              required: true,
                            },
                            {
                              key: "outcome",
                              label: "关联商机终态",
                              options: [
                                ["won", "成交"],
                                ["lost", "失单"],
                              ],
                              required: true,
                            },
                            {
                              key: "reason",
                              label: "结案原因",
                              required: true,
                            },
                          ]}
                          send={(f) =>
                            save(prefix + "outcomes", c.revision, {
                              ...f,
                              candidate_id: candidate.id,
                            })
                          }
                        />
                      </div>
                    );
                  })}
                </>
              )}
            </div>
          )}
        </>
      )}
    </Panel>
  );
}
