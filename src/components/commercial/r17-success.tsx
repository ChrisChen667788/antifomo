"use client";
import { useState } from "react";
import { terms, type Plan } from "./r12-success-fields";
import styles from "./r17-delivery.module.css";

type Observation = Plan["data"]["observations"][number];
type Targets = NonNullable<Plan["data"]["targets"]>;
// A deficit is in hundredths of one event. Avoid deriving a count from rounded rates.
export function recovery(point: Observation, t: Targets, extra: number) {
  const { eligible, active, successful, requests } = point;
  const deficit = t.reliability * requests - 100 * successful;
  return {
    activate: Math.max(
      0,
      Math.ceil((eligible * t.adoption - 100 * active) / 100),
    ),
    shortfall: Math.max(0, Math.ceil(deficit / 100)),
    streak:
      deficit <= 0
        ? 0
        : t.reliability === 100
          ? null
          : Math.ceil(deficit / (100 - t.reliability)),
    successes: Math.max(0, Math.ceil((deficit + t.reliability * extra) / 100)),
  };
}

export function HealthRecovery({ data: d }: { data: Plan["data"] }) {
  const [value, setValue] = useState("100");
  const current = d.observations.at(-1),
    previous = d.observations.at(-2);
  if (!current || !d.targets) return null;
  const extra = Number(value);
  const valid = /^\d+$/.test(value) && extra >= 1 && extra <= 1000000000;
  const result = recovery(current, d.targets, valid ? extra : 0);
  const drift =
    previous &&
    (previous.eligible !== current.eligible ||
      previous.requests !== current.requests);
  return (
    <details className={styles.panel}>
      <summary>恢复目标试算 · {current.observed_on}</summary>
      {drift && (
        <p className={styles.late}>
          两期分母不同。适用人数 {previous.eligible} → {current.eligible}
          ，请求数 {previous.requests} → {current.requests}。请先核实统计范围。
        </p>
      )}
      <dl className={styles.facts}>
        <div>
          <dt>固定人数，达标还需活跃</dt>
          <dd>{result.activate} 人</dd>
        </div>
        <div>
          <dt>本期成功数缺口</dt>
          <dd>{result.shortfall} 次</dd>
        </div>
        <div>
          <dt>保持累计口径，最短连续成功</dt>
          <dd>
            {result.streak === null ? "无法恢复至 100%" : result.streak + " 次"}
          </dd>
        </div>
      </dl>
      <div className={styles.bar}>
        <label>
          假设新增请求{" "}
          <input
            type="number"
            step={1}
            min={1}
            max={1000000000}
            value={value}
            aria-invalid={!valid}
            className={styles.selector}
            onChange={(e) => setValue(e.target.value)}
          />
        </label>
        <span role="status">
          {!valid
            ? "请输入 1 至 10 亿的整数"
            : result.successes > extra
              ? "即使全部成功也无法达标"
              : "至少成功 " +
                result.successes +
                " 次，可失败 " +
                (extra - result.successes) +
                " 次"}
        </span>
      </div>
      <p className={styles.muted}>
        按最近一期的原始计数追加请求，目标成功率 {d.targets.reliability}
        %。若下一期单独统计，请按新分母重算。试算不写回观察记录。
      </p>
    </details>
  );
}

