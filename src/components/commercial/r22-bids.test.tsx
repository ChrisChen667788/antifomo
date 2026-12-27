import {
  render,
  act,
  screen,
  fireEvent,
  cleanup,
  waitFor,
} from "@testing-library/react";
import { afterEach, it, expect, vi } from "vitest";
import { commercialRequest, CommercialApiError } from "@/lib/api/commercial";
import type { TeamPanelProps } from "./r21-shared";
import type { Board, Book, Entry, Interpretation } from "./r22-bids-data";
import { BidsPanel } from "./r22-bids";

vi.mock("@/lib/api/commercial", async (original) => ({
  ...(await original<typeof import("@/lib/api/commercial")>()),
  commercialRequest: vi.fn(),
}));
const send = vi.mocked(commercialRequest);
const p: TeamPanelProps = {
  token: "local",
  userId: "a",
  persona: "sales",
  space: { space_id: "s", name: "Test", role: "owner" },
  lang: "en",
  opportunity: { id: "procurement" } as TeamPanelProps["opportunity"],
  onForbidden: vi.fn(),
  onExpired: vi.fn(),
};
const state: Board = {
  basis: "basis",
  revision: 5,
  roles: ["sales", "manager"],
  team: [
    { id: "a", name: "Anne" },
    { id: "b", name: "Bo" },
  ],
  closed: false,
  as_of: "2026-06-01T12:00:00Z",
  books: [],
  events: [],
  spans: [{ id: "signal", page: 9, text: "Provide a narrative." }],
};
const lot: Book = {
  id: "v1",
  lot: "6",
  title: "Schedule B",
  ready: false,
  counts: { unassigned: 2 },
  deadline: "2029-07-01T09:00:00Z",
  decision_live: false,
  rows: [
    {
      line: 1,
      number: 4,
      page: 8,
      hint: "required",
      text: "Supplier must train team",
      status: "unassigned",
    },
    {
      line: 2,
      number: 7,
      page: 9,
      hint: "required",
      text: "Must hand over",
      status: "unassigned",
    },
  ],
};
const active = { ...state, books: [lot] };
const change = (name: string, value: string) =>
  fireEvent.change(screen.getByLabelText(name), { target: { value } });
async function last() {
  await waitFor(() => expect(send).toHaveBeenCalledTimes(2));
  return JSON.parse(String(send.mock.calls[1][2]?.body));
}
afterEach(() => {
  cleanup();
  send.mockReset();
  vi.clearAllMocks();
});
it("2.253 only checks FTS on explicit request and respects the server retry window", async () => {
  const feed = { ocid: "bound", notice: "07", checked: state.as_of, lots: [] };
  send.mockResolvedValueOnce({ ...state, feed }).mockResolvedValueOnce({
    ...state,
    feed: { ...feed, block: "check_feed" },
    probe: {
      state: "limited",
      at: state.as_of,
      retry: "2026-06-01T13:00:00Z",
    },
  });
  render(<BidsPanel {...p} />);
  const button = await screen.findByText("Compare with Find a Tender");
  expect(send.mock.calls[0][0]).toBe(
    "/api/commercial/opportunities/procurement/bidroom",
  );
  expect(send).toHaveBeenCalledTimes(1);
  fireEvent.click(button);
  expect(await last()).toEqual({
    action: "probe",
    basis: "basis",
    expected_revision: 5,
    idempotency_key: expect.any(String),
  });
  expect(await screen.findByText(/Rate limit/)).toBeTruthy();
  expect(screen.getByText("Compare with Find a Tender")).toBeDisabled();
  expect(screen.queryByText("Build checklist")).toBeNull();
});
it("2.255 submits a pinned excerpt with its page and no file path", async () => {
  send.mockResolvedValueOnce(state).mockResolvedValueOnce(active);
  render(<BidsPanel {...p} />);
  await screen.findByText("Build checklist");
  change("Lot code", "6");
  change("Submission deadline (local)", "2029-07-02T12:00");
  change("Document and revision", "Rev 6");
  change("Evidence source", "signal");
  change("Notice, lot and amendment check", "Latest notice reviewed");
  expect(screen.getByLabelText("Source excerpt")).toHaveAttribute("readonly");
  fireEvent.click(screen.getByText("Build checklist"));
  expect(await last()).toEqual({
    action: "edition",
    lot: "6",
    title: "Rev 6",
    span: "signal",
    text: "Provide a narrative.",
    page: 9,
    deadline: new Date("2029-07-02T12:00").toISOString(),
    confirmation: "Latest notice reviewed",
    basis: "basis",
    expected_revision: 5,
    idempotency_key: expect.any(String),
  });
});
it("2.258 preserves the selected row across a scoped batch assignment", async () => {
  send
    .mockResolvedValueOnce(active)
    .mockResolvedValueOnce({ ...active, revision: 6 });
  render(<BidsPanel {...p} />);
  fireEvent.click(await screen.findByText("Must hand over"));
  change("Response owner", "b");
  change("Internal deadline (local)", "2028-06-01T13:10");
  fireEvent.click(screen.getByLabelText(/Assign all unassigned/));
  fireEvent.click(screen.getByRole("button", { name: "Assign" }));
  expect(await last()).toMatchObject({
    action: "assign",
    line: 2,
    owner: "b",
    category: "required",
    same_hint: true,
  });
  expect(await screen.findByText("Page 9 · Line 7")).toBeTruthy();
});
it("2.262 hides self-review and clears the excerpt on revoked access", async () => {
  const self = {
    ...lot.rows[0],
    status: "review",
    owner: { actor: "a" },
    response: {
      text: "Included",
      reference: "Ref7",
      valid_to: "2029-06-30T12:00:00Z",
      variance: false,
      quote: "Sensitive response",
    },
  };
  send
    .mockResolvedValueOnce({ ...state, books: [{ ...lot, rows: [self] }] })
    .mockRejectedValueOnce(
      new CommercialApiError(403, { code: "source_access_denied" }),
    );
  render(<BidsPanel {...p} lang="zh" />);
  expect(
    await screen.findByText("Sensitive response", { selector: "blockquote" }),
  ).toBeTruthy();
  expect(screen.queryByText("保存复核")).toBeNull();
  fireEvent.click(screen.getByText("刷新"));
  await waitFor(() => expect(p.onForbidden).toHaveBeenCalledWith("source"));
  expect(screen.queryByText("Sensitive response")).toBeNull();
});
it("2.264 presents an internal checksum for acknowledgment, not outbound submission", async () => {
  const live = {
    ...lot,
    checksum: "a".repeat(64),
    decision: { actor: "b", proceed: true, reason: "Complete" },
    decision_live: true,
    packet: { lines: [] },
  };
  send
    .mockResolvedValueOnce({ ...state, books: [live] })
    .mockResolvedValueOnce({
      ...state,
      books: [{ ...live, receipt: { actor: "a", at: state.as_of } }],
    });
  render(<BidsPanel {...p} />);
  fireEvent.click(await screen.findByText("Verify and acknowledge handoff"));
  expect(await last()).toMatchObject({
    action: "verify",
    checksum: live.checksum,
    edition: "v1",
  });
  expect(await screen.findByText(/Handoff verified/)).toBeTruthy();
});

