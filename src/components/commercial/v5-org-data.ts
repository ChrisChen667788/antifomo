export type Collection<T> = Record<string, T>;
export type OrgView = {
  rates?: Collection<{
    low: number;
    high: number;
    currency: string;
    until: string;
  }>;
  deliveries?: Collection<{
    batch: string;
    accepted?: string;
    reported?: string;
    needs_handoff?: boolean;
  }>;
  packets?: Collection<{
    status: string;
    receipt?: string;
    content: Record<string, string | number>;
  }>;
  instances?: Collection<{
    name: string;
    active: boolean;
    paused: boolean;
    columns: string[];
  }>;
  mappings?: Collection<{
    external: string;
    basis: string;
    watermark: number;
    ticket: string;
    conflicts: Record<
      string,
      { base?: string; local?: string; remote?: string }
    >;
    quarantine: string[];
  }>;
  outbox?: Collection<{
    status: string;
    reason: string;
    receipt?: string;
    values: Record<string, string>;
  }>;

  revision: number;
  owner: boolean;
  organizations: { name: string; id: string }[];
  organization?: string;
  authority_revision?: number;
  membership?: string;
  role?: string;
  paused?: boolean;
  stale?: boolean;
  directory?: Collection<string>;
  members?: Collection<{
    display: string;
    unit: string;
    active: boolean;
    role: string;
    epoch: number;
    verified: boolean;
  }>;
  proposals?: Collection<{
    kind: string;
    affected: string[];
    changes: {
      display: string;
      role: string;
      unit: string;
      enabled: boolean;
    }[];
  }>;
  projects?: Collection<{ source: string }>;
  duties?: Collection<{
    project: string;
    owner: string;
    duty: string;
    needs_owner: boolean;
    pending?: { candidate: string };
  }>;
  emergency?: Collection<{
    grantee: string;
    field: string;
    until: string;
    consumed?: string;
    revoked?: string;
    approvals: Collection<unknown>;
  }>;
  shifts?: Collection<{
    member: string;
    zone: string;
    segments: { day: string; offset: number; leave?: boolean }[];
  }>;
  inbound?: {
    loan: string;
    lender: string;
    starts: string;
    ends: string;
    available: boolean;
  }[];
  audits?: Collection<{ until: string }>;
  agreements?: Collection<{
    name: string;
    partner: string;
    region: string;
    product: string;
    version: number;
  }>;
  invitations?: Collection<{
    lot: string;
    active?: boolean;
    partner?: string;
    claimed?: string;
    conflict?: boolean;
    selected?: boolean;
    until: string;
    project?: string;
    actions: string[];
  }>;
  requests?: Collection<{
    invite: string;
    template: string;
    clause: string;
    status: string;
    text?: string;
  }>;
  events?: {
    id: string;
    kind: string;
    at: string;
    role: string;
    membership: string;
    authority_revision: number;
  }[];
  legacy_count?: number;
  backup_count?: number;
};
export const operations: Record<string, [string, string, string]> = {
  init: ["建立组织", "Create organisation", "name"],
  directory: [
    "预览目录导入",
    "Preview directory import",
    "source watermark complete",
  ],
  confirm: ["确认组织调整", "Confirm change", "proposal"],
  move: ["预演岗位调动", "Preview reassignment", "member unit starts ends"],
  verify: ["核验自然人", "Verify identity", "member natural evidence"],
  project: ["绑定当前商机", "Bind current deal", "project"],
  duty: ["登记责任", "Register duty", "project duty owner"],
  handover: ["分派交接", "Assign handover", "duty candidate until"],
  receive: ["接收责任", "Accept duty", "duty"],
  emergency: [
    "申请一次性授权",
    "Request one use",
    "project grantee field until",
  ],
  approve: ["独立核准", "Approve access", "request"],
  use: ["使用授权", "Use access", "project request field note"],
  revoke: ["撤回临时授权", "Revoke access", "request"],
  audit: ["发起权限复核", "Start access review", "until"],
  attest: ["核准成员权限", "Attest access", "audit members"],
  shift: [
    "登记本地班次",
    "Local shift",
    "member zone starts ends start_offset end_offset",
  ],
  leave: ["按当地日期调休", "Leave by local date", "shift day"],
  loan: ["发起跨组织借调", "Offer availability", "shift borrower starts ends"],
  book: ["接收借调", "Book availability", "loan"],
  agreement: [
    "登记伙伴协议",
    "Partner agreement",
    "partner name region product until",
  ],
  invite: [
    "发出内部邀请记录",
    "Register invitation",
    "project agreement member lot process region product actions until",
  ],
  claim: ["登记标包", "Claim lot", "invite"],
  award: ["裁定归属", "Resolve lot", "invite explanation"],
  consortium: ["核对联合履约", "Consortium roles", "invite through"],
  request: ["分派补件", "Assign evidence", "invite span clause template"],
  supply: ["提交补件", "Supply evidence", "request text"],
  review: ["核对原件", "Review evidence", "request approved internal_note"],
  withdraw: ["撤销邀请", "Withdraw invitation", "invite"],
  correct: [
    "更新标包截止",
    "Revise lot deadline",
    "invite zone until cancelled",
  ],
  rate: [
    "登记报价边界",
    "Set pricing limits",
    "invite tier currency low high floor until",
  ],
  dispatch: [
    "分派交付批次",
    "Assign delivery batch",
    "invite batch recipient prior replacement_for",
  ],
  report: ["报告完成", "Report delivery", "batch"],
  accept: ["确认收件", "Accept delivery", "batch"],
  package: ["预览披露范围", "Preview disclosure", "invite until columns"],
  sign: ["核准披露", "Authorise disclosure", "package"],
  deliver: ["隔离收件", "Deliver locally", "package"],
  retire: ["伙伴退场", "Retire partner", "agreement"],
  instance: [
    "配置隔离实例",
    "Configure local instance",
    "name object_type purpose zone columns shadow_of",
  ],
  map: ["绑定映射", "Link mapping", "project instance external until case_id"],
  draft: [
    "提交变更预览",
    "Preview changes",
    "mapping reason stage amount currency deadline status",
  ],
  authorise: ["核准变更", "Approve changes", "event"],
  dispatch_event: ["本地投递", "Local delivery", "event simulate_timeout"],
  retry: ["重试", "Retry delivery", "event"],
  receive_event: [
    "模拟接收",
    "Simulate receipt",
    "mapping external_event sequence stage amount currency deadline status",
  ],
  resolve: ["处理冲突", "Resolve conflict", "mapping field choice"],
  control: [
    "设置传输",
    "Configure delivery",
    "instance paused interval maximum",
  ],
  switch: ["切换影子实例", "Switch to shadow", "instance target"],
  backup: ["记录旧版清单", "Snapshot legacy index", ""],
  backfill: ["影子回填", "Shadow backfill", ""],
  rollback: ["暂停并回退", "Pause and revert", ""],
  resume: ["恢复影子工作区", "Resume shadow ledger", ""],
};
export const terms: Record<string, [string, string]> = {
  cancelled: ["取消标包", "Cancel lot"],
  tier: ["代理级别", "Tier"],
  price: ["查看价格", "View price"],
  currency: ["币种", "Currency"],
  low: ["终端下限", "Retail minimum"],
  high: ["终端上限", "Retail maximum"],
  floor: ["内部底价", "Private floor"],
  batch: ["交付批次", "Batch"],
  recipient: ["接收人", "Recipient"],
  prior: ["前置批次", "Predecessor"],
  replacement_for: ["替补批次", "Replaces batch"],
  columns: ["允许字段", "Permitted fields"],
  purpose: ["用途", "Purpose"],
  object_type: ["对象类型", "Object type"],
  shadow_of: ["影子来源", "Shadow source"],
  case_id: ["工单编号（可选）", "Case ID (optional)"],
  mapping: ["目标映射", "Mapping"],
  event: ["事件", "Event"],
  reason: ["变更理由", "Change reason"],
  stage: ["阶段", "Stage"],
  amount: ["金额", "Amount"],
  deadline: ["截止时间", "Deadline"],
  status: ["状态", "Status"],
  simulate_timeout: ["模拟超时", "Simulate timeout"],
  external_event: ["外部事件号", "External event ID"],
  sequence: ["序号", "Sequence"],
  choice: ["采纳值", "Choice"],
  local: ["本地", "Local"],
  remote: ["远端", "Remote"],
  hold: ["待核", "Hold"],
  paused: ["暂停", "Pause"],
  interval: ["间隔（秒）", "Interval (s)"],
  maximum: ["尝试上限", "Attempt limit"],
  target: ["目标实例", "Target instance"],
  ticket: ["工单", "Ticket"],
  deal: ["商机", "Deal"],
  queued: ["已入队", "Queued"],
  preview: ["预览", "Preview"],
  local_received: ["本地已收", "Local receipt"],
  recall_pending: ["撤回待确认", "Recall pending"],
  local_receipt: ["本地回执", "Local receipt"],
  timeout: ["超时", "Timeout"],
  replaced: ["已替换", "Replaced"],
  needs_reconfirmation: ["需重新确认", "Reconfirmation needed"],
  name: ["名称", "Name"],
  source: ["目录来源", "Directory source"],
  watermark: ["批次水位", "Watermark"],
  complete: [
    "完整快照，停用缺席账号",
    "Complete snapshot. Disable missing accounts",
  ],
  external: ["外部人员编号", "External ID"],
  account: ["空间账号", "Account"],
  display: ["显示名", "Display name"],
  unit: ["部门", "Unit"],
  role: ["组织岗位", "Role"],
  enabled: ["启用", "Enabled"],
  proposal: ["待确认批次", "Pending batch"],
  member: ["成员", "Member"],
  starts: ["开始", "Start"],
  ends: ["结束", "End"],
  natural: ["自然人核验代号", "Verified person key"],
  evidence: ["核验凭证编号", "Verification reference"],
  project: ["商机", "Opportunity"],
  duty: ["责任项", "Duty"],
  owner: ["责任人", "Owner"],
  candidate: ["接手人", "Recipient"],
  until: ["有效期至", "Valid until"],
  grantee: ["被授权人", "Grantee"],
  field: ["可写字段", "Editable field"],
  request: ["申请或补件", "Request"],
  note: ["备注", "Note"],
  audit: ["复核批次", "Review"],
  members: ["复核对象", "Subjects"],
  zone: ["时区，如 Asia/Shanghai", "Time zone, e.g. Asia/Shanghai"],
  start_offset: ["起始偏移（分钟，可选）", "Start offset (minutes, optional)"],
  end_offset: ["结束偏移（分钟，可选）", "End offset (minutes, optional)"],
  shift: ["班次", "Shift"],
  day: ["当地日期", "Local date"],
  borrower: ["借调组织", "Borrower"],
  loan: ["可约时段", "Availability"],
  partner: ["伙伴编号", "Partner ID"],
  region: ["地区", "Region"],
  product: ["产品", "Product"],
  agreement: ["协议", "Agreement"],
  lot: ["标包", "Lot"],
  process: ["采购过程编号", "Procurement ID"],
  actions: ["允许操作", "Permitted actions"],
  invite: ["标包邀请", "Lot invitation"],
  explanation: ["裁定依据", "Grounds"],
  through: ["履约截止", "Fulfilment deadline"],
  certificate_until: ["资质截止", "Certificate expiry"],
  parent: ["上级承包方", "Prime contractor"],
  span: ["条款段落", "Clause passage"],
  clause: ["条款原句", "Exact clause"],
  template: ["材料要求", "Evidence template"],
  text: ["证明原文", "Evidence text"],
  approved: ["核对通过，未选则退回", "Checked. Leave off to return"],
  internal_note: ["内部评语", "Internal notes"],
  staff: ["经办人", "Staff"],
  manager: ["主管", "Manager"],
  reviewer: ["复核人", "Reviewer"],
  opportunity: ["商机", "Deal"],
  on_call: ["值班", "On call"],
  delivery: ["交付", "Delivery"],
  approval: ["审批", "Approval"],
  handover_note: ["交接备注", "Handover note"],
  delivery_note: ["交付备注", "Delivery note"],
  lead: ["牵头", "Lead"],
  sign: ["签约", "Signatory"],
  implement: ["实施", "Implementation"],
  service: ["售后", "Service"],
  read: ["查看", "Read"],
  claim: ["申请", "Claim"],
  supply: ["补件", "Supply"],
  pending: ["待提供", "Pending"],
  submitted: ["已提交", "Submitted"],
  checked: ["已核对", "Checked"],
  returned: ["退回", "Returned"],
};
export const roles = ["lead", "sign", "implement", "service"];
export function buildCommand(
  kind: string,
  form: FormData,
  source: string,
  view?: OrgView,
) {
  const get = (name: string) => String(form.get(name) ?? "").trim();
  const when = (name: string) => new Date(get(name)).toISOString();
  const change: Record<string, unknown> = { kind };
  for (const key of operations[kind][2].split(" ").filter(Boolean)) {
    if (
      ["draft", "receive_event"].includes(kind) &&
      ["stage", "amount", "currency", "deadline", "status"].includes(key)
    )
      continue;
    if (["prior", "replacement_for", "shadow_of", "case_id"].includes(key))
      change[key] = get(key) || null;
    else if (
      [
        "complete",
        "approved",
        "cancelled",
        "paused",
        "simulate_timeout",
      ].includes(key)
    )
      change[key] = form.has(key);
    else if (["actions", "members", "columns"].includes(key))
      change[key] = form.getAll(key);
    else if (
      [
        "watermark",
        "low",
        "high",
        "floor",
        "sequence",
        "interval",
        "maximum",
      ].includes(key) ||
      key.endsWith("_offset")
    )
      change[key] = get(key) ? Number(get(key)) : null;
    else if (key === "loan") {
      const [lender, loan] = get(key).split("/");
      Object.assign(change, { lender, loan });
    } else if (
      ["starts", "ends", "until", "through"].includes(key) &&
      kind !== "shift"
    )
      change[key] = when(key);
    else change[key] = get(key);
  }
  if (kind === "directory")
    change.members = form.getAll("entry").map((i) => ({
      external: get(i + "external"),
      account: get(i + "account"),
      unit: get(i + "unit"),
      display: get(i + "display"),
      role: get(i + "role"),
      enabled: form.has(i + "enabled"),
    }));
  if (kind === "consortium")
    change.parties = form.getAll("entry").map((i) => ({
      agreement: get(i + "agreement"),
      duty: get(i + "duty"),
      parent: get(i + "parent") || null,
      certificate_until: when(i + "certificate_until"),
    }));
  if (kind === "request") change.source_revision = source;
  if (kind === "resolve")
    change.basis = view?.mappings?.[get("mapping")]?.basis;
  if (["draft", "receive_event"].includes(kind))
    change.values = Object.fromEntries(
      ["stage", "amount", "currency", "deadline", "status"]
        .filter((k) => get(k) !== "")
        .map((k) => [k, k === "deadline" ? when(k) : get(k)]),
    );
  return change;
}
