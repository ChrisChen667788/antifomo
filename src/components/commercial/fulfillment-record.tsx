"use client";

import type {
  Expansion,
  ServiceCase,
} from "@/lib/api/commercial-service-cases";
import { pausedForCustomer } from "./r22-service-wait";
import { serviceDuration } from "@/lib/api/commercial-service-cases";
import type { ProjectProps } from "./project-tools";
import styles from "./fulfillment-record.module.css";

export const memberName = (members: ProjectProps["assignees"], id?: string) =>
  members.find((member) => member.user_id === id)?.name ??
  (id ? "已登记成员" : "未记录");

function duration(minutes: number) {
  if (minutes < 60) return serviceDuration(minutes);
  const tenths = Math.round(minutes * 10);
  const hours = Math.floor(tenths / 600);
  const rest = (tenths % 600) / 10;
  return hours + " 小时" + (rest ? " " + rest + " 分" : "");
}

export function ContractClock({
  data,
  clocks,
}: Pick<ServiceCase, "data" | "clocks">) {
  if (!data.contract) return <span>时限未知 · 缺适用合同</span>;
  if (clocks.remaining_minutes == null)
    return <span>时限待核 · 缺计时依据</span>;
  const paused = pausedForCustomer(data, clocks);
  const label = paused
    ? "已暂停 · 暂停时"
    : data.state === "closed"
      ? "关闭时"
      : "";
  const remaining = duration(Math.abs(clocks.remaining_minutes));
  return (
    <span className={clocks.overdue ? styles.overdue : undefined}>
      {label}
      {clocks.overdue ? "已超时 " : "余 "}
      {remaining}
    </span>
  );
}

export function NextVisit({
  data,
  overdue,
}: {
  data: ServiceCase["data"];
  overdue?: boolean;
}) {
  const follow = data.r7_followup;
  if (!follow || follow.status !== "pending") return <span>待安排</span>;
  return (
    <div>
      <time
        className={overdue ? styles.overdue : undefined}
        dateTime={follow.due_on}
      >
        {follow.due_on}
        {overdue && " · 回访逾期"}
      </time>
      <small className={styles.muted}>{follow.action}</small>
    </div>
  );
}

export function RenewalReceipts({
  candidates,
  replies,
  members,
  sourceTitle,
  openOpportunity,
}: {
  candidates: Expansion[];
  replies: { id: string; conversation: string; feedback: string }[];
  members: ProjectProps["assignees"];
  sourceTitle: string;
  openOpportunity: (id: string) => void;
}) {
  return (
    <section className={styles.block} aria-label="续约交接回执">
      <h3>续约交接回执</h3>
      {candidates.length === 0 && (
        <p className={styles.muted}>本工单暂无可查看的续约或扩展线索。</p>
      )}
      {candidates.map((candidate) => {
        const reply = replies.find((r) => r.id === candidate.reply_id);
        return (
          <article className={styles.item} key={candidate.id}>
            <h4>
              {candidate.department} ·{" "}
              {candidate.status === "accepted"
                ? "销售已接手"
                : candidate.status === "returned"
                  ? "销售已退回"
                  : "等待销售接手"}
            </h4>
            <dl className={styles.facts}>
              <div>
                <dt>来源工单</dt>
                <dd>{sourceTitle}</dd>
              </div>
              <div>
                <dt>提交人 / 接手销售</dt>
                <dd>
                  {memberName(members, candidate.proposed_by)} /{" "}
                  {memberName(members, candidate.owner_id)}
                </dd>
              </div>
              <div>
                <dt>客户回访</dt>
                <dd>
                  {reply
                    ? reply.conversation + " · " + reply.feedback
                    : "未关联可读回访"}
                </dd>
              </div>
              <div>
                <dt>
                  {candidate.status === "returned" ? "退回原因" : "销售决定"}
                </dt>
                <dd>{candidate.decision_reason || "等待销售决定"}</dd>
              </div>
              <div>
                <dt>下一步</dt>
                <dd>{candidate.next_step}</dd>
              </div>
              {candidate.decided_at && (
                <div>
                  <dt>决定时间（北京）</dt>
                  <dd>
                    {new Date(candidate.decided_at).toLocaleString("zh-CN", {
                      timeZone: "Asia/Shanghai",
                      hour12: false,
                    })}
                  </dd>
                </div>
              )}
            </dl>
            <details>
              <summary>查看线索判断依据</summary>
              <p>已证实价值 · {candidate.value}</p>
              <p>待核问题 · {candidate.counterevidence}</p>
              <p>合同到期 · {candidate.contract_end || "待核"}</p>
            </details>
            {candidate.opportunity_id && (
              <button
                className={styles.link}
                type="button"
                data-return-focus={"renewal-" + candidate.id}
                onClick={() => openOpportunity(candidate.opportunity_id!)}
              >
                打开接手商机
              </button>
            )}
          </article>
        );
      })}
    </section>
  );
}
