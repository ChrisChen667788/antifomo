export const actions = {
  cancel: ["撤回未实施计划", "Withdraw unimplemented plan"],
  link: ["核对并关联原工单", "Confirm case link"],
  breach: ["核实超时处理", "Review missed target"],
  open: ["新建正式工单", "Open formal case"],
  respond: ["登记首响", "Record first response"],
  wait: ["等待内部处理", "Wait for internal work"],
  resume: ["恢复处理", "Resume"],
  resolve: ["提交复验", "Submit for verification"],
  verify: ["核实并关单", "Verify & close"],
  reopen: ["重新打开", "Reopen"],
  escalate: ["升级给负责人", "Escalate to lead"],
  take: ["接手升级", "Take escalation"],
  plan: ["提报维护变更", "Propose maintenance"],
  approve: ["批准维护窗口", "Approve window"],
  reject: ["退回变更", "Return change"],
  apply: ["登记已实施", "Record implementation"],
  pass: ["复测通过", "Confirm test passed"],
  fail: ["复测失败", "Report failed test"],
  rollback: ["登记已回退", "Record rollback"],
  receipt: ["登记客户验收", "Record customer acceptance"],
  dispute: ["登记客户异议", "Record customer objection"],
  prevent: ["制定防复发措施", "Plan corrective action"],
  confirm_fix: ["复核防复发措施", "Verify corrective action"],
  value: ["对照业务指标", "Compare outcomes"],
  review: ["复核续约依据", "Review renewal evidence"],
  receive: ["销售接收依据", "Accept sales handoff"],
};
export type Action = keyof typeof actions;
export const gates = {
  won: ["确认赢单", "Confirm closed won"],
  release: ["取得当前可用的商务签发", "Obtain a current commercial release"],
  handoff: ["由交付正式接手", "Accept delivery handoff"],
  signature: ["登记客户签字凭据", "Record signed contract evidence"],
  contract: [
    "在提报中绑定登记合同",
    "Pin a registered contract to the proposal",
  ],
  future: ["等待合同生效", "Wait for the contract to take effect"],
  freeze: [
    "在交付项目接收条目并冻结服务范围",
    "Accept a delivery item and freeze its service scope",
  ],
};
export const states = {
  open: ["处理中", "Open"],
  waiting: ["等待", "Waiting"],
  verifying: ["待复验", "Verifying"],
  closed: ["已关闭", "Closed"],
};
export const urgency = {
  closed: ["已关单", "Closed"],
  check: ["计时待复核", "Check SLA"],
  late: ["已超时", "Overdue"],
  paused: ["获准暂停", "Paused"],
  due: ["处理余量不超过 30 分钟", "30 min or less"],
  working: ["计时中", "Running"],
};
export const changes = {
  cancelled: ["维护计划已撤回", "Plan withdrawn"],
  none: ["尚无维护变更", "No maintenance change"],
  pending: ["待独立审批", "Awaiting independent review"],
  invalid: ["提报授权失效，需重新提报", "Authority lapsed. Resubmit."],
  rejected: ["已退回", "Returned"],
  expired: ["窗口已过，需重提", "Window expired. Resubmit."],
  scheduled: ["已批准，等待窗口", "Approved, waiting for window"],
  ready: ["可登记窗口内实施", "In approved window"],
  testing: ["待服务独立复测", "Awaiting independent service test"],
  rollback_due: ["须先核实并回退", "Rollback required"],
  rolled_back: ["已登记回退", "Rollback recorded"],
  tested: ["复测已通过", "Retest passed"],
};
export const risks = {
  breach: ["服务超时未复核", "Unreviewed SLA breach"],
  escalation: ["升级未接手", "Unacknowledged escalation"],
  basis: ["承诺或范围需复核", "Review release or scope"],
  open: ["尚未关单", "Case not closed"],
  change: ["变更未完成", "Change incomplete"],
  receipt: ["无当前客户验收记录", "No current customer receipt"],
  recurrence: ["复开后防复发措施待核实", "Verify prevention after reopening"],
  payment: ["缺回款凭据", "Payment unrecorded"],
  clock: ["计时需复核", "Check service clock"],
  value: ["缺测量对照", "Missing outcome comparison"],
  flat: ["指标未改善", "No improvement recorded"],
};
export const hints: Partial<Record<Action, string[]>> = {
  link: [
    "请逐项对照当前承诺和已有正式工单的冻结验收条件。仅同一范围才可关联。",
    "Compare this release with the frozen acceptance criteria. Link only matching work.",
  ],
  breach: [
    "说明超时影响、补救依据及客户沟通记录。原始超时事实仍保留。",
    "Record the impact, remedy and customer discussion. The original breach remains visible.",
  ],
  open: [
    "说明客户影响和当前现象。由你接单，计时从本次正式开单开始。",
    "Describe the customer impact. You own the case. Its SLA starts now.",
  ],
  respond: [
    "填写已实际回复的时间和内容摘要。此处不会发送消息。",
    "Summarise the response already sent. This form does not contact the customer.",
  ],
  wait: [
    "说明依赖对象与下一次核对时间。内部等待继续计时。",
    "Name the dependency and next check. Internal waits do not pause the SLA.",
  ],
  resolve: [
    "说明修复内容和可供复验的证据。",
    "Describe the fix and the evidence to verify.",
  ],
  verify: [
    "记录复验结果。关单与客户验收分别记录。",
    "Record the verification result. Customer acceptance is separate.",
  ],
  reopen: [
    "说明复发症状及范围。原工单继续计时，重新核对验收和续约依据。",
    "Describe the recurrence. The original clock continues. Recheck acceptance and renewal evidence.",
  ],
  escalate: [
    "说明需负责人决定的事项和时限。原责任人继续负责。",
    "State what the lead must decide and by when. Case ownership stays unchanged.",
  ],
  take: [
    "说明协调方案和反馈时间。",
    "Record the coordination plan and next update.",
  ],
  plan: [
    "说明受影响的服务和变更内容。重新提报需重新审批，不能改写合同范围。",
    "Describe affected services and the change. A new plan requires fresh approval. The contract stays unchanged.",
  ],
  apply: [
    "仅记录在批准窗口内已完成的维护，系统不执行部署。",
    "Log completed work within the approved window. This does not deploy software.",
  ],
  rollback: [
    "核对回退步骤、实施人及恢复证据后再确认。",
    "Verify the rollback steps, operator and recovery evidence before recording.",
  ],
  receipt: [
    "凭据时间须在本次关单后。重新登记会清除当前指标结论，需重新测量。",
    "Use a receipt after this closure. Replacing it requires a new comparison.",
  ],
  dispute: [
    "说明客户异议。当前验收与指标结论将失效。",
    "Describe the objection. Current acceptance and outcome conclusions will lapse.",
  ],
  value: [
    "写明可复核的数据来源、同口径样本及周期，后测应在本次关单后。",
    "Identify comparable samples, period and source. Measure the result after this closure.",
  ],
  prevent: [
    "说明已查明的复发根因，另列可复验的整改措施。",
    "Describe the root cause and a separately testable corrective action.",
  ],
  review: [
    "仅复核本单的续约沟通依据。请另查其他未结风险。",
    "Review this case only. Check other open risks separately.",
  ],
  receive: [
    "填写下次客户沟通安排。不会自动建商机、签约或对外发送。",
    "Record the next conversation. No opportunity, signature or customer message is created.",
  ],
};
export type History = {
  action: Action;
  cycle?: number;
  closure?: string;
  valid: boolean;
  by?: string;
  note: string;
  at: string;
  risk?: "low" | "medium" | "high";
  test?: string;
  rollback_plan?: string;
  start?: string;
  end?: string;
  reference?: string;
  received_at?: string;
  countermeasure?: string;
  due?: string;
  metric?: string;
  unit?: string;
  direction?: "lower" | "higher";
  before?: string;
  after?: string;
  improvement?: string;
  improvement_pct?: string | null;
};
export type Case = {
  id: string;
  title: string;
  item: string;
  criteria: string;
  owner?: string;
  revision: number;
  case_revision: number;
  state: keyof typeof states;
  attention: keyof typeof urgency;
  change: keyof typeof changes;
  risk: (keyof typeof risks)[];
  actions: Action[];
  clocks: {
    remaining_minutes: number | null;
    due_at: string | null;
    response_due_at: string | null;
    first_response_minutes: number | null;
    last_verified_at: string | null;
    reopen_count: number;
    overdue: boolean | null;
  };
  linked: boolean;
  breach: boolean;
  current: boolean;
  accepted: boolean;
  reviewed: boolean;
  received: boolean;
  history: History[];
  events: { action: string; at: string; state: keyof typeof states }[];
  escalation: "none" | "pending" | "taken";
  prevention_late: boolean;
};
export type Board = {
  basis: string;
  observed_at: string;
  missing: (keyof typeof gates)[];
  may_open: boolean;
  choices: {
    item_id: string;
    title: string;
    criteria: string;
    delivery_revision: number;
  }[];
  release_revision: number | null;
  reference: string | null;
  criteria: string | null;
  contract_ref: string | null;
  contract: { revision: number } | null;
  internal_ticket: keyof typeof states | null;
  cases: Case[];
  selected?: string;
};
