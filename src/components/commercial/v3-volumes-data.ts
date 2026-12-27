export type Copy = (zh: string, english: string) => string;
export type FormTask = (
  form: FormData,
) => Record<string, unknown> | Promise<Record<string, unknown>>;
export type Submit = (
  task: FormTask,
) => React.FormEventHandler<HTMLFormElement>;
export type Signature = { actor: string };
export type Metric = Record<
  | "name"
  | "environment"
  | "hardware"
  | "precision"
  | "load"
  | "unit"
  | "mode"
  | "value"
  | "compare",
  string
>;
export type Rule = {
  kind?: string | null;
  take?: number | null;
  children?: Rule[];
};
export type Part = {
  part: number;
  start: number;
  end: number;
  name: string;
  digest: string;
  attempts: number;
  version: string;
  readable: boolean;
  recheckable?: boolean;
  status: string;
  count?: number;
  issue?: string;
  warnings?: string[];
};
export type Proof = {
  id: string;
  issuer: string;
  serial: string;
  bidder: string;
  product: string;
  lots: string[];
  delegate: boolean;
  digest: string;
  start: string;
  end: string;
  kind: string;
  location: string;
  metric?: Metric;
  revoked?: { reason: string };
  gap_days?: number | null;
  exclusive?: string;
};
type Source = { ref: string; page: number; text: string; mandatory: boolean };
export type Line = Source & {
  line: number;
  part: number;
  location: string;
  owner?: string;
  task: string;
  status: string;
  common: string[];
  draft?: string;
  required: string[];
  needs_proof: boolean;
  needs_metric: boolean;
  scope?: Signature & { decision: string; source: string; reason: string };
  response?: Signature & {
    note: string;
    rule?: Rule;
    proofs: string[];
    metric?: Metric;
  };
  review?: Signature & { reason: string; approve: boolean };
  check?: {
    manual: boolean;
    usable: boolean;
    gaps: string[];
    errors: Record<string, string[]>;
    match: string[][];
  };
};
export type Interval = [number, number];
export type Volume = {
  id: string;
  lot: string;
  title: string;
  bidder: string;
  issuer: string;
  product: string;
  delegated: boolean;
  deadline: string;
  opening: string;
  performance: string;
  total: number;
  parts: Part[];
  invalid_prior?: Part[];
  rows: Line[];
  ready: boolean;
  block?: string;
  frozen: boolean;
  checksum?: string;
  replaces?: string;
  before: (Source & { pending: boolean })[];
  maps: {
    before: string[];
    after: string[];
    decision: string;
    reason: string;
    task: string;
  }[];
  suggestions: Record<
    string,
    { count: number; candidates: { ref: string; cues: string[] }[] }
  >;
  counts: Record<
    | "pages"
    | "total"
    | "reviewed"
    | "applicable"
    | "proofs"
    | "usable"
    | "arbitrations",
    number
  >;
  missing: Interval[];
  manifest_missing: Interval[];
  unassigned: Interval[];
  spans: {
    start: number;
    end: number;
    owner: Signature;
    reason: string;
    id: string;
  }[];
  handoff?: { checksum: string; at: string; actor: string };
};
export type Desk = {
  as_of?: string;
  lot_access?: {
    restricted: boolean;
    expires?: string;
    eligible?: string[];
    grants?: {
      user_id: string;
      lots: string[];
      expires: string;
      active: boolean;
    }[];
  };
  basis: string;
  revision: number;
  roles: string[];
  volumes: Volume[];
  proofs: Proof[];
  position_revision: number;
  position?: { volume: string; part: number; ref: string; offset: number };
};
export type Context = {
  t: Copy;
  submit: Submit;
  volume: Volume;
  desk: Desk;
  manager: boolean;
  writer: boolean;
  userId: string;
  name: (id: string) => string;
};
export const get = (d: FormData, k: string) => String(d.get(k) ?? "").trim();
export const ranges = (holes: Interval[]) =>
  holes.map(([a, b]) => (a === b ? String(a) : a + "–" + b)).join(", ");
