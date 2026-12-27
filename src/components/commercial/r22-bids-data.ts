export type Person = { actor: string };
export type Sign = Person & { allow: boolean; reason: string };
type Threshold = { limit: number; inclusive: boolean };
export type Interpretation = {
  hard: boolean;
  scored: boolean;
  exception: boolean;
  ordinary: boolean;
  proofs: string[];
  mode: "all" | "any" | "none";
  threshold?: Threshold | null;
  cues: string[];
  requires_dual: boolean;
  locked: boolean;
};
export type Coverage = {
  mode: "originals" | "excerpt";
  complete: boolean;
  can_import: boolean;
  files: {
    filename: string;
    digest: string;
    format: string;
    version: string;
    complete: boolean;
    rows: number;
    warnings: string[];
  }[];
  missing: string[];
  warnings: string[];
  expected_files: string[];
  row_count: number;
};
export type DocumentPreview = {
  basis: string;
  revision: number;
  coverage: Coverage & { checksum: string };
  rows: { page: number; text: string; location: string }[];
};
export type Entry = {
  location?: string;
  line: number;
  page: number;
  number: number;
  text: string;
  hint: string;
  interpretation?: Interpretation;
  correction_reason?: string;
  status: string;
  owner?: Person;
  due?: string;
  category?: string;
  question?: { text: string };
  resolution?: { answer: string; source: string };
  response?: {
    text: string;
    reference: string;
    proof_refs?: Record<string, string>;
    quote: string;
    variance: boolean;
    valid_to: string;
  };
  exception?: Sign;
  review?: Sign;
  second_review?: Sign;
};
export type Book = {
  coverage?: Coverage;
  id: string;
  lot: string;
  title?: string;
  anchor?: { revision: string; start: number; end: number };
  confirmation?: string;
  deadline?: string;
  enquiry?: string;
  block?: string;
  rows: Entry[];
  counts: Record<string, number>;
  ready: boolean;
  limits?: (Threshold & { line: number; count: number; exceeded: boolean })[];
  sha256?: string;
  decision?: Person & { proceed: boolean; reason: string };
  decision_live: boolean;
  checksum?: string;
  receipt?: Person & { at: string };
  packet?: {
    lines: {
      line: number;
      reference: string;
      reviewer: string;
      second_reviewer?: string;
      proof_refs?: Record<string, string>;
      owner: string;
      variance: boolean;
      valid_to: string;
    }[];
  };
};
export type Board = {
  reference_rehearsal?: boolean;
  as_of: string;
  spans: { id: string; text: string; page: number }[];
  basis: string;
  revision: number;
  roles: string[];
  team: { name: string; id: string }[];
  market?: string;
  closed: boolean;
  books: Book[];
  feed?: {
    ocid: string;
    notice: string;
    checked: string;
    block?: string;
    lots: {
      lot: string;
      available: boolean;
      deadline: string | null;
      decision: string;
      changes: string[];
    }[];
  };
  probe?: {
    state: string;
    at: string;
    retry: string;
    documents?: number;
    new?: string[];
    missing?: string[];
  };
  events: {
    at: string;
    actor: string;
    action: string;
    line?: number;
    edition?: string;
  }[];
};

