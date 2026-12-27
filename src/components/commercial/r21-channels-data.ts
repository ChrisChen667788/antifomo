import type { Language } from "./r21-shared";

type Amount = {
  amount: string | null;
  amount_gross: string | null;
  currency: string;
};
type Lot = {
  lot: string;
  classification?: string[];
  shared_classification?: string[];
  subject: string;
  stage: string;
  deadline: string | null;
  enquiry: string | null;
  budget: Amount | null;
};
export type Process = {
  ocid: string;
  fingerprint: string;
  budget_changed: boolean;
  notices: {
    notice: string;
    title: string;
    published: string;
    stage: string;
    budget: Amount | null;
    lots: Lot[];
  }[];
  current: (Lot & { decision: string; changes: string[] })[];
};
export type Referral = {
  id: string;
  creator: string;
  taken_by?: string;
  legal?: string;
  network: string;
  partner: string;
  permission: string;
  reference: string;
  expires: string;
  state: string;
  issue: string | null;
  lot: string | null;
  contracting?: "ours" | "partner";
  approval?: string;
  internal_status: string | null;
};
export type Market = "GB" | "SG";
export type Board = {
  revision: number;
  market: Market | null;
  markets: Record<
    Market,
    {
      zone: string;
      currency: string;
      checks: string[];
      deployment: "local_only";
      procurement: "manual" | "FTS";
    }
  >;
  roles: string[];
  signal_revision: string;
  referrals: Referral[];
  checked_at: string | null;
  quota?: { reason: "running" | "limited"; owner: "self" | "other"; until: string } | null;
  uk: Process | null;
  events: {
    revision: number;
    action: string;
    referral: string | null;
    at: string;
  }[];
};

const words: Record<string, [string, string]> = {
  authority: ["确认采购主体", "Verify the contracting authority"],
  conditions: ["参与资格", "Participation requirements"],
  lot_scope: ["标包适用范围", "Applicable lots"],
  addenda: ["最新更正", "Latest amendments"],
  supplier_route: ["供应商注册方式", "Supplier registration route"],
  submission_language: ["递交语言", "Submission language"],
  milestones: ["履约节点", "Delivery milestones"],
  manual: ["人工核对原件", "Manual source checks"],
  FTS: ["英国公开公告只读", "Find a Tender · read only"],
  local_only: ["不迁移或跨区同步资料", "No migration or cross-region sync"],
  classification: ["标包 CPV", "Lot CPV"],
  shared_classification: ["共用 CPV", "Shared CPV"],
  SG: ["新加坡", "Singapore"],
  GB: ["英国", "United Kingdom"],
  screen: ["可核实资格", "Check eligibility"],
  invitation: ["招标", "Tender"],
  withdrawn: ["已撤回", "Withdrawn"],
  closed: ["结果或终止", "Result or closure"],
  early: ["前期计划", "Planning"],
  watch: ["前期跟踪", "Watch only"],
  update: ["更正公告", "Amendment"],
  review_change: ["先核对更正", "Check amendment first"],
  missing_time: ["截止或时区待核", "Verify cutoff and zone"],
  past: ["已过截止", "Past deadline"],
  unknown: ["回原文核实", "Verify source"],
  unmapped: ["包号映射待核", "Verify lot references"],
  verify_reference: ["原包号需人工核对", "Verify original lot reference"],
  missing_lot: ["最新公告缺该包", "Lot absent in latest notice"],
  ambiguous: ["同时发布，顺序待核", "Simultaneous releases"],
  new: ["新增", "Added"],
  absent: ["缺失", "Missing"],
  budget: ["金额", "Budget"],
  stage: ["阶段", "Stage"],
  deadline: ["截止", "Deadline"],
  enquiry: ["提问时限", "Clarifications"],
  subject: ["名称", "Title"],
  status_only: ["限状态核对", "Status only"],
  internal: ["仅内部", "Internal only"],
  direct: ["直接转介", "Direct"],
  aws: ["AWS", "AWS"],
  microsoft: ["微软", "Microsoft"],
  received: ["已记录", "Received"],
  taken: ["已内部接手", "Assigned internally"],
  declined: ["不跟进", "Declined"],
  attested: ["签约方已复核", "Contract holder checked"],
  eligible: ["已核登记条件", "Eligibility reviewed"],
  expired: ["邀请已到期", "Invitation expired"],
  changed: ["授权或依据变化", "Authority or evidence changed"],
  lot_review: ["先核实标包", "Verify lot first"],
  invite: ["记录邀请", "Record invitation"],
  take: ["内部接手", "Take ownership"],
  withdraw: ["撤回", "Withdraw"],
  decline: ["不跟进", "Decline"],
  attest: ["复核签约方", "Check contract holder"],
  recheck: ["清除旧结论并重核", "Clear decisions and recheck"],
  region: ["设置地区", "Market set"],
  link: ["关联采购过程", "Link procurement"],
  ours: ["我方签约", "Our organisation"],
  partner: ["伙伴签约", "Partner"],
  fts_incomplete: [
    "未取得完整公告，原记录保留。请核对 OCID 或稍后重试。",
    "Incomplete public record. Verify the OCID or retry. Saved history is unchanged.",
  ],
  fts_changed: [
    "公告有变化，请重新预览。",
    "Notices changed. Preview the latest history.",
  ],
  fts_partial: [
    "新快照缺少旧公告，未覆盖已存历史。",
    "A previous notice is missing. Saved history was retained.",
  ],
  other_partner_active: [
    "同一商机或标包已有合作方接手，请先核实归属。",
    "Another referral is active on this scope. Verify ownership.",
  ],
  reference_unavailable: [
    "邀请编号已占用，请核实渠道和编号。",
    "Reference unavailable. Check the channel and reference.",
  ],
  independent_review: [
    "需要另一名同事复核。",
    "An independent reviewer is required.",
  ],
  channel_job_required: [
    "需要当前商机的销售、渠道、经理或法务岗位。",
    "A sales, partner, manager or legal role is required on this project.",
  ],
  region_in_use: [
    "尚有活动邀请或已关联英国过程，请保留原地区。",
    "The project has an active invitation or linked procurement.",
  ],
  source_changed: [
    "来源已更新，请刷新。",
    "Source updated. Refresh this view.",
  ],
};
export function caption(key: string, lang: Language) {
  return words[key]?.[lang === "en" ? 1 : 0] ?? null;
}
export function money(value: Amount | null, lang: Language) {
  if (!value) return lang === "en" ? "No amount stated" : "金额待核";
  const { currency, amount, amount_gross: gross } = value;
  if (gross === null)
    return (
      currency +
      " " +
      amount +
      (lang === "en" ? " · VAT basis unconfirmed" : " · 税口径待核")
    );
  return [
    amount !== null
      ? currency + " " + amount + (lang === "en" ? " excl. VAT" : " 未税")
      : null,
    currency + " " + gross + (lang === "en" ? " incl. VAT" : " 含税"),
  ]
    .filter(Boolean)
    .join(" / ");
}
export function timeAt(value: string | null, zone: string, lang: Language) {
  if (
    !value ||
    !Number.isFinite(Date.parse(value)) ||
    !/(?:Z|[+-]\d\d:\d\d)$/.test(value)
  )
    return lang === "en" ? "Unconfirmed" : "待核";
  return new Intl.DateTimeFormat(lang === "en" ? "en-GB" : "zh-CN", {
    timeZone: zone,
    timeZoneName: "longOffset",
    year: "numeric",
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hourCycle: "h23",
  }).format(new Date(value));
}
