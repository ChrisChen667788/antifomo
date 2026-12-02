import type { Assignee, EvidenceRef } from "@/lib/api/commercial-business";
import type { ProjectField } from "./project-form";

export const topics = [
  ["采购假设", "hypothesis", "verify"],
  ["决策人访谈", "question", "answer"],
  ["购买选项", "alternative", "tradeoff"],
  ["竞品异议", "rebuttal", "review_rebuttal"],
  ["投标放行", "gate", "decide"],
  ["投标倒排", "schedule", "finish_step"],
  ["澄清清单", "gap", "resolve", "reassign_gap"],
  ["让步交换", "exchange", "assess_exchange"],
  ["赢面预测", "forecast"],
  ["结案复盘", "retrospect"],
] as const;
export type Event = {
  id: string;
  action: string;
  revision: number;
  at: string;
  actor_id: string;
  evidence?: EvidenceRef;
  [key: string]: unknown;
};
export type View = {
  revision: number;
  stage: string;
  notice_revision: string;
  events: Event[];
  sources: EvidenceRef[];
  submission_at: string | null;
  blockers: string[];
  decision_current: boolean;
  gap_queue: (Event & { overdue: boolean; owner_available?: boolean })[];
  plan: null | {
    current: boolean;
    steps: {
      step: string;
      start: string;
      end: string;
      owner_id: string;
      status: string;
    }[];
  };
  forecast_summary: {
    count: number;
    median: number | null;
    spread: number | null;
  };
  calibration: null | { outcome: string; mean_brier: number; count: number };
};
export const verbs: Record<string, string> = {
  hypothesis: "登记采购假设",
  verify: "检验采购假设",
  question: "准备访谈问题",
  answer: "回填客户答复",
  alternative: "登记购买选项",
  tradeoff: "比较两个选项",
  rebuttal: "拟定异议回应",
  review_rebuttal: "复核回应",
  gate: "核查投标门槛",
  decide: "签署投标研判",
  schedule: "按截止时间倒排",
  finish_step: "完成当前步骤",
  gap: "登记澄清问题",
  resolve: "核销澄清问题",
  reassign_gap: "改派澄清负责人",
  exchange: "设置让步条件",
  assess_exchange: "核算对价",
  forecast: "冻结个人预测",
  retrospect: "登记结案复盘",
};
export const codes: Record<string, string> = {
  ours: "本方方案",
  rival: "替代供应商",
  status_quo: "维持现状",
  pass: "通过",
  unknown: "待核",
  fail: "不满足",
  supported: "证据支持",
  refuted: "证据反驳",
  inconclusive: "尚无定论",
  approved: "准予内部使用",
  revise: "退回重拟",
  go: "参与投标",
  no_go: "放弃本次投标",
  hold: "暂缓决定",
  eligibility: "投标资格",
  capacity: "履约能力",
  commercial: "商务条件",
  qualification: "资格准备",
  review: "响应复核",
  submission: "投标递交",
  amendment: "更正待核",
  won: "赢单",
  lost: "输单",
  due: "办理中",
  late: "逾期",
  planned: "待开始",
  done: "已完成",
};
export const numericFields = new Set([
  "rating",
  "qualification_hours",
  "review_hours",
  "submission_hours",
  "impact",
  "cost",
  "floor",
  "offered_return",
  "low",
  "estimate",
  "high",
]);
const text = (key: string, label: string): ProjectField => ({
  key,
  label,
  required: true,
});
const number = (
  key: string,
  label: string,
  min: number,
  max: number,
): ProjectField => ({ ...text(key, label), kind: "number", min, max, step: 1 });
const select = (
  key: string,
  label: string,
  options: readonly (readonly [string, string])[],
  required = true,
): ProjectField => ({ key, label, options, required });
const coded = (key: string, label: string, values: string[]) =>
  select(
    key,
    label,
    values.map((v) => [v, codes[v]]),
  );
