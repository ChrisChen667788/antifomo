import { useRef, useState } from "react";
import { type Case, type Board, states } from "./r22-service-copy";
import {
  inQueue,
  queues,
  responseBand,
  stamp,
  type Queue,
} from "./r22-service-policy";
import styles from "./r22-service.module.css";

export function CaseFinder({
  board,
  item,
  i,
  locked,
  select,
}: {
  board: Board;
  item: Case;
  i: number;
  locked: boolean;
  select: (id: string, origin: HTMLButtonElement) => void;
}) {
  const [scope, pick] = useState<Queue>("all");
  const [query, search] = useState("");
  const [expanded, toggle] = useState(false);
  const results = useRef<HTMLUListElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const t = (zh: string, en: string) => (i ? en : zh);
  const terms = query.trim().toLowerCase().split(/\s+/).filter(Boolean);
  const matching = board.cases.filter((c) => {
    const text = [
      c.id,
      c.title,
      c.item,
      c.owner,
      states[c.state][i],
      c.criteria,
    ]
      .join(" ")
      .toLowerCase();
    return terms.every((term) => text.includes(term));
  });
  const rows = matching.filter((c) => inQueue(c, scope, board.observed_at));
  const count = (q: Queue) =>
    board.cases.filter((c) => inQueue(c, q, board.observed_at)).length;
  return (
    <details
      className={styles.finder}
      onToggle={(e) => toggle(e.currentTarget.open)}
    >
      <summary data-review-summary="">
        {t("交班核查", "Shift review")} ·{" "}
        {t("首响临近或逾期", "Response due or late")} {count("response")} ·{" "}
        {t("待接手与改派", "Lead or owner needed")} {count("shift")}
      </summary>
      {expanded && (
        <>
          <div className={styles.find}>
            <input
              ref={input}
              type="search"
              disabled={locked}
              aria-label={t("检索合同工单", "Search contract cases")}
              placeholder={t(
                "工单、负责人或验收条件",
                "Case, owner or criteria",
              )}
              value={query}
              onChange={(e) => search(e.target.value)}
              onKeyDown={(e) => {
                if (e.nativeEvent.isComposing || e.defaultPrevented) return;
                if (e.key === "Escape" && query) {
                  e.stopPropagation();
                  e.preventDefault();
                  search("");
                }
                if (e.key === "Enter") {
                  e.preventDefault();
                  results.current?.querySelector("button")?.focus();
                }
              }}
            />
            <span role="status" aria-atomic="true">
              {rows.length} / {board.cases.length} {t("单", "cases")}
            </span>
          </div>
          <div
            className={styles.segments}
            role="group"
            aria-label={t("工单范围", "Case scope")}
          >
            {(Object.keys(queues) as Queue[]).map((k) => (
              <button
                type="button"
                key={k}
                disabled={locked}
                aria-pressed={scope === k}
                onClick={() => pick(k)}
              >
                {queues[k][i]} ·{" "}
                {
                  matching.filter((c) => inQueue(c, k, board.observed_at))
                    .length
                }
              </button>
            ))}
          </div>
          {!rows.length && (
            <div className={styles.line}>
              <small>
                {t(
                  "该范围下没有匹配工单，当前工单保持不变。",
                  "No matches. The selected case stays open.",
                )}
              </small>
              <button
                disabled={locked}
                type="button"
                onClick={() => {
                  search("");
                  pick("all");
                  input.current?.focus();
                }}
              >
                {t("清除筛选", "Reset filters")}
              </button>
            </div>
          )}
          <ul className={styles.queue} ref={results}>
            {rows.map((c) => {
              const first = responseBand(c, board.observed_at);
              const near = first === "soon" || first === "late";
              const due = near ? c.clocks.response_due_at : c.clocks.due_at;
              return (
                <li key={c.id}>
                  <button
                    type="button"
                    disabled={locked}
                    aria-current={c.id === item.id ? "true" : undefined}
                    onClick={(e) => select(c.id, e.currentTarget)}
                  >
                    <span>
                      <strong>{c.title}</strong> · {c.id.slice(0, 8)} ·{" "}
                      {c.owner || t("待改派", "Unassigned")}
                    </span>
                    <small>
                      {states[c.state][i]}
                      {c.escalation === "pending" &&
                        t(" · 升级待接手", " · Lead needed")}
                      {c.state !== "closed" &&
                        (c.attention === "check"
                          ? t(" · 计时待核", " · Check SLA")
                          : c.attention === "paused" && !near
                            ? t(" · 获准暂停", " · Paused")
                            : due && (
                                <>
                                  {" "}
                                  ·{" "}
                                  {near
                                    ? t("首响", "Response")
                                    : t("处理", "Resolution")}{" "}
                                  {stamp(due)}
                                </>
                              ))}
                    </small>
                  </button>
                </li>
              );
            })}
          </ul>
          <small>
            {t(
              "按本合同可见工单核对。这里切换查看，不会变更负责人。",
              "Only visible cases for this contract. Selecting a case does not reassign it.",
            )}
          </small>
        </>
      )}
    </details>
  );
}