const labels: Record<string, [string, string]> = {
  required: ["硬性资格", "Mandatory"],
  scored: ["评分项", "Scored"],
  information: ["说明项", "Information"],
  unknown: ["待判读", "Unclassified"],
  unassigned: ["待分工", "Assign"],
  reassign: ["需重新核对分工", "Check assignment"],
  clarify: ["等澄清", "Clarification pending"],
  overdue: ["响应超期", "Overdue"],
  respond: ["待响应", "Response due"],
  expired: ["证明已过期", "Proof expired"],
  noncompliant: ["硬性条件不符", "Mandatory gap"],
  exception: ["待法务处理偏差", "Legal review"],
  review: ["待独立复核", "Independent review"],
  second_review: ["待第二人复核", "Second independent review"],
  returned: ["已退回", "Returned"],
  accepted: ["已核对", "Reviewed"],
  edition_changed: [
    "商机来源或公告已换版。请按最新依据重新建版。",
    "Source changed. Start a new edition against the latest notice.",
  ],
  closed: ["项目已关闭", "Project closed"],
  authority: [
    "建版人的授权已变化，请重新建版。",
    "The original authorisation changed. Create a new edition.",
  ],
  past: ["已过投标截止时间", "Bid deadline passed"],
  lot_closed: ["该包已不可办理", "Lot no longer available"],
  check_feed: [
    "请在地区与伙伴核对公告和更正，或重新比对。",
    "Review changes in Markets & partners or check again.",
  ],
  refresh: [
    "英国公告超过 24 小时未核对。请重新比对。",
    "Last check was over 24 hours ago. Check again.",
  ],
  match: ["与已关联公告一致", "Matches the linked record"],
  limited: ["上游限流，已暂停", "Rate limit. Checks paused"],
  unavailable: ["服务不可用，请稍后核对", "Service unavailable"],
  changed: ["公告变化", "Notice changed"],
  incomplete: ["沿革不完整", "Incomplete notice history"],
  probe: ["比对公告", "Notice check"],
  edition: ["材料定版", "Document captured"],
  assign: ["分工", "Assignment"],
  reply: ["响应", "Response"],
  ask: ["提出澄清", "Question"],
  resolve: ["记录答复", "Answer recorded"],
  decide: ["内部决策", "Decision"],
  verify: ["交接核对", "Handoff verified"],
  review_change: ["有更正", "Amended"],
  verify_reference: ["核对原始包号", "Match original lot code"],
  screen: ["可核对", "Available"],
  ambiguous: ["发布时间冲突", "Publication conflict"],
  missing_time: ["缺少截止时间", "Missing deadline"],
  unmapped: ["标包未对应", "Unmapped"],
  watch: ["意向阶段", "Planning"],
  withdrawn: ["已撤回", "Withdrawn"],
  missing_lot: ["新公告未列此包", "Absent from latest release"],
  bidroom_document_size: [
    "最多 10 份原件，合计不超过 5 MiB。",
    "Choose up to 10 files, 5 MiB in total.",
  ],
  bidroom_document_format: [
    "请选用 PDF、DOCX 或 XLSX 文件，文本请通过摘录录入。",
    "Choose PDF, DOCX or XLSX. Use excerpt mode for plain text.",
  ],
  bidroom_document_duplicate: [
    "存在重名或重复文件，请逐份核实。",
    "Check for duplicate filenames or repeated files.",
  ],
  bidroom_document_invalid: [
    "文件或清单无效，请核实文件是否损坏及名称是否准确。",
    "Check the manifest, filenames and file contents.",
  ],
  bidroom_document_coverage: [
    "原件不完整，请补齐缺件并核对未读部分。",
    "Resolve missing or unreadable originals before recommending a bid.",
  ],
  bidroom_document_changed: [
    "文件与预览不一致，请重新预览。",
    "Files have changed. Preview again.",
  ],
  bidroom_capacity: [
    "该项目的当前标包合计最多 240 行。",
    "Maximum 240 active lines per project.",
  ],
  bidroom_reference: [
    "原始包号不匹配，需逐字核对。",
    "The original lot code does not match.",
  ],
  bidroom_due: [
    "内部日期须在当前时间之后且不晚于截止。",
    "Choose a future date no later than the bid deadline.",
  ],
  bidroom_size: [
    "最多 80 个非空行，每行不超过 1200 字符。",
    "At most 80 nonempty lines and 1,200 characters per line.",
  ],
  bidroom_category: [
    "锁定的硬性要求不可降级。改判或含例外时请逐条分工并填写理由。",
    "Keep locked requirements mandatory. Record a reason individually for exceptions or reclassification.",
  ],
  bidroom_proofs: [
    "按组合要求补齐材料，分别引用不同的文件或页码。",
    "Complete the evidence set using distinct references for each item.",
  ],
  bidroom_batch: [
    "请逐条核对例外或已分工的条款。",
    "Review exceptions and assigned requirements individually.",
  ],
  bidroom_phase: [
    "办理状态已变化，请刷新后复核。",
    "Review status changed. Refresh before proceeding.",
  ],
  bidroom_evidence: [
    "请检查证明有效期或未关闭的澄清。",
    "Check proof expiry and unresolved questions.",
  ],
  bidroom_cooldown: [
    "未到可重新核对的时间。",
    "Wait until the next check time.",
  ],
  bidroom_separate: [
    "该步骤需另一名成员处理。",
    "Another team member must complete this step.",
  ],
  bidroom_enquiry: [
    "已过答疑时间，或当前有未完成的澄清。",
    "Check the enquiry deadline and open questions.",
  ],
};
const materials: Record<string, string> = {
  截图: "Screenshot",
  第三方检测报告: "Third-party test report",
  检测报告: "Test report",
  原厂能力证明: "Manufacturer capability statement",
  承诺函: "Letter of commitment",
  授权书: "Letter of authorisation",
  合同: "Contract",
  验收证明: "Acceptance record",
};
export function proofName(key: string, en: boolean) {
  return en && Object.hasOwn(materials, key) ? materials[key] : key;
}
export function label(code: string, en: boolean) {
  return labels[code]?.[en ? 1 : 0];
}
export function localTime(value: string | undefined | null, en: boolean) {
  return value
    ? new Date(value).toLocaleString(en ? "en-GB" : "zh-CN", {
        dateStyle: "medium",
        timeStyle: "short",
      })
    : "—";
}
export function stamp(value: string) {
  const date = new Date(value);
  return Number.isNaN(date.valueOf()) ? null : date.toISOString();
}
