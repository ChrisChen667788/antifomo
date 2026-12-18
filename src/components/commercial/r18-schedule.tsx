"use client";
import { LevelPanel } from "./r19-level-panel";
import { useState } from "react";
import { calendarEnd, margin, schedule } from "./r18-plan";
import styles from "./r17-delivery.module.css";
type Choice = {
  id: string;
  title: string;
  days?: number;
  hint?: string;
  owner?: string;
  effort?: number;
};
type Estimate = { cost: number | null; effort: number | null };
type Snapshot = Estimate & { days: number; names: string; links: string[] };
type Props = {
  choices: Choice[];
  people?: { user_id: string; name: string }[];
  estimate: Estimate;
  jump: (id: string) => void;
};

export function ScenarioPlanner(props: Props) {
  const [base, pin] = useState<Snapshot | null>(null);
  const [cost, setCost] = useState(""),
    [effort, setEffort] = useState(""),
    [days, setDays] = useState(""),
    [date, setDate] = useState("");
  if (!props.choices.length) return null;
  return (
    <details className={styles.panel}>
      <summary>联排变更 · 核对关键路径和预算</summary>
      <p className={styles.muted}>
        只推演所选增量。完成前置项后才开始下一项，无关联项并行。先算依赖下限，再展开人员排期核对冲突。仅内部试算。
      </p>
      <div className={styles.inputs}>
        <label>
          原交付日
          <input
            type="date"
            className={styles.selector}
            value={date}
            onChange={(e) => setDate(e.target.value)}
          />
        </label>
        <label>
          最多顺延（天）
          <input
            className={styles.selector}
            type="number"
            min="0"
            value={days}
            onChange={(e) => setDays(e.target.value)}
          />
        </label>
        <label>
          可增人日
          <input
            className={styles.selector}
            type="number"
            min="0"
            step=".01"
            value={effort}
            onChange={(e) => setEffort(e.target.value)}
          />
        </label>
        <label>
          预算余量（元）
          <input
            className={styles.selector}
            type="number"
            min="0"
            step=".01"
            value={cost}
            onChange={(e) => setCost(e.target.value)}
          />
        </label>
      </div>
      {base && (
        <div className={styles.muted}>
          对照方案 · {base.names} · {base.days} 天 · {base.effort ?? "待补"}{" "}
          人日 · {base.cost ?? "待补"} 元
          <p>{base.links.join("；") || "全部并行"}</p>
          <button
            type="button"
            className={styles.action}
            onClick={() => pin(null)}
          >
            移除对照
          </button>
        </div>
      )}
      <DependencyGrid
        key={JSON.stringify(props.choices)}
        {...props}
        base={base}
        pin={pin}
        limits={{ cost, effort, days, date }}
      />
    </details>
  );
}

