import {
  evidenceIndex,
  locator,
  matchesTerms,
  searchTerms,
} from "./bid-review-evidence";
import { describe, expect, it } from "vitest";
import {
  compareOriginals,
  eligibleReviewer,
  inQueue,
  nextOpen,
  originalNames,
  proofGap,
  proofRisk,
  sourceOf,
  type Queue,
} from "./bid-review-data";
import type { Board, Book, DocumentPreview, Entry } from "./r22-bids-data";

const a = "annex.pdf";
const b = a + " · second.pdf";
function file(filename: string, digest = filename) {
  return {
    filename,
    digest,
    rows: 1,
    complete: true,
    format: "pdf",
    version: "1",
    warnings: [],
  };
}
const coverage: DocumentPreview["coverage"] = {
  mode: "originals",
  files: [file(a), file(b)],
  checksum: "preview",
  complete: true,
  row_count: 2,
  warnings: [],
  missing: [],
  expected_files: [a, b],
  can_import: true,
};
const files = originalNames(coverage);
const board: Board = {
  as_of: "2026-01-01T00:00Z",
  spans: [],
  basis: "b",
  revision: 1,
  roles: ["sa"],
  team: [],
  closed: false,
  books: [],
  events: [],
};
const lot: Book = {
  id: "book",
  lot: "A",
  rows: [],
  counts: {},
  decision_live: false,
  ready: false,
  coverage,
  deadline: "2026-01-10T12:00Z",
};
function text(value: string, page: number, source = a) {
  return { text: value, page, location: source + " · " + page };
}
function row(n: number, value = "offer", source = a): Entry {
  return {
    ...text(value, n, source),
    line: n,
    number: 1,
    hint: "required",
    status: "respond",
    owner: { actor: "owner" },
  };
}
const reply = {
  reference: "R",
  text: "response",
  quote: "x",
  variance: false,
  valid_to: "2026-01-10T20:00+08:00",
};
const rule = {
  hard: false,
  scored: true,
  mode: "all" as const,
  exception: false,
  ordinary: false,
  proofs: ["A", "B"],
  requires_dual: true,
  cues: [],
  locked: false,
};
const inList = (name: Queue, patch: Partial<Entry>, user = "sa") =>
  inQueue(name, { ...row(1), ...patch }, lot, board, user, files);
