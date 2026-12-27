import {
  summarize,
  type TedPage,
  type TedFilters,
  type TedItem,
} from "./ted-pages";

// Keep evidence with the exact page containing the first valid occurrence.
// Each query creates a new immutable list of results, never persisted or posted.
export type TedBatch = {
  id: number;
  filters: TedFilters;
  pages: (TedPage & { receivedAt: number; response_sha256?: unknown })[];
  stale?: boolean;
};
type Observation = TedItem & { sourcePage: number };
type Status =
  "classification" | "date" | "language" | "title" | "seen" | "missing";
export const statuses: Record<Status, string> = {
  classification: "采购分类变化",
  date: "发布日期变化",
  language: "标题语种变化",
  title: "标题文字变化",
  seen: "本次才见",
  missing: "本次暂未见",
};
export type Difference = {
  number: string;
  before?: Observation;
  after?: Observation;
  changes: Status[];
};
function changes(
  before: Observation | undefined,
  after: Observation | undefined,
): Status[] {
  if (!before) return ["seen"];
  if (!after) return ["missing"];
  const flags: Status[] = [];
  const normalize = (codes: string[]) => [...new Set(codes)].sort().join(",");
  if (
    normalize(before.codes) !== normalize(after.codes) ||
    before.match !== after.match
  )
    flags.push("classification");
  if (before.published !== after.published) flags.push("date");
  // A different translation is not evidence that the notice was amended.
  if (before.language !== after.language) flags.push("language");
  else if (
    before.title.normalize("NFC").trim().replace(/\s+/gu, " ") !==
    after.title.normalize("NFC").trim().replace(/\s+/gu, " ")
  )
    flags.push("title");
  return flags;
}
export function comparable(a: TedFilters, b: TedFilters) {
  return (
    a.country === b.country &&
    a.cpv === b.cpv &&
    a.since === b.since &&
    a.until === b.until &&
    a.limit === b.limit
  );
}
export function compareBatches(baseline: TedBatch, current: TedBatch) {
  if (
    !comparable(baseline.filters, current.filters) ||
    baseline.stale ||
    current.stale ||
    baseline.id === current.id ||
    !baseline.pages.length ||
    !current.pages.length
  )
    return;
  const a = summarize(baseline.pages),
    b = summarize(current.pages);
  const index = (items: Observation[]) =>
    new Map(items.map((i) => [i.number, i]));
  const old = index(a.items),
    recent = index(b.items);
  const rows: Difference[] = [];
  let unchanged = 0;
  for (const number of new Set([...old.keys(), ...recent.keys()])) {
    const before = old.get(number),
      after = recent.get(number);
    const flags = changes(before, after);
    if (flags.length) rows.push({ number, before, after, changes: flags });
    else unchanged++;
  }
  const order = Object.keys(statuses);
  rows.sort(
    (a, b) => order.indexOf(a.changes[0]) - order.indexOf(b.changes[0]),
  );
  const limited = Boolean(
    baseline.pages.at(-1)?.truncated ||
    current.pages.at(-1)?.truncated ||
    a.excluded ||
    b.excluded ||
    a.read !== b.read,
  );
  return { rows, unchanged, limited };
}
export function pageDigest(value: unknown) {
  return typeof value === "string" && /^[0-9a-f]{64}$/.test(value)
    ? value
    : undefined;
}
