import {
  act,
  cleanup,
  render,
  screen,
  fireEvent,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, it, expect, vi } from "vitest";
import { commercialRequest, CommercialApiError } from "@/lib/api/commercial";
import type { TeamPanelProps } from "./r21-shared";
import type { Board } from "./r22-bids-data";
import { BidsPanel } from "./r22-bids";
import { ReferenceMigration } from "./reference-migration";

vi.mock("@/lib/api/commercial", async (original) => ({
  ...(await original<typeof import("@/lib/api/commercial")>()),
  commercialRequest: vi.fn(),
}));
const req = vi.mocked(commercialRequest);
const props: TeamPanelProps = {
  token: "sample",
  userId: "owner",
  persona: "sales",
  lang: "en",
  space: { role: "owner", space_id: "team", name: "Synthetic" },
  opportunity: { id: "unit" } as TeamPanelProps["opportunity"],
  onExpired: vi.fn(),
  onForbidden: vi.fn(),
};
const board: Board = {
  reference_rehearsal: true,
  revision: 2,
  basis: "live",
  as_of: "2029-07-01T00:00:00Z",
  roles: ["manager"],
  team: [],
  events: [],
  spans: [],
  closed: false,
  books: [
    {
      id: "A",
      lot: "3",
      counts: {},
      ready: false,
      decision_live: false,
      rows: [
        {
          line: 1,
          page: 2,
          number: 4,
          text: "non-public text",
          status: "unassigned",
          hint: "required",
        },
        {
          line: 2,
          page: 5,
          number: 7,
          text: "non-public text",
          status: "unassigned",
          hint: "required",
        },
        {
          line: 3,
          page: 5,
          number: 9,
          text: "non-public text",
          status: "unassigned",
          hint: "required",
        },
      ],
    },
  ],
};
const entry = {
  book_id: "A",
  lot: "3",
  line: 1,
  location: "page:2/line:4",
  reason: "",
  reference_id: null,
};
const plan = {
  revision: 2,
  basis: "live",
  plan_id: "non-public-plan",
  eligible: 2,
  mapped: 1,
  blocked: 1,
  entries: [
    entry,
    {
      ...entry,
      line: 2,
      location: "page:5/line:7",
      reference_id: "non-public-reference",
    },
    { ...entry, line: 3, location: "", reason: "missing_document" },
  ],
};
const saved = {
  ...plan,
  mapped: 2,
  entries: [
    { ...entry, reference_id: "non-public-new" },
    ...plan.entries.slice(1),
  ],
};
const preview = "Reference migration preview";
const path = "/api/commercial/opportunities/unit/reference-preview";
const invalidate = vi.fn();
const panel = { ...props, oid: "unit", board, dirty: false, invalidate };
afterEach(() => {
  cleanup();
  req.mockReset();
  vi.clearAllMocks();
  vi.restoreAllMocks();
});

it("shows a collapsed owner-only preview after a board load, then forgets it on a role change", async () => {
  req.mockResolvedValueOnce(board).mockResolvedValueOnce(plan);
  const ui = render(<BidsPanel {...props} />);
  const open = await screen.findByText(preview);
  expect(req).toHaveBeenCalledTimes(1);
  expect(screen.queryByText(/Back up the old/)).toBeNull();
  expect(screen.queryByText("Page 2, line 4")).toBeNull();
  fireEvent.click(open);
  expect(await screen.findByText("Page 2, line 4")).toBeVisible();
  expect(req.mock.calls[1][0]).toBe(path);
  expect(req.mock.calls[1][2]).toMatchObject({
    method: "GET",
    cache: "no-store",
  });
  ui.rerender(
    <BidsPanel {...props} space={{ ...props.space, role: "editor" }} />,
  );
  expect(screen.queryByText(preview)).toBeNull();
  expect(screen.queryByText("Page 2, line 4")).toBeNull();
  expect(req).toHaveBeenCalledTimes(2);
});