export const dateTime = (iso: string) => new Date(iso).toLocaleString();
export const fileError = "volume_file";
export async function fingerprint(file: File) {
  if (!file || !file.size || file.size > 5 * 1024 * 1024)
    throw new Error(fileError);
  const hash = await crypto.subtle.digest("SHA-256", await file.arrayBuffer());
  return Array.from(new Uint8Array(hash), (b) =>
    b.toString(16).padStart(2, "0"),
  ).join("");
}
const words: Record<string, [string, string]> = {
  pending: ["待处理", "Pending"],
  failed: ["未读完", "Incomplete"],
  done: ["已提取", "Extracted"],
  unread: ["存在不能可靠提取的内容", "Unreliable extraction"],
  pages: ["与登记页数不符", "Page count mismatch"],
  limit: ["已达容量限制", "Capacity reached"],
  new: ["新条款", "New"],
  number: ["编号或位置变化", "Renumbered or moved"],
  rewrite: ["重写", "Rewrite"],
  arbitrate: ["待裁决", "Needs a decision"],
  check_proof: ["重核证明", "Recheck evidence"],
  mapping: ["待对照", "Unmapped"],
  scope: ["待确认范围", "Scope unclear"],
  exclude: ["本包排除", "Excluded"],
  shared: ["公共背景", "Background"],
  include: ["适用", "Applies"],
  unassigned: ["未分工", "Unassigned"],
  respond: ["待回复", "Needs response"],
  proof: ["待补证明", "Evidence issue"],
  review: ["待复核", "Review pending"],
  approved: ["已核", "Reviewed"],
  returned: ["已退回", "Returned"],
  exact: ["原文相同", "Identical"],
  chapter: ["章节相同", "Same chapter"],
  neighbour: ["相邻句相同", "Same neighbour"],
  moved: ["已移页", "Moved"],
  lot: ["标包", "Lot"],
  issuer: ["出具方", "Issuer"],
  bidder: ["投标主体", "Bidder"],
  product: ["产品范围", "Product"],
  delegate: ["转授权", "Delegation"],
  revoked: ["已撤回", "Revoked"],
  authority: ["经办人权限", "Access changed"],
  deadline: ["递交", "Submission"],
  opening: ["开标", "Opening"],
  performance: ["履约", "Performance"],
  gap: ["有效期断档", "Coverage gap"],
  report: ["可比报告", "Comparable report"],
  environment: ["环境版本", "Environment version"],
  hardware: ["硬件型号", "Hardware"],
  precision: ["精度", "Precision"],
  load: ["负载", "Load"],
  unit: ["单位", "Unit"],
  name: ["指标名称", "Measure"],
  value: ["数值", "Value"],
  mode: ["测量类型", "Mode"],
  compare: ["约束方向", "Comparison"],
  sustained: ["持续", "Sustained"],
  peak: ["峰值", "Peak"],
  link: ["建立对应", "Map"],
  added: ["新增", "Added"],
  removed: ["已删", "Removed"],
  unmatched: ["暂无法匹配", "Unresolved"],
  volume_file: [
    "每个原件需为 1 B 至 5 MiB，浏览器需支持安全摘要。",
    "Each file needs 1 B–5 MiB and a secure browser context.",
  ],
  bidroom_volume_grant: [
    "请重新读取标包授权，确认人员、标包和截止时间。",
    "Reload lot permissions and check members, lot codes and expiry.",
  ],
  bidroom_volume_overlap: [
    "页码或责任重叠，请更正或由负责人填写裁决理由。",
    "Overlap. Correct the pages or have a manager resolve the assignment.",
  ],
  bidroom_document_changed: [
    "原件摘要已变化，请重新选择获准的分册。",
    "Digest mismatch. Choose the authorised part.",
  ],
  bidroom_document_duplicate: ["同一原件不能重复登记。", "Duplicate document."],
  bidroom_volume_source_changed: [
    "来源授权或版本已变，请重新读取长卷并复验分册。",
    "Source access or version changed. Reload the volume and recheck this part.",
  ],
  bidroom_volume_chain: [
    "续证必须选择同一出具方、编号、类别的最新版本。",
    "Renew the latest version with the same issuer, serial and type.",
  ],
  bidroom_volume_map: [
    "请检查新旧条款。拆分或合并时一侧必须只有一条。",
    "Check the mapping. A split or merge needs one line on one side.",
  ],
  bidroom_volume_carry: [
    "只允许引用已独立复核、内容和主体不变的普通草稿。",
    "Only approved, unchanged plain text may be reused.",
  ],
  bidroom_volume_required: [
    "请核对证明要求、测量条件和强制条款。",
    "Check proof requirements, test conditions and mandatory terms.",
  ],
  bidroom_volume_busy: [
    "解析队列繁忙，请稍后重试。",
    "Parser busy. Retry shortly.",
  ],
  bidroom_volume_proof: [
    "证明不满足要求，请查看缺口。",
    "Check the evidence gaps first.",
  ],
  bidroom_document_invalid: [
    "请检查必填字段、日期顺序与规则层数。",
    "Check required fields, date order and rule depth.",
  ],
  bidroom_document_size: [
    "每分册限 5 MiB、200 页。",
    "At most 5 MiB and 200 pages per part.",
  ],
};
export function say(t: Copy, key: string, fallback?: string) {
  const wordsForKey = words[key];
  return wordsForKey ? t(...wordsForKey) : (fallback ?? key);
}