it("moves through matching bid lines by keyboard and recovers from empty filters", async () => {
  send.mockResolvedValueOnce(active);
  render(<BidsPanel {...p} />);
  const first = await screen.findByRole("button", {
    name: /Supplier must train/,
  });
  const last = screen.getByRole("button", { name: /Must hand over/ });
  fireEvent.keyDown(first, { key: "ArrowDown" });
  expect(last).toHaveFocus();
  expect(first).toHaveAttribute("aria-current", "true");
  fireEvent.click(last);
  change("Search requirements", "9.7");
  expect(screen.getByText("Requirements · 1 / 2")).toBeVisible();
  fireEvent.click(screen.getByText("Mine"));
  expect(screen.getByText("No matching items.")).toBeVisible();
  fireEvent.click(screen.getByText("Clear filters"));
  expect(screen.getByText("Page 9 · Line 7")).toBeVisible();
  expect(screen.getByLabelText("Search requirements")).toHaveFocus();
  expect(send).toHaveBeenCalledTimes(1);
});

it("steps through the current result set, preserving the active draft when returning to the list", async () => {
  const confirm = vi.spyOn(window, "confirm").mockReturnValue(false);
  try {
    send.mockResolvedValueOnce(active);
    render(<BidsPanel {...p} />);
    fireEvent.click(
      await screen.findByRole("button", { name: /Supplier must train/ }),
    );
    expect(screen.getByText("Page 8 · Line 4")).toHaveFocus();
    fireEvent.click(screen.getByText("Next"));
    expect(screen.getByText("Page 9 · Line 7")).toHaveFocus();
    change("Response owner", "b");
    fireEvent.click(screen.getByText("Back to list"));
    expect(
      screen.getByRole("button", { name: /Must hand over/ }),
    ).toHaveFocus();
    change("Search requirements", "9.7");
    fireEvent.click(screen.getByRole("button", { name: /Must hand over/ }));
    expect(screen.getByLabelText("Response owner")).toHaveValue("b");
    expect(screen.getByText("Previous")).toBeDisabled();
    expect(confirm).not.toHaveBeenCalled();
    fireEvent.click(screen.getByText("Clear filters"));
    fireEvent.click(screen.getByText("Previous"));
    expect(confirm).toHaveBeenCalledTimes(1);
    expect(screen.getByLabelText("Response owner")).toHaveValue("b");
    expect(send).toHaveBeenCalledTimes(1);
  } finally {
    confirm.mockRestore();
  }
});

const scoring: Interpretation = {
  hard: false,
  scored: true,
  exception: false,
  ordinary: false,
  proofs: [],
  mode: "none",
  cues: ["不得分"],
  requires_dual: false,
  locked: false,
};
const scored: Entry = {
  ...lot.rows[0],
  text: "未提交不得分",
  hint: "scored",
  interpretation: scoring,
};
const reply = {
  text: "Service included",
  reference: "A3",
  quote: "A statement",
  valid_to: "2029-06-30T12:00:00Z",
  variance: false,
  proof_refs: { 截图: "P2", 合同: "P5" },
};
function showRows(
  rows: Entry[],
  patch: Partial<Book> = {},
  actor: Partial<TeamPanelProps> = {},
) {
  const current = { ...state, books: [{ ...lot, rows, ...patch }] };
  send.mockResolvedValue(current);
  render(<BidsPanel {...p} {...actor} />);
}
it("2.303 separates lost points from a locked prohibition at its original page and line", async () => {
  showRows(
    [
      scored,
      {
        ...lot.rows[1],
        text: "不得分包",
        interpretation: {
          ...scoring,
          hard: true,
          scored: false,
          cues: ["不得"],
          locked: true,
        },
      },
    ],
    {},
    { lang: "zh" },
  );
  expect(await screen.findByText("页 8 · 行 4")).toBeVisible();
  expect(screen.getByText("提示依据 · 不得分")).toBeVisible();
  expect(screen.getByText(/失分本身/)).toBeVisible();
  fireEvent.click(screen.getByText("下一条"));
  expect(screen.getByText("页 9 · 行 7")).toBeVisible();
  expect(screen.getByText("提示依据 · 不得")).toBeVisible();
  expect(screen.getByText(/硬性要求已锁定/)).toBeVisible();
  expect(screen.getByText(/禁止性条款/)).toBeVisible();
  expect(
    (screen.getByLabelText("判读") as HTMLSelectElement).options,
  ).toHaveLength(1);
  expect(screen.getByLabelText("判读")).toHaveValue("required");
  expect(send).toHaveBeenCalledTimes(1);
});
it.each(["required", "information"])(
  "2.303 requires an individual correction reason for %s and excludes exceptions from batch counts",
  async (category) => {
    showRows([
      scored,
      { ...scored, line: 2, number: 5 },
      {
        ...scored,
        line: 3,
        number: 6,
        interpretation: { ...scoring, exception: true },
      },
    ]);
    const batch = await screen.findByLabelText(/Assign all unassigned/);
    expect(batch).toHaveAccessibleName(/\(2\)/);
    fireEvent.click(batch);
    change("Classification", category);
    expect(screen.queryByLabelText(/Assign all unassigned/)).toBeNull();
    const reason = screen.getByLabelText(
      /Classification or exception rationale/,
    );
    expect(reason).toBeRequired();
    expect(reason).toHaveAttribute("maxlength", "500");
    change("Response owner", "b");
    change("Internal deadline (local)", "2028-06-01T13:10");
    fireEvent.change(reason, { target: { value: "  " } });
    fireEvent.click(screen.getByRole("button", { name: "Assign" }));
    expect(reason).toHaveFocus();
    expect(send).toHaveBeenCalledTimes(1);
    fireEvent.change(reason, { target: { value: " Scope amended " } });
    fireEvent.click(screen.getByRole("button", { name: "Assign" }));
    expect(await last()).toMatchObject({
      action: "assign",
      same_hint: false,
      category,
      correction_reason: "Scope amended",
    });
  },
);
it("2.303 asks for scope of an exception even if the suggested category is kept", async () => {
  showRows([
    {
      ...scored,
      interpretation: { ...scoring, exception: true, requires_dual: true },
    },
    { ...scored, line: 2 },
  ]);
  expect(
    await screen.findByLabelText(/Classification or exception rationale/),
  ).toBeRequired();
  expect(screen.queryByLabelText(/Assign all unassigned/)).toBeNull();
});
async function fillResponse(mode: Interpretation["mode"], variance = "no") {
  showRows([
    {
      ...scored,
      status: "respond",
      owner: { actor: "a" },
      category: "scored",
      interpretation: {
        ...scoring,
        mode,
        proofs: mode === "none" ? ["合同"] : ["截图", "合同"],
      },
    },
  ]);
  await screen.findByLabelText("Proposed response");
  change("Proposed response", "Provide proof");
  change("Proof reference and page", "A 1");
  change("Proof excerpt for independent checking", "Evidence excerpt");
  change("Proof valid until (local)", "2028-06-01T13:10");
  change("Variance", variance);
  return screen.getByText("Request review");
}
it("2.303 requires every reference for an all-of group and catches normalised duplicates", async () => {
  const save = await fillResponse("all");
  expect(screen.getByLabelText("Screenshot")).toHaveAttribute(
    "maxlength",
    "240",
  );
  change("Screenshot", " P1 ");
  fireEvent.click(save);
  expect(screen.getByLabelText("Contract")).toHaveFocus();
  expect(screen.getByRole("alert")).toHaveTextContent("each document");
  change("Contract", "ｐ １");
  fireEvent.click(save);
  expect(screen.getByRole("alert")).toHaveTextContent("Duplicate reference");
  expect(send).toHaveBeenCalledTimes(1);
  change("Contract", "A".repeat(241));
  fireEvent.click(save);
  expect(screen.getByRole("alert")).toHaveTextContent("240");
  change("Contract", "P2");
  fireEvent.click(save);
  expect(await last()).toMatchObject({
    action: "reply",
    proof_refs: { 截图: "P1", 合同: "P2" },
    variance: false,
  });
});
it("2.303 accepts a single alternative, retaining the original key for a translated label", async () => {
  const save = await fillResponse("any");
  fireEvent.click(save);
  expect(screen.getByRole("alert")).toHaveTextContent("at least one");
  change("Contract", "Appendix 3");
  fireEvent.click(save);
  expect((await last()).proof_refs).toEqual({ 合同: "Appendix 3" });
});
it("2.303 allows a declared variance with incomplete proof, without inventing a reference", async () => {
  fireEvent.click(await fillResponse("all", "yes"));
  expect(await last()).toMatchObject({ variance: true, proof_refs: {} });
});
it("2.303 uses only the legacy reference for a single material", async () => {
  const save = await fillResponse("none");
  expect(screen.queryByLabelText("Contract")).toBeNull();
  fireEvent.click(save);
  expect(await last()).not.toHaveProperty("proof_refs");
});
const sensitive: Entry = {
  ...scored,
  status: "second_review",
  owner: { actor: "b" },
  response: reply,
  category: "scored",
  interpretation: {
    ...scoring,
    proofs: ["截图", "合同"],
    mode: "all",
    requires_dual: true,
  },
  review: { actor: "c", reason: "Checked", allow: true },
  exception: { actor: "d", reason: "Resolved", allow: true },
};
it.each(["b", "c", "d"])(
  "2.303 excludes actor %s from second review",
  async (userId) => {
    showRows([sensitive], {}, { userId });
    await screen.findByText(/A different presales/);
    expect(screen.queryByText("Record second review")).toBeNull();
  },
);
it("2.303 submits only a separate second decision to the per-line endpoint", async () => {
  showRows([sensitive]);
  await screen.findByText("Record second review");
  expect(screen.getByText("P2")).toBeVisible();
  expect(screen.getByText("P5")).toBeVisible();
  change("Second review", "accept");
  change("Reason for review", "Checked scope independently");
  fireEvent.click(screen.getByText("Record second review"));
  expect(await last()).toMatchObject({
    action: "second_review",
    allow: true,
    reason: "Checked scope independently",
    edition: "v1",
    line: 1,
  });
});
it("2.303 keeps first review independent from the second reviewer", async () => {
  showRows([{ ...sensitive, status: "review", review: undefined }]);
  await screen.findByText("Record review");
  expect(screen.queryByText("Record second review")).toBeNull();
  change("Independent review", "return");
  change("Reason for review", "More evidence");
  fireEvent.click(screen.getByText("Record review"));
  expect(await last()).toMatchObject({
    action: "review",
    allow: false,
    reason: "More evidence",
  });
});
it("2.303 restricts the second reviewer to presales or manager, excluding sales-only users", async () => {
  send.mockResolvedValue({
    ...state,
    roles: ["sales"],
    books: [{ ...lot, rows: [sensitive] }],
  });
  render(<BidsPanel {...p} />);
  await screen.findByText(/A different presales/);
  expect(screen.queryByText("Record second review")).toBeNull();
});
it.each([true, false])(
  "2.303 renders the exact cumulative trigger and independently blocks only proceeding when exceeded (%s)",
  async (inclusive) => {
    showRows([scored], {
      ready: true,
      limits: [{ line: 1, limit: 2, inclusive, count: 2, exceeded: inclusive }],
    });
    const yes = await screen.findByRole("option", { name: "Recommend bid" });
    expect(screen.getByText(/Page 8, line 4/)).toHaveTextContent(
      inclusive ? "Trigger ≥ 2" : "Trigger > 2",
    );
    if (inclusive) {
      expect(yes).toBeDisabled();
      change("Manager decision", "yes");
      change("Decision basis", "No submission");
      fireEvent.click(screen.getByText("Record decision"));
      expect(send).toHaveBeenCalledTimes(1);
    } else expect(yes).toBeEnabled();
    change("Manager decision", inclusive ? "no" : "yes");
    change("Decision basis", "Check completed");
    fireEvent.click(screen.getByText("Record decision"));
    expect(await last()).toMatchObject({
      action: "decide",
      proceed: !inclusive,
    });
  },
);