it("keeps the preview local and sends only the checked revision and plan on explicit test mapping", async () => {
  req.mockResolvedValueOnce(plan).mockResolvedValueOnce(saved);
  render(<ReferenceMigration {...panel} />);
  expect(req).not.toHaveBeenCalled();
  fireEvent.click(screen.getByText(preview));
  expect(await screen.findByText("Original or digest missing")).toBeVisible();
  expect(document.body.textContent).not.toContain("non-public");
  expect(screen.getByText(/Back up the old/)).toBeVisible();
  expect(screen.getByText(/Freeze legacy writes/)).toBeVisible();
  expect(screen.getByText(/Rehearse rollback/)).toBeVisible();
  const controls = within(
    screen.getByRole("group", { name: "Filter reference status" }),
  );
  fireEvent.click(controls.getByText("Needs review"));
  expect(screen.queryByText("Page 2, line 4")).toBeNull();
  expect(screen.getByText("Original or digest missing")).toBeVisible();
  fireEvent.click(controls.getByText("Unmapped"));
  expect(screen.getByText("Page 2, line 4")).toBeVisible();
  expect(req).toHaveBeenCalledTimes(1);
  const action = screen.getByRole("button", {
    name: "Add test mappings, up to 1",
  });
  expect(action).toBeDisabled();
  fireEvent.click(screen.getByRole("checkbox"));
  fireEvent.click(action);
  expect(await screen.findByText(/Test mappings checked/)).toBeVisible();
  expect(req.mock.calls[1][0]).toBe(path);
  expect(req.mock.calls[1][2]?.method).toBe("POST");
  expect(JSON.parse(String(req.mock.calls[1][2]?.body))).toEqual({
    expected_revision: 2,
    plan_id: plan.plan_id,
  });
  expect(screen.queryByRole("checkbox")).toBeNull();
  expect(document.body.textContent).not.toContain("non-public");
  expect(req).toHaveBeenCalledTimes(2);
});

it("limits each explicit batch to 80 and requires a fresh confirmation before continuing", async () => {
  const original = board.books[0];
  const books = ["A", "B"].map((id, i) => ({
    ...original,
    id,
    lot: String(i + 1),
    rows: Array.from({ length: 41 }, (_, n) => ({
      ...original.rows[0],
      line: n + 1,
      number: n + 1,
    })),
  }));
  const entries = books.flatMap((b) =>
    b.rows.map((r) => ({
      ...entry,
      book_id: b.id,
      lot: b.lot,
      line: r.line,
      location: "page:2/line:" + r.number,
    })),
  );
  const batch = { ...plan, entries, mapped: 0, eligible: 82, blocked: 0 };
  req.mockResolvedValueOnce(batch).mockResolvedValueOnce({
    ...batch,
    plan_id: "next",
    mapped: 80,
    entries: entries.map((r, i) => ({
      ...r,
      reference_id: i < 80 ? "mapped-" + i : null,
    })),
  });
  render(<ReferenceMigration {...panel} board={{ ...board, books }} />);
  fireEvent.click(screen.getByText(preview));
  fireEvent.click(await screen.findByRole("checkbox"));
  fireEvent.click(screen.getByText("Add test mappings, up to 80"));
  expect(await screen.findByText("Add test mappings, up to 2")).toBeDisabled();
  expect(screen.getByRole("checkbox")).not.toBeChecked();
  expect(req).toHaveBeenCalledTimes(2);
});

it("cancels a pending read when hidden and rejects late data after a new identity or board", async () => {
  const hidden = vi.spyOn(document, "hidden", "get");
  let resolve!: (value: typeof plan) => void;
  req
    .mockImplementationOnce(
      () =>
        new Promise<typeof plan>((finish) => {
          resolve = finish;
        }),
    )
    .mockResolvedValueOnce(plan);
  const ui = render(<ReferenceMigration {...panel} />);
  fireEvent.click(screen.getByText(preview));
  await waitFor(() => expect(req).toHaveBeenCalledTimes(1));
  hidden.mockReturnValue(true);
  fireEvent(document, new Event("visibilitychange"));
  expect(req.mock.calls[0][2]?.signal?.aborted).toBe(true);
  hidden.mockReturnValue(false);
  fireEvent(document, new Event("visibilitychange"));
  await act(async () => resolve(plan));
  expect(screen.queryByText("Page 2, line 4")).toBeNull();
  expect(req).toHaveBeenCalledTimes(1);
  fireEvent.click(screen.getByText(preview));
  await screen.findByText("Page 2, line 4");
  ui.rerender(<ReferenceMigration {...panel} userId="next" />);
  expect(screen.queryByText("Page 2, line 4")).toBeNull();
  ui.rerender(
    <ReferenceMigration {...panel} board={{ ...board, revision: 3 }} />,
  );
  expect(screen.getByText(preview).closest("details")?.open).toBe(false);
  expect(req).toHaveBeenCalledTimes(2);
});