function diff(value: number | null, before: number | null, unit = "") {
  if (value == null || before == null) return "待补";
  const d = Math.round(value * 100) - Math.round(before * 100);
  return !Number.isSafeInteger(d)
    ? "超出范围"
    : d === 0
      ? "持平"
      : (d > 0 ? "+" : "") + String(d / 100) + unit;
}
function DependencyGrid({
  choices,
  people,
  estimate,
  jump,
  base,
  pin,
  limits,
}: Props & {
  base: Snapshot | null;
  pin: (s: Snapshot) => void;
  limits: { cost: string; days: string; date: string; effort: string };
}) {
  const [edges, change] = useState(new Map<string, string[]>());
  const [reviewed, setReviewed] = useState(false);
  const tasks = choices.map((t) => ({ ...t, before: edges.get(t.id) ?? [] }));
  const result = schedule(tasks);
  const name = (id: string) =>
    choices.find((t) => t.id === id)?.title ?? "待核";
  const snapshot =
    "days" in result
      ? {
          ...estimate,
          days: result.days,
          names: choices.map((t) => t.title).join("、"),
          links: tasks.flatMap((t) =>
            t.before.map((p) => name(p) + " → " + t.title),
          ),
        }
      : null;
  return (
    <>
      {tasks.map((t) => (
        <fieldset className={styles.line} key={t.id}>
          <legend>
            {t.title} · 顺延 {t.days ?? "待补"} 天
          </legend>
          <p className={styles.muted}>
            原依赖 · {t.hint || "待核"}
            {tasks.length > 1 ? "。勾选须先完成的变更。" : ""}
          </p>
          {tasks
            .filter((p) => p.id !== t.id)
            .map((p) => (
              <label key={p.id}>
                <input
                  type="checkbox"
                  aria-label={t.title + " 依赖 " + p.title}
                  checked={t.before.includes(p.id)}
                  onChange={(e) => {
                    change(
                      new Map(edges).set(
                        t.id,
                        e.target.checked
                          ? [...t.before, p.id]
                          : t.before.filter((b) => b !== p.id),
                      ),
                    );
                    setReviewed(false);
                  }}
                />
                {p.title}
              </label>
            ))}
        </fieldset>
      ))}
      {"error" in result ? (
        <p role="alert" className={styles.late}>
          {result.error} · {result.affected.map(name).join("、")}
        </p>
      ) : (
        <>
          <div className={styles.line}>
            <label>
              <input
                type="checkbox"
                checked={reviewed}
                onChange={(e) => setReviewed(e.target.checked)}
              />
              已核对依赖，未选项可以并行，外部前提已满足
            </label>
          </div>
          {reviewed && snapshot && (
            <>
              <dl className={styles.facts} aria-live="polite">
                <div>
                  <dt>组合顺延</dt>
                  <dd>
                    {result.days} 天 · {margin(limits.days, result.days, 0)}
                  </dd>
                </div>
                <div>
                  <dt>预计交付日</dt>
                  <dd>
                    {calendarEnd(limits.date, result.days) ??
                      (limits.date ? "日期越界" : "未填原交付日")}
                  </dd>
                </div>
                <div>
                  <dt>新增人日</dt>
                  <dd>{margin(limits.effort, estimate.effort)}</dd>
                </div>
                <div>
                  <dt>预算（元）</dt>
                  <dd>{margin(limits.cost, estimate.cost)}</dd>
                </div>
              </dl>
              <p className={styles.muted}>
                关键项没有机动时间。点名称核对原变更单。
              </p>
              {result.windows.map((w) => (
                <div key={w.id} className={styles.schedule}>
                  <button
                    type="button"
                    className={styles.action}
                    onClick={() => jump(w.id)}
                  >
                    {name(w.id)}
                  </button>
                  <div className={styles.timeline} aria-hidden="true">
                    <i
                      data-critical={w.slack === 0}
                      style={{
                        marginInlineStart:
                          (w.start / (result.days || 1)) * 100 + "%",
                        width:
                          ((w.finish - w.start) / (result.days || 1)) * 100 +
                          "%",
                      }}
                    />
                  </div>
                  <span>
                    +{w.start} → +{w.finish} 天 ·{" "}
                    {w.slack ? "可机动 " + w.slack + " 天" : "关键项"}
                  </span>
                </div>
              ))}
              {base && (
                <p role="status">
                  相对对照 · 工期 {diff(result.days, base.days, " 天")} · 人日{" "}
                  {diff(estimate.effort, base.effort)} · 费用{" "}
                  {diff(estimate.cost, base.cost, " 元")}
                </p>
              )}
              <button
                className={styles.action}
                type="button"
                onClick={() => pin(snapshot)}
              >
                {base ? "替换对照方案" : "设为本页对照方案"}
              </button>
              {people?.length ? (
                <LevelPanel
                  key={JSON.stringify(people.map((p) => p.user_id))}
                  people={people}
                  tasks={tasks.map((t) => ({ ...t, owner: t.owner ?? "" }))}
                  anchor={limits.date}
                  limit={limits.days}
                  jump={jump}
                />
              ) : null}
            </>
          )}
        </>
      )}
    </>
  );
}