it("2.303 shows the second reviewer and item-level references in the live handoff", async () => {
  showRows(
    [
      {
        ...sensitive,
        status: "accepted",
        second_review: { actor: "a", reason: "Second sign-off", allow: true },
      },
    ],
    {
      decision_live: true,
      decision: { actor: "b", proceed: true, reason: "Complete" },
      ready: true,
      packet: {
        lines: [
          {
            line: 1,
            owner: "b",
            reviewer: "c",
            second_reviewer: "a",
            reference: "A3",
            proof_refs: reply.proof_refs,
            valid_to: reply.valid_to,
            variance: false,
          },
        ],
      },
    },
  );
  const line = await screen.findByRole("listitem");
  expect(line).toHaveTextContent("Bo → Access changed → Anne");
  expect(line).toHaveTextContent("ScreenshotP2");
  expect(line).toHaveTextContent("ContractP5");
  expect(send).toHaveBeenCalledTimes(1);
});

const report = {
  basis: state.basis,
  revision: state.revision,
  rows: [{ text: "Provide a manual", page: 2, location: "a.pdf · 第 2 页" }],
  coverage: {
    mode: "originals" as const,
    files: [
      {
        filename: "a.pdf",
        format: "pdf",
        digest: "f".repeat(64),
        version: "bid-original/1",
        rows: 1,
        complete: true,
        warnings: [],
      },
      {
        filename: "b.docx",
        format: "docx",
        digest: "b".repeat(64),
        version: "bid-original/1",
        rows: 0,
        complete: false,
        warnings: ["图片待人工核对"],
      },
    ],
    warnings: ["Low confidence"],
    can_import: true,
    row_count: 1,
    expected_files: ["a.pdf", "b.docx", "c.xlsx"],
    missing: ["c.xlsx"],
    complete: false,
    checksum: "a".repeat(64),
  },
};
const originals = [new File(["A"], "a.pdf"), new File(["B"], "b.docx")];
async function selectOriginals(files = originals) {
  render(<BidsPanel {...p} />);
  fireEvent.click(await screen.findByLabelText("Original files"));
  change("Required filenames · one per line", "a.pdf\nb.docx\nc.xlsx");
  fireEvent.change(screen.getByLabelText(/Choose originals/), {
    target: { files },
  });
  return screen.getByText("Preview originals");
}
function lotInfo() {
  change("Lot code", "6");
  change("Submission deadline (local)", "2029-07-02T12:00");
  change("Document and revision", "Schedule B");
  change("Notice, lot and amendment check", "Checked notice");
}
it("2.304 sends only originals, required filenames and the preview checksum, and blocks positive decisions when incomplete", async () => {
  send
    .mockResolvedValueOnce(state)
    .mockResolvedValueOnce(report)
    .mockResolvedValueOnce({
      ...state,
      books: [
        {
          ...lot,
          ready: true,
          coverage: report.coverage,
          rows: [{ ...scored, ...report.rows[0] }],
        },
      ],
    });
  const preview = await selectOriginals();
  lotInfo();
  const save = screen.getByText("Build checklist");
  expect(save).toBeDisabled();
  fireEvent.click(preview);
  expect(await screen.findByText("Missing files · c.xlsx")).toBeVisible();
  expect(screen.getByText("图片待人工核对")).toBeVisible();
  expect(screen.getByText("a.pdf · 第 2 页")).toBeVisible();
  const search = screen.getByRole("searchbox", {
    name: "Find text, sheet or page",
  });
  fireEvent.change(search, { target: { value: "missing-file" } });
  expect(screen.queryByText("Provide a manual")).toBeNull();
  fireEvent.click(screen.getByText("Clear search"));
  fireEvent.change(search, { target: { value: "MANUal   a.pdf" } });
  expect(screen.getByText("Provide a manual")).toBeVisible();
  fireEvent.keyDown(search, { key: "Enter" });
  expect(screen.getByRole("list", { name: "Extracted items" })).toHaveFocus();
  expect(send).toHaveBeenCalledTimes(2);
  const body = {
    basis: state.basis,
    expected_revision: state.revision,
    documents: [
      { filename: "a.pdf", content: "QQ==" },
      { filename: "b.docx", content: "Qg==" },
    ],
    expected_files: report.coverage.expected_files,
  };
  expect(send.mock.calls[1][0]).toBe(
    "/api/commercial/opportunities/procurement/bidroom/documents/preview",
  );
  expect(send.mock.calls[1][2]).toMatchObject({
    method: "POST",
    cache: "no-store",
  });
  expect(await last()).toEqual(body);
  expect(save).toBeEnabled();
  fireEvent.click(save);
  await waitFor(() => expect(send).toHaveBeenCalledTimes(3));
  const cmd = JSON.parse(String(send.mock.calls[2][2]?.body));
  expect(cmd).toMatchObject({
    ...body,
    lot: "6",
    action: "edition",
    preview_checksum: report.coverage.checksum,
  });
  for (const key of ["page", "span", "text", "rows", "coverage"])
    expect(cmd).not.toHaveProperty(key);
  expect(
    await screen.findByRole("option", { name: "Recommend bid" }),
  ).toBeDisabled();
  expect(screen.getByText("a.pdf · 第 2 页", { selector: "p" })).toBeVisible();
  expect(screen.queryByRole("radio", { name: "Original files" })).toBeNull();
});
it("2.304 ignores late previews after changes and invalidates approval if the manifest changes", async () => {
  let resolve!: (reply: typeof report) => void;
  send
    .mockResolvedValueOnce(state)
    .mockImplementationOnce(
      () =>
        new Promise((r) => {
          resolve = r;
        }),
    )
    .mockResolvedValueOnce(report);
  const preview = await selectOriginals();
  fireEvent.click(preview);
  await last();
  fireEvent.click(screen.getByText("Clear files"));
  expect(send.mock.calls[1][2]?.signal?.aborted).toBe(true);
  await act(async () => resolve(report));
  expect(screen.queryByText("Provide a manual")).toBeNull();
  fireEvent.change(screen.getByLabelText(/Choose originals/), {
    target: { files: originals },
  });
  fireEvent.click(preview);
  await screen.findByText("Provide a manual");
  change("Required filenames · one per line", "a.pdf");
  expect(screen.queryByText("Provide a manual")).toBeNull();
  expect(screen.getByText("Build checklist")).toBeDisabled();
  expect(send).toHaveBeenCalledTimes(3);
});
it("2.304 never submits an unreadable preview and clears the files when switching to excerpts", async () => {
  send.mockResolvedValueOnce(state).mockResolvedValueOnce({
    ...report,
    rows: [],
    coverage: { ...report.coverage, row_count: 0, can_import: false },
  });
  fireEvent.click(await selectOriginals());
  await screen.findByText(/Capture requires/);
  expect(screen.getByText("Build checklist")).toBeDisabled();
  fireEvent.click(screen.getByLabelText("Excerpt or TXT"));
  expect(screen.getByLabelText("Source excerpt")).toBeVisible();
  expect(screen.queryByText(/a.pdf/)).toBeNull();
  fireEvent.click(screen.getByLabelText("Original files"));
  expect(screen.getByText("Preview originals")).toBeDisabled();
  expect(screen.getByLabelText(/Required filenames/)).toHaveValue("");
});
it.each([
  ["rejected.txt", 1, "Choose PDF"],
  ["too-big.pdf", 5 * 1024 * 1024 + 1, "5 MiB"],
  ["../secret.docx", 1, "Check the manifest"],
] as const)(
  "2.304 rejects files outside local boundaries (%s)",
  async (name, size, message) => {
    send.mockResolvedValueOnce(state);
    const file = new File([new Uint8Array(size)], name);
    fireEvent.click(await selectOriginals([file]));
    expect(screen.getByRole("alert")).toHaveTextContent(message);
    expect(send).toHaveBeenCalledTimes(1);
  },
);
it("2.304 discards private input after a denied preview", async () => {
  send
    .mockResolvedValueOnce(state)
    .mockRejectedValueOnce(
      new CommercialApiError(403, { code: "source_access_denied" }),
    );
  fireEvent.click(await selectOriginals());
  await waitFor(() => expect(p.onForbidden).toHaveBeenCalledWith("source"));
  expect(screen.queryByText(/a.pdf/)).toBeNull();
  expect(screen.queryByLabelText(/Choose originals/)).toBeNull();
});
it("2.304 keeps excerpt-only decision compatibility while explicitly labelling its scope", async () => {
  showRows([scored], {
    ready: true,
    coverage: { ...report.coverage, mode: "excerpt", files: [] },
  });
  expect(await screen.findByText("Excerpt only")).toBeVisible();
  expect(screen.getByRole("option", { name: "Recommend bid" })).toBeEnabled();
});