export function Monitor({
  item,
  i,
  observed,
}: {
  item: Case;
  i: number;
  observed: string;
}) {
  const t = (zh: string, en: string) => (i ? en : zh);
  const band = responseBand(item, observed);
  const c = item.clocks;
  const warnings = [
    band === "soon" &&
      t(
        "快照时首响期限在一小时内，请先核对是否已实际回复。",
        "First response due within one hour at the snapshot. Verify whether a reply was sent.",
      ),
    band === "late" &&
      t(
        "快照时首响已逾期，尚未登记首响。",
        "First response overdue and unrecorded at the snapshot.",
      ),
    band === "check" &&
      t(
        "首响期限待核，不能按正常计时处理。",
        "First response deadline unverified. Check the clock.",
      ),
    item.state === "waiting" &&
      (item.attention === "paused"
        ? t(
            "处理已获准暂停。首响须单独核实。",
            "Resolution clock paused. Check first response separately.",
          )
        : item.attention === "check"
          ? t(
              "等待计时待核，请核对合同与暂停批复。",
              "Waiting clock unverified. Check terms and pause approval.",
            )
          : t(
              "等待不代表停表。请到工单详情核对等待对象、合同和批复。",
              "Waiting does not imply a pause. Check the waiting party, terms and approvals in case details.",
            )),
    item.escalation === "pending" &&
      t(
        "升级尚未接手，原负责人继续值守。",
        "Escalation pending. The current owner remains on duty.",
      ),
    item.escalation === "taken" &&
      t(
        "接手升级不改变工单负责人。",
        "Acknowledgement does not transfer case ownership.",
      ),
    !item.owner &&
      item.state !== "closed" &&
      t(
        "请在工单详情核对实际值守人及待接班人。",
        "Check current duty and the incoming assignee in case details.",
      ),
  ].filter((v): v is string => !!v);
  const closed = item.state === "closed";
  return (
    <>
      {warnings.length > 0 && (
        <ul className={styles.guidance}>
          {warnings.map((x) => (
            <li key={x}>{x}</li>
          ))}
        </ul>
      )}
      {closed && (
        <div
          className={styles.proof}
          aria-label={t("本轮验收核查", "Current acceptance checks")}
          role="group"
        >
          <small>
            {t("本轮关单", "Verified closure")} · {stamp(c.last_verified_at)}
          </small>
          <ol>
            <li>
              {t("客户验收", "Customer acceptance")} ·{" "}
              {item.accepted
                ? t("本轮有效", "Valid this closure")
                : t("缺有效凭据", "Current receipt needed")}
            </li>
            <li>
              {t("业务对照", "Outcome comparison")} ·{" "}
              {!item.accepted || item.risk.includes("value")
                ? t("待测量", "New measurement needed")
                : item.risk.includes("flat")
                  ? t("未见改善", "No improvement")
                  : t("已记录改善", "Improvement recorded")}
            </li>
            <li>
              {t("负责人复核", "Lead review")} ·{" "}
              {item.reviewed
                ? t("已复核", "Reviewed")
                : item.risk.length
                  ? t("先处理风险", "Resolve risks first")
                  : t("待复核", "Pending")}
            </li>
            <li>
              {t("销售接收", "Sales handoff")} ·{" "}
              {item.received
                ? t("已接收", "Accepted")
                : item.reviewed
                  ? t("待接收", "Ready")
                  : t("等待复核", "Waiting on review")}
            </li>
          </ol>
        </div>
      )}
    </>
  );
}
