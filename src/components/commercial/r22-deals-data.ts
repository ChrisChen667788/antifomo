export const seats = [
  "sponsor",
  "economic",
  "technical",
  "security",
  "procurement",
  "legal",
] as const;
export const reasons = [
  "budget",
  "timing",
  "value",
  "fit",
  "sponsor",
  "competition",
  "terms",
  "other",
];
export const labels: Record<string, [string, string]> = {
  sponsor: ["业务发起人", "Sponsor"],
  economic: ["预算决策人", "Budget owner"],
  technical: ["技术把关人", "Technical lead"],
  security: ["安全评审", "Security"],
  procurement: ["采购", "Procurement"],
  legal: ["法务", "Legal"],
  backing: ["支持", "Supports"],
  concern: ["有顾虑", "Concerned"],
  veto: ["明确反对", "Objects"],
  unknown: ["待确认", "Unknown"],
  minutes: ["分钟", "Minutes"],
  hours: ["小时", "Hours"],
  defects: ["缺陷数", "Defects"],
  cases: ["处理量", "Cases handled"],
  waiting: ["等前置或重新授权", "Waiting for dependency or access"],
  recheck: ["重新核回执", "Reconfirm receipt"],
  late: ["已逾期", "Late"],
  open: ["可推进", "Ready"],
  done: ["已核回执", "Receipt recorded"],
  block: ["被阻塞", "Blocked"],
  budget: ["预算", "Budget"],
  timing: ["时间", "Timing"],
  value: ["价值", "Value"],
  fit: ["方案适配", "Fit"],
  competition: ["竞争", "Competition"],
  terms: ["条款", "Terms"],
  other: ["其他", "Other"],
  status_quo: ["维持现状", "Current process"],
  internal: ["客户自建", "In-house build"],
  supplier: ["其他供应商", "Other supplier"],
  pipeline: ["跟踪", "Pipeline"],
  best_case: ["争取", "Best case"],
  commit: ["内部承诺", "Commit"],
  accept: ["认可", "Accept"],
  return: ["退回补证", "Request changes"],
  won: ["赢单", "Won"],
  lost: ["丢单", "Lost"],
};
export const obstacles: Record<string, [string, string]> = {
  decision: ["核对项目决策链", "Check decision network"],
  sponsor: ["确认发起人支持", "Confirm sponsor support"],
  economic: ["确认预算方支持", "Confirm budget support"],
  single: ["建立第二条独立联系", "Establish an independent second contact"],
  veto: ["处理反对或失效岗位", "Resolve objections or revoked roles"],
  target: ["明确价值指标", "Agree a measurable target"],
  plan: ["补齐行动计划或解除阻塞", "Complete or unblock the plan"],
  stage: ["先完成商机资格确认", "Qualify the opportunity first"],
  shortfall: ["对照试验未达目标，需复测", "Retest the unmet target"],
  trial: ["独立复核对照结果", "Review the comparison independently"],
  terms: [
    "在会签与履约中完成内部签发",
    "Issue the terms in Reviews & delivery",
  ],
};
export const actions: Record<string, [string, string]> = {
  seat: ["核对客户角色", "Map customer role"],
  target: ["设定价值指标", "Set a target"],
  step: ["添加共同行动", "Add joint action"],
  done: ["登记回执", "Record receipt"],
  block: ["标记阻塞", "Record blocker"],
  reschedule: ["调整时间", "Reschedule"],
  compare: ["录入同口径对照", "Compare alternatives"],
  forecast: ["更新预测", "Update forecast"],
  outcome: ["记录赢输归因", "Record outcome"],
  check_trial: ["复核对照结果", "Review comparison"],
  check_forecast: ["复核销售预测", "Review forecast"],
  check_outcome: ["复核归因", "Review outcome"],
  rebase: ["按新版重建", "Start a new plan"],
};
export const errors: Record<string, [string, string]> = {
  deal_person: ["请检查参与人及任职。", "Check the participant and seats."],
  deal_scope: ["请核实主体、标包和事项是否重复或失效。", "Check for an invalid or duplicate scope."],
  deal_relation: ["关系重复、过期或主体不正确。", "Duplicate, expired or invalid relationship."],
  deal_authority: ["请核对授权、期限和可转授范围。", "Verify the authority, dates and delegation limits."],
  deal_quorum: ["认可人数不能超过成员数。", "Minimum votes cannot exceed membership."],
  deal_dependency: ["请核对行动依赖和原回执。", "Check dependencies and previous receipts."],
  deal_receipt: ["请检查回执和逐项原句。", "Check receipt lines and quotations."],
  deal_metric: ["核对目标版本、指标及误差口径。", "Check target version, metrics and tolerances."],
  deal_limit: ["已达到项目记录上限。", "Project record limit reached."],
  deal_unreachable: [
    "原引荐路径不可用，请重新读取计划并核实关系。",
    "That introduction is unavailable. Reload the plan and check the route.",
  ],
  deal_evidence: ["请重新核实项目原文。", "Check the project source again."],
  deal_direction: [
    "处理量需提高，耗时和缺陷数需降低。",
    "Increase throughput or reduce time or defects.",
  ],
  deal_cycle: ["引荐关系不能形成闭环。", "A referral cannot create a loop."],
  deal_close: [
    "成交时间应晚于现在及行动期限。",
    "Choose a close date after the open tasks and current time.",
  ],
  deal_expiry: [
    "成交时间超出报价有效期。",
    "Close date exceeds the quote validity period.",
  ],
  deal_move_children: [
    "先顺延后续行动，再调整本项。",
    "Move dependent steps first.",
  ],
  deal_move_parent: [
    "本项须晚于前置行动。",
    "Schedule this after its dependency.",
  ],
  deal_due: [
    "安排未来的时间，晚于前置行动。",
    "Use a future date after any dependency.",
  ],
  deal_date: [
    "请选择未来时间，单项最多调整 20 次。",
    "Use a future date. Each step allows up to 20 changes.",
  ],
  deal_step: [
    "核对客户角色，或检查是否达到 60 项上限。",
    "Check the buyer role and the 60-step limit.",
  ],
};
type Base = {
  note: string;
  at: string;
  span_id?: string;
  owner: string | null;
  mine: boolean;
  valid: boolean;
};
type Reviewed = Base & {
  current: boolean;
  accepted: boolean;
  may_review: boolean;
  review?: Base & { decision: string };
};
export type Mode = { action: string; item?: string; seat?: string };
export type Room = {
  decision?: import("./v3-deals-data").DecisionView | null;
  revision: number;
  opportunity_revision: number;
  source_revision: string;
  source_version: number;
  promise_revision: number;
  expiry: string | null;
  spans: { id: string; text: string }[];
  roles: string[];
  closed: boolean;
  stage: string;
  changed: boolean;
  paths: Record<string, string[]>;
  blockers: string[];
  categories: string[];
  next_id: string | null;
  patterns: { stage: string; reason: string; count: number }[];
  ledger: {
    seats?: Record<
      string,
      Base & { alias: string; stance: string; via: string | null }
    >;
    target?: Base & {
      current: number;
      goal: number;
      delta: number;
      unit: string;
      sample: number;
    };
    steps?: (Base & {
      id: string;
      seat: string;
      due: string;
      customer_task: string;
      depends: string | null;
      state: string;
      can_move: boolean;
      receipt?: Base & { action: string };
      moves: (Base & { previous: string; reason: string })[];
    })[];
    trial?: Reviewed & {
      unit: string;
      sample: number;
      goal: number;
      alternative: string;
      ours: number;
      theirs: number;
      limitation: string;
      delta: number;
      met: boolean;
    };
    forecast?: Reviewed & { category: string; closes: string };
    outcome?: Reviewed & { stage: string; reason: string; correction: string };
    history?: {
      category: string;
      closes: string;
      at: string;
      decision: string | null;
      slipped: boolean;
    }[];
  };
};
export function fields(form: HTMLFormElement, mode: Mode, data: Room) {
  const body: Record<string, unknown> = {
    action: mode.action,
    expected_revision: data.revision,
    source_revision: data.source_revision,
    opportunity_revision: data.opportunity_revision,
  };
  if (mode.item) body.item = mode.item;
  if (mode.action === "forecast") body.promise_revision = data.promise_revision;
  for (const [name, input] of new FormData(form)) {
    const value = String(input).trim();
    if (name === "via" && value === "direct") {
      body.via = null;
      continue;
    }
    body[name] = ["current", "goal", "sample", "ours", "theirs"].includes(name)
      ? Number(value)
      : ["due", "closes"].includes(name)
        ? new Date(value).toISOString()
        : value || null;
  }
  return body;
}