export function recordTitle(row: Event) {
  for (const key of [
    "claim",
    "question",
    "answer",
    "option",
    "objection",
    "requirement",
    "step",
    "issue",
    "resolution",
    "concession",
    "driver",
    "lesson",
    "reason",
    "note",
    "finding",
  ]) {
    const value = row[key];
    if (typeof value === "string") return codes[value] ?? value;
  }
  return verbs[row.action];
}
export function fields(
  action: string,
  view: View,
  members: Assignee[],
): ProjectField[] {
  const options = (kind: string) =>
    view.events
      .filter(
        (r) =>
          r.action === kind &&
          (!r.evidence || r.evidence.revision_id === view.notice_revision),
      )
      .filter(
        (r) =>
          !(action === "review_rebuttal" || action === "answer") ||
          !view.events.some((v) => v.action === action && v.target === r.id),
      )
      .map(
        (r) =>
          [
            r.id,
            kind === "alternative"
              ? String(r.criterion) + " · " + recordTitle(r)
              : recordTitle(r),
          ] as const,
      );
  const target = (kind: string, label: string) =>
    select("target", label, options(kind));
  const evidence = (required = true) =>
    select(
      "evidence",
      "公告原文",
      view.sources.map((s) => [s.span_id, s.quote]),
      required,
    );
  const owners = members
    .filter((m) => m.role !== "viewer")
    .map((m) => [m.user_id, m.name] as const);
  switch (action) {
    case "hypothesis":
      return [
        text("claim", "采购假设"),
        text("falsifier", "什么事实会推翻假设"),
        evidence(),
      ];
    case "verify":
      return [
        target("hypothesis", "待检验假设"),
        coded("result", "证据判断", ["supported", "refuted", "inconclusive"]),
        text("finding", "原文如何支持或反驳"),
        evidence(),
      ];
    case "question":
      return [
        target("hypothesis", "要核实的假设"),
        text("stakeholder", "拟访谈岗位或决策人"),
        text("question", "向对方询问什么"),
      ];
    case "answer":
      return [
        target("question", "已准备的问题"),
        text("respondent", "实际答复人或岗位"),
        text("answer", "客户答复记录"),
        evidence(false),
      ];
    case "alternative":
      return [
        text("criterion", "客户评价维度"),
        text("option", "购买选项名称"),
        coded("type", "选项类型", ["ours", "rival", "status_quo"]),
        text("assessment", "该选项的判断依据"),
        number("rating", "本维表现（1–5）", 1, 5),
        evidence(),
      ];
    case "tradeoff":
      return [
        select("preferred", "倾向购买选项", options("alternative")),
        select("other", "同维度对照选项", options("alternative")),
        text("reason", "客户需要接受的取舍"),
      ];
    case "rebuttal":
      return [
        text("objection", "客户的具体异议"),
        text("response", "建议回应"),
        text("limit", "不能承诺的边界"),
        evidence(),
      ];
    case "review_rebuttal":
      return [
        target("rebuttal", "待核回应稿"),
        coded("result", "复核决定", ["approved", "revise"]),
        text("reason", "复核理由"),
      ];
    case "gate":
      return [
        coded("requirement", "投标门槛", [
          "eligibility",
          "capacity",
          "commercial",
        ]),
        coded("result", "核查结论", ["pass", "unknown", "fail"]),
        text("reason", "符合程度与依据"),
        evidence(),
      ];
    case "decide":
      return [
        coded("result", "参与决定", ["go", "no_go", "hold"]),
        text("reason", "决定依据及剩余风险"),
      ];
    case "schedule":
      return [
        select(
          "deadline",
          "项目有效响应截止",
          view.submission_at
            ? [
                [
                  view.submission_at,
                  new Date(view.submission_at).toLocaleString(),
                ],
              ]
            : [],
        ),
        ...["qualification", "review", "submission"].flatMap((step) => [
          select(step + "_owner", codes[step] + "负责人", owners),
          number(step + "_hours", codes[step] + "工时（连续小时）", 1, 720),
        ]),
        evidence(),
      ];
    case "finish_step":
      return [
        coded("step", "办理步骤", ["qualification", "review", "submission"]),
        text("note", "完成情况"),
      ];
    case "gap":
      return [
        text("issue", "需要采购方澄清什么"),
        number("impact", "影响程度（1–5）", 1, 5),
        select("owner_id", "澄清负责人", owners),
        { ...text("due_at", "内部核查期限"), kind: "datetime-local" },
        evidence(),
      ];
    case "reassign_gap":
      return [
        select(
          "target",
          "需改派问题",
          view.gap_queue.map((r) => [r.id, recordTitle(r)]),
        ),
        select("owner_id", "新澄清负责人", owners),
        text("reason", "改派原因"),
      ];
    case "resolve":
      return [
        select(
          "target",
          "待核销问题",
          view.gap_queue.map((r) => [r.id, recordTitle(r)]),
        ),
        text("resolution", "核销理由与结论"),
        evidence(),
      ];
    case "exchange":
      return [
        text("concession", "本方拟作让步"),
        text("requested_return", "要求对方交换的条件"),
        number("cost", "让步成本（元）", 0, 1e12),
        number("floor", "最低净回报（元）", 0, 1e12),
        evidence(),
      ];
    case "assess_exchange":
      return [
        target("exchange", "已登记的让步条件"),
        number("offered_return", "对价折算金额（元）", 0, 1e12),
        text("note", "对价折算依据"),
      ];
    case "forecast":
      return [
        number("low", "赢面下界（%）", 0, 100),
        number("estimate", "个人赢面判断（%）", 0, 100),
        number("high", "赢面上界（%）", 0, 100),
        text("driver", "影响判断的主要变数"),
        evidence(),
      ];
    case "retrospect":
      return [
        text("lesson", "实际结果暴露了哪项判断偏差"),
        text("next_test", "下次跟单应提前验证什么"),
        evidence(),
      ];
    default:
      return [];
  }
}
