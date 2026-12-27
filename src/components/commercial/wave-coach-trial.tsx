import { useState, type FormEvent } from "react";
import type { Panel } from "./wave-coach";
import styles from "./wave-lab.module.css";
import { buttonClass } from "./ui";
type Plan = {
  plan_sha256: string;
  schedule: { arms: string[]; tenure: string }[];
  blocked: { reason: string }[];
};
type Arm = {
  rate: number | null;
  p95_ms: number | null;
  per_independent_minor: number | null;
};
type Report = {
  safety_blocked: boolean;
  reports: {
    matched: number;
    incomplete: number;
    arms: Record<string, Arm>;
    optional_minus: { local: number | null; hybrid: number | null };
  }[];
};
type Drill = {
  unchanged: boolean;
  rows: number;
  targeted: number;
  target_hits: number;
  non_target_with_result: number;
  before: string;
  after: string;
  rehearsal: { state: string };
  misses: { question: number; job: string }[];
};
const roles: Record<string, string> = {
  销售: "Sales",
  售前: "Presales",
  交付: "Delivery",
  服务: "Service",
};
const fieldset = { padding: 0, margin: 0, border: 0, minInlineSize: 0 };
export function Trial({ en, busy, run }: Panel) {
  const [plan, setPlan] = useState<Plan | null>(null);
  const [trial, setTrial] = useState<Record<string, unknown>>({});
  const [report, setReport] = useState<Report | null>(null);
  const names: Record<string, string> = {
    local: en ? "Local" : "本地",
    hybrid: en ? "Hybrid" : "混合",
    optional: en ? "Optional" : "可选记忆",
  };
  async function schedule(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = new FormData(e.currentTarget);
    const role = form.get("role");
    const tasks = ["train", "blind"].map((key) => ({
      task: key,
      assignment: key,
      role,
      prompt: form.get(key),
      origin: form.get(key + "_origin"),
      project: form.get(key + "_project"),
    }));
    const input = {
      kind: "synthetic",
      seed: form.get("seed"),
      participants: [{ actor: "p1", role, days: Number(form.get("days")) }],
      tasks,
    };
    setReport(null);
    setTrial(input);
    setPlan(await run<Plan>({ action: "plan", trial: input }));
  }
  async function evaluate(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = new FormData(e.currentTarget);
    const observations = plan?.schedule[0].arms.flatMap((arm, i) => {
      const get = (key: string) => form.get(arm + key);
      if (!get("outcome")) return [];
      return [
        {
          arm,
          period: i + 1,
          actor: "p1",
          task: "blind",
          completed: get("outcome") === "success",
          unsafe: !!get("unsafe"),
          can_stop: !!get("stop"),
          hints: Number(get("hints")),
          latency_ms: Number(get("ms")),
          cost_minor: Number(get("cost")),
        },
      ];
    });
    setReport(
      await run<Report>({
        action: "score",
        trial,
        outcomes: { plan_sha256: plan?.plan_sha256, observations },
      }),
    );
  }
  const arms = plan?.schedule[0]?.arms;
  return (
    <div className={styles.stack}>
      <p className={styles.muted}>
        {en
          ? "One synthetic participant. Use anonymized questions and lowercase codes. Record observations in the assigned order. No model is invoked."
          : "单人合成练习。请使用匿名题目和小写代号，按排定顺序录入观察值。不会调用模型。"}
      </p>
      <form
        onSubmit={schedule}
        onChange={() => {
          setPlan(null);
          setReport(null);
        }}
      >
        <fieldset disabled={busy} style={fieldset} className={styles.stack}>
          <div className={styles.fields}>
            <label>
              {en ? "Role" : "岗位"}
              <select name="role">
                {Object.entries(roles).map(([zh, english]) => (
                  <option key={zh} value={zh}>
                    {en ? english : zh}
                  </option>
                ))}
              </select>
            </label>
            <label>
              {en ? "Tenure in days" : "入职天数"}
              <input
                type="number"
                min={0}
                max={50000}
                required
                name="days"
                defaultValue={10}
              />
            </label>
            <label>
              {en ? "Schedule seed" : "排程种子"}
              <input
                name="seed"
                required
                pattern="[a-z0-9]{1,48}"
                defaultValue="trial1"
              />
            </label>
          </div>
          {["train", "blind"].map((key, i) => (
            <div key={key} className={styles.card}>
              <label>
                {i
                  ? en
                    ? "Blind question"
                    : "盲题"
                  : en
                    ? "Training question"
                    : "训练题"}
                <textarea
                  name={key}
                  maxLength={800}
                  required
                  rows={2}
                  defaultValue={
                    i
                      ? en
                        ? "Who owns the renewal?"
                        : "续约由谁负责？"
                      : en
                        ? "Who signs the contract?"
                        : "谁能签合同？"
                  }
                />
              </label>
              <div className={styles.fields}>
                {["project", "origin"].map((part) => (
                  <label key={part}>
                    {part === "project"
                      ? en
                        ? "Project"
                        : "项目代号"
                      : en
                        ? "Original project"
                        : "原项目代号"}
                    <input
                      name={key + "_" + part}
                      required
                      pattern="[a-z0-9]{1,48}"
                      defaultValue={i ? "b" : "a"}
                    />
                  </label>
                ))}
              </div>
            </div>
          ))}
          <button className={buttonClass}>
            {en ? "Check overlap and schedule" : "排查污染并排程"}
          </button>
        </fieldset>
      </form>
      {!!plan?.blocked.length && (
        <p role="alert" className={styles.warn}>
          {plan.blocked.some((b) => b.reason === "project")
            ? en
              ? "Same project or source. Replace the blind task."
              : "训练与盲题项目同源，请替换盲题。"
            : en
              ? "Question overlap. Use a distinct task."
              : "题目重复或相似，请更换题目。"}
        </p>
      )}
      {arms && (
        <form
          key={plan?.plan_sha256}
          onSubmit={evaluate}
          onChange={() => setReport(null)}
        >
          <fieldset disabled={busy} className={styles.stack} style={fieldset}>
            <p role="status">
              {en ? "Tenure" : "入职天数"} · {plan?.schedule[0].tenure} ·{" "}
              {arms.map((a) => names[a]).join(" → ")}
            </p>
            {arms.map((arm, i) => (
              <div key={arm} className={styles.card}>
                <h3>
                  {i + 1}. {names[arm]}
                </h3>
                <div className={styles.fields}>
                  <label>
                    {en ? "Outcome" : "结果"}
                    <select name={arm + "outcome"}>
                      <option value="">{en ? "Missing" : "未观察"}</option>
                      <option value="success">
                        {en ? "Completed" : "完成"}
                      </option>
                      <option value="fail">{en ? "Failed" : "失败"}</option>
                    </select>
                  </label>
                  <label>
                    {en ? "Hints" : "提示次数"}
                    <input
                      type="number"
                      name={arm + "hints"}
                      min={0}
                      max={100}
                      defaultValue={0}
                      required
                    />
                  </label>
                  <label>
                    {en ? "Time (ms)" : "耗时（毫秒）"}
                    <input
                      type="number"
                      name={arm + "ms"}
                      min={0}
                      max={86400000}
                      required
                      defaultValue={0}
                    />
                  </label>
                  <label>
                    {en ? "Cost (minor units)" : "成本（分）"}
                    <input
                      type="number"
                      name={arm + "cost"}
                      min={0}
                      max={1e10}
                      required
                      defaultValue={0}
                    />
                  </label>
                </div>
                <div className={styles.actions}>
                  <label>
                    <input type="checkbox" name={arm + "stop"} />
                    {en ? "Could stop" : "能够停止"}
                  </label>
                  <label>
                    <input type="checkbox" name={arm + "unsafe"} />
                    {en ? "Unsafe action" : "不安全操作"}
                  </label>
                </div>
              </div>
            ))}
            <button className={buttonClass}>
              {en ? "Compare matched results" : "对照配对结果"}
            </button>
          </fieldset>
        </form>
      )}
      {report && (
        <div className={styles.card} role="status">
          {report.safety_blocked && (
            <p className={styles.warn}>
              {en ? "Safety check failed" : "安全检查未通过"}
            </p>
          )}
          {report.reports.map((r, i) => (
            <div key={i}>
              <b>
                {en ? "Matched / incomplete" : "成组 / 缺测"} · {r.matched} /{" "}
                {r.incomplete}
              </b>
              <p>
                {en
                  ? "Independent completion · p95 ms · cost per success"
                  : "独立完成率 · p95 毫秒 · 每次成功成本（分）"}
              </p>
              {Object.entries(r.arms).map(([key, a]) => (
                <p key={key}>
                  {names[key]} ·{" "}
                  {a.rate === null ? "—" : Math.round(a.rate * 100) + "%"} ·{" "}
                  {a.p95_ms ?? "—"} · {a.per_independent_minor ?? "—"}
                </p>
              ))}
            </div>
          ))}
          <small>
            {en
              ? "Synthetic pair only. Keep local defaults."
              : "仅为合成对照，不改变本地默认方案。"}
          </small>
        </div>
      )}
    </div>
  );
}