// Only a generic check for a categorical signal, never another project's narrative.
export const prompts: Record<string, [string, string]> = {
  budget: [
    "谁能批准这笔预算，何时能保留额度？",
    "Who can approve the spend and when can funds be reserved?",
  ],
  timing: [
    "从决策日倒排，哪件客户配合事项最晚必须完成？",
    "Work back from the decision date. Which customer action cannot slip?",
  ],
  value: [
    "客户用什么样本验收，改善到多少才值得切换？",
    "What sample and threshold would justify switching?",
  ],
  fit: [
    "哪些真实约束可能让验证方案在交付时失效？",
    "Which constraints could invalidate the pilot during rollout?",
  ],
  sponsor: [
    "业务发起人调岗后，谁还能推动技术和采购两条线？",
    "Who can keep technology and procurement moving if the sponsor leaves?",
  ],
  competition: [
    "与维持现状或自建相比，有哪项可复验的劣势？",
    "What measurable disadvantage remains against the current process or an internal build?",
  ],
  terms: [
    "哪项承诺仍需要财务、法务或交付重新确认？",
    "Which commitment still needs finance, legal or delivery review?",
  ],
  other: [
    "哪一条未经确认的判断最影响下一步？",
    "Which untested assumption matters most for the next step?",
  ],
};
