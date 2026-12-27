import { afterEach, it, expect, vi } from "vitest";
import { cleanup, render, fireEvent, screen } from "@testing-library/react";
import type { Board, Book, Entry } from "./r22-bids-data";
import { shiftReport } from "./bid-review-shift";
import { evidenceIndex } from "./bid-review-evidence";
import { ReviewQueue } from "./bid-review-queue";

const response = {
  reference: "Ref-company",
  quote: "price ¥98123",
  text: "private offer",
  valid_to: "2027-02-01T00:00Z",
  variance: false,
};
const row: Entry = {
  line: 1,
  page: 3,
  number: 1,
  location: "secret.pdf · Page 3",
  text: "Client coordinates",
  status: "accepted",
  category: "required",
  hint: "required",
  owner: { actor: "Owner Jane" },
  response,
};
const pending = {
  ...row,
  line: 2,
  status: "second_review",
  response: { ...response, quote: "second quote" },
};
const book: Book = {
  id: "id-private",
  lot: "client private",
  title: "Real opportunity",
  rows: [
    row,
    pending,
    {
      ...row,
      line: 3,
      status: "exception",
      response: { ...response, variance: true },
    },
  ],
  counts: {},
  ready: false,
  decision_live: false,
  coverage: {
    mode: "originals",
    complete: false,
    expected_files: ["secret.pdf"],
    missing: ["secret.pdf"],
    warnings: ["unreadable fallback"],
    row_count: 3,
    files: [],
    can_import: false,
  },
  limits: [{ line: 1, limit: 7, count: 9, exceeded: true, inclusive: true }],
};
const board: Board = {
  basis: "basis",
  revision: 9,
  as_of: "2027-01-02T03:04Z",
  books: [book],
  closed: false,
  roles: ["sales"],
  team: [{ name: "Owner Jane", id: "x" }],
  events: [],
  spans: [],
};
const index = evidenceIndex(book);
const descriptor = Object.getOwnPropertyDescriptor(navigator, "clipboard");
afterEach(() => {
  cleanup();
  if (descriptor) Object.defineProperty(navigator, "clipboard", descriptor);
  else Reflect.deleteProperty(navigator, "clipboard");
});
const view = (data = board, rows = [row], open = vi.fn()) => (
  <ReviewQueue
    board={data}
    book={data.books[0]}
    en={true}
    userId="x"
    rows={rows}
    shown={rows[0]}
    queue=""
    choose={vi.fn()}
    open={open}
    activeFilter={true}
    references={index}
  />
);
const press = (name: string) =>
  fireEvent.click(screen.getByRole("button", { name }));
it("reports all blocked work and shared contradictions on a strict allowlist", () => {
  const report = shiftReport(board, book, [row], false, true, index)!;
  expect(report.groups).toHaveLength(2);
  expect(report.warnings[0].items).toHaveLength(3);
  expect(report.text).toMatch(/Legal .* #3/);
  expect(report.text).toMatch(/Another presales .* #2/);
  expect(report.text).toContain("Incomplete originals");
  expect(report.text).toContain("Lot variance limit exceeded");
  for (const excluded of [
    "Client",
    "secret",
    "98123",
    "private",
    "Owner Jane",
    "opportunity",
    "Ref-company",
    "offer",
    "unreadable fallback",
    "second quote",
  ])
    expect(report.text).not.toContain(excluded);
});
it("keeps global blocks and out-of-scope counts while limiting item links to the visible subset", () => {
  const report = shiftReport(board, book, [row], true, true, index)!;
  expect(report.text).toContain("Open in scope 0 / 1 · Open in lot 2 / 3");
  expect(report.text).toContain("Reference differences outside scope 2");
  expect(report.text).toContain("Open outside scope 2");
  expect(report.text).not.toContain("#2");
  expect(report.text).not.toContain("#3");
  expect(report.text).toContain("Lot variance limit exceeded");
  expect(report.text).toContain("No approval");
});
it("hides empty filtered copies and sends clause clicks only to local navigation", () => {
  const open = vi.fn();
  const ui = render(view(board, [row], open));
  press("Shift notes");
  press("Another presales reviewer or lead · Perform second review #2");
  expect(open).toHaveBeenCalledWith(pending);
  press("Use filtered items");
  expect(
    screen.queryByRole("button", { name: /Perform second review/ }),
  ).toBeNull();
  ui.rerender(view(board, [], open));
  expect(screen.getByText(/No matching items/)).toBeVisible();
  expect(screen.queryByText("Copy internal notes")).toBeNull();
});
it("copies only after an explicit click, selects after denial, then removes notes on revision and access changes", async () => {
  const writeText = vi
    .fn()
    .mockRejectedValueOnce(new Error())
    .mockResolvedValue(undefined);
  Object.defineProperty(navigator, "clipboard", {
    configurable: true,
    value: { writeText },
  });
  const ui = render(view());
  press("Shift notes");
  const field = screen.getByLabelText(
    "Shift note preview",
  ) as HTMLTextAreaElement;
  expect(writeText).not.toHaveBeenCalled();
  press("Copy internal notes");
  await screen.findByText(/Copy blocked/);
  expect(field).toHaveFocus();
  expect(field.selectionEnd - field.selectionStart).toBe(field.value.length);
  press("Copy internal notes");
  await screen.findByText("Shift notes copied");
  expect(writeText).toHaveBeenLastCalledWith(field.value);
  ui.rerender(view({ ...board, revision: 10 }));
  expect(screen.queryByLabelText("Shift note preview")).toBeNull();
  press("Shift notes");
  expect(screen.queryByText("Shift notes copied")).toBeNull();
  ui.rerender(view({ ...board, books: [{ ...book, block: "authority" }] }));
  expect(screen.queryByText("Shift notes")).toBeNull();
  expect(screen.queryByLabelText("Shift note preview")).toBeNull();
});
it("never treats unknown server codes as copyable content or uses an old book from a different snapshot", () => {
  const replacement = { ...book, rows: [{ ...row, status: "client 905632" }] };
  const snapshot = { ...board, books: [replacement] };
  expect(
    shiftReport(snapshot, book, [row], false, true, index),
  ).toBeUndefined();
  expect(
    shiftReport({ ...board, closed: true }, book, [row], false, true, index),
  ).toBeUndefined();
  const report = shiftReport(
    snapshot,
    replacement,
    [],
    false,
    false,
    new Map(),
  )!;
  expect(report.text).not.toContain("905632");
  expect(report.text).toContain("刷新并核实条款状态");
});
it("avoids claiming a live handoff from an excerpt or a no-bid decision", () => {
  const excerpt = {
    ...book,
    coverage: undefined,
    limits: undefined,
    ready: true,
    rows: [row],
    decision: { actor: "Owner Jane", proceed: false, reason: "private loss" },
    decision_live: true,
  };
  const report = shiftReport(
    { ...board, books: [excerpt] },
    excerpt,
    [row],
    false,
    true,
    new Map(),
  )!;
  expect(report.text).toContain("Excerpts only");
  expect(report.text).toContain("no-bid decision");
  expect(report.text).not.toContain("private loss");
  expect(report.text).not.toContain("Handoff acknowledged");
  const blocked = { ...excerpt, rows: [pending], ready: false };
  const stillNoBid = shiftReport(
    { ...board, books: [blocked] },
    blocked,
    [pending],
    false,
    true,
    new Map(),
  )!;
  expect(stillNoBid.text).toContain("no-bid decision");
  expect(stillNoBid.text).toContain("outstanding requirements");
});
