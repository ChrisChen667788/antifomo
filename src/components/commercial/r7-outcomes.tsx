"use client";
import { AdminEmpty } from "./admin-sections";
import css from "./admin-sections.module.css";
import { useEffect, useRef, useState } from "react";
import {
  commercialRequest,
  commercialResponse,
  type CommercialSpace,
} from "@/lib/api/commercial";
import {
  type AuthBoundary,
  useCommercialAction,
} from "./use-commercial-action";
import { Field, fieldClass, secondaryClass } from "./ui";

import { useCommercialRedesign } from "./workbench-edition";
import { useReturnState } from "./workspace-navigation";

type Stats = {
  observations: number;
  completed: number;
  failed: number;
  abandoned: number;
  pairs: number;
  slower: number;
  unattested: number;
  median_saved_minutes: number | null;
  known_cost_fen: number | null;
  cost_samples: number;
};
type Row = {
  day: string;
  opportunity_id: string;
  pilot_id: string;
  role: string;
  difficulty: string;
  outcome: string;
  attested: boolean;
  saved_minutes: number | null;
  missed_items: number | null;
  rework_count: number | null;
};
type Report = {
  summary: Stats;
  by_role: Record<string, Stats>;
  items: Row[];
  detail_total?: number;
  limit: number;
};
const roles: Record<string, string> = {
  sales: "销售",
  sa: "售前",
  delivery: "交付",
  service: "服务",
};
const outcomes: Record<string, string> = {
  completed: "完成",
  failed: "失败",
  abandoned: "放弃",
};
const difficulties: Record<string, string> = {
  routine: "常规",
  complex: "复杂",
  uncertain: "条件不明",
};
type Props = AuthBoundary & {
  token: string;
  space: CommercialSpace;
  onOpen: (id: string) => void;
};

const cohorts = {
  all: "全部观察",
  paired: "已配对",
  unpaired: "未配对",
  slower: "用时增加",
  failed: "失败",
  abandoned: "放弃",
};
type Cohort = keyof typeof cohorts;
const minutes = (value: number | null) =>
  value === null
    ? "尚无可比较的前后记录"
    : value === 0
      ? "用时持平"
      : (value < 0 ? "多用 " : "节省 ") + Math.abs(value) + " 分钟";
const environments: Record<string, string> = {
  internal: "团队内测",
  customer: "客户现场",
  rehearsal: "隔离演练",
};

