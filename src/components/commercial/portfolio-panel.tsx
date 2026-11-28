"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import {
  CommercialApiError,
  commercialRequest,
  type CommercialSpace,
} from "@/lib/api/commercial";
import type { OpportunityStage } from "@/lib/api/commercial-business";
import { stageLabels } from "./business-shared";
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
    citation_id: string;
    citation_revision: number;
    follow_up: string;
  }[];
  decision: null | {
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
type Comparison = {
  counts: {
    matched: number;
    changed: number;
    added: number;
    unchanged: number;
  };
  items: (Project & {
    change: "changed" | "added";
    before: Pick<Project, "stage" | "followup" | "due"> | null;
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
          <p>当前可读商机尚无已登记的产品缺口。</p>
        ))}
      {row && (
        <section
          key={row.key + "." + row.basis + "." + row.revision}
          aria-label="需求依据与取舍"
        >
          <h3>{row.question}</h3>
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
              </li>
            ))}
          </ul>
          {row.decision && (
            <p>
              已登记{choices[row.decision.choice]} · {row.decision.reason} ·
              复核日期 {row.decision.review_on}
              {!row.decision.current && " · 请重新核对依据"}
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
                ...fields,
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
  const current = usePortfolioRead<Pipeline>(
    base + "/pipeline",
    token,
    refresh,
    auth,
  );
  const compare = usePortfolioRead<Comparison>(
    checkpoint ? base + "/checkpoints/" + checkpoint : "",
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
                onChange={(e) => setCheckpoint(e.target.value)}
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
          </div>
          {checkpoint && compare.value && (
            <section aria-label="基线差异">
              <h3>与基线比较</h3>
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
} as const;
type WeeklyRow = {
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
type WeeklyQueue = {
  total: number;
  day: string;
  items: WeeklyRow[];
  assignees: { user_id: string; name: string }[];
};

function WeeklyBoard({ space, token, onOpen, ...auth }: Props) {
  const url = "/api/commercial/spaces/" + space.space_id + "/portfolio/weekly";
  const [offset, setOffset] = useState(0);
  const pageSize = 25;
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
    url + "?offset=" + offset + "&limit=" + pageSize,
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
        先看逾期、退回和待指派的项目行动。近七天协调过的行动保留在表中，方便会上复查。
      </p>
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
                  <td data-label="所在商机">{item.project}</td>
                  <td data-label="处理状态">
                    {item.blocker
                      ? blockers[item.blocker]
                      : item.status === "completed"
                        ? "已完成"
                        : "已协调"}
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
          <p>当前没有待协调行动，近七天也没有周会决议。</p>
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
          {row.blocker && (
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
    <div className="space-y-4">
      <div className="cu-list-tabs" role="group" aria-label="复盘主题">
        {[
          ["demands", "产品需求取舍"],
          ["pipeline", "商机组合复盘"],
          ["weekly", "周会协调"],
        ].map(([key, label]) => (
          <button
            key={key}
            aria-pressed={tab === key}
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
