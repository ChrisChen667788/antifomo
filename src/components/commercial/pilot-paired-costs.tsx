"use client";
import { useState } from "react";
import { Disclosure, useAuthorizedRead } from "./r8-radar-ui";
import { Field, fieldClass, Notice, secondaryClass } from "./ui";
import type { AuthBoundary } from "./use-commercial-action";

const arms = { baseline: "旧流程", local: "原生工作台", enhanced: "增强方案" };
const experience = { new: "新人", experienced: "熟手" };
const roleNames = {
  sales: "销售",
  sa: "售前",
  delivery: "交付",
  service: "服务",
};
const state = {
  assigned: "已分配",
  returned: "已退回",
  completed: "已完成",
  failed: "失败",
  abandoned: "放弃",
};
type Team = {
  role: keyof typeof roleNames;
  experience: keyof typeof experience;
  arm: keyof typeof arms;
  missing: string[];
};
type Group = Team & {
  phase_minutes?:Record<string,number>;
  fee_fen?:Record<string,number>;
  retries?:number;
  failed_minutes?:number;
  quality_pct?:number;
  assigned: number;
  qualified: number;
  failed: number;
  abandoned: number;
  disputed: number;
  minutes: number;
  shifted_minutes: number;
  waiting: number;
  unit_minutes: number | null;
  total_fen: number | null;
  unit_fen: number | null;
  known_fen: number;
  duplicates: number;
  details: {
    task_ref: string;
    outcome: keyof typeof state;
    minutes: number;
    qualified: boolean;
    events: number;
    disputed?: boolean;
    duplicates?: number;
    known_fen?: number;
    waiting?: number;
    shifted_minutes?: number;
    missing?: string[];
    order?: number;
    actual_path?: string;
    pair_key?: string;
    attempts?: number;
    help_count?: number;
  }[];
};
type Comparison = Team & {
  base: keyof typeof arms;
  pairs: number;
  saving_pct: number | null;
  net_minutes?: number|null;
  unit_cost_delta_fen?:number|null;
};
type Report = {
  digest: string;
  cohort_id: string;
  groups: Group[];
  comparisons: Comparison[];
  unmatched_logs: number;
  eligible_for_review: false;
  external_actions: 0;
};
type Props = AuthBoundary & { path: string; token: string; cohort: string };
const name = (item: Team) =>
  roleNames[item.role] + " · " + experience[item.experience];
const money = (fen: number | null) =>
  fen === null ? "未知" : (fen / 100).toFixed(2) + " 元";
const compact = (value: number) =>
  value.toLocaleString("zh-CN", { maximumFractionDigits: 4 });