export function R7Outcomes({ token, space, onOpen, ...auth }: Props) {
  const candidate = useCommercialRedesign();
  const [detailRole, setDetailRole] = useReturnState("outcome-detail-role", "");
  const [cohort, setCohort] = useReturnState<Cohort>(
    "outcome-detail-cohort",
    "all",
  );
  const [environment, setEnvironment] = useReturnState(
    "outcome-environment",
    "internal",
  );
  const [difficulty, setDifficulty] = useReturnState("outcome-difficulty", "");
  const [since, setSince] = useReturnState("outcome-since", "");
  const [until, setUntil] = useReturnState("outcome-until", "");
  const [offset, setOffset] = useReturnState("outcome-offset", 0);
  const [selected, setSelected] = useReturnState("observation-selected", "");
  const [refresh, setRefresh] = useState(0);
  const [loaded, setLoaded] = useState<{ key: string; value: Report } | null>(
    null,
  );
  const { perform, error, busy } = useCommercialAction(auth);
  const params = new URLSearchParams({ environment });
  if (difficulty) params.set("difficulty", difficulty);
  if (since) params.set("since", since);
  if (until) params.set("until", until);
  const base =
    "/api/commercial/spaces/" +
    encodeURIComponent(space.space_id) +
    "/outcomes";
  if (candidate && detailRole) params.set("role", detailRole);
  if (candidate && cohort !== "all") params.set("cohort", cohort);
  const filter = params.toString();
  const url = base + "?" + filter + "&offset=" + offset;
  const key = JSON.stringify([token, url, refresh]);
  const invalid = !!since && !!until && since > until;
  useEffect(() => {
    let active = true;
    if (!invalid)
      void perform(() => commercialRequest<Report>(url, token)).then((r) => {
        if (active) setLoaded(r ? { key, value: r.value } : null);
      });
    return () => {
      active = false;
    };
  }, [key, perform, url, token, invalid]);
  const report = !invalid && loaded?.key === key ? loaded.value : null;
  const pageSize = report?.limit || 25;
  const observationId = (row: Row) =>
    [row.pilot_id, row.opportunity_id, row.role].join("-");
  const jump = useRef(false);
  const detail = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    if (error || invalid) jump.current = false;
    if (report && jump.current) {
      jump.current = false;
      detail.current?.focus();
    }
  }, [report, error, invalid]);
  function drill(role: string, group: Cohort) {
    if (role === detailRole && cohort === group && offset === 0)
      detail.current?.focus();
    else jump.current = true;
    setDetailRole(role);
    setCohort(group);
    setOffset(0);
    setSelected("");
  }
  function clearFilters() {
    setDetailRole("");
    setCohort("all");
    setSince("");
    setUntil("");
    setDifficulty("");
    setEnvironment("internal");
    setOffset(0);
    setSelected("");
  }
  async function download() {
    const file = await perform(async () =>
      (
        await commercialResponse(
          base + "/export?" + filter + (candidate ? "&include_scope=true" : ""),
          token,
        )
      ).blob(),
    );
    if (!file) return;
    const address = URL.createObjectURL(file.value);
    const link = document.createElement("a");
    link.href = address;
    link.download = "岗位成效-" + environment + ".csv";
    link.click();
    window.setTimeout(() => URL.revokeObjectURL(address), 1000);
  }
  const controls = (
    <>
      <div className="cu-report-controls">
        <Field label="试点环境">
          <select
            className={fieldClass}
            value={environment}
            onChange={(e) => {
              setEnvironment(e.target.value);
              setOffset(0);
              setSelected("");
            }}
          >
            <option value="internal">团队内测</option>
            <option value="customer">客户现场</option>
            <option value="rehearsal">隔离演练</option>
          </select>
        </Field>
        <Field label="案例难度">
          <select
            className={fieldClass}
            value={difficulty}
            onChange={(e) => {
              setDifficulty(e.target.value);
              setOffset(0);
              setSelected("");
            }}
          >
            <option value="">全部</option>
            {Object.entries(difficulties).map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </select>
        </Field>
        <Field label="观察始日">
          <input
            className={fieldClass}
            type="date"
            value={since}
            onChange={(e) => {
              setSince(e.target.value);
              setOffset(0);
              setSelected("");
            }}
          />
        </Field>
        <Field label="观察止日">
          <input
            className={fieldClass}
            type="date"
            value={until}
            onChange={(e) => {
              setUntil(e.target.value);
              setOffset(0);
              setSelected("");
            }}
          />
        </Field>
      </div>
      <p className="cu-meta">
        观察日期按北京时间。已记录费用只汇总已确认且登记实际费用的观察。
      </p>
    </>
  );
  return (
    <section
      aria-label="岗位成效复盘"
      className="cu-panel cu-outcomes space-y-4"
    >
      {candidate ? (
        <details className="cu-outcome-filter">
          <summary>
            筛选观察
            <span>
              {environments[environment]} ·{" "}
              {difficulties[difficulty] || "全部难度"} · {since || "不限始日"}{" "}
              至 {until || "不限止日"}
            </span>
          </summary>
          {controls}
        </details>
      ) : (
        controls
      )}
      {invalid && <p role="alert">观察止日须在始日当天或之后。</p>}
      {error && <p role="alert">{error}</p>}
      <button
        className={secondaryClass}
        disabled={busy || invalid}
        onClick={() => setRefresh((n) => n + 1)}
      >
        刷新统计
      </button>{" "}
      <button
        className={secondaryClass}
        disabled={!report || busy}
        onClick={() => void download()}
      >
        导出筛选明细
      </button>
      {!invalid && !error && !report && (
        <p role="status" className="cu-state-line">
          正在读取本次筛选的观察…
        </p>
      )}
      {(difficulty ||
        since ||
        until ||
        detailRole ||
        cohort !== "all" ||
        environment !== "internal") && (
        <button className={secondaryClass} onClick={clearFilters}>
          清除筛选
        </button>
      )}
      {report && (
        <>
          {candidate ? (
            <div className={"cu-report-scope " + css.stage}>
              <strong>
                {minutes(report.summary.median_saved_minutes)}
                {report.summary.pairs > 0 && "（中位数）"}
              </strong>
              <button
                className="cu-outcome-drill"
                onClick={() => drill("", "paired")}
              >
                已配对 {report.summary.pairs} / {report.summary.observations}
              </button>
              <button
                className="cu-outcome-drill"
                onClick={() => drill("", "unpaired")}
              >
                未配对 {report.summary.observations - report.summary.pairs}
              </button>
              <button
                className="cu-outcome-drill"
                onClick={() => drill("", "slower")}
              >
                用时增加 {report.summary.slower}
              </button>
            </div>
          ) : (
            <p>
              共 {report.summary.observations} 条岗位观察，其中{" "}
              {report.summary.pairs}{" "}
              条已确认完成且具备成对用时。节时中位数按这些样本计算，负数表示用时增加。
            </p>
          )}
          <div
            className="overflow-x-auto cu-role-stats"
            role="region"
            aria-label="岗位统计横向表格"
            tabIndex={0}
          >
            <table
              aria-label="按岗位统计"
              className="cu-metric-table w-full min-w-[640px] text-left text-sm tabular-nums [&_td]:px-3 [&_td]:py-3 [&_th]:px-3 [&_th]:py-3"
            >
              <thead className="bg-[var(--work-inset)]">
                <tr>
                  {[
                    "岗位",
                    "完成 / 失败 / 放弃",
                    "成对 / 总数",
                    "节时中位数（分钟）",
                    "用时增加",
                    "已记录费用（元）",
                  ].map((h) => (
                    <th scope="col" key={h}>
                      {h}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {Object.entries(report.by_role).map(([k, s]) => (
                  <tr key={k} className="border-b border-[var(--cu-line)]">
                    <th scope="row">{roles[k]}</th>
                    <td>
                      {s.completed} / {s.failed} / {s.abandoned}
                    </td>
                    <td>
                      {candidate ? (
                        <button
                          className="cu-outcome-drill"
                          aria-label={roles[k] + "已配对明细"}
                          onClick={() => drill(k, "paired")}
                        >
                          {s.pairs} / {s.observations}
                        </button>
                      ) : (
                        <>
                          {s.pairs} / {s.observations}
                        </>
                      )}
                    </td>
                    <td>
                      {candidate
                        ? minutes(s.median_saved_minutes)
                        : (s.median_saved_minutes ?? "无成对样本")}
                    </td>
                    <td>{s.slower}</td>
                    <td>
                      {s.known_cost_fen === null
                        ? "待核"
                        : (s.known_cost_fen / 100).toFixed(2)}
                      （{s.cost_samples} 条）
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <h3
            className="cu-panel-title"
            id="cu-observation-detail"
            ref={detail}
            tabIndex={-1}
          >
            观察明细
          </h3>
          {candidate && (
            <div className="cu-report-controls">
              <Field label="明细岗位">
                <select
                  className={fieldClass}
                  value={detailRole}
                  onChange={(e) => drill(e.target.value, cohort)}
                >
                  <option value="">全部岗位</option>
                  {Object.entries(roles).map(([k, v]) => (
                    <option key={k} value={k}>
                      {v}
                    </option>
                  ))}
                </select>
              </Field>
              <Field label="明细范围">
                <select
                  className={fieldClass}
                  value={cohort}
                  onChange={(e) => drill(detailRole, e.target.value as Cohort)}
                >
                  {Object.entries(cohorts).map(([k, v]) => (
                    <option key={k} value={k}>
                      {v}
                    </option>
                  ))}
                </select>
              </Field>
              <span>
                {report.detail_total ?? report.summary.observations} 条符合条件
              </span>
            </div>
          )}
          {report.items.length === 0 && (
            <AdminEmpty title="当前条件下暂无岗位观察。">
              {detailRole || cohort !== "all"
                ? "可放宽明细范围，保留当前观察日期和试点环境。"
                : "请核对试点环境与日期范围。成对节时需要同一任务的前后用时。"}
            </AdminEmpty>
          )}
          {candidate && (detailRole || cohort !== "all") && (
            <button
              type="button"
              className={secondaryClass}
              onClick={() => drill("", "all")}
            >
              仅清除明细筛选
            </button>
          )}
          {selected &&
            !report.items.some((r) => observationId(r) === selected) && (
              <p role="status" className="cu-state-line">
                之前查看的观察已不在当前列表。
              </p>
            )}
          {report.items.map((r) => (
            <div
              key={[r.pilot_id, r.opportunity_id, r.role].join("/")}
              className="cu-observation border-b border-[var(--cu-line)] py-2 text-sm"
              data-selected={selected === observationId(r)}
            >
              <strong>
                {r.day} · {roles[r.role]} · {outcomes[r.outcome]}
              </strong>
              　{difficulties[r.difficulty]}　
              {r.attested ? "已按该环境确认" : "待本人确认"}　
              {candidate
                ? r.saved_minutes === null
                  ? !r.attested
                    ? "未配对 · 待本人确认"
                    : r.outcome !== "completed"
                      ? "未配对 · 未完成"
                      : "未配对 · 缺少前后用时"
                  : minutes(r.saved_minutes)
                : "节时 " +
                  (r.saved_minutes == null
                    ? "待核"
                    : r.saved_minutes + " 分钟")}
              　漏项 {r.missed_items ?? "待核"}　返工 {r.rework_count ?? "待核"}
              　
              <button
                className={secondaryClass}
                data-return-focus={"observation-" + observationId(r)}
                onClick={() => {
                  setSelected(observationId(r));
                  onOpen(r.opportunity_id);
                }}
              >
                打开商机
              </button>
            </div>
          ))}
          <nav className="cu-pager" aria-label="观察分页">
            <button
              className={secondaryClass}
              disabled={offset === 0}
              onClick={() => {
                setSelected("");
                setOffset(Math.max(0, offset - pageSize));
              }}
            >
              上一页
            </button>
            <span>第 {1 + Math.floor(offset / pageSize)} 页</span>
            <button
              className={secondaryClass}
              disabled={
                offset + pageSize >=
                (report.detail_total ?? report.summary.observations)
              }
              onClick={() => {
                setSelected("");
                setOffset(offset + pageSize);
              }}
            >
              下一页
            </button>
          </nav>
        </>
      )}
    </section>
  );
}