describe("reading order, review roles and evidence", () => {
  it("routes originals containing the location delimiter to the longest matching filename", () => {
    expect(sourceOf(row(1, "x", b), files)).toBe(b);
    expect(inList("unlocated", { location: "missing · 1" })).toBe(true);
    expect(inList("unlocated", row(1))).toBe(false);
    expect(originalNames({ ...coverage, mode: "excerpt" })).toEqual([]);
  });
  it("supports server time and the precise one-day boundary independently of host time", () => {
    expect(inList("deadline", { due: "2026-01-02T08:00+08:00" })).toBe(true);
    expect(inList("deadline", { due: "2026-01-02T00:00:01Z" })).toBe(false);
    expect(inList("deadline", { due: board.as_of })).toBe(false);
    expect(inList("deadline", { due: "n/a" })).toBe(false);
    expect(
      inList("deadline", { due: "2026-01-01T01:00Z", status: "accepted" }),
    ).toBe(false);
  });
  it("keeps expiry warnings advisory even for approved items", () => {
    const item = { ...row(1), response: reply, status: "accepted" };
    expect(inList("expires", item)).toBe(true);
    expect(proofRisk(item, { ...lot, deadline: undefined })).toBe(false);
    expect(proofRisk(item, { ...lot, deadline: "2026-01-10T11:59:59Z" })).toBe(
      false,
    );
    expect(inList("openHard", item)).toBe(false);
  });
  it("uses the main reference for a single proof, alternatives for any, and distinct values for all", () => {
    const one = {
      ...row(1),
      interpretation: { ...rule, mode: "none" as const, proofs: ["A"] },
    };
    expect(proofGap(one)).toEqual(["A"]);
    expect(proofGap({ ...one, response: reply })).toEqual([]);
    const partial = {
      ...row(2),
      interpretation: rule,
      response: { ...reply, proof_refs: { A: "Ａ １" } },
    };
    expect(proofGap(partial)).toEqual(["B"]);
    expect(
      proofGap({ ...partial, interpretation: { ...rule, mode: "any" } }),
    ).toEqual([]);
    expect(
      inList("missing", {
        ...partial,
        response: { ...reply, proof_refs: { A: "Ａ １", B: "a1" } },
      }),
    ).toBe(true);
    expect(
      inList("missing", {
        ...partial,
        response: { ...reply, proof_refs: { A: "Ａ １", B: "A2" } },
      }),
    ).toBe(false);
    expect(inList("missing", { status: "expired" })).toBe(true);
  });
  it("excludes response owners, first and variance signers from second review", () => {
    const first = { actor: "first", allow: true, reason: "OK" };
    const item = {
      ...row(1),
      status: "second_review",
      exception: { ...first, actor: "legal" },
      review: first,
    };
    expect(inList("review", item)).toBe(true);
    for (const user of ["first", "owner", "legal"])
      expect(inList("review", item, user)).toBe(false);
    expect(inList("dual", item, "owner")).toBe(true);
    expect(
      inList("review", { ...item, review: { ...first, allow: false } }),
    ).toBe(false);
    expect(
      inQueue("review", item, lot, { ...board, closed: true }, "sa", files),
    ).toBe(false);
    expect(
      inQueue(
        "review",
        item,
        { ...lot, block: "authority" },
        board,
        "sa",
        files,
      ),
    ).toBe(false);
    expect(
      eligibleReviewer({ ...item, status: "exception" }, ["legal"], "counsel"),
    ).toBe(true);
    expect(
      eligibleReviewer({ ...item, status: "exception" }, ["manager"], "mgr"),
    ).toBe(false);
  });
  it("keeps clarification, variance, rework and mandatory reasons independent", () => {
    expect(inList("clarification", { status: "clarify" })).toBe(true);
    expect(inList("rework", { status: "clarify" })).toBe(false);
    expect(inList("rework", { status: "overdue" })).toBe(true);
    expect(inList("rework", { status: "returned" })).toBe(true);
    expect(inList("variance", { response: { ...reply, variance: true } })).toBe(
      true,
    );
    expect(inList("openHard", { category: "scored" })).toBe(false);
    expect(
      inList("openHard", {
        category: "scored",
        interpretation: { ...rule, locked: true },
      }),
    ).toBe(true);
  });
  it("wraps in filtered order without counting the selected item twice", () => {
    const rows = [row(9), { ...row(12), status: "accepted" }, row(19)];
    expect(nextOpen(rows, rows[0])).toBe(rows[2]);
    expect(nextOpen(rows, rows[2])).toBe(rows[0]);
    expect(nextOpen(rows.slice(0, 2), rows[0])).toBeUndefined();
    expect(nextOpen([], undefined)).toBeUndefined();
  });
});
describe("edition comparison", () => {
  it("keeps negation and dates, separates moves from same-location edits, and surfaces binary changes", () => {
    const previous = {
      ...lot,
      rows: [
        row(1, "10 June"),
        row(2, "must deliver"),
        row(3, "training"),
        row(4, "unchanged", b),
      ],
    };
    const next = {
      basis: "b",
      revision: 1,
      coverage: { ...coverage, files: [file(a, "updated"), file(b)] },
      rows: [
        text("11 June", 1),
        text("must not deliver", 2),
        text("training", 7),
        text("unchanged", 4, b),
      ],
    };
    const diff = compareOriginals(previous, next);
    expect(diff.changedFiles).toEqual([a]);
    expect(diff.equal).toBe(1);
    expect(diff.changes.map((c) => c.kind)).toEqual([
      "edited",
      "edited",
      "moved",
    ]);
    expect(diff.changes[2].before?.line).toBe(3);
    expect(diff.changes[2].after?.location).toBe(a + " · 7");
  });
  it("does not quietly match repeated, renamed or unknown-source clauses", () => {
    const previous = {
      ...lot,
      rows: [row(1, "A"), row(2, "A"), row(3, "B", b), row(4, "C", "?")],
    };
    const next = {
      basis: "b",
      revision: 1,
      coverage: { ...coverage, files: [file(a), file("other.pdf")] },
      rows: [
        text("A", 6),
        text("A", 7),
        text("B", 3, "other.pdf"),
        text("C", 4, "?"),
      ],
    };
    const diff = compareOriginals(previous, next);
    expect(diff.addedFiles).toEqual(["other.pdf"]);
    expect(diff.removedFiles).toEqual([b]);
    expect(diff.equal).toBe(0);
    expect(diff.changes.filter((c) => c.kind === "added")).toHaveLength(4);
    expect(diff.changes.filter((c) => c.kind === "removed")).toHaveLength(4);
  });
  it("does not infer a change on a page with multiple equally plausible edits", () => {
    const previous = {
      ...lot,
      rows: [row(1, "A"), { ...row(1, "B"), number: 2, line: 2 }],
    };
    const next = {
      basis: "b",
      revision: 1,
      coverage,
      rows: [text("C", 1), text("D", 1)],
    };
    expect(compareOriginals(previous, next).changes.map((c) => c.kind)).toEqual(
      ["added", "added", "removed", "removed"],
    );
  });
});

