import type { Action, Board, Case, History } from "./r22-service-copy";

type Label = readonly [string, string];
export function stamp(when?: string | null) {
  const date = when && Date.parse(when);
  return typeof date === "number" && Number.isFinite(date)
    ? new Date(date).toISOString().slice(0, 19).replace("T", " ") + " UTC"
    : "—";
}

// Wall time to the response deadline at the server's observation instant.
// Never decrement remaining SLA minutes using the browser's local clock.
export function responseBand(item: Case, observed: string) {
  if (item.state === "closed") return "closed";
  if (item.clocks.first_response_minutes != null) return "recorded";
  const due = Date.parse(item.clocks.response_due_at ?? "");
  const snapshot = Date.parse(observed);
  if (
    item.attention === "check" ||
    item.risk.includes("clock") ||
    !Number.isFinite(due - snapshot)
  )
    return "check";
  if (due < snapshot) return "late";
  return due - snapshot <= 3600000 ? "soon" : "waiting";
}

export const queues = {
  all: ["全部", "All"],
  response: ["首响临近或逾期", "Response due or late"],
  followup: ["处理临期或逾时", "Service due or late"],
  waiting: ["等待与停表", "Waiting or paused"],
  shift: ["待接手与改派", "Lead or owner needed"],
  change: ["变更待处理", "Change pending"],
  receipt: ["关单待验收", "Closed without acceptance"],
  renewal: ["待复核或接收", "Review or handoff"],
} as const;
export type Queue = keyof typeof queues;
export function inQueue(item: Case, scope: Queue, observed: string) {
  switch (scope) {
    case "all":
      return true;
    case "response":
      return ["soon", "late"].includes(responseBand(item, observed));
    case "followup":
      return (
        item.state !== "closed" &&
        (item.clocks.overdue === true ||
          item.attention === "due" ||
          (item.attention === "late" &&
            item.clocks.remaining_minutes != null &&
            item.clocks.remaining_minutes <= 30))
      );
    case "waiting":
      return item.state === "waiting" || item.attention === "paused";
    case "shift":
      return (
        item.escalation === "pending" ||
        (!item.owner && item.state !== "closed")
      );
    case "change":
      return item.risk.includes("change");
    case "receipt":
      return item.state === "closed" && !item.accepted;
    case "renewal":
      return (
        item.state === "closed" &&
        item.accepted &&
        !item.risk.length &&
        !item.received
      );
  }
}

export const evidenceScopes = {
  all: ["全部记录", "All records"],
  change: ["维护变更", "Maintenance"],
  acceptance: ["验收与异议", "Acceptance or objection"],
  prevention: ["整改与升级", "Correction or escalation"],
  value: ["指标与续约", "Outcomes or renewal"],
  previous: ["往轮或失效", "Prior or expired"],
} as const;
export type EvidenceScope = keyof typeof evidenceScopes;
export function previousRound(e: History, item: Case) {
  const closed = item.clocks.last_verified_at;
  if (e.cycle != null && e.cycle !== item.clocks.reopen_count) return true;
  if (e.closure && closed && Date.parse(e.closure) !== Date.parse(closed))
    return true;
  return false;
}
export function inScope(e: History, item: Case, scope: EvidenceScope) {
  switch (scope) {
    case "all":
      return true;
    case "change":
      return [
        "plan",
        "approve",
        "reject",
        "apply",
        "pass",
        "fail",
        "rollback",
        "cancel",
      ].includes(e.action);
    case "acceptance":
      return ["receipt", "dispute"].includes(e.action);
    case "prevention":
      return ["breach", "escalate", "take", "prevent", "confirm_fix"].includes(
        e.action,
      );
    case "value":
      return ["value", "review", "receive"].includes(e.action);
    case "previous":
      return !e.valid || previousRound(e, item);
  }
}

export function eventLabel(a: string, i: number) {
  const entries: Record<string, Label> = {
    wait: ["开始等待，类型请查工单", "Started waiting. See case for type"],
    assign: ["分派接班人", "Assigned next owner"],
    accept_shift: ["确认接班", "Accepted shift"],
    return_shift: ["退回补证", "Returned for evidence"],
    approve_pause: ["核对暂停批复", "Checked pause approval"],
    amend_terms: ["补充条款重算", "Recalculated after amendment"],
    link_contract: ["补录登记合同", "Linked registered contract"],
    note: ["回访记录", "Follow-up"],
    clock_warning: ["时限提醒", "Deadline warning"],
  };
  return entries[a]?.[i];
}

// Only rules that cannot become valid as a snapshot ages are enforced.
// Future receipt/measurement times are checked against the server at submission.
export function dateIssue(
  fields: Record<string, unknown>,
  action: Action,
  board: Board,
  item?: Case,
): { name: string; text: Label } | undefined {
  const parse = (name: string) => Date.parse(String(fields[name]));
  const snapshot = Date.parse(board.observed_at);
  const closed = Date.parse(item?.clocks.last_verified_at ?? "");
  if (["plan", "value"].includes(action) && !(parse("start") < parse("end")))
    return {
      name: "end",
      text: [
        "结束时间必须晚于开始时间。",
        "The end must be later than the start.",
      ],
    };
  if (action === "plan" && parse("end") <= snapshot)
    return {
      name: "end",
      text: [
        "维护窗口已过，请核实结束时间。",
        "The window has elapsed. Check the end time.",
      ],
    };
  if (action === "prevent" && parse("due") <= snapshot)
    return {
      name: "due",
      text: [
        "整改期限必须晚于服务端测量时间。",
        "The corrective deadline must follow the server snapshot.",
      ],
    };
  if (
    ["receipt", "dispute", "value"].includes(action) &&
    Number.isFinite(closed)
  ) {
    const name = action === "value" ? "end" : "received_at";
    if (parse(name) < closed)
      return {
        name,
        text: [
          "不得早于本次核实关单时间。",
          "Use a time at or after this verified closure.",
        ],
      };
  }
}