it("opens a filtered bid from search and clears the filter without writing", async () => {
  send.mockResolvedValueOnce(active);
  render(<BidsPanel {...p} />);
  const find = await screen.findByLabelText("Search requirements");
  fireEvent.change(find, { target: { value: "9.7" } });
  fireEvent.keyDown(find, { key: "Enter", isComposing: true });
  expect(screen.getByText("Page 9 · Line 7")).not.toHaveFocus();
  fireEvent.keyDown(find, { key: "Enter" });
  expect(screen.getByText("Page 9 · Line 7")).toHaveFocus();
  fireEvent.keyDown(find, { key: "Escape" });
  expect(find).toHaveFocus();
  expect(find).toHaveValue("");
  expect(
    screen.getByRole("button", { name: /Must hand over/ }),
  ).toHaveAttribute("aria-current", "true");
  expect(send).toHaveBeenCalledTimes(1);
});

it("limits the preview to one file at a time and restores the finder after an empty filter", async () => {
  send.mockResolvedValueOnce(state).mockResolvedValueOnce(report);
  fireEvent.click(await selectOriginals());
  const selector = await screen.findByRole("combobox", {
    name: "Filter preview by file",
  });
  fireEvent.change(selector, { target: { value: "b.docx" } });
  expect(screen.queryByText("Provide a manual")).toBeNull();
  fireEvent.click(screen.getByText("Clear search"));
  expect(selector).toHaveValue("");
  expect(screen.getByLabelText("Find text, sheet or page")).toHaveFocus();
  expect(screen.getByText("Provide a manual")).toBeVisible();
  expect(send).toHaveBeenCalledTimes(2);
});