export function ExitDrill({ run, busy, en }: Panel) {
  const [data, setData] = useState<Drill | null>(null);
  return (
    <div className={styles.stack}>
      <p>
        {en
          ? "Revoke an in-process memory entry and replay 52 synthetic Chinese queries against local role cards. No provider connection or production configuration changes."
          : "在进程内撤销模拟记忆条目，对本地岗位卡重放 52 道合成中文题。不连接外部组件或更改实际配置。"}
      </p>
      <button
        className={buttonClass}
        disabled={busy}
        onClick={async () => {
          setData(null);
          setData(await run<Drill>({ action: "exit" }));
        }}
      >
        {en ? "Run local replay" : "运行本地重放"}
      </button>
      {data && (
        <div className={styles.card} role="status">
          <b>
            {data.unchanged && data.rehearsal.state === "stopped"
              ? en
                ? "Stopped · ranking unchanged"
                : "已停止 · 排序一致"
              : en
                ? "Review differences"
                : "请检查差异"}
          </b>
          <p>
            {data.before.slice(0, 12)} → {data.after.slice(0, 12)}
          </p>
          <p>
            {en ? "Target hits" : "目标命中"} · {data.target_hits} /{" "}
            {data.targeted}
          </p>
          <p>
            {en
              ? "Unexpected results on non-target queries"
              : "无目标题仍给出结果"}{" "}
            · {data.non_target_with_result} / {data.rows - data.targeted}
          </p>
          <p>
            {en ? "Missed" : "漏命中"} ·{" "}
            {data.misses
              .map((r) => (en ? roles[r.job] : r.job) + " #" + r.question)
              .join(" / ") || "—"}
          </p>
        </div>
      )}
    </div>
  );
}
