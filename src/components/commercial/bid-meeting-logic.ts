import type { Book } from "./r12-bid-editor";

export type Lot = { id: string; data: { package_key: string; title: string } };
type Criterion = Book["criteria"][number];
export type Timing = Pick<Book, "revision" | "bid_revision" | "clock"> & {
  bid_id: string;
  package_key: string;
  state: "confirmed" | "inactive" | "check";
  as_of: string;
};
const stamp = (date?: string | null) => Date.parse(date ?? "");
export function beijing(date?: string | null) {
  if (!Number.isFinite(stamp(date))) return "未确认";
  return new Intl.DateTimeFormat("zh-CN", {
    timeZone: "Asia/Shanghai",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hourCycle: "h23",
  }).format(stamp(date));
}
export function verifiedClocks(
  book: Book,
  lots: [Lot, Lot],
  times: [Timing, Timing],
) {
  if (
    lots[0].id === lots[1].id ||
    times.some(
      (t, i) =>
        t.bid_id !== lots[i].id || t.package_key !== lots[i].data.package_key,
    ) ||
    book.revision !== times[0].revision ||
    book.bid_revision !== times[0].bid_revision
  )
    return null;
  const asOf = Math.max(...times.map((t) => stamp(t.as_of)));
  if (!Number.isFinite(asOf)) return null;
  const clocks = times.map((t) =>
    t.state === "confirmed" && stamp(t.clock) > asOf ? t.clock : null,
  );
  return {
    asOf,
    clocks,
    difference: clocks.every(Boolean)
      ? stamp(clocks[1]) - stamp(clocks[0])
      : null,
  };
}
export function duration(ms: number) {
  const seconds = Math.ceil(Math.abs(ms) / 1000);
  const minutes = Math.floor(seconds / 60);
  return (
    [
      minutes >= 1440 ? Math.floor(minutes / 1440) + " 天" : "",
      minutes % 1440 >= 60 ? Math.floor((minutes % 1440) / 60) + " 小时" : "",
      minutes % 60 ? (minutes % 60) + " 分" : "",
      seconds % 60 ? Math.ceil(seconds % 60) + " 秒" : "",
    ]
      .filter(Boolean)
      .join(" ") || "同一时刻"
  );
}

export function clarificationImpact(book: Book) {
  const blocked = new Set(
    book.blockers.filter((b) => b.code === "question").map((b) => b.target),
  );
  const criteria = new Map(
    book.criteria.filter((c) => c.status !== "retired").map((c) => [c.id, c]),
  );
  const impact = new Map(book.impact?.rows.map((r) => [r.criterion_id, r]));
  return book.questions
    .filter((q) => !q.superseded)
    .map((q) => {
      const c = criteria.get(q.target);
      const row = impact.get(q.target);
      const direct = book.sections.filter((s) => s.criteria.includes(q.target));
      const shared = [...new Set(row?.dependent_ids)].filter(
        (id) =>
          id !== q.target &&
          row?.proof_digest &&
          impact.get(id)?.proof_digest === row.proof_digest &&
          criteria.has(id),
      );
      const indirect = book.sections.filter(
        (s) =>
          !direct.includes(s) && s.criteria.some((id) => shared.includes(id)),
      );
      const pending = !q.reply || blocked.has(q.id);
      return {
        q,
        c,
        direct,
        indirect,
        pending,
        shared: shared.map((id) => criteria.get(id)!.check),
        state: !c
          ? "子项待重定位"
          : !q.reply
            ? "待正式答复"
            : pending
              ? "答复已变更"
              : "已关联答复",
      };
    })
    .sort((a, b) => Number(b.pending) - Number(a.pending));
}