it("does not create a second operation when a failed save is retried after preview filtering", async () => {
  send
    .mockResolvedValueOnce(state)
    .mockResolvedValueOnce(report)
    .mockRejectedValueOnce(new Error("connection interrupted"))
    .mockResolvedValueOnce(active);
  const preview = await selectOriginals();
  lotInfo();
  fireEvent.click(preview);
  const chooser = await screen.findByLabelText("Filter preview by file");
  const save = screen.getByText("Build checklist");
  fireEvent.click(save);
  await waitFor(() => expect(send).toHaveBeenCalledTimes(3));
  await waitFor(() => expect(save).toBeEnabled());
  fireEvent.change(chooser, { target: { value: "a.pdf" } });
  change("Find text, sheet or page", "manual");
  fireEvent.click(save);
  await waitFor(() => expect(send).toHaveBeenCalledTimes(4));
  const original = JSON.parse(String(send.mock.calls[2][2]?.body));
  expect(original.idempotency_key).toBeTruthy();
  expect(JSON.parse(String(send.mock.calls[3][2]?.body))).toEqual(original);
});

const longLot: Book = {
  ...lot,
  id: "long",
  sha256: "1".repeat(64),
  coverage: {
    ...report.coverage,
    complete: true,
    missing: [],
    warnings: [],
    expected_files: ["a.pdf", "b.docx"],
    files: report.coverage.files.map((f) => ({
      ...f,
      rows: 40,
      complete: true,
      warnings: [],
    })),
    row_count: 80,
  },
  counts: { accepted: 40, unassigned: 40 },
  rows: Array.from({ length: 80 }, (_, index) => ({
    ...lot.rows[0],
    line: index + 1,
    page: Math.floor(index / 4) + 1,
    number: (index % 4) + 1,
    text: "Training for agency " + (index + 1),
    status: index % 2 ? "unassigned" : "accepted",
    location:
      (index < 40 ? "a.pdf" : "b.docx") +
      " · Page " +
      (Math.floor(index / 4) + 1),
  })),
};
const longState = {
  ...state,
  books: [longLot, { ...lot, id: "short", lot: "7" }],
};
const jump = "Jump to requirement";
const byFile = "Filter requirements by file";
const byStatus = "Filter requirements by status";
it("locates the exact item in an 80-line two-file lot and restores row focus without a write", async () => {
  send.mockResolvedValueOnce(longState);
  render(<BidsPanel {...p} />);
  await screen.findByLabelText(jump);
  change(byFile, "b.docx");
  change(byStatus, "unassigned");
  expect(screen.getByText("Requirements · 20 / 80")).toBeVisible();
  change(jump, "80");
  const title = screen.getByRole("heading", { name: "Item 80" });
  expect(title).toHaveFocus();
  expect(screen.getByRole("button", { name: "Next" })).toBeDisabled();
  fireEvent.keyDown(title, { key: "Escape", isComposing: true });
  expect(title).toHaveFocus();
  const row = document.querySelector<HTMLElement>(
    '[aria-label="Lot requirements"] [aria-current]',
  )!;
  row.scrollIntoView = vi.fn();
  fireEvent.keyDown(title, { key: "Escape" });
  expect(row).toHaveFocus();
  expect(row.scrollIntoView).toHaveBeenCalledWith(
    expect.objectContaining({ behavior: "instant", block: "nearest" }),
  );
  expect(row).toHaveTextContent("Training for agency 80");
  fireEvent.keyDown(row, { key: "Escape" });
  expect(screen.getByLabelText("Search requirements")).toHaveFocus();
  change("Search requirements", "Ｂ．ｄｏｃｘ   training ＃８０");
  expect(screen.getByText("Requirements · 1 / 80")).toBeVisible();
  change("Search requirements", "#8");
  expect(screen.getByLabelText(jump)).toBeDisabled();
  fireEvent.click(screen.getByText("Clear filters"));
  expect(screen.getByText("Requirements · 80 / 80")).toBeVisible();
  expect(screen.getByRole("heading", { name: "Item 80" })).toBeVisible();
  expect(send).toHaveBeenCalledTimes(1);
});

it("preserves the selected file, status and line by lot, then forgets them on a revision or a page hide", async () => {
  const changed = { ...state, books: [{ ...longLot, sha256: "2".repeat(64) }] };
  send.mockResolvedValueOnce(longState).mockResolvedValue(changed);
  render(<BidsPanel {...p} />);
  await screen.findByLabelText(byFile);
  change(byFile, "b.docx");
  change(byStatus, "unassigned");
  change(jump, "76");
  change("Lot", "short");
  expect(screen.queryByLabelText(jump)).toBeNull();
  expect(screen.getByLabelText("Search requirements")).toHaveValue("");
  change("Lot", "long");
  expect(screen.getByLabelText(byFile)).toHaveValue("b.docx");
  expect(screen.getByLabelText(byStatus)).toHaveValue("unassigned");
  expect(screen.getByRole("heading", { name: "Item 76" })).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Refresh" }));
  await waitFor(() => expect(screen.getByLabelText(byFile)).toHaveValue(""));
  expect(screen.getByLabelText(byStatus)).toHaveValue("");
  change("Search requirements", "agency #80");
  const hidden = vi.spyOn(document, "hidden", "get");
  try {
    hidden.mockReturnValue(true);
    fireEvent(document, new Event("visibilitychange"));
    expect(screen.queryByLabelText("Search requirements")).toBeNull();
    hidden.mockReturnValue(false);
    fireEvent(document, new Event("visibilitychange"));
    expect(await screen.findByLabelText("Search requirements")).toHaveValue("");
    expect(screen.getByRole("heading", { name: "Item 1" })).toBeVisible();
  } finally {
    hidden.mockRestore();
  }
});

it("rejects a filter or jump that would discard an active answer until confirmed", async () => {
  send.mockResolvedValueOnce(longState);
  const ask = vi.spyOn(window, "confirm").mockReturnValue(false);
  try {
    render(<BidsPanel {...p} />);
    await screen.findByLabelText(jump);
    change(jump, "78");
    change("Response owner", "a");
    change(byFile, "b.docx");
    change(byStatus, "unassigned");
    expect(ask).not.toHaveBeenCalled();
    change(byFile, "a.pdf");
    change(jump, "80");
    change("Lot", "short");
    expect(ask).toHaveBeenCalledTimes(3);
    expect(screen.getByLabelText(byFile)).toHaveValue("b.docx");
    expect(screen.getByLabelText("Response owner")).toHaveValue("a");
    ask.mockReturnValue(true);
    change(jump, "80");
    expect(screen.getByLabelText("Response owner")).toHaveValue("");
    expect(send).toHaveBeenCalledTimes(1);
  } finally {
    ask.mockRestore();
  }
});

