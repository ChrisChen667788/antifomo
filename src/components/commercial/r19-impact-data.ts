type Pair = {
  key: string;
  before: number;
  after: number;
  rework: number;
  quality: "met" | "failed";
};
export type Sample = {
  process: string;
  reference: string;
  definition: string;
  baseline: string;
  observed: string;
  same_scope: boolean;
  hourly_fen: number;
  cost_fen: number;
  volume: number;
  pairs: Pair[];
};
export type Metrics = {
  size: number;
  before: number;
  after: number;
  rework: number;
  credit: number;
  median: number;
  worst: number;
  best: number;
  without_best: number;
  failed: number;
  slower: number;
  scenarios: {
    share: number;
    gross_fen: number;
    net_fen: number;
    break_even: number | null;
  }[];
};
export type Estimate = { stats: Metrics; risks: string[]; fingerprint: string };
export type Impact = {
  state: "pending" | "returned" | "confirmed" | "stale" | "withdrawn";
  latest: Omit<Estimate, "fingerprint"> & {
    sample: Sample;
    revision: number;
    author: string;
    intervention_id?: string;
    review?: { by: string; reason: string; at: string };
  };
  history: {
    revision: number;
    at: string;
    status: Exclude<Impact["state"], "stale">;
    author: string;
  }[];
};
export type Brief = Pick<
  Metrics,
  | "size"
  | "before"
  | "after"
  | "credit"
  | "median"
  | "rework"
  | "slower"
  | "failed"
  | "without_best"
> & {
  revision: number;
  trial_revision: number;
  baseline: string;
  observed: string;
};
export function briefText(b: Brief) {
  return [
    "内部配对复盘 · 计划第 " +
      b.revision +
      " 版 · 抽样第 " +
      b.trial_revision +
      " 版",
    b.baseline + " 与 " + b.observed + " · " + b.size + " 对",
    "基准 " +
      b.before +
      " 人分钟，当前含返工 " +
      b.after +
      " 人分钟，返工 " +
      b.rework +
      " 人分钟",
    "净节省 " + b.credit + " 人分钟 · 每对中位 " + b.median + " 分钟",
    "变慢 " +
      b.slower +
      " 对 · 未达标 " +
      b.failed +
      " 对 · 去掉最佳单项余 " +
      b.without_best +
      " 人分钟",
    "内部复核，未证明现金收益、客户确认或续约。",
  ].join("\n");
}
export function parsePairs(raw: string): Pair[] | string {
  const lines = raw.trim().split(/\r?\n/);
  if (!raw.trim() || lines.length < 2 || lines.length > 60)
    return "请粘贴 2 至 60 行配对记录";
  const pairs: Pair[] = [],
    seen = new Set<string>();
  for (const [i, line] of lines.entries()) {
    const cols = line.trim().split(/[ \t]+/);
    const [key, before, after, rework, q] = cols;
    const row = "第 " + (i + 1) + " 行 · ";
    if (
      cols.length !== 5 ||
      !/^[a-zA-Z0-9_-]{1,24}$/.test(key) ||
      !["通过", "未过"].includes(q)
    )
      return row + "请核对 5 列、匿名编号及质量结论";
    if (seen.has(key.toLowerCase())) return row + "编号重复";
    if (
      ![before, after, rework].every(
        (t) => /^\d+$/.test(t) && Number(t) <= 14400,
      ) ||
      Number(before) === 0
    )
      return row + "工时须为整数分钟，基准应大于零";
    seen.add(key.toLowerCase());
    pairs.push({
      key,
      before: Number(before),
      after: Number(after),
      rework: Number(rework),
      quality: q === "通过" ? "met" : "failed",
    });
  }
  return pairs;
}
export function asFen(value: string) {
  if (!/^\d{1,9}(\.\d{1,2})?$/.test(value)) return null;
  const [yuan, part = ""] = value.split(".");
  return Number(yuan) * 100 + Number(part.padEnd(2, "0"));
}