export function schedule(book: Book, now: number) {
  const cutoff = stamp(book.clock);
  const unsafe =
    book.impact?.manual ||
    book.impact?.terminated ||
    book.blockers.some((b) =>
      ["clock", "lot_inactive", "closed", "unmapped_amendment"].includes(
        b.code,
      ),
    );
  return book.criteria
    .filter(
      (c) =>
        !c.ready &&
        c.status !== "retired" &&
        !(c.status === "deviation" && c.obligation === "optional"),
    )
    .map((c) => {
      const due = stamp(c.assignment?.due_at);
      const assigned = Boolean(c.assignment?.owner_id && Number.isFinite(due));
      const stage =
        c.status === "changed"
          ? "重定原句"
          : c.status === "submitted"
            ? "独立复核"
            : c.status === "returned"
              ? "退回补件"
              : c.status === "proof_stale"
                ? "换证"
                : "补齐依据";
      const rank =
        assigned && due <= now
          ? 0
          : !assigned
            ? 1
            : unsafe || !Number.isFinite(cutoff) || due >= cutoff
              ? 2
              : due - now <= 86400000
                ? 3
                : 4;
      const label = [
        "已逾期",
        "待分派",
        unsafe || !Number.isFinite(cutoff) ? "待核截标" : "不早于截标",
        "一天内到期",
        "已排期",
      ][rank];
      return {
        c,
        stage,
        label,
        rank,
        due,
        buffer: !unsafe && assigned && due < cutoff ? cutoff - due : null,
      };
    })
    .sort(
      (a, b) =>
        a.rank - b.rank ||
        a.due - b.due ||
        Number(b.c.obligation === "required") -
          Number(a.c.obligation === "required"),
    );
}

export function proofWindow(book: Book) {
  const groups = new Map<string, { items: Criterion[]; notes: Set<string> }>();
  const rows = new Map(book.impact?.rows.map((r) => [r.criterion_id, r]));
  const cutoff = stamp(book.clock);
  for (const c of book.criteria) {
    if (c.status === "retired" || !c.assessment?.proof) continue;
    const key = rows.get(c.id)?.proof_digest || "criterion:" + c.id;
    const group = groups.get(key) ?? {
      items: [] as Criterion[],
      notes: new Set<string>(),
    };
    const check = c.proof_check;
    group.items.push(c);
    const reasons: Record<string, string> = {
      lot_conflict: "包号冲突",
      date_uncertain: "日期有歧义",
      expired: "证明已过期",
      source_changed: "证明来源已变更",
    };
    if (!check?.valid)
      group.notes.add(reasons[check?.reason ?? ""] ?? "证明待复核");
    if (c.status === "changed" || book.impact?.manual)
      group.notes.add("适用条款待重定位");
    if (!check?.explicit_lot) group.notes.add("未明确限定本包");
    const end = stamp(check?.expires_at);
    if (!Number.isFinite(end)) group.notes.add("未提取到有效期");
    else if (
      !Number.isFinite(cutoff) ||
      book.impact?.terminated ||
      book.blockers.some((b) =>
        ["clock", "closed", "lot_inactive", "unmapped_amendment"].includes(
          b.code,
        ),
      )
    )
      group.notes.add("截标待核");
    else if (end <= cutoff) group.notes.add("有效期未覆盖截标");
    else if (end - cutoff <= 86400000) group.notes.add("截标后一天内到期");
    groups.set(key, group);
  }
  return Array.from(groups.values()).sort(
    (a, b) => b.notes.size - a.notes.size,
  );
}

