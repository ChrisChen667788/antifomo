// The preview is local and read-only. A file fingerprint is not a signature.
const stageLabels = {
  closed: "已结束",
  update: "核对更正",
  early: "采购计划",
  unknown: "阶段待核",
  invitation: "采购公告",
};
export const bins = {
  specific: "本包 IT 分类",
  application: "软件交付线索",
  shared: "仅项目分类",
  other: "其他采购",
};
export type Notice = {
  notice: string;
  process: string;
  published: string;
  title: string;
  lot: string;
  subject: string;
  stage: keyof typeof stageLabels;
  own: string[];
  shared: string[];
  unmapped: number;
  enquiry: string | null;
  deadline: string | null;
};
const fields = [
  "notice",
  "process",
  "published",
  "title",
  "lot",
  "subject",
  "stage",
  "own",
  "shared",
  "unmapped",
  "enquiry",
  "deadline",
];
const ownKeys = (v: unknown, keys: string[]) =>
  typeof v === "object" &&
  v !== null &&
  Object.keys(v).length === keys.length &&
  keys.every((k) => Object.hasOwn(v, k));
function stamp(value: string) {
  if (
    typeof value !== "string" ||
    !/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\+00:00$/.test(value)
  )
    return false;
  const date = new Date(value);
  return (
    Number.isFinite(date.valueOf()) &&
    date.toISOString().slice(0, 19) === value.slice(0, 19)
  );
}
function safe(value: unknown, pattern: RegExp) {
  return typeof value === "string" && pattern.test(value);
}
function plain(text: unknown) {
  return (
    typeof text === "string" &&
    text.length <= 440 &&
    !/[\u0000-\u001f\u202a-\u202e\u2066-\u2069<>@]|https?:\/\/|www\./i.test(
      text,
    )
  );
}
export function parseFile(raw: string) {
  if (raw.length > 524288) throw new Error("size");
  const file = JSON.parse(raw);
  if (
    !ownKeys(file, ["schema", "source_sha256", "collected", "rows"]) ||
    file.schema !== "af-fts-1" ||
    !safe(file.source_sha256, /^[a-f0-9]{64}$/) ||
    !stamp(file.collected) ||
    !Array.isArray(file.rows) ||
    !file.rows.length ||
    file.rows.length > 600
  )
    throw new Error("format");
  const rows: Notice[] = file.rows;
  for (const r of rows) {
    if (
      !ownKeys(r, fields) ||
      !safe(r.notice, /^\d{6}-\d{4}$/) ||
      !safe(r.process, /^ocds-[a-z0-9]{6}-[a-zA-Z0-9-]{1,65}$/) ||
      !safe(r.lot, /^[A-Za-z0-9._-]{0,40}$/) ||
      !plain(r.title) ||
      !plain(r.subject) ||
      !stamp(r.published) ||
      (r.deadline !== null && !stamp(r.deadline)) ||
      (r.enquiry !== null && !stamp(r.enquiry)) ||
      typeof r.stage !== "string" ||
      !Object.hasOwn(stageLabels, r.stage) ||
      !Number.isInteger(r.unmapped) ||
      r.unmapped < 0 ||
      r.unmapped > 1000 ||
      ![r.own, r.shared].every(
        (list) =>
          Array.isArray(list) &&
          list.length <= 60 &&
          list.every((c) => safe(c, /^\d{8}$/)),
      )
    ) {
      throw new Error("bad lot");
    }
  }
  return {
    rows,
    collected: file.collected as string,
    fingerprint: file.source_sha256 as string,
  };
}

export function fieldTime(s: string | null) {
  return s
    ? new Date(s).toLocaleString("zh-CN", {
        timeZone: "Asia/Shanghai",
        year: "numeric",
        month: "2-digit",
        day: "2-digit",
        hour: "2-digit",
        minute: "2-digit",
        hourCycle: "h23",
      })
    : "未列明";
}
const tech = (code: string) => /^(48|72)/.test(code);
const phrase =
  /\b(?:software|cloud hosted|machine learning|artificial intelligence|data platform|saas|digital transformation|(?:booking|management|information) system|application development|systems integration)\b/i;
function category(row: Notice): keyof typeof bins {
  if (row.own.some(tech)) return "specific";
  // A general project title or inherited code alone must not imply a lot deliverable.
  if (phrase.test(row.subject || (!row.lot ? row.title : "")))
    return "application";
  return row.shared.some(tech) || phrase.test(row.title) ? "shared" : "other";
}

function action(r: Notice, now: number, tied: boolean) {
  if (tied) return "同刻版本待核";
  if (r.stage !== "invitation") return stageLabels[r.stage];
  if (Date.parse(r.published) > now) return "发布时间待核";
  if (!r.deadline) return "截止待核";
  const due = Date.parse(r.deadline);
  if (due <= now) return "已过截止";
  if (r.enquiry && Date.parse(r.enquiry) > due) return "时点冲突";
  if (r.unmapped) return "标包关系待核";
  if (due - now <= 72 * 3600000) return "72 小时内截止";
  if (r.enquiry && Date.parse(r.enquiry) <= now) return "提问已截止";
  return "查原公告";
}

export function compare(rows: Notice[], now: number) {
  const groups = new Map<string, Notice[]>();
  const releases = new Map<string, { process: string; date: string }>();
  const latest = new Map<string, number>();
  const seen = new Map<string, string>();
  for (const row of rows) {
    const identity = row.notice + "/" + row.lot;
    const hash = JSON.stringify(
      fields.map((field) => row[field as keyof Notice]),
    );
    const prior = releases.get(row.notice);
    if (
      (prior &&
        (prior.process !== row.process || prior.date !== row.published)) ||
      (seen.has(identity) && seen.get(identity) !== hash)
    )
      throw new Error("conflicting release");
    if (seen.has(identity)) continue;
    seen.set(identity, hash);
    releases.set(row.notice, { process: row.process, date: row.published });
    latest.set(
      row.process,
      Math.max(Date.parse(row.published), latest.get(row.process) ?? 0),
    );
    const k = row.process + "/" + row.lot;
    groups.set(k, [...(groups.get(k) || []), row]);
  }
  return Array.from(groups.values())
    .map((history) => {
      history.sort((a, b) => Date.parse(b.published) - Date.parse(a.published));
      const [row, older] = history;
      const changed = !!older && row.deadline !== older.deadline;
      const stale = latest.get(row.process)! > Date.parse(row.published);
      const status = stale
        ? "新版未列本包"
        : action(row, now, older?.published === row.published);
      const enquiryPassed = !!row.enquiry && Date.parse(row.enquiry) <= now;
      return {
        row,
        history,
        changed,
        status,
        enquiryPassed,
        bin: category(row),
        stale,
      };
    })
    .sort(
      (a, b) =>
        Object.keys(bins).indexOf(a.bin) - Object.keys(bins).indexOf(b.bin) ||
        (a.row.deadline ?? "9999").localeCompare(b.row.deadline ?? "9999"),
    );
}