it("fails closed for mismatched versions, unknown locations or unlisted books", async () => {
  for (const invalid of [
    { ...plan, basis: "other" },
    { ...plan, revision: 8 },
    {
      ...plan,
      entries: [{ ...entry, book_id: "outside" }, ...plan.entries.slice(1)],
    },
    {
      ...plan,
      entries: [
        { ...entry, location: "hidden-file" },
        ...plan.entries.slice(1),
      ],
    },
  ]) {
    invalidate.mockClear();
    req.mockResolvedValueOnce(invalid);
    const ui = render(<ReferenceMigration {...panel} />);
    fireEvent.click(screen.getByText(preview));
    await waitFor(() =>
      expect(invalidate).toHaveBeenCalledWith(409, "reference_changed"),
    );
    expect(screen.queryByText("hidden-file")).toBeNull();
    expect(screen.queryByRole("checkbox")).toBeNull();
    ui.unmount();
  }
});

it("clears the whole board when the source is revoked while writing", async () => {
  req
    .mockResolvedValueOnce(board)
    .mockResolvedValueOnce(plan)
    .mockRejectedValueOnce(
      new CommercialApiError(403, { code: "source_access_denied" }),
    );
  render(<BidsPanel {...props} />);
  fireEvent.click(await screen.findByText(preview));
  await screen.findByText("Page 2, line 4");
  fireEvent.click(screen.getByLabelText(/isolated test database/));
  fireEvent.click(screen.getByText("Add test mappings, up to 1"));
  await waitFor(() => expect(props.onForbidden).toHaveBeenCalledWith("source"));
  expect(screen.queryByText(preview)).toBeNull();
  expect(screen.queryByText("Page 2, line 4")).toBeNull();
  expect(document.body.textContent).not.toContain("non-public");
});

it("does not map during an unsaved edit or retain rows on collapse", async () => {
  req.mockResolvedValueOnce(plan);
  render(<ReferenceMigration {...panel} lang="zh" dirty />);
  const title = screen.getByText("引用迁移预演");
  fireEvent.click(title);
  expect(await screen.findByRole("checkbox")).toBeDisabled();
  expect(screen.getByText(/新增测试映射/)).toBeDisabled();
  fireEvent.click(title);
  await waitFor(() => expect(screen.queryByText("Page 2, line 4")).toBeNull());
  expect(req).toHaveBeenCalledTimes(1);
});

it("keeps the entry hidden by default and when disabled despite ownership", async () => {
  for (const flag of [undefined, false]) {
    req.mockResolvedValueOnce({ ...board, reference_rehearsal: flag });
    const ui = render(<BidsPanel {...props} />);
    await waitFor(() => expect(screen.queryByText(/Checking…/)).toBeNull());
    await waitFor(() =>
      expect(document.querySelector("fieldset")).not.toBeNull(),
    );
    expect(screen.queryByText(preview)).toBeNull();
    ui.unmount();
  }
  expect(req).toHaveBeenCalledTimes(2);
});
it("narrows visible references by lot while keeping the full batch scope explicit", async () => {
  const books = [board.books[0], { ...board.books[0], id: "B", lot: "North" }];
  req.mockResolvedValueOnce({
    ...plan,
    eligible: 3,
    entries: [...plan.entries, { ...entry, book_id: "B", lot: "North" }],
  });
  render(<ReferenceMigration {...panel} board={{ ...board, books }} />);
  fireEvent.click(screen.getByText(preview));
  const consent = await screen.findByRole("checkbox");
  fireEvent.click(consent);
  const action = screen.getByRole("button", {
    name: "Add test mappings, up to 2",
  });
  expect(action).toBeEnabled();
  fireEvent.change(screen.getByLabelText("Lot"), {
    target: { value: "North" },
  });
  expect(screen.getByText("Showing 1 / 4")).toBeVisible();
  expect(screen.getByText("North · #1")).toBeVisible();
  expect(screen.queryByText("Page 5, line 7")).toBeNull();
  expect(action).toBeDisabled();
  expect(consent).not.toBeChecked();
  expect(action).toHaveAccessibleDescription(
    /all eligible lots regardless of filters/,
  );
  expect(req).toHaveBeenCalledTimes(1);
});
