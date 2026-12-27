"use client";
import { AdminEmpty } from "./admin-sections";
import css from "./admin-sections.module.css";
import { ReviewDraft, type Verification } from "./demand-feedback";
import { DemandSource, type DemandEvent, causes } from "./demand-events";

import { useCallback, useEffect, useRef, useState } from "react";
import {
  CommercialApiError,
  commercialRequest,
  type CommercialSpace,
} from "@/lib/api/commercial";
import type { OpportunityStage } from "@/lib/api/commercial-business";
import { stageLabels } from "./business-shared";
import {
  CheckpointEditor,
  FrozenDetails,
  SnapshotTotals,
  type PairReport,
  type Frozen,
} from "./pipeline-history";
import { PlanReview, type PlanItem } from "./weekly-plan";
import { ProjectForm } from "./project-form";
import { Field, fieldClass, secondaryClass } from "./ui";
import {
  useCommercialAction,
  useIdempotency,
  type AuthBoundary,
} from "./use-commercial-action";
import { useReturnState } from "./workspace-navigation";

const choices = {
  investigate: "进一步验证",
  schedule: "纳入排期",
  defer: "暂缓",
} as const;
const statuses = {
  overdue: "跟进逾期",
  undated: "日期待定",
  scheduled: "已定日期",
  closed: "已结案",
} as const;
type Followup = keyof typeof statuses;
type Demand = {
  key: string;
  question: string;
  basis: string;
  revision: number;
  accounts: number;
  projects: number;
  occurrences: number;
  sources: {
    opportunity_id: string;
    title: string;
    event?: DemandEvent;
    verification?: Verification;
    account_id?: string;
    account_name?: string;
    identity_status?: string;
    citation_id: string;
    citation_revision: number;
    follow_up: string;
  }[];
  decision: null | {
    alternative?: string;
    verify?: string;
    choice: keyof typeof choices;
    reason: string;
    review_on: string;
    current: boolean;
  };
};
type Project = {
  opportunity_id: string;
  title: string;
  stage: OpportunityStage;
  followup: Followup;
  due: string | null;
};
type Pipeline = {
  business_day: string;
  counts: Record<Followup, number>;
  items: Project[];
  checkpoints: { id: string; created_at: string }[];
};
type Comparison = PairReport & {
  counts: {
    matched: number;
    changed: number;
    added: number;
    unchanged: number;
  };
  items: (Project &
    Frozen & {
      change: "changed" | "added" | "unchanged";
      before: (Pick<Project, "stage" | "followup" | "due"> & Frozen) | null;
    })[];
};
type Props = AuthBoundary & {
  space: CommercialSpace;
  token: string;
  onOpen: (id: string, assignmentId?: string) => void;
};

function usePortfolioRead<T>(
  url: string,
  token: string,
  refresh: number,
  auth: AuthBoundary,
  checked?: (value: T | undefined) => void,
) {
  const { perform, error } = useCommercialAction(auth);
  const [loaded, setLoaded] = useState<{ key: string; value: T } | null>(null);
  const key = JSON.stringify([url, token, refresh]);
  useEffect(() => {
    let active = true,
      request = 0;
    const read = async () => {
      const id = ++request;
      setLoaded(null);
      if (document.hidden || !url) return;
      const result = await perform(() => commercialRequest<T>(url, token));
      if (active && id === request) {
        checked?.(result?.value);
        if (result) setLoaded({ key, value: result.value });
      }
    };
    void Promise.resolve().then(() => {
      if (active) void read();
    });
    window.addEventListener("focus", read);
    document.addEventListener("visibilitychange", read);
    return () => {
      active = false;
      window.removeEventListener("focus", read);
      document.removeEventListener("visibilitychange", read);
    };
  }, [checked, key, perform, token, url]);
  return { value: loaded?.key === key ? loaded.value : null, error };
}