function savings(c: Comparison) {
  if (c.saving_pct === null || !c.pairs || c.missing.length)
    return "净节时未知";
  const delta = c.saving_pct;
  if (delta === 0) return "工时持平";
  if (delta < 0) return "额外投入 " + compact(-delta) + "%";
  return "净节时 " + compact(delta) + "%";
}
function GroupDetails({ row: g }: { row: Group }) {
  return (
    <details className="border-t py-2">
      <summary className="cursor-pointer">
        {name(g)} · {arms[g.arm]} · 失败 {g.failed} · 放弃 {g.abandoned} · 争议{" "}
        {g.disputed}
      </summary>
      <p>
        已计入合计的其他岗位投入 {g.shifted_minutes} 人分钟，另列等待{" "}
        {g.waiting} 分钟。去重剔除费用凭据 {g.duplicates} 行。
      </p>
      {g.phase_minutes && g.fee_fen && <>
        <p>合格率 {g.quality_pct}% · 退回 {g.retries} 次 · 未合格投入 {g.failed_minutes} 人分钟</p>
        <p>人分钟　准备 {g.phase_minutes.prepare} · 办理 {g.phase_minutes.work} · 求助 {g.phase_minutes.help} · 核对 {g.phase_minutes.check} · 评审 {g.phase_minutes.review} · 重录 {g.phase_minutes.reentry} · 返工 {g.phase_minutes.rework}</p>
        <p>额外费用　推理 {money(g.fee_fen.inference)} · 存储 {money(g.fee_fen.storage)} · 运维 {money(g.fee_fen.operations)} · 外部复核 {money(g.fee_fen.review)}</p>
      </>}
      {g.missing.length > 0 && <p>缺口 · {g.missing.join("、")}</p>}
      {g.details.map((d, i) => (
        <article
          className="break-words border-t py-2"
          key={d.task_ref + "-" + i}
        >
          <p>
            {d.task_ref} · {state[d.outcome]} ·{" "}
            {d.qualified ? "合格" : "未计入合格"} · {d.events} 行有效工时 ·{" "}
            {d.events ? d.minutes + " 人分钟" : "工时未知"}
            {d.disputed && " · 两份评审有分歧"}
          </p>
          {d.pair_key && (
            <p>
              配对 {d.pair_key.slice(0, 8)} · 第 {d.order} 题 · 实际路径{" "}
              {arms[d.actual_path as keyof typeof arms] ?? "待核"} · 提交{" "}
              {d.attempts} 次 · 求助 {d.help_count} 次
            </p>
          )}
          {d.events > 0 && d.known_fen !== undefined && (
            <p>
              已知成本 {money(d.known_fen)} · 跨岗 {d.shifted_minutes} 人分钟 ·
              等待 {d.waiting} 分钟 · 去重 {d.duplicates} 行
            </p>
          )}
          {!!d.missing?.length && <p>待核 · {d.missing.join("、")}</p>}
        </article>
      ))}
    </details>
  );
}
function ReportBody(data: Props) {
  const read = useAuthorizedRead<Report>(
    data.path + "/paired-costs",
    data.token,
    data,
  );
  const [role, setRole] = useState("all");
  const report = read.data;
  if (!report)
    return (
      <Notice
        error={read.error}
        message={read.busy ? "正在核对配对与费用…" : undefined}
      />
    );
  if (report.cohort_id !== data.cohort)
    return <p role="alert">演练组已变化，请重新读取试点。</p>;
  const filter = (r: Team) => role === "all" || role === r.role;
  const groups = report.groups.filter(filter);
  return (
    <section aria-label="合格产出成本对照" className="space-y-3">
      <div className="flex flex-wrap items-end gap-2">
        <Field label="核算岗位">
          <select
            className={fieldClass}
            value={role}
            onChange={(e) => setRole(e.target.value)}
          >
            <option value="all">全部岗位</option>
            {Object.entries(roleNames).map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </select>
        </Field>
        <button
          type="button"
          className={secondaryClass}
          onClick={() => read.reload()}
        >
          重新核算
        </button>
      </div>
      <p>
        合成演练 · {report.cohort_id} · 核算摘要 {report.digest.slice(0, 12)} ·
        全组未匹配工时 {report.unmatched_logs} 行
      </p>
      <p>
        每件成本包含失败、返工与放弃产生的投入。没有合格件或缺少计价依据时，单位成本留空。
      </p>
      {groups.length ? (
        <table className="cu-ledger" aria-label="按岗位、熟练度和方案核算">
          <thead>
            <tr>
              {[
                "岗位与方案",
                "合格 / 分配",
                "已记人分钟",
                "每件人分钟",
                "总成本",
                "每件成本",
              ].map((label) => (
                <th key={label} scope="col">
                  {label}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {groups.map((g) => (
              <tr key={name(g) + g.arm}>
                <th scope="row">
                  {name(g)} · {arms[g.arm]}
                </th>
                <td data-label="合格 / 分配">
                  {g.qualified} / {g.assigned}
                </td>
                <td data-label="已记人分钟">{g.minutes}</td>
                <td data-label="每件人分钟">
                  {g.unit_minutes === null || !g.qualified
                    ? "未知"
                    : compact(g.unit_minutes)}
                </td>
                <td data-label="总成本">
                  {money(g.total_fen)}
                  {g.total_fen === null && (
                    <span>（已知 {money(g.known_fen)}）</span>
                  )}
                </td>
                <td data-label="每件成本">
                  {money(
                    g.total_fen === null || !g.qualified ? null : g.unit_fen,
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        <p>当前岗位尚无已分配任务。</p>
      )}
      <h4>同等质量的配对结果</h4>
      {(["baseline", "local"] as const).map((base) => {
        const arm = base === "baseline" ? "local" : "enhanced";
        const comparisons = report.comparisons.filter(
          (c) => filter(c) && c.base === base && c.arm === arm,
        );
        return (
          <section key={base} className="space-y-1">
            <h5>
              {arms[base]} → {arms[arm]}{arm==="enhanced"?"（等质净节时至少 15% 才可提交评审）":""}
            </h5>
            {comparisons.length ? (
              comparisons.map((c) => (
                <p key={name(c)}>
                  {name(c)} · {c.pairs} 对 · {savings(c)}
                  {c.net_minutes!=null && c.unit_cost_delta_fen!=null && <> · 工时净减少 {c.net_minutes} 人分钟 · 每份合格产出成本净减少 {money(c.unit_cost_delta_fen)}</>}
                  {c.missing.length ? " · " + c.missing.join("、") : ""}
                </p>
              ))
            ) : (
              <p>尚无可比较的等质配对。</p>
            )}
          </section>
        );
      })}
      <h4>逐项核对工时与异常</h4>
      {groups.map((g) => (
        <GroupDetails key={name(g) + g.arm} row={g} />
      ))}
      <p>仅供演练复算。释放工时不能直接计为现金收益。未发起增强启用评审。</p>
    </section>
  );
}
export function PairedCosts(props: Props) {
  return (
    <Disclosure title="配对成本与跨岗投入">
      <ReportBody {...props} />
    </Disclosure>
  );
}
