import type { Book, Entry } from "./r22-bids-data";
import { originalNames, sourceOf } from "./bid-review-data";

const normal = (s: string) => s.normalize("NFKC").toLowerCase();
const identity = (s: string) => normal(s).replace(/\s+/g, "");
type Use = { row: Entry; primary: boolean; materials: string[]; label: string };
export type EvidenceGroup = {
  uses: Use[];
  primary: Set<Entry>;
  differingDates: boolean;
  differingQuotes: boolean;
  differingVariance: boolean;
};
export type EvidenceIndex = Map<Entry, EvidenceGroup[]>;
export function evidenceIndex(book: Book): EvidenceIndex {
  const grouped = new Map<string, Map<Entry, Use>>();
  const byEntry: EvidenceIndex = new Map();
  if (book.block) return byEntry;
  function record(row: Entry, label: string, material?: string) {
    const key = identity(label);
    if (!key) return;
    let rows = grouped.get(key);
    if (!rows) grouped.set(key, (rows = new Map()));
    let use = rows.get(row);
    if (!use)
      rows.set(row, (use = { row, label, primary: false, materials: [] }));
    if (material) use.materials.push(material);
    else use.primary = true;
  }
  for (const row of book.rows) {
    if (!row.response) continue;
    record(row, row.response.reference);
    for (const [material, label] of Object.entries(
      row.response.proof_refs ?? {},
    ))
      record(row, label, material);
  }
  for (const rows of grouped.values()) {
    if (rows.size < 2) continue;
    const uses = [...rows.values()];
    // Expiry, quote and variance are properties of the response. Do not
    // attribute them to an individual material reference on that response.
    const primary = uses.flatMap((u) =>
      u.primary && u.row.response ? [u.row.response] : [],
    );
    const group: EvidenceGroup = {
      uses,
      primary: new Set(uses.filter((u) => u.primary).map((u) => u.row)),
      differingDates:
        new Set(
          primary.map((r) => Date.parse(r.valid_to)).filter(Number.isFinite),
        ).size > 1,
      differingQuotes:
        new Set(primary.map((r) => r.quote.trim()).filter(Boolean)).size > 1,
      differingVariance: new Set(primary.map((r) => r.variance)).size > 1,
    };
    for (const { row } of uses) {
      const list = byEntry.get(row);
      if (list) list.push(group);
      else byEntry.set(row, [group]);
    }
  }
  return byEntry;
}
// Reopen a citation by pasting this exact locator in the same lot.
// Do not put text, filenames, customer identifiers, or staff in the clipboard.
// Restrict the identifier to the UUID returned by the edition service or a safe local slug.
export function locator(book: Book, entry: Entry) {
  if (
    book.block ||
    !book.rows.includes(entry) ||
    !book.sha256 ||
    !/^[0-9a-f]{64}$/i.test(book.sha256) ||
    !/^[a-z\d-]{1,64}$/i.test(book.id)
  )
    return;
  const parts = [
    "#" + entry.line,
    "edition:" + book.id,
    "sha256:" + book.sha256,
  ];
  if (book.coverage?.mode === "originals") {
    const source = sourceOf(entry, originalNames(book.coverage));
    const file = book.coverage.files.find((f) => f.filename === source);
    if (!file || !/^[0-9a-f]{64}$/i.test(file.digest)) return;
    parts.push("source:" + file.digest);
  } else {
    parts.push("p:" + entry.page);
  }
  return parts.join(" ");
}

export type SearchTerm =
  | { key: "range"; start: number; end: number }
  | { key: "page"; page: number }
  | {
      key: "text" | "ref" | "quote" | "source" | "edition" | "sha256";
      value: string;
    };
export function searchTerms(query: string): SearchTerm[] {
  // Keep quoted phrases together in both CJK and Latin scripts. An open
  // quotation at the end of an IME edit is treated as a partial phrase.
  const tokens: string[] = [];
  let token = "",
    inQuote = false;
  for (const c of normal(query).replace(/[“”]/g, '"')) {
    if (c === '"') inQuote = !inQuote;
    else if (!inQuote && /\s/.test(c)) {
      if (token) tokens.push(token);
      token = "";
    } else token += c;
  }
  if (token) tokens.push(token);
  return tokens.map((token): SearchTerm => {
    const range = /^#(\d+)(?:-#?(\d+))?$/.exec(token);
    if (range)
      return {
        key: "range",
        start: Number(range[1]),
        end: Number(range[2] ?? range[1]),
      };
    const page = /^(?:p|页):(\d+)$/.exec(token);
    if (page) return { key: "page", page: Number(page[1]) };
    const field = /^(ref|编号|quote|引文|source|edition|sha256):(.+)$/.exec(
      token,
    );
    if (field) {
      const key = field[1],
        value = field[2];
      if (key === "ref" || key === "编号")
        return { key: "ref", value: identity(value) };
      if (key === "quote" || key === "引文") return { key: "quote", value };
      if (key === "source" || key === "edition" || key === "sha256")
        return { key, value };
    }
    return { key: "text", value: token };
  });
}
type SearchRow = Pick<
  Entry,
  "page" | "text" | "location" | "response" | "resolution"
>;
export function matchesTerms(
  terms: SearchTerm[],
  row: SearchRow,
  line: number,
  other: string[] = [],
  book?: Book,
) {
  if (!terms.length) return true;
  const references = [
    row.response?.reference,
    ...Object.values(row.response?.proof_refs ?? {}),
    row.resolution?.source,
  ].filter((s): s is string => !!s);
  const fields = [
    row.text,
    row.location ?? "",
    row.response?.quote ?? "",
    ...references,
    ...other,
  ].map(normal);
  return terms.every((term) => {
    switch (term.key) {
      case "range":
        return line >= term.start && line <= term.end;
      case "page":
        return row.page === term.page;
      case "ref":
        return (
          !!term.value && references.some((r) => identity(r) === term.value)
        );
      case "quote":
        return normal(row.response?.quote ?? "").includes(term.value);
      case "text":
        return fields.some((field) => field.includes(term.value));
      case "edition":
        return !!book && !book.block && normal(book.id) === term.value;
      case "sha256":
        return (
          !!book && !book.block && normal(book.sha256 ?? "") === term.value
        );
      case "source": {
        if (!book || book.block) return false;
        const source = sourceOf(row, originalNames(book.coverage));
        return (
          book.coverage?.files.some(
            (f) => f.filename === source && normal(f.digest) === term.value,
          ) ?? false
        );
      }
    }
  });
}
