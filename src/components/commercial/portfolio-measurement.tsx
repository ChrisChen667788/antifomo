import styles from "./response-collaboration.module.css";

type Bilingual = [string, string];

export type MeasurementAudit = {
  timing?: {
    participants: number;
    unlinked_runs: number;
    conflicting_runs: number;
    observed_us: number;
    removed_us: number;
    rounding_us: number;
    credited_seconds: number;
  };
  coverage?: {
    planned_tasks: number | null;
    missing_tasks: number | null;
    window_start: string | null;
    window_end: string | null;
    min_tasks: number;
    min_people: number | null;
    weak_groups: number;
    issues: string[];
    methods: Record<
      string,
      {
        observed: number;
        independent: number;
        unobserved: number | null;
        lower_rate: number | null;
        upper_rate: number | null;
      }
    >;
  };
};

const issues: Record<string, Bilingual> = {
  unbounded_period: ["未锁定起止时间", "Window not fixed"],
  unplanned_sample: ["未指定计划题数", "No planned sample size"],
  incomplete_assignment: ["计划题目未收齐", "Tasks missing"],
  no_people_minimum: ["未指定最低人数", "No participant minimum"],
  unlinked_participant: ["缺少匿名码", "Unlinked participants"],
  simultaneous_methods: [
    "同人跨方法计时重叠",
    "Concurrent methods for one person",
  ],
  insufficient_strata: ["分组样本不足", "Insufficient samples per group"],
  missing_costs: ["成本未齐", "Incomplete costs"],
  mixed_origins: ["计时来源不同", "Mixed time sources"],
  mixed_configurations: ["同一方法使用多个配置", "Configuration drift"],
  missing_time: ["缺少有效工时", "Effective time missing"],
  unpaired_tasks: ["有题目未同源配对", "Unmatched tasks"],
};
const methodNames: Record<string, Bilingual> = {
  native: ["原生", "Native"],
  local: ["本地模型", "Local"],
  memory: ["可选记忆", "Memory"],
};
export const measurementErrors: Record<string, Bilingual> = {
  portfolio_employee_plan: [
    "员工评测请填写起止时间、计划题数和每组最低人数。",
    "Employee trials require a window, a task count and a participant minimum.",
  ],
  portfolio_measure_identity: [
    "请填写本期发放的匿名码。",
    "Enter the participant code issued for this period.",
  ],
  portfolio_measure_window: [
    "操作区间需在本期起止时间内。",
    "Keep the interval within the trial window.",
  ],
  portfolio_measure_capacity: [
    "已达到计划题数，请核对题目编号。",
    "Task limit reached. Check the task code.",
  ],
  portfolio_measure_person: [
    "同题同方法应沿用原参与人的匿名码。",
    "Use the original participant code for this task and method.",
  ],
};

export function MeasurementSummary({
  en,
  audit,
}: {
  en: boolean;
  audit: MeasurementAudit;
}) {
  const t = (zh: string, english: string) => (en ? english : zh);
  const { timing: c, coverage: s } = audit;
  if (!c || !s)
    return (
      <p className={styles.caption}>
        {t(
          "旧口径未按人跨任务排重，不能用于员工组织回报测算。",
          "Legacy timing lacks participant-level deduplication and cannot support employee ROI.",
        )}
      </p>
    );
  const lang = en ? "en" : "zh-CN";
  const when = (iso: string) =>
    new Date(iso).toLocaleString(lang, { timeZoneName: "short" });
  const seconds = (us: number) =>
    (us / 1e6).toLocaleString(lang, { maximumFractionDigits: 6 }) + " s";
  const pct = (n: number) =>
    n.toLocaleString(lang, { style: "percent", maximumFractionDigits: 1 });
  return (
    <details>
      <summary>
        {t("样本与计时核对", "Sample and time audit")} ·{" "}
        {t("已识别人数", "Participants")} {c.participants} ·{" "}
        {t("重叠扣除", "Overlap removed")} {seconds(c.removed_us)}
      </summary>
      {s.issues.length > 0 && (
        <p>
          <b>{t("待核对", "Check")}</b> ·{" "}
          {s.issues.map((k) => issues[k]?.[en ? 1 : 0] ?? k).join(" / ")}
        </p>
      )}
      {s.window_start && s.window_end && (
        <p>
          {when(s.window_start)} – {when(s.window_end)}
        </p>
      )}
      <p>
        {t("计划题数", "Target tasks")} {s.planned_tasks ?? "—"} ·{" "}
        {t("未登记题数", "Unrecorded")} {s.missing_tasks ?? "—"}
      </p>
      <p>
        {t(
          "按岗位、经验和难度分组。每组每种方法至少",
          "By role, experience and difficulty. Per method, at least",
        )}{" "}
        {s.min_tasks} {t("对可比题目", "matched tasks")} / {s.min_people ?? "—"}{" "}
        {t("人", "participants")} · {t("不足组数", "Below target")}{" "}
        {s.weak_groups}
      </p>
      <div className={styles.compare}>
        {Object.entries(s.methods)
          .filter(([method, r]) => method !== "memory" || r.observed > 0)
          .map(([method, r]) => (
            <div key={method}>
              <b>{methodNames[method]?.[en ? 1 : 0] ?? method}</b>
              <p>
                {t("独立完成", "Independent")} {r.independent}/{r.observed} ·{" "}
                {t("缺测", "Missing")} {r.unobserved ?? "—"}
              </p>
              {r.lower_rate !== null && r.upper_rate !== null && (
                <p>
                  {t("可能范围", "Possible range")} {pct(r.lower_rate)} –{" "}
                  {pct(r.upper_rate)}
                </p>
              )}
            </div>
          ))}
      </div>
      <p className={styles.caption}>
        {t(
          "范围按缺测全部未完成、全部独立完成两种情形计算。分母为计划题数。",
          "Bounds assume none or all missing trials were completed independently, over the planned tasks.",
        )}
      </p>
      <p>
        {t("各任务工时合计", "Task time")} {seconds(c.observed_us)} −{" "}
        {t("重叠", "overlap")} {seconds(c.removed_us)} −{" "}
        {t("不足整秒", "fractions")} {seconds(c.rounding_us)} ={" "}
        {t("计入工时", "credited")} {c.credited_seconds} s
      </p>
      <p>
        {t("未关联记录", "Unlinked runs")} {c.unlinked_runs} ·{" "}
        {t("跨方法冲突", "Conflicting runs")} {c.conflicting_runs}
      </p>
      <p className={styles.caption}>
        {t(
          "同一人的多页操作只记一次。返工优先于复核和操作，同级均分，等待与后台不计入工时。重叠扣除不算产品节省。",
          "One clock per participant. Rework precedes review, then active work. Ties split equally. Waiting and background are excluded. Deduplication is not a productivity gain.",
        )}
      </p>
    </details>
  );
}