// A private, transient worksheet. Both measurements require independently attributed
// evidence and matching protocols. Never write a competitor assertion to the book.
export type Trial = { ref: string; value: string; unit: string };
const scales: Record<string, number> = { ms: 1, s: 1000, rps: 1, rpm: 1 / 60 };
export function comparison(
  metric: "p95" | "throughput",
  a: Trial,
  b: Trial,
  confirmed: boolean[],
) {
  const normalize = (s: string) =>
    s.normalize("NFKC").replace(/\s+/g, "").toLowerCase();
  if (
    !normalize(a.ref) ||
    !normalize(b.ref) ||
    normalize(a.ref) === normalize(b.ref)
  )
    return { error: "请分别注明两份报告与页码。" };
  if (confirmed.length !== 4 || !confirmed.every(Boolean))
    return { error: "两份报告有未核对的测试条件，暂不比较。" };
  const allowed = metric === "p95" ? ["ms", "s"] : ["rps", "rpm"];
  const parse = (t: Trial) =>
    allowed.includes(t.unit) && /^\d+(?:\.\d+)?$/.test(t.value.trim())
      ? Number(t.value) * scales[t.unit]
      : NaN;
  const x = parse(a),
    y = parse(b);
  const pct = 100 * ((x - y) / y);
  if (![x, y, pct].every(Number.isFinite) || x <= 0 || y <= 0)
    return { error: "请核实两侧数值和单位，需为正数。" };
  return {
    x,
    y,
    pct,
    unit: metric === "p95" ? "毫秒" : "请求/秒",
    preferred:
      x === y
        ? "样本相同"
        : (metric === "p95" ? x < y : x > y)
          ? "本方案样本占优"
          : "参照样本占优",
  };
}
export const prompts = {
  authorization:
    "授权书需要列明本标包编号吗？请确认可接受的出具主体、有效期截止日和替代材料。",
  performance:
    "请明确验收数据集、测试环境、并发量、采样窗口及达标阈值，是否有指定的复测方法？",
  cutoff:
    "请确认更正后的提交截止时间、时区及适用包号，其他标包是否保持原截止时间？",
  acceptance:
    "请确认验收责任方、现场验证步骤与通过标准。未通过时允许的整改期限是多少？",
};
export function questionDraft(
  lot: string,
  c: Criterion,
  type: keyof typeof prompts,
) {
  return "标包 " + lot + "，关于「" + c.check + "」：" + prompts[type];
}
export function preread(book: Book) {
  const index = new Map(book.criteria.map((c) => [c.id, c]));
  const covered = new Set(book.sections.flatMap((s) => s.criteria));
  const questions = new Set(
    clarificationImpact(book)
      .filter((q) => q.pending)
      .map((q) => q.q.target),
  );
  const stale = new Set(
    book.blockers
      .filter((b) => b.code === "section_stale")
      .map((b) => b.target),
  );
  return {
    missing: book.criteria.filter((c) => c.ready && !covered.has(c.id)),
    sections: book.sections.map((s) => {
      const cited = s.criteria.map((id) => index.get(id));
      const flags: string[] = [];
      if (stale.has(s.id)) flags.push("引用已变化");
      if (!cited.length || cited.some((c) => !c?.ready))
        flags.push("依据未就绪");
      if (s.criteria.some((id) => questions.has(id)))
        flags.push("仍有待澄清项");
      const absolute = [
        ...new Set(
          s.wording.match(
            /无条件|保证通过|零故障|永久有效|百分之百|100\s*[%％]/g,
          ),
        ),
      ];
      if (absolute.length)
        flags.push("核对承诺用词「" + absolute.join("、") + "」");
      return { s, cited, flags };
    }),
  };
}
export type Handoff = {
  bid_id: string;
  bid_revision: number;
  book_revision: number;
  package_key: string;
  sha256: string;
  receipt_id: string;
  signed_at: string;
  sections: {
    id: string;
    heading: string;
    wording: string;
    requirements: { id: string; quote: string }[];
  }[];
};
export function isCurrent(book: Book, bid: Lot, result: Handoff) {
  const last = book.receipts.at(-1);
  if (
    !last ||
    !result.sections.length ||
    result.bid_id !== bid.id ||
    result.package_key !== bid.data.package_key ||
    result.receipt_id !== last.id ||
    result.sha256 !== last.sha256 ||
    result.sha256 !== book.sha256 ||
    result.book_revision !== book.revision ||
    result.bid_revision !== book.bid_revision ||
    stamp(result.signed_at) !== stamp(last.at)
  )
    return false;
  const sections = new Map(result.sections.map((s) => [s.id, s]));
  const quotes = new Map(book.criteria.map((c) => [c.id, c.pin.quote]));
  return (
    sections.size === book.sections.length &&
    sections.size === result.sections.length &&
    book.sections.every((s) => {
      const signed = sections.get(s.id);
      if (
        !signed ||
        signed.heading !== s.heading ||
        signed.wording !== s.wording ||
        signed.requirements.length !== s.criteria.length ||
        !s.criteria.length
      )
        return false;
      const actual = new Map(signed.requirements.map((r) => [r.id, r.quote]));
      return (
        actual.size === s.criteria.length &&
        s.criteria.every(
          (id) => quotes.has(id) && actual.get(id) === quotes.get(id),
        )
      );
    })
  );
}