describe("local evidence joins and locator checks", () => {
  const first = {
    ...row(10, "Service hours"),
    response: {
      ...reply,
      reference: "Ｃ ４",
      quote: "Must deliver",
      proof_refs: { A: "C4" },
    },
  };
  const second = {
    ...row(11, "Service and maintenance hours", b),
    response: {
      ...reply,
      reference: "c4",
      quote: "Must deliver",
      valid_to: "2026-01-10T12:00:00Z",
    },
  };
  const fileA = { ...file(a), digest: "a".repeat(64) };
  const book = {
    ...lot,
    rows: [first, second],
    sha256: "f".repeat(64),
    coverage: { ...coverage, files: [fileA, file(b)] },
  };
  it("does not double count the same row or treat different representations of the same instant as a conflict", () => {
    expect(evidenceIndex({ ...lot, rows: [first] }).size).toBe(0);
    const references = evidenceIndex(book);
    expect(references.get(first)?.[0].uses).toHaveLength(2);
    expect(references.get(first)?.[0].uses[0].materials).toEqual(["A"]);
    expect(inQueue("shared", first, book, board, "a", files, references)).toBe(
      true,
    );
    expect(
      inQueue("differing", first, book, board, "a", files, references),
    ).toBe(false);
    expect(evidenceIndex({ ...book, block: "authority" }).size).toBe(0);
  });
  it("compares primary response attributes without assigning them to a material-level reference", () => {
    const changed = {
      ...second,
      response: {
        ...second.response,
        variance: true,
        quote: "Must NOT deliver",
        valid_to: "2026-01-10T13:00Z",
      },
    };
    const related = {
      ...row(12),
      response: { ...reply, reference: "other", proof_refs: { B: "c4" } },
    };
    const index = evidenceIndex({ ...book, rows: [first, changed, related] });
    expect(index.get(first)?.[0]).toMatchObject({
      differingDates: true,
      differingVariance: true,
      differingQuotes: true,
    });
    expect(inQueue("differing", first, book, board, "a", files, index)).toBe(
      true,
    );
    expect(inQueue("differing", related, book, board, "a", files, index)).toBe(
      false,
    );
    expect(inQueue("shared", related, book, board, "a", files, index)).toBe(
      true,
    );
  });
  it("keeps ranges, joined phrases and numbered references exact", () => {
    const check = (q: string, r: Entry = first) =>
      matchesTerms(searchTerms(q), r, r.line, [], book);
    expect(check("＃９－１０ 页：１０ 编号：“c 4” 引文:“MUST deliver”")).toBe(
      true,
    );
    expect(check("#11-#10")).toBe(false);
    expect(check("ref:c")).toBe(false);
    expect(check('ref:"C ４" quote:deliver')).toBe(true);
    expect(check('"service hours"', second)).toBe(false);
    expect(check("service hours", second)).toBe(true);
    expect(check('ref:"Ｃ４”', second)).toBe(true);
    expect(check("source:xyz")).toBe(false);
  });
  it("binds the locator to a line, edition, lot digest and original digest, without copying customer text or filenames", () => {
    const id = locator(book, first);
    expect(id).toBeDefined();
    for (const word of [a, "Service", "Must", "Ｃ", "owner"])
      expect(id).not.toContain(word);
    const terms = searchTerms(id ?? "");
    const verify = (current: Book, item: Entry = first) =>
      matchesTerms(terms, item, item.line, [], current);
    expect(verify(book)).toBe(true);
    expect(verify({ ...book, sha256: "3".repeat(64) })).toBe(false);
    expect(verify({ ...book, id: "other" })).toBe(false);
    expect(verify({ ...book, block: "authority" })).toBe(false);
    expect(verify({ ...book, coverage })).toBe(false);
    expect(verify(book, second)).toBe(false);
    expect(locator({ ...book, block: "authority" }, first)).toBeUndefined();
    expect(locator(book, second)).toBeUndefined();
    expect(locator({ ...book, coverage: undefined }, first)).toContain("p:10");
  });
});