export function priorities(items: Plan[]) {
  return items
    .filter((p) => p.data.stage !== "completed")
    .map((plan) => {
      const { data: d, window: w, today, source } = plan;
      const work = d.interventions
        .filter((i) => i.status !== "confirmed")
        .sort((a, b) => a.due_on.localeCompare(b.due_on));
      const due = work.filter((i) => i.due_on <= today);
      const acknowledged = !!d.notice?.acknowledged;
      const requiresNotice = !acknowledged && d.stage === "active";
      const urgent = requiresNotice && !!w && w.days_left <= 7;
      const changed = source.current_revision !== d.ticket.revision;
      const risk =
        d.observations.at(-1)?.health === "red" ||
        d.commitments.some((c) => c.finding === "gap");
      const rank =
        urgent && w.days_left <= 0
          ? 0
          : due.length
            ? 1
            : urgent
              ? 2
              : requiresNotice && !w
                ? 3
                : changed || risk
                  ? 4
                  : 5;
      const next =
        d.stage !== "active"
          ? terms[d.stage]
          : urgent || (requiresNotice && !w)
            ? !w
              ? "补录通知窗口"
              : w.days_left < 0
                ? "核实逾期处理方案"
                : d.notice
                  ? "请销售确认通知安排"
                  : "核对并登记通知安排"
            : due.length
              ? "跟进到期干预"
              : changed
                ? "核对工单新版本"
                : risk
                  ? "复查承诺或健康缺口"
                  : requiresNotice && w?.status === "open"
                    ? "推进通知安排"
                    : (plan.blocking[0] ?? "复核交接条件");
      return { plan, work, due, urgent, changed, rank, next, acknowledged };
    })
    .sort(
      (a, b) =>
        a.rank - b.rank ||
        (a.rank === 1 ? a.due[0].due_on.localeCompare(b.due[0].due_on) : 0) ||
        (a.plan.window?.days_left ?? Infinity) -
          (b.plan.window?.days_left ?? Infinity) ||
        a.plan.id.localeCompare(b.plan.id),
    );
}

export function RenewalQueue({
  items,
  open,
  member,
  busy,
}: {
  items: Plan[];
  open: (id: string) => void;
  member: (id: string) => string;
  busy?: boolean;
}) {
  const [view, choose] = useState("active");
  const rows = priorities(items);
  if (!rows.length) return null;
  const groups = [
    { key: "active", label: "跟进中", lines: rows },
    {
      key: "notice",
      label: "七天内或逾期未确认",
      lines: rows.filter((r) => r.urgent),
    },
    {
      key: "intervention",
      label: "到期干预",
      lines: rows.filter((r) => r.due.length),
    },
    {
      key: "changed",
      label: "工单有更新",
      lines: rows.filter((r) => r.changed),
    },
  ];
  const selected = groups.find((g) => g.key === view)?.lines ?? [];
  return (
    <details className={styles.panel}>
      <summary>续约与干预次序 · {rows.length} 份计划</summary>
      <div className={styles.options} role="group" aria-label="按续约待办筛选">
        {groups.map((g) => (
          <button
            key={g.key}
            type="button"
            aria-pressed={view === g.key}
            onClick={() => choose(g.key)}
          >
            {g.label} {g.lines.length}
          </button>
        ))}
      </div>
      <p className={styles.muted}>
        按 {rows[0].plan.today}{" "}
        的本商机记录，先看今日或已过期未确认通知，再跟进到期干预、七天内通知及缺失窗口。切换计划前请先保存编辑。
      </p>
      {!selected.length && <p className={styles.line}>该条件下没有待办。</p>}
      {selected.map(
        ({ plan: p, work, due, changed, next, acknowledged, urgent }) => (
          <div key={p.id} className={styles.line}>
            <div className={styles.bar}>
              <button
                type="button"
                className={styles.action}
                disabled={busy}
                onClick={() => open(p.id)}
              >
                {p.data.title}
              </button>
              <span className={urgent ? styles.late : styles.muted}>
                {p.window ? "通知截止 " + p.window.deadline : "未设通知窗口"} ·{" "}
                {acknowledged ? "销售已确认" : "待核"}
              </span>
            </div>
            <div className={styles.bar}>
              <span>{next}</span>
              <span className={styles.muted}>
                {changed && "工单版本有变化 · "}到期 {due.length} / 待核{" "}
                {work.length} 项
              </span>
            </div>
            {work.length > 0 && (
              <p className={styles.muted}>
                最早干预 · {work[0].due_on} · {member(work[0].owner_id)} ·{" "}
                {work[0].issue}（{terms[work[0].status] ?? "待核"}）
              </p>
            )}
          </div>
        ),
      )}
    </details>
  );
}
