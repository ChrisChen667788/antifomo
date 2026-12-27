import type { Board } from "./r21-promises";
import styles from "./r21-promises.module.css";

export type ReviewPlan = {
  counts: Record<string, number>;
  missing: number;
  bottleneck: string[];
  preserve: string[];
  avoid: string[];
};

export function formatInstant(raw: string, en: boolean, zone?: string) {
  const d = new Date(raw);
  if (!Number.isFinite(d.getTime()) || !/(Z|[+-]\d\d:\d\d)$/i.test(raw)) {
    return en ? "Check date and time zone" : "请核对时间与时区";
  }
  return new Intl.DateTimeFormat(en ? "en-GB" : "zh-CN", {
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    timeZoneName: "longOffset",
    hourCycle: "h23",
    timeZone: zone,
  }).format(d);
}

export function PromiseContinuity({
  b,
  en,
  member,
}: {
  b: Board;
  en: boolean;
  member: (id: string) => string;
}) {
  const { review_plan: plan, handoff: hand, ticket, proposal } = b;
  if (!proposal) return null;
  const tr = (z: string, e: string) => (en ? e : z);
  const names: Record<string, string> = {
    manager: tr("经理签发", "Manager sign-off"),
    finance: tr("财务", "Finance"),
    delivery: tr("交付", "Delivery"),
    legal: tr("法务", "Legal"),
  };
  const list = (keys: string[]) =>
    keys.map((k) => names[k] ?? k).join(en ? ", " : "、");
  const author = member(proposal.author);
  const officers = Object.keys(b.reviews).filter(
    (k) => b.reviews[k].decision === "return",
  );
  const stale =
    b.state === "stale" || (!!hand && hand.status !== "returned" && !b.usable);
  const alert =
    !!plan?.missing || !!plan?.avoid.length || stale || b.state === "blocked";
  const title = () => {
    if (stale)
      return tr(
        "当前承诺已失效，先核对原文、授权和条款",
        "Recheck evidence, authority and terms before relying on this commitment",
      );
    if (hand?.status === "returned")
      return tr(
        `交付退回，${member(hand.owner)} 负责修订`,
        `Delivery returned this to ${member(hand.owner)} for revision`,
      );
    if (officers.length)
      return tr(
        `${list(officers)}退回，联系 ${author} 修订`,
        `Returned by ${list(officers)}. Ask ${author} to revise`,
      );
    if (hand?.status === "offered")
      return tr(
        `等待交付接收，当前仍由 ${member(hand.owner)} 负责`,
        `Awaiting delivery acceptance. ${member(hand.owner)} still owns this handoff`,
      );
    if (hand?.status === "accepted")
      return tr(
        `交付接收人 · ${member(hand.owner)}`,
        `Accepted by ${member(hand.owner)}`,
      );
    if (b.usable)
      return tr(
        `由 ${author} 发起交付交接`,
        `${author} can offer this to delivery`,
      );
    if (plan?.missing)
      return tr(
        `${list(plan.bottleneck)}还缺 ${plan.missing} 名独立签署人`,
        `${list(plan.bottleneck)} need ${plan.missing} more independent signer(s)`,
      );
    if (plan)
      return b.state === "ready"
        ? tr("等待独立经理签发", "Awaiting independent manager sign-off")
        : tr("会签与签发分工", "Review and sign-off coverage");
    return null;
  };
  const heading = title();
  if (!heading) return null;
  return (
    <div className={styles.continuity} data-warning={alert}>
      <strong>{heading}</strong>
      {plan && (
        <>
          {plan.missing > 0 && (
            <p>
              {tr(
                "请项目管理员补充人选。起草人、各部门会签人和签发人需互相独立。",
                "Ask the project admin to add coverage. Authors, reviewers and issuers must all be different people.",
              )}
            </p>
          )}
          {plan.avoid.length > 0 && (
            <p>
              {tr(
                `你若签署${list(plan.avoid)}，其他岗位将缺人。请优先保留${list(plan.preserve)}职责。`,
                `Signing for ${list(plan.avoid)} would leave another role uncovered. Keep your capacity for ${list(plan.preserve)}.`,
              )}
            </p>
          )}
          <details>
            <summary>
              {tr("查看岗位人数与限制", "Check coverage and limits")}
            </summary>
            <p>
              {Object.entries(plan.counts)
                .map(([key, n]) => `${names[key]} ${n}`)
                .join(" · ")}
            </p>
            <small>
              {tr(
                "只统计当前可用岗位，排除起草人和已签署人。兼岗会重复计数，原文权限及操作资格以提交时核验为准。",
                "Counts exclude the author and existing signers. A person may hold several roles. Access and permissions are checked on submission.",
              )}
            </small>
          </details>
        </>
      )}
      {ticket && (
        <p>
          {tr("服务责任人", "Service owner")} · {member(ticket.owner_id)}
          {ticket.pending &&
            tr(
              `，${member(ticket.pending)} 确认接班后才转移责任`,
              ` until ${member(ticket.pending)} accepts the shift`,
            )}
          {ticket.clocks.due_at && (
            <>
              {" "}
              · {tr("工单时限", "Ticket due")}{" "}
              <time dateTime={ticket.clocks.due_at}>
                {formatInstant(ticket.clocks.due_at, en)}
              </time>
            </>
          )}
        </p>
      )}
    </div>
  );
}