function DemandBoard({ space, token, onOpen, ...auth }: Props) {
  const base =
    "/api/commercial/spaces/" + space.space_id + "/portfolio/demands";
  const [refresh, setRefresh] = useState(0);
  const [selected, select] = useReturnState("portfolio-demand", "");
  const draftScope = useCallback(
    (d: Demand) =>
      JSON.stringify([space.space_id, token, d.key, d.basis, d.revision]),
    [space.space_id, token],
  );
  const [draft, setDraft] = useState<{
    scope: string;
    values: Record<string, string>;
  } | null>(null);
  const keepAuthorizedDraft = useCallback(
    (data?: { items: Demand[] }) => {
      setDraft((previous) =>
        previous && data?.items.some((d) => draftScope(d) === previous.scope)
          ? previous
          : null,
      );
    },
    [draftScope],
  );
  const { value, error } = usePortfolioRead<{ items: Demand[] }>(
    base,
    token,
    refresh,
    auth,
    keepAuthorizedDraft,
  );
  const action = useCommercialAction(auth);
  const requestKey = useIdempotency();
  const row = value?.items.find((d) => d.key === selected);
  const candidates = new Map<string, string>();
  for (const source of row?.sources ?? []) {
    if (source.account_id && source.identity_status === "candidate") {
      candidates.set(source.account_id, source.account_name ?? "待核档案");
    }
  }
  return (
    <section className="space-y-3" aria-label="需求取舍">
      <p className="cu-meta">
        按涉及客户数排序。同一客户的多笔商机分别计入商机数。
      </p>
      {(error || action.error) && <p role="alert">{error || action.error}</p>}
      {!value && !error && <p role="status">正在核对可读缺口…</p>}
      {value &&
        (value.items.length ? (
          <table className="cu-ledger" aria-label="需求影响">
            <thead>
              <tr>
                {["需求", "客户", "商机", "缺口记录", "最近取舍"].map((h) => (
                  <th key={h} scope="col">
                    {h}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {value.items.map((d) => (
                <tr key={d.key}>
                  <th scope="row">
                    <button
                      type="button"
                      className="cu-text-action"
                      aria-expanded={d.key === selected}
                      onClick={() => select(d.key === selected ? "" : d.key)}
                    >
                      {d.question}
                      {d.sources[0]?.event &&
                        " · " + causes[d.sources[0].event.cause]}
                    </button>
                  </th>
                  <td data-label="客户">{d.accounts}</td>
                  <td data-label="商机">{d.projects}</td>
                  <td data-label="缺口记录">{d.occurrences}</td>
                  <td data-label="最近取舍">
                    {d.decision
                      ? choices[d.decision.choice] +
                        (d.decision.current ? "" : " · 依据有变")
                      : "待取舍"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : (
          <AdminEmpty title="当前可读商机尚无已登记的产品缺口。">
            在商机中记录客户要求、现有能力和差距后，可按受影响客户数一起评估。
          </AdminEmpty>
        ))}
      {row && (
        <section
          key={row.key + "." + row.basis + "." + row.revision}
          aria-label="需求依据与取舍"
        >
          <h3>{row.question}</h3>
          {row.sources[0]?.event && (
            <p>
              按客户档案编号去重。同名须分别核对。已派{" "}
              {row.sources.filter((s) => s.verification).length} 项 · 已验证{" "}
              {
                row.sources.filter((s) => s.verification?.status === "verified")
                  .length
              }{" "}
              项 · 需重开{" "}
              {
                row.sources.filter((s) => s.verification?.status === "reopen")
                  .length
              }{" "}
              项
            </p>
          )}
          <ul>
            {row.sources.map((s) => (
              <li key={s.citation_id}>
                <button
                  className="cu-text-action"
                  onClick={() => onOpen(s.opportunity_id)}
                >
                  {s.title}
                </button>
                {" · 缺口记录第 " + s.citation_revision + " 版"}
                {s.follow_up && " · " + s.follow_up}
                {s.account_id && (
                  <span>
                    {" "}
                    · {s.account_name} · 客户档案 {s.account_id.slice(0, 8)}{" "}
                    {s.identity_status === "restricted" && " · 合并关系受限"}
                  </span>
                )}
                {s.verification && (
                  <ReviewDraft
                    auth={auth}
                    token={token}
                    path={base + "/" + row.key + "/draft"}
                    basis={row.basis}
                    revision={row.revision}
                    cid={s.citation_id}
                    result={s.verification}
                  />
                )}
                {s.event && (
                  <DemandSource
                    source={s}
                    auth={auth}
                    token={token}
                    refresh={() => setRefresh((n) => n + 1)}
                  />
                )}
              </li>
            ))}
          </ul>
          {row.decision && (
            <p>
              已登记{choices[row.decision.choice]} · {row.decision.reason} ·
              复核日期 {row.decision.review_on}
              {!row.decision.current && " · 请重新核对依据"}
              {row.decision.verify &&
                " · 替代步骤 " +
                  row.decision.alternative +
                  " · 复验标准 " +
                  row.decision.verify}
            </p>
          )}
          {row.sources[0]?.event && (
            <p>
              取舍理由仅限负责人。每位原提报人仅收到本项的取舍类别、替代步骤、复验标准和复核日。请勿填客户标识或对外承诺。
            </p>
          )}
          <ProjectForm
            draft={{
              values: draft?.scope === draftScope(row) ? draft.values : {},
              change: (values) => {
                const scope = draftScope(row);
                setDraft((previous) =>
                  Object.keys(values).length
                    ? { scope, values }
                    : previous?.scope === scope
                      ? null
                      : previous,
                );
              },
            }}
            fields={[
              {
                key: "choice",
                label: "需求取舍",
                required: true,
                options: Object.entries(choices),
                initial: row.decision?.choice ?? "investigate",
              },
              {
                key: "reason",
                label: "取舍理由",
                kind: "textarea",
                required: true,
              },
              ...Array.from(candidates, ([id, name]) => ({
                key: "check_" + id,
                label: "核对候选客户 " + name + " · " + id.slice(0, 8),
                required: true,
                options: [["checked", "已核对客户档案及关联商机"]] as const,
              })),
              ...(row.sources[0]?.event
                ? [
                    {
                      key: "alternative",
                      label: "可分享的替代步骤",
                      required: true,
                    },
                    { key: "verify", label: "原场景复验标准", required: true },
                  ]
                : []),
              {
                key: "review_on",
                label: "下次复核日期",
                kind: "date",
                required: true,
              },
            ]}
            submit="登记产品取舍"
            busy={action.busy}
            send={async (fields) => {
              const body = {
                ...Object.fromEntries(
                  Object.entries(fields).filter(
                    ([k]) => !k.startsWith("check_"),
                  ),
                ),
                ...(candidates.size
                  ? { checked_accounts: Array.from(candidates.keys()) }
                  : {}),
                basis: row.basis,
                expected_revision: row.revision,
              };
              const saved = await action.perform(() =>
                commercialRequest(base + "/" + row.key, token, {
                  method: "POST",
                  body: JSON.stringify({
                    ...body,
                    idempotency_key: requestKey([row.key, body]),
                  }),
                }),
              );
              if (saved) setRefresh((n) => n + 1);
              return !!saved;
            }}
          />
        </section>
      )}
    </section>
  );
}

function PipelineBoard({ space, token, onOpen, ...auth }: Props) {
  const base = "/api/commercial/spaces/" + space.space_id + "/portfolio";
  const [refresh, setRefresh] = useState(0);
  const [cohort, setCohort] = useReturnState<Followup | "all">(
    "portfolio-followup",
    "all",
  );
  const [checkpoint, setCheckpoint] = useReturnState(
    "portfolio-checkpoint",
    "",
  );
  const [end, setEnd] = useState("");
  const [reviewOn, setReviewOn] = useState("");
  const query = end
    ? "?" +
      new URLSearchParams({
        from_checkpoint: checkpoint,
        to_checkpoint: end,
        ...(reviewOn ? { review_on: reviewOn } : {}),
      })
    : "";
  const current = usePortfolioRead<Pipeline>(
    base + "/pipeline",
    token,
    refresh,
    auth,
  );
  const compare = usePortfolioRead<Comparison>(
    checkpoint ? base + "/checkpoints/" + checkpoint + query : "",
    token,
    refresh,
    auth,
  );
  const action = useCommercialAction(auth);
  const key = useRef("");
  const visible =
    current.value?.items.filter(
      (p) => cohort === "all" || p.followup === cohort,
    ) ?? [];
  const error = current.error || compare.error || action.error;
  return (
    <section className="space-y-4" aria-label="商机组合复盘">
      {error && <p role="alert">{error}</p>}
      {!current.value && !current.error && (
        <p role="status">正在核对商机范围…</p>
      )}
      {current.value && (
        <>
          <p className="cu-meta">
            统计日 {current.value.business_day}（北京时间） · 当前可读商机{" "}
            {current.value.items.length} 笔
          </p>
          <div
            className="flex flex-wrap gap-2"
            role="group"
            aria-label="按跟进情况查看"
          >
            <button
              className={secondaryClass}
              aria-pressed={cohort === "all"}
              onClick={() => setCohort("all")}
            >
              全部商机
            </button>
            {Object.entries(statuses).map(([k, label]) => (
              <button
                key={k}
                className={secondaryClass}
                aria-pressed={cohort === k}
                onClick={() => setCohort(k as Followup)}
              >
                {label} {current.value?.counts[k as Followup]}
              </button>
            ))}
          </div>
          <details>
            <summary>查看匹配商机（{visible.length}）</summary>
            <ul>
              {visible.map((p) => (
                <li key={p.opportunity_id}>
                  <button
                    className="cu-text-action"
                    onClick={() => onOpen(p.opportunity_id)}
                  >
                    {p.title}
                  </button>{" "}
                  · {stageLabels[p.stage]} · {statuses[p.followup]}
                  {p.due ? " · " + p.due : ""}
                </li>
              ))}
            </ul>
          </details>
          <CheckpointEditor
            auth={{ ...auth, token, base }}
            items={current.value.items}
            day={current.value.business_day}
            saved={(id) => {
              setCheckpoint(id);
              setEnd("");
              setRefresh((n) => n + 1);
            }}
          />
          <div className="flex flex-wrap gap-3 items-end">
            <button
              className={secondaryClass}
              disabled={action.busy}
              onClick={async () => {
                key.current ||= crypto.randomUUID();
                const saved = await action.perform(() =>
                  commercialRequest<{ id: string }>(
                    base + "/checkpoints",
                    token,
                    {
                      method: "POST",
                      body: JSON.stringify({ idempotency_key: key.current }),
                    },
                  ),
                );
                if (saved) {
                  key.current = "";
                  setCheckpoint(saved.value.id);
                  setEnd("");
                  setRefresh((n) => n + 1);
                }
              }}
            >
              留存本次商机基线
            </button>
            <Field label="对照哪次基线">
              <select
                className={fieldClass}
                value={checkpoint}
                onChange={(e) => {
                  setCheckpoint(e.target.value);
                  setEnd("");
                }}
              >
                <option value="">选择基线</option>
                {current.value.checkpoints.map((c) => (
                  <option key={c.id} value={c.id}>
                    {new Date(
                      /(?:Z|[+-]\d\d:\d\d)$/.test(c.created_at)
                        ? c.created_at
                        : c.created_at + "Z",
                    ).toLocaleString("zh-CN", {
                      timeZone: "Asia/Shanghai",
                      hour12: false,
                    })}{" "}
                    · {c.id.slice(0, 6)}
                  </option>
                ))}
              </select>
            </Field>
            {checkpoint && (
              <Field label="结束快照">
                <select
                  className={fieldClass}
                  value={end}
                  onChange={(e) => setEnd(e.target.value)}
                >
                  <option value="">对照当前状态</option>
                  {current.value.checkpoints
                    .filter((c) => c.id !== checkpoint)
                    .map((c) => (
                      <option key={c.id} value={c.id}>
                        {new Date(
                          /(?:Z|[+-]\d\d:\d\d)$/.test(c.created_at)
                            ? c.created_at
                            : c.created_at + "Z",
                        ).toLocaleString("zh-CN", {
                          timeZone: "Asia/Shanghai",
                        })}{" "}
                        · {c.id.slice(0, 6)}
                      </option>
                    ))}
                </select>
              </Field>
            )}
            {end && (
              <Field label="复核日期">
                <input
                  type="date"
                  className={fieldClass}
                  value={reviewOn}
                  max={current.value.business_day}
                  onChange={(e) => setReviewOn(e.target.value)}
                />
              </Field>
            )}
          </div>
          {checkpoint && compare.value && (
            <section aria-label="基线差异">
              <h3>{end ? "两次冻结对照" : "与基线比较"}</h3>
              {compare.value.to_checkpoint && (
                <SnapshotTotals report={compare.value} />
              )}
              <p>
                可比 {compare.value.counts.matched} 笔 · 有变化{" "}
                {compare.value.counts.changed} 笔 · 本次新增可见{" "}
                {compare.value.counts.added} 笔
              </p>
              {compare.value.items.length ? (
                <ul>
                  {compare.value.items.map((p) => (
                    <li key={p.opportunity_id}>
                      <button
                        className="cu-text-action"
                        onClick={() => onOpen(p.opportunity_id)}
                      >
                        {p.title}
                      </button>{" "}
                      ·{" "}
                      {p.before
                        ? stageLabels[p.before.stage] +
                          " / " +
                          statuses[p.before.followup] +
                          " / " +
                          (p.before.due ?? "无日期") +
                          " → "
                        : "新增 · "}
                      {stageLabels[p.stage]} / {statuses[p.followup]} /{" "}
                      {p.due ?? "无日期"}
                      {end && <FrozenDetails row={p} />}
                    </li>
                  ))}
                </ul>
              ) : (
                <p>当前可比较范围内没有变化。</p>
              )}
            </section>
          )}
        </>
      )}
    </section>
  );
}
const blockers = {
  overdue: "已逾期",
  returned: "已退回",
  unassigned: "待指派",
  pending: "待接收",
  blocked: "前置受阻",
  abandoned: "已放弃",
} as const;
type WeeklyRow = PlanItem & {
  id: string;
  title: string;
  project: string;
  opportunity_id: string;
  owner_id: string | null;
  blocker: keyof typeof blockers | null;
  revision: number;
  due_at: string | null;
  decision: string | null;
  status: string;
};
const agendaTopics = {
  urgent: [
    "两日内及逾期",
    "先核对到期日与责任人。调整内部安排后，另行确认对外日期。",
  ],
  owner: ["缺负责人", "指定接手人并约定反馈时间，等本人确认后再移交。"],
  handoff: ["交接待处理", "核对退回原因和待接收人。材料补齐后再请对方确认。"],
  dependency: ["前置受阻", "先落实前置任务负责人。可并行的事项可以先推进。"],
} as const;
type Topic = keyof typeof agendaTopics;
type WeeklyQueue = {
  agenda?: {
    focus: Topic | "all";
    counts: Record<Topic, number>;
    fingerprint: string;
    rows: number;
  };
  totals?: {
    pending: number;
    accepted: number;
    returned: number;
    blocked: number;
    abandoned: number;
  };
  notifications?: number;
  total: number;
  day: string;
  items: WeeklyRow[];
  assignees: { user_id: string; name: string }[];
};

function WeeklyBoard({ space, token, onOpen, ...auth }: Props) {
  const url = "/api/commercial/spaces/" + space.space_id + "/portfolio/weekly";
  const [offset, setOffset] = useState(0);
  const pageSize = 25;
  const [includeAll, setIncludeAll] = useState(false);
  const [topic, changeTopic] = useState<Topic | "all">("all");
  const [refresh, setRefresh] = useState(0);
  const [selected, select] = useReturnState("portfolio-weekly-assignment", "");
  const [draft, setDraft] = useState<{
    scope: string;
    values: Record<string, string>;
  } | null>(null);
  const rowScope = useCallback(
    (item: WeeklyRow) =>
      JSON.stringify([space.space_id, token, item.id, item.revision]),
    [space.space_id, token],
  );
  const retainReadable = useCallback(
    (queue?: WeeklyQueue) => {
      setDraft((previous) =>
        previous &&
        queue?.items.some(
          (item) => item.blocker && rowScope(item) === previous.scope,
        )
          ? previous
          : null,
      );
    },
    [rowScope],
  );
  const { value, error } = usePortfolioRead<WeeklyQueue>(
    url +
      "?offset=" +
      offset +
      "&limit=" +
      pageSize +
      "&plan=true&include_all=" +
      includeAll +
      (topic === "all" ? "" : "&focus=" + topic),
    token,
    refresh,
    auth,
    retainReadable,
  );
  const action = useCommercialAction(auth);
  const key = useIdempotency();
  const row = value?.items.find((item) => item.id === selected);
  const scope = row ? rowScope(row) : "";
  return (
    <section className="space-y-3" aria-label="周会协调">
      <p className="cu-meta">
        按阶段排查未接收、受阻或待决定的行动。改派须由接手人确认，外部承诺日期保持不变。
      </p>
      <label>
        <input
          type="checkbox"
          checked={includeAll}
          onChange={(e) => {
            setOffset(0);
            setIncludeAll(e.target.checked);
          }}
        />{" "}
        显示全部行动与独立支线
      </label>
      {value?.agenda && (
        <section aria-label="本周先处理什么" className="space-y-2">
          <div className="cu-list-tabs" role="group" aria-label="周会议题">
            {(["all", ...Object.keys(agendaTopics)] as (Topic | "all")[]).map(
              (key) => (
                <button
                  key={key}
                  type="button"
                  aria-pressed={key === topic}
                  disabled={action.busy}
                  onClick={() => {
                    setOffset(0);
                    changeTopic(key);
                  }}
                >
                  {key === "all"
                    ? "全部议题"
                    : agendaTopics[key][0] + " " + value.agenda!.counts[key]}
                </button>
              ),
            )}
          </div>
          <p className="cu-meta">
            {topic === "all"
              ? "同一行动可能涉及多个议题，数字覆盖所有页。"
              : agendaTopics[topic][1]}
          </p>
          <button
            type="button"
            className={secondaryClass}
            disabled={
              action.busy || !value.agenda.rows || value.agenda.focus !== topic
            }
            onClick={async () => {
              const agenda = value.agenda!;
              const params = new URLSearchParams({
                plan: "true",
                include_all: String(includeAll),
                focus: topic,
                brief_digest: agenda.fingerprint,
              });
              const saved = await action.perform(() =>
                commercialRequest<{
                  fingerprint: string;
                  scope: string;
                  rows: number;
                  groups: unknown[];
                }>(url + "?" + params, token),
              );
              if (!saved || document.hidden) return;
              const packet = saved.value;
              if (
                packet.fingerprint !== agenda.fingerprint ||
                packet.scope !== topic ||
                packet.rows !== agenda.rows ||
                !Array.isArray(packet.groups)
              ) {
                action.setError("议题范围已变化，请刷新周会清单");
                return;
              }
              const href = URL.createObjectURL(
                new Blob([JSON.stringify(packet, null, 2)], {
                  type: "application/json",
                }),
              );
              const link = document.createElement("a");
              link.href = href;
              link.download = "agenda-" + value.day + "-" + topic + ".json";
              link.click();
              setTimeout(() => URL.revokeObjectURL(href), 1000);
            }}
          >
            下载本议题汇总（{value.agenda.rows} 项，不含人名和项目名）
          </button>
          <button
            className="cu-text-action"
            type="button"
            disabled={action.busy}
            onClick={() => {
              action.setError("");
              setRefresh((r) => r + 1);
            }}
          >
            刷新周会清单
          </button>
        </section>
      )}
      {value?.totals && topic === "all" && (
        <div className="flex flex-wrap items-center gap-3">
          <p>
            待接收 {value.totals.pending} · 已接收 {value.totals.accepted} ·
            受阻 {value.totals.blocked} · 退回 {value.totals.returned} · 放弃{" "}
            {value.totals.abandoned} · 延期提醒 {value.notifications}
          </p>
          <button
            className={secondaryClass}
            disabled={action.busy}
            onClick={async () => {
              const saved = await action.perform(() =>
                commercialRequest(url + "?plan=true&export=true", token),
              );
              if (!saved) return;
              const href = URL.createObjectURL(
                new Blob([JSON.stringify(saved.value, null, 2)], {
                  type: "application/json",
                }),
              );
              const a = document.createElement("a");
              a.href = href;
              a.download = "weekly-" + value.day + ".json";
              a.click();
              setTimeout(() => URL.revokeObjectURL(href), 1000);
            }}
          >
            导出行动对账清单
          </button>
        </div>
      )}
      {(error || action.error) && <p role="alert">{error || action.error}</p>}
      {!value && !error && <p role="status">正在核对项目行动…</p>}
      {value &&
        (value.items.length ? (
          <table className="cu-ledger" aria-label="周会行动清单">
            <thead>
              <tr>
                {["项目行动", "所在商机", "处理状态", "负责人", "跟进日"].map(
                  (h) => (
                    <th key={h} scope="col">
                      {h}
                    </th>
                  ),
                )}
              </tr>
            </thead>
            <tbody>
              {value.items.map((item) => (
                <tr key={item.id}>
                  <th scope="row">
                    <button
                      type="button"
                      className="cu-text-action"
                      aria-expanded={item.id === selected}
                      onClick={() =>
                        select(item.id === selected ? "" : item.id)
                      }
                    >
                      {item.title}
                    </button>
                  </th>
                  <td data-label="所在商机">
                    {item.stage && stageLabels[item.stage] + " · "}
                    {item.project}
                  </td>
                  <td data-label="处理状态">
                    {item.blocker
                      ? blockers[item.blocker]
                      : item.status === "completed"
                        ? "已完成"
                        : item.coordination?.action === "accept"
                          ? "已接收"
                          : "可继续"}
                  </td>
                  <td data-label="负责人">
                    {value.assignees.find(
                      (person) => person.user_id === item.owner_id,
                    )?.name ?? (item.owner_id ? "原成员" : "待指派")}
                  </td>
                  <td data-label="跟进日">
                    {item.due_at
                      ? new Intl.DateTimeFormat("sv-SE", {
                          timeZone: "Asia/Shanghai",
                        }).format(new Date(item.due_at))
                      : "待定"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : (
          <p>
            {value.totals
              ? "当前没有待协调行动。可勾选全部行动查看独立支线。"
              : "当前没有待协调行动，近七天也没有周会决议。"}
          </p>
        ))}
      {value && (offset > 0 || value.total > pageSize) && (
        <nav aria-label="周会行动分页" className="flex items-center gap-3">
          <button
            type="button"
            className={secondaryClass}
            disabled={offset === 0}
            onClick={() => setOffset((n) => Math.max(n - pageSize, 0))}
          >
            上一页
          </button>
          <span>
            第 {Math.floor(offset / pageSize) + 1} 页 · 共 {value.total} 项
          </span>
          <button
            type="button"
            className={secondaryClass}
            disabled={offset + pageSize >= value.total}
            onClick={() => setOffset((n) => n + pageSize)}
          >
            下一页
          </button>
        </nav>
      )}
      {row && value && (
        <section className="space-y-2" aria-label="行动协调详情">
          <h3>{row.title}</h3>
          <button
            type="button"
            className="cu-text-action"
            onClick={() => onOpen(row.opportunity_id, row.id)}
          >
            打开项目行动
          </button>
          {row.decision && <p>最近决议 · {row.decision}</p>}
          {row.coordination && (
            <PlanReview
              key={scope}
              row={row}
              people={value.assignees}
              busy={action.busy}
              send={async (fields) => {
                const body = { ...fields, expected_revision: row.revision };
                let stale = false;
                const saved = await action.perform(async () => {
                  try {
                    return await commercialRequest(url + "/" + row.id, token, {
                      method: "POST",
                      body: JSON.stringify({
                        ...body,
                        idempotency_key: key([row.id, body]),
                      }),
                    });
                  } catch (error) {
                    stale =
                      error instanceof CommercialApiError &&
                      error.status === 409;
                    throw error;
                  }
                });
                if (saved || stale) setRefresh((n) => n + 1);
                if (stale)
                  action.setError("行动或会审已变化，请按最新清单处理。");
                return !!saved;
              }}
            />
          )}
          {row.blocker && !row.coordination && (
            <ProjectForm
              key={scope}
              draft={{
                values: draft?.scope === scope ? draft.values : {},
                change: (values) => setDraft({ scope, values }),
              }}
              fields={[
                {
                  key: "assignee_id",
                  label: "协调后负责人",
                  required: true,
                  options: value.assignees.map(
                    (person) => [person.user_id, person.name] as const,
                  ),
                },
                {
                  key: "follow_up_on",
                  label: "跟进日期（北京时间 18 时）",
                  kind: "date",
                  required: true,
                },
                {
                  key: "reason",
                  label: "决议和下一步",
                  kind: "textarea",
                  required: true,
                },
              ]}
              submit="确认分派并加入待办"
              busy={action.busy}
              send={async (fields) => {
                const body = { ...fields, expected_revision: row.revision };
                let stale = false;
                const saved = await action.perform(async () => {
                  try {
                    return await commercialRequest(url + "/" + row.id, token, {
                      method: "POST",
                      body: JSON.stringify({
                        ...body,
                        idempotency_key: key([row.id, body]),
                      }),
                    });
                  } catch (error) {
                    stale =
                      error instanceof CommercialApiError &&
                      error.status === 409;
                    throw error;
                  }
                });
                if (stale)
                  action.setError(
                    "这项行动已有更新或已退出调度，请按最新清单处理。",
                  );
                if (saved || stale) setRefresh((n) => n + 1);
                return !!saved;
              }}
            />
          )}
        </section>
      )}
    </section>
  );
}

export function PortfolioPanel(props: Props) {
  const [tab, setTab] = useReturnState("portfolio-section", "demands");
  return (
    <div className={css.review + " space-y-4"}>
      <div className="cu-list-tabs" role="group" aria-label="复盘主题">
        {[
          ["demands", "产品需求取舍"],
          ["pipeline", "商机组合复盘"],
          ["weekly", "周会协调"],
        ].map(([key, label]) => (
          <button
            key={key}
            aria-pressed={tab === key}
            onKeyDown={(e) => {
              if (e.altKey || e.ctrlKey || e.metaKey || e.shiftKey) return;
              const buttons =
                e.currentTarget.parentElement?.querySelectorAll("button");
              if (!buttons) return;
              const index = Array.from(buttons).indexOf(e.currentTarget);
              const to =
                e.key === "ArrowRight"
                  ? (index + 1) % buttons.length
                  : e.key === "ArrowLeft"
                    ? (index + buttons.length - 1) % buttons.length
                    : e.key === "Home"
                      ? 0
                      : e.key === "End"
                        ? buttons.length - 1
                        : null;
              if (to === null) return;
              e.preventDefault();
              buttons[to]?.focus();
            }}
            onClick={() => setTab(key)}
          >
            {label}
          </button>
        ))}
      </div>
      {tab === "demands" ? (
        <DemandBoard {...props} />
      ) : tab === "weekly" ? (
        <WeeklyBoard {...props} />
      ) : (
        <PipelineBoard {...props} />
      )}
    </div>
  );
}
