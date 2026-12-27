import type { EvidenceIndex } from "./bid-review-evidence";
import type {
  Board,
  Book,
  Coverage,
  DocumentPreview,
  Entry,
} from "./r22-bids-data";

type Located = { location?: string };
export function originalNames(coverage?: Coverage) {
  // A permitted filename can itself contain the location delimiter.
  return coverage?.mode === "originals"
    ? coverage.files.map((f) => f.filename).sort((a, b) => b.length - a.length)
    : [];
}
export function sourceOf(row: Located, files: string[]) {
  return files.find((name) => row.location?.startsWith(name + " · "));
}

export function eligibleReviewer(row: Entry, roles: string[], userId: string) {
  if (!row.owner || row.owner.actor === userId) return false;
  if (row.status === "exception") return roles.includes("legal");
  if (
    !roles.some((r) => r === "manager" || r === "sa") ||
    row.exception?.actor === userId
  )
    return false;
  if (row.status === "second_review")
    return !!row.review?.allow && row.review.actor !== userId;
  return row.status === "review";
}

export const queueLabels = {
  openHard: ["硬性要求待核", "Open mandatory"],
  missing: ["待补证明", "Proof gaps"],
  expires: ["截标前到期", "Expires by closing"],
  review: ["需我复核", "For my review"],
  dual: ["仍需二审", "Second review due"],
  clarification: ["待答疑", "Open questions"],
  variance: ["存在偏差", "With variance"],
  rework: ["退回或逾期", "Returned or overdue"],
  deadline: ["一天内到期", "Due within 24 hours"],
  shared: ["多条复用编号", "Shared references"],
  differing: ["同编号响应差异", "Reference differences"],
  unlocated: ["原件定位待查", "Unmatched source"],
} as const;
export type Queue = keyof typeof queueLabels;
export const queues = Object.keys(queueLabels) as Queue[];

// The server's status and eligibility checks still decide release. The extra
// filters give the reviewer a reading order; they never create an approval.
export function proofRisk(row: Entry, book: Book) {
  const end = Date.parse(row.response?.valid_to ?? "");
  return Number.isFinite(end) && end <= Date.parse(book.deadline ?? "");
}
export function proofGap(row: Entry) {
  const info = row.interpretation;
  if (!info || !info.proofs.length) return [];
  if (info.mode === "none")
    return info.proofs.length === 1 && !row.response?.reference?.trim()
      ? info.proofs
      : [];
  const refs = row.response?.proof_refs ?? {};
  const seen = new Set<string>();
  const gaps = info.proofs.filter((k) => {
    const value = (refs[k] ?? "")
      .replace(/\s+/g, "")
      .normalize("NFKC")
      .toLowerCase();
    if (!value || seen.has(value)) return true;
    seen.add(value);
    return false;
  });
  if (info.mode === "any" && seen.size > 0 && !gaps.some((k) => k in refs))
    return [];
  return gaps;
}
export function inQueue(
  queue: Queue,
  row: Entry,
  book: Book,
  board: Board,
  userId: string,
  files: string[],
  references?: EvidenceIndex,
) {
  switch (queue) {
    case "shared":
      return !!references?.has(row);
    case "differing":
      return !!references
        ?.get(row)
        ?.some(
          (g) =>
            g.primary.has(row) &&
            (g.differingDates || g.differingQuotes || g.differingVariance),
        );
    case "review":
      return (
        !book.block &&
        !board.closed &&
        eligibleReviewer(row, board.roles, userId)
      );
    case "openHard":
      return (
        row.status !== "accepted" &&
        (row.interpretation?.locked ||
          row.status === "noncompliant" ||
          (row.category ?? row.hint) === "required")
      );
    case "expires":
      return proofRisk(row, book);
    case "missing":
      return row.status === "expired" || proofGap(row).length > 0;
    case "dual":
      return row.status === "second_review";
    case "clarification":
      return row.status === "clarify";
    case "variance":
      return !!row.response?.variance;
    case "rework":
      return row.status === "returned" || row.status === "overdue";
    case "deadline": {
      const left = Date.parse(row.due ?? "") - Date.parse(board.as_of);
      return left > 0 && left <= 86400000 && row.status !== "accepted";
    }
    case "unlocated":
      return files.length > 0 && !sourceOf(row, files);
  }
}

export function nextOpen(rows: Entry[], selected: Entry | undefined) {
  const start = selected ? rows.indexOf(selected) : -1;
  return [...rows.slice(start + 1), ...rows.slice(0, Math.max(0, start))].find(
    (r) => r.status !== "accepted",
  );
}

export type SourceLine = {
  line: number;
  text: string;
  location: string;
  source: string | undefined;
};
export type Change = {
  kind: "added" | "removed" | "edited" | "moved";
  before?: SourceLine;
  after?: SourceLine;
};
function group(rows: SourceLine[], key: (row: SourceLine) => string) {
  const map = new Map<string, SourceLine[]>();
  for (const r of rows) {
    // Never imply continuity between unidentified sources.
    if (!r.source) continue;
    const bucket = JSON.stringify([r.source, key(r)]);
    const existing = map.get(bucket);
    if (existing) existing.push(r);
    else map.set(bucket, [r]);
  }
  return map;
}
// Preserve whitespace, negation, punctuation and repeated identical clauses.
// Match exact pairs first, then unique moves before comparing unambiguous
// locations. Do not infer renames or restore a prior decision.
export function compareOriginals(previous: Book, preview: DocumentPreview) {
  const oldFiles = originalNames(previous.coverage),
    newFiles = originalNames(preview.coverage);
  const changes: Change[] = [];
  const oldRows = new Set(
    previous.rows.map((r) => ({
      line: r.line,
      text: r.text,
      location: r.location ?? "",
      source: sourceOf(r, oldFiles),
    })),
  );
  const newRows = new Set(
    preview.rows.map((r, i) => ({
      line: i + 1,
      text: r.text,
      location: r.location,
      source: sourceOf(r, newFiles),
    })),
  );
  let equal = 0;
  function match(key: (row: SourceLine) => string, kind?: "moved" | "edited") {
    const from = group([...oldRows], key),
      to = group([...newRows], key);
    for (const [k, prior] of from) {
      const current = to.get(k);
      if (!current || (kind && (prior.length !== 1 || current.length !== 1)))
        continue;
      for (let i = 0; i < Math.min(prior.length, current.length); i++) {
        const before = prior[i],
          after = current[i];
        oldRows.delete(before);
        newRows.delete(after);
        if (kind) changes.push({ kind, before, after });
        else equal++;
      }
    }
  }
  match((r) => JSON.stringify([r.location, r.text]));
  match((r) => r.text, "moved");
  match((r) => r.location, "edited");
  for (const after of newRows) changes.push({ kind: "added", after });
  for (const before of oldRows) changes.push({ kind: "removed", before });
  changes.sort(
    (a, b) => (a.after?.line ?? Infinity) - (b.after?.line ?? Infinity),
  );
  const changedFiles = preview.coverage.files
    .filter((file) => {
      const old = previous.coverage?.files.find(
        (f) => f.filename === file.filename,
      );
      return old && old.digest !== file.digest;
    })
    .map((f) => f.filename);
  return {
    changes,
    equal,
    changedFiles,
    addedFiles: newFiles.filter((n) => !oldFiles.includes(n)),
    removedFiles: oldFiles.filter((n) => !newFiles.includes(n)),
  };
}
