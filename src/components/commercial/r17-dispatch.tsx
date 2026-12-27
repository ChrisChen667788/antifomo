"use client";
import { useState } from "react";
import type { ServiceCase } from "@/lib/api/commercial-service-cases";
import styles from "./r17-delivery.module.css";

function local(date?: string | null) {
  if (!date || !Number.isFinite(Date.parse(date))) return "待核";
  return new Date(date).toLocaleString("zh-CN", {
    timeZone: "Asia/Shanghai",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  });
}

export function ResponseTiming({
  clocks: c,
}: {
  clocks: ServiceCase["clocks"];
}) {
  const s = c.response_status;
  if (!s || s === "closed" || s === "responded") return null;
  const pending = s === "unverified" || c.pending_review || !c.response_due_at;
  return (
    <div
      className={
        !pending && (s === "late" || s === "due") ? styles.late : styles.muted
      }
    >
      {pending
        ? "待首响 · 时限待核"
        : (s === "late"
            ? "已过首响时点"
            : s === "due"
              ? "首响临期"
              : "待首响") +
          " · " +
          local(c.response_due_at) +
          "（上海）"}
    </div>
  );
}

export function escalation(row: ServiceCase) {
  const { handover: h, clocks: c, data: d } = row;
  const tasks: string[] = [];
  const current =
    h?.state === "accepted" &&
    h.can_promise &&
    !h.missing.length &&
    d.shift?.received &&
    d.shift.receiver_id === h.on_duty
      ? d.shift.readback
      : undefined;
  if (c.response_status === "late" || c.response_status === "due")
    tasks.push("立即核对首响责任和客户回执");
  else if (c.first_response_minutes == null) tasks.push("明确首次响应的责任人");
  if (c.pending_review || !d.contract || !h?.can_promise)
    tasks.push("补核适用合同与计时依据，暂缓对外承诺");
  else if (c.overdue) tasks.push("复核处理超时，向值班负责人说明影响");
  if (c.reopen_count)
    tasks.push(
      "已重开 " + c.reopen_count + " 次，对比上次关闭证据与本次复发范围",
    );
  if (!current) tasks.push("核实接班授权、维护窗口与回退条件");
  if (d.state === "waiting") tasks.push("核清等待方和恢复处理条件");
  if (row.next_visit_status === "overdue")
    tasks.push("核实回访逾期原因和补访安排");
  return { current, tasks };
}

export function EscalationBrief({
  row,
  member,
}: {
  row: ServiceCase;
  member: (id: string) => string;
}) {
  const [checked, mark] = useState<string[]>([]);
  const { current, tasks } = escalation(row);
  if (row.data.state === "closed") return null;
  const onDuty = row.handover?.on_duty || row.data.owner_id;
  const remaining = tasks.filter((t) => !checked.includes(t)).length;
  return (
    <details className={styles.panel}>
      <summary>
        交班与升级核查 ·{" "}
        {tasks.length ? remaining + " 项待复述" : "核对值守路径"}
      </summary>
      <div className={styles.bar}>
        <span>当前值守 · {member(onDuty)}</span>
        <span className={styles.muted}>
          第 {row.revision} 版 · {local(row.clocks.as_of)}（上海）
        </span>
      </div>
      <ResponseTiming clocks={row.clocks} />
      {current ? (
        <dl className={styles.facts}>
          <div>
            <dt>升级路径</dt>
            <dd>{current.escalation}</dd>
          </div>
          <div>
            <dt>观察截止</dt>
            <dd>{local(current.observe_until)}</dd>
          </div>
          <div>
            <dt>接班约定回访</dt>
            <dd>{local(current.next_visit_at)}</dd>
          </div>
        </dl>
      ) : (
        <p className={styles.late}>
          {row.handover?.missing?.join(" · ") || "接班记录尚待核实"}
          ，请先联系值守人。
        </p>
      )}
      <p className={styles.muted}>
        仅作班前复述。勾选不改变工单、不通知客户，也不代替升级审批。重新打开页面、时限状态或工单版本变化后重新核对。
      </p>
      {tasks.map((task) => (
        <div key={task} className={styles.line}>
          <label>
            <input
              type="checkbox"
              checked={checked.includes(task)}
              onChange={(e) =>
                mark(
                  e.target.checked
                    ? [...checked, task]
                    : checked.filter((t) => t !== task),
                )
              }
            />
            {task}
          </label>
        </div>
      ))}
      {!!tasks.length && !remaining && (
        <p role="status">复述完成。请将实际处理结果登记在工单事件中。</p>
      )}
    </details>
  );
}