it("avoids contradictory status and Open filters and clears navigation after access changes", async () => {
  send
    .mockResolvedValueOnce(longState)
    .mockRejectedValueOnce(
      new CommercialApiError(403, { code: "source_access_denied" }),
    );
  render(<BidsPanel {...p} />);
  await screen.findByLabelText(jump);
  fireEvent.click(screen.getByRole("button", { name: "Open" }));
  change(byStatus, "accepted");
  expect(screen.getByRole("button", { name: "Open" })).toHaveAttribute(
    "aria-pressed",
    "false",
  );
  expect(screen.getByText("Requirements · 40 / 80")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Open" }));
  expect(screen.getByLabelText(byStatus)).toHaveValue("");
  change(jump, "60");
  fireEvent.click(screen.getByRole("button", { name: "Refresh" }));
  await screen.findByRole("alert");
  expect(screen.queryByLabelText(byFile)).toBeNull();
  expect(screen.queryByText("Training for agency 60")).toBeNull();
  expect(p.onForbidden).toHaveBeenCalledWith("source");
});

it("keeps one Tab stop for 80 requirements, jumps by ten and steps through filtered headings", async () => {
  send.mockResolvedValueOnce(longState);
  render(<BidsPanel {...p} />);
  await screen.findByLabelText(jump);
  change(byFile, "b.docx");
  change(byStatus, "unassigned");
  const list = screen.getByRole("group", { name: "Lot requirements" });
  const rows = list.querySelectorAll("button");
  expect(rows).toHaveLength(20);
  expect(Array.from(rows).filter((b) => b.tabIndex === 0)).toEqual([rows[0]]);
  fireEvent.keyDown(rows[0], { key: "PageDown" });
  expect(rows[10]).toHaveFocus();
  fireEvent.keyDown(rows[10], { key: "PageDown" });
  expect(rows[19]).toHaveFocus();
  fireEvent.keyDown(rows[19], { key: "PageUp" });
  expect(rows[9]).toHaveFocus();
  fireEvent.keyDown(rows[9], { key: "ArrowRight" });
  const title = screen.getByRole("heading", { name: "Item 60" });
  expect(title).toHaveFocus();
  fireEvent.keyDown(title, { key: "ArrowLeft", isComposing: true });
  fireEvent.keyDown(title, { key: "ArrowRight", shiftKey: true });
  fireEvent.keyDown(title, { key: "ArrowRight", repeat: true });
  expect(title).toHaveFocus();
  fireEvent.keyDown(title, { key: "ArrowLeft" });
  const previous = screen.getByRole("heading", { name: "Item 58" });
  expect(previous).toHaveFocus();
  fireEvent.keyDown(previous, { key: "Escape" });
  expect(rows[8]).toHaveFocus();
  expect(rows[8].tabIndex).toBe(0);
  expect(send).toHaveBeenCalledTimes(1);
});

it("guards edits when the heading shortcut changes requirements and leaves form arrows alone", async () => {
  const confirm = vi.spyOn(window, "confirm").mockReturnValue(false);
  try {
    send.mockResolvedValueOnce(active);
    render(<BidsPanel {...p} />);
    const row = await screen.findByRole("button", {
      name: /Supplier must train/,
    });
    fireEvent.click(row);
    change("Response owner", "b");
    const owner = screen.getByLabelText("Response owner");
    fireEvent.keyDown(owner, { key: "ArrowRight" });
    expect(confirm).not.toHaveBeenCalled();
    const title = screen.getByText("Page 8 · Line 4");
    fireEvent.keyDown(title, { key: "ArrowRight" });
    expect(confirm).toHaveBeenCalledOnce();
    expect(owner).toHaveValue("b");
    expect(send).toHaveBeenCalledTimes(1);
  } finally {
    confirm.mockRestore();
  }
});

it("opens the source breakdown without overriding an unsaved review or the active filter", async () => {
  send.mockResolvedValueOnce(longState);
  const ask = vi.spyOn(window, "confirm").mockReturnValue(false);
  try {
    render(<BidsPanel {...p} />);
    await screen.findByLabelText(jump);
    change(jump, "78");
    change("Response owner", "a");
    change(byStatus, "unassigned");
    fireEvent.click(screen.getByRole("button", { name: /Source breakdown/ }));
    const file = screen.getByRole("button", {
      name: /a.pdf.*Items 40.*Reviewed 20/,
    });
    fireEvent.click(file);
    expect(ask).toHaveBeenCalledTimes(1);
    expect(screen.getByLabelText("Response owner")).toHaveValue("a");
    expect(file).toHaveAttribute("aria-pressed", "false");
    ask.mockReturnValue(true);
    fireEvent.click(file);
    expect(screen.getByLabelText(byFile)).toHaveValue("a.pdf");
    expect(screen.getByLabelText(byStatus)).toHaveValue("unassigned");
    expect(send).toHaveBeenCalledTimes(1);
  } finally {
    ask.mockRestore();
  }
});

const queue = "Lot review queue";
it("separates visible and lot progress, visits hidden work and restores the selected source and filters", async () => {
  send.mockResolvedValue(longState);
  render(<BidsPanel {...p} />);
  await screen.findByLabelText(byFile);
  change(byFile, "b.docx");
  change(queue, "openHard");
  expect(screen.getByText(/Open in view/)).toHaveTextContent(
    "Open in view 20 · Open in lot 40",
  );
  fireEvent.click(screen.getByText("First open #42"));
  expect(screen.getByRole("heading", { name: "Item 42" })).toHaveFocus();
  fireEvent.click(screen.getByText("Next open #44"));
  expect(screen.getByRole("heading", { name: "Item 44" })).toHaveFocus();
  fireEvent.click(screen.getByText("Open outside filters · 20"));
  expect(screen.getByRole("heading", { name: "Item 2" })).toHaveFocus();
  expect(screen.getByLabelText(byFile)).toHaveValue("");
  fireEvent.click(screen.getByText("Restore previous view"));
  expect(screen.getByLabelText(queue)).toHaveValue("openHard");
  expect(screen.getByLabelText(byFile)).toHaveValue("b.docx");
  expect(screen.getByRole("heading", { name: "Item 44" })).toHaveFocus();
  fireEvent.keyDown(screen.getByRole("heading", { name: "Item 44" }), {
    key: "End",
  });
  expect(screen.getByRole("heading", { name: "Item 80" })).toHaveFocus();
  fireEvent.keyDown(screen.getByRole("heading", { name: "Item 80" }), {
    key: "Home",
  });
  expect(screen.getByRole("heading", { name: "Item 42" })).toHaveFocus();
  expect(send).toHaveBeenCalledTimes(1);
});
it("applies the draft guard to source context, hidden work and restoration", async () => {
  send.mockResolvedValue(longState);
  const ask = vi.spyOn(window, "confirm").mockReturnValue(false);
  try {
    render(<BidsPanel {...p} />);
    await screen.findByLabelText(byFile);
    change("Search requirements", "#40");
    fireEvent.click(screen.getByText("Show source context"));
    expect(screen.queryByText("Following item #41")).toBeNull();
    change("Response owner", "a");
    fireEvent.click(screen.getByText("Prior item #39"));
    fireEvent.click(screen.getByText("Open outside filters · 39"));
    expect(ask).toHaveBeenCalledTimes(2);
    expect(screen.getByLabelText("Response owner")).toHaveValue("a");
    ask.mockReturnValue(true);
    fireEvent.click(screen.getByText("Prior item #39"));
    expect(screen.getByRole("heading", { name: "Item 39" })).toHaveFocus();
    fireEvent.click(screen.getByText("Next"));
    change("Response owner", "b");
    ask.mockReturnValue(false);
    // The same row remains selected. Restoring its filter does not discard the edit.
    fireEvent.click(screen.getByText("Restore previous view"));
    expect(screen.getByLabelText("Response owner")).toHaveValue("b");
    expect(screen.getByLabelText("Search requirements")).toHaveValue("#40");
    expect(send).toHaveBeenCalledTimes(1);
  } finally {
    ask.mockRestore();
  }
});
it("offers a position after same-scope checks without keeping a search or an answer, then drops it on role change", async () => {
  send
    .mockResolvedValueOnce(longState)
    .mockResolvedValueOnce(longState)
    .mockResolvedValue({ ...longState, roles: ["sales"] });
  render(<BidsPanel {...p} />);
  await screen.findByLabelText(byFile);
  change("Search requirements", "#66");
  change("Response owner", "b");
  const hidden = vi.spyOn(document, "hidden", "get");
  const cycle = async () => {
    hidden.mockReturnValue(true);
    fireEvent(document, new Event("visibilitychange"));
    expect(screen.queryByLabelText(queue)).toBeNull();
    hidden.mockReturnValue(false);
    fireEvent(document, new Event("visibilitychange"));
    expect(await screen.findByLabelText("Search requirements")).toHaveValue("");
  };
  try {
    await cycle();
    fireEvent.click(screen.getByText("Resume item #66"));
    expect(screen.getByRole("heading", { name: "Item 66" })).toHaveFocus();
    expect(screen.getByLabelText("Response owner")).toHaveValue("");
    await cycle();
    expect(screen.queryByText(/Resume item/)).toBeNull();
    expect(screen.getByRole("heading", { name: "Item 1" })).toBeVisible();
    expect(send).toHaveBeenCalledTimes(3);
  } finally {
    hidden.mockRestore();
  }
});
it("matches proof references, separates response ownership from independent review and surfaces expiry", async () => {
  showRows([
    sensitive,
    { ...lot.rows[1], owner: { actor: "a" }, status: "respond" },
  ]);
  await screen.findByLabelText(queue);
  fireEvent.click(screen.getByText("Mine"));
  change(queue, "review");
  expect(screen.getByRole("button", { name: "Mine" })).toHaveAttribute(
    "aria-pressed",
    "false",
  );
  expect(screen.getByText("Record second review")).toBeVisible();
  expect(screen.getByText(/Proof expires by closing/)).toBeVisible();
  change("Search requirements", "Ａ３ P５");
  expect(screen.getByText("Record second review")).toBeVisible();
  change(queue, "expires");
  expect(screen.getByText("Record second review")).toBeVisible();
  change(queue, "missing");
  expect(screen.queryByText("Record second review")).toBeNull();
  fireEvent.click(screen.getByText(/Open outside filters/));
  fireEvent.click(screen.getByText("Restore previous view"));
  expect(screen.getByLabelText("Search requirements")).toHaveFocus();
  expect(screen.getByLabelText(queue)).toHaveValue("missing");
  expect(send).toHaveBeenCalledTimes(1);
});
it("preflights manifest differences before upload and requires a fresh confirmation after new files", async () => {
  const old = {
    ...longLot,
    rows: [
      {
        ...sensitive,
        text: "Supply a manual",
        location: report.rows[0].location,
      },
    ],
  };
  const updated = {
    ...report,
    rows: [
      ...report.rows,
      { text: "Additional annex", location: "a.pdf · Page 3", page: 3 },
    ],
  };
  send
    .mockResolvedValueOnce({ ...state, books: [old] })
    .mockResolvedValue(updated);
  render(<BidsPanel {...p} />);
  fireEvent.click(
    await screen.findByRole("button", { name: "New or replacement edition" }),
  );
  fireEvent.click(screen.getByLabelText("Original files"));
  lotInfo();
  change("Required filenames · one per line", "a.pdf\nA.PDF\nc.xlsx");
  fireEvent.change(screen.getByLabelText(/Choose originals/), {
    target: { files: originals },
  });
  expect(screen.getByText("Not selected · c.xlsx")).toBeVisible();
  expect(screen.getByText("Not on manifest · b.docx")).toBeVisible();
  expect(screen.getByText("Duplicate manifest names")).toBeVisible();
  expect(send).toHaveBeenCalledTimes(1);
  change("Required filenames · one per line", "a.pdf\nb.docx\nc.xlsx");
  const checkbox = /Replace this edition and remove/;
  expect(screen.getByLabelText(checkbox)).toBeDisabled();
  fireEvent.click(screen.getByText("Preview originals"));
  expect(await screen.findByText("Edited at source · 1 / 2")).toBeVisible();
  expect(screen.getByText(/All lot progress resets/)).toHaveTextContent(
    "Responses 1 · Items with review 1",
  );
  expect(screen.getByText(/Incomplete coverage/)).toBeVisible();
  fireEvent.click(screen.getByLabelText(checkbox));
  fireEvent.click(screen.getByText("Next difference"));
  expect(screen.getByText("New or unmatched · 2 / 2")).toBeVisible();
  change("Difference type", "edited");
  expect(screen.getByText("Edited at source · 1 / 1")).toBeVisible();
  expect(screen.getByLabelText(checkbox)).toBeChecked();
  change("Required filenames · one per line", "a.pdf\nb.docx");
  expect(screen.getByLabelText(checkbox)).not.toBeChecked();
  expect(screen.getByLabelText(checkbox)).toBeDisabled();
  expect(screen.queryByLabelText("Difference type")).toBeNull();
  expect(send).toHaveBeenCalledTimes(2);
});

it("checks shared main references across originals, retaining the referenced item as a return point", async () => {
  const rows = longLot.rows.map((r, i) =>
    i === 0 || i === 40
      ? {
          ...r,
          response: {
            ...reply,
            proof_refs: undefined,
            reference: i ? "A 5" : "Ａ５",
            quote: i ? "No transfer" : "Transfer",
            variance: i > 0,
            valid_to: i ? "2030-02-02T00:00:00Z" : reply.valid_to,
          },
        }
      : r,
  );
  send.mockResolvedValue({ ...state, books: [{ ...longLot, rows }] });
  render(<BidsPanel {...p} />);
  await screen.findByLabelText(queue);
  change(queue, "differing");
  expect(screen.getByText("Requirements · 2 / 80")).toBeVisible();
  change("Search requirements", 'ref:"A 5" quote:"No transfer" #40-43 p:11');
  expect(screen.getByText("Requirements · 1 / 80")).toBeVisible();
  fireEvent.click(screen.getByText("Check shared references · 1"));
  expect(screen.getByText(/Same main reference/)).toHaveTextContent(
    "Expiry differs · Quote differs · Variance differs",
  );
  fireEvent.click(screen.getByText("Inspect related item #1"));
  expect(screen.getByRole("heading", { name: "Item 1" })).toHaveFocus();
  fireEvent.click(screen.getByText("Restore previous view"));
  expect(screen.getByRole("heading", { name: "Item 41" })).toHaveFocus();
  expect(screen.getByLabelText(queue)).toHaveValue("differing");
  expect(send).toHaveBeenCalledTimes(1);
});

it("copies only a scoped locator on request and offers manual selection when denied", async () => {
  const old = Object.getOwnPropertyDescriptor(navigator, "clipboard");
  const writeText = vi
    .fn()
    .mockRejectedValueOnce(new Error("denied"))
    .mockResolvedValue(undefined);
  Object.defineProperty(navigator, "clipboard", {
    configurable: true,
    value: { writeText },
  });
  try {
    send
      .mockResolvedValueOnce(longState)
      .mockRejectedValueOnce(
        new CommercialApiError(403, { code: "source_access_denied" }),
      );
    render(<BidsPanel {...p} />);
    await screen.findByLabelText(jump);
    change(jump, "79");
    fireEvent.click(screen.getByText("Item locator"));
    const field = screen.getByLabelText("Item locator") as HTMLTextAreaElement;
    expect(writeText).not.toHaveBeenCalled();
    fireEvent.click(screen.getByText("Copy locator"));
    await screen.findByText(/Copy unavailable/);
    expect(field).toHaveFocus();
    expect(field.selectionEnd - field.selectionStart).toBe(field.value.length);
    fireEvent.click(screen.getByText("Copy locator"));
    await screen.findByText("Locator copied");
    expect(writeText).toHaveBeenLastCalledWith(field.value);
    expect(field.value).not.toMatch(/agency|docx|Bo|Anne/);
    change("Search requirements", field.value);
    expect(screen.getByText("Requirements · 1 / 80")).toBeVisible();
    expect(screen.getByRole("heading", { name: "Item 79" })).toBeVisible();
    expect(send).toHaveBeenCalledTimes(1);
    fireEvent.click(screen.getByRole("button", { name: "Refresh" }));
    await screen.findByRole("alert");
    expect(screen.queryByLabelText("Item locator")).toBeNull();
    expect(screen.queryByLabelText("Search requirements")).toBeNull();
  } finally {
    if (old) Object.defineProperty(navigator, "clipboard", old);
    else Reflect.deleteProperty(navigator, "clipboard");
  }
});

it("uses preview item numbers and phrases before capture without confusing filename prefixes", async () => {
  const secondName = "a.pdf · more.pdf";
  const preview = {
    ...report,
    coverage: {
      ...report.coverage,
      files: [
        report.coverage.files[0],
        { ...report.coverage.files[1], filename: secondName },
      ],
    },
    rows: [
      report.rows[0],
      {
        location: secondName + " · Page 2",
        page: 2,
        text: "Provide a user manual",
      },
    ],
  };
  send.mockResolvedValueOnce(state).mockResolvedValueOnce(preview);
  fireEvent.click(await selectOriginals());
  await screen.findByLabelText("Filter preview by file");
  change("Filter preview by file", "a.pdf");
  expect(screen.queryByText("Provide a user manual")).toBeNull();
  change("Filter preview by file", "");
  change("Find text, sheet or page", '＃２ p:2 "user manual"');
  expect(screen.getByText("Provide a user manual")).toBeVisible();
  expect(screen.queryByText("Provide a manual")).toBeNull();
  expect(send).toHaveBeenCalledTimes(2);
});

it("uses the normal unsaved guard and return route for an out-of-scope bid shift item", async () => {
  send.mockResolvedValue(longState);
  const ask = vi.spyOn(window, "confirm").mockReturnValue(false);
  try {
    render(<BidsPanel {...p} />);
    await screen.findByLabelText(byFile);
    change("Search requirements", "#66");
    change("Response owner", "b");
    fireEvent.click(screen.getByText("Shift notes"));
    const choose = "Sales and presales · Classify and assign an owner";
    change(choose, "4");
    expect(ask).toHaveBeenCalledOnce();
    expect(screen.getByLabelText("Response owner")).toHaveValue("b");
    ask.mockReturnValue(true);
    change(choose, "4");
    expect(screen.getByRole("heading", { name: "Item 4" })).toHaveFocus();
    fireEvent.click(screen.getByText("Restore previous view"));
    expect(screen.getByRole("heading", { name: "Item 66" })).toHaveFocus();
    expect(screen.getByLabelText("Search requirements")).toHaveValue("#66");
    expect(send).toHaveBeenCalledTimes(1);
  } finally {
    ask.mockRestore();
  }
});

it("can scope the active item to its own original and jump back to search without losing an unsaved response", async () => {
  const ask = vi.spyOn(window, "confirm").mockReturnValue(false);
  try {
    send.mockResolvedValueOnce(longState);
    render(<BidsPanel {...p} />);
    await screen.findByLabelText(jump);
    change(byStatus, "unassigned");
    change(jump, "74");
    change("Response owner", "b");
    const fileScope = screen.getByRole("button", { name: "This file only" });
    fireEvent.click(fileScope);
    expect(fileScope).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByText("Requirements · 20 / 80")).toBeVisible();
    expect(screen.getByLabelText(byFile)).toHaveValue("b.docx");
    expect(screen.getByLabelText(byStatus)).toHaveValue("unassigned");
    expect(
      screen.getByRole("group", { name: "Review requirements" }),
    ).toHaveTextContent("17 / 20");
    fireEvent.click(
      screen.getByRole("button", { name: "Go to requirement search" }),
    );
    expect(screen.getByLabelText("Search requirements")).toHaveFocus();
    expect(screen.getByLabelText("Response owner")).toHaveValue("b");
    expect(ask).not.toHaveBeenCalled();
    fireEvent.keyDown(screen.getByLabelText("Search requirements"), {
      key: "Enter",
    });
    expect(screen.getByRole("heading", { name: "Item 74" })).toHaveFocus();
    fireEvent.click(fileScope);
    expect(fileScope).toHaveAttribute("aria-pressed", "false");
    expect(screen.getByText("Requirements · 40 / 80")).toBeVisible();
    expect(screen.getByLabelText("Response owner")).toHaveValue("b");
    change("Search requirements", "#42");
    expect(ask).toHaveBeenCalledTimes(1);
    expect(screen.getByLabelText("Response owner")).toHaveValue("b");
    expect(send).toHaveBeenCalledTimes(1);
  } finally {
    ask.mockRestore();
  }
});

it("only shortens an identical ordinal in list previews and never derives an original from an unknown filename", async () => {
  const raw = "第 74 项 · 仅限园区内部使用";
  const rows = longLot.rows.map((row) =>
    row.line === 74
      ? { ...row, location: "unknown.pdf · Page 1", text: raw }
      : row,
  );
  send.mockResolvedValueOnce({ ...state, books: [{ ...longLot, rows }] });
  render(<BidsPanel {...p} lang="zh" />);
  await screen.findByLabelText("跳至条款");
  change("跳至条款", "74");
  expect(screen.getByText("仅限园区内部使用")).toBeVisible();
  expect(screen.getByText(raw, { selector: "blockquote" })).toBeVisible();
  expect(screen.queryByRole("button", { name: "仅此原件" })).toBeNull();
  expect(send).toHaveBeenCalledTimes(1);
});
