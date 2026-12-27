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
import type { Board } from "./r22-bids-data";
import { ReferenceMigration } from "./reference-migration";

vi.mock("@/lib/api/commercial", async (original) => ({
  ...(await original<typeof import("@/lib/api/commercial")>()),
  commercialRequest: vi.fn(),
}));
const req = vi.mocked(commercialRequest);
const board: Board = {
  reference_rehearsal: true,
  revision: 2,
  basis: "a".repeat(64),
  as_of: "2029-07-01T00:00:00Z",
  roles: ["manager"],
  team: [],
  events: [],
  spans: [],
  closed: false,
  books: [],
};
const panel = {
  token: "sample",
  userId: "owner",
  space: { role: "owner", space_id: "team", name: "Synthetic" },
  lang: "en",
  board,
  oid: "unit",
  dirty: false,
  invalidate: vi.fn(),
} as const;
const preview = {
  revision: 2,
  basis: board.basis,
  plan_id: "main",
  eligible: 0,
  mapped: 0,
  blocked: 0,
  entries: [],
};
const notice = {
  revision: 2,
  basis: board.basis,
  source: "notice",
  plan_id: "b".repeat(64),
  eligible: 82,
  mapped: 1,
  blocked: 6,
  reasons: { missing: 3, conflict: 2, unsupported: 1 },
  references: ["c".repeat(64)],
};
const formal = {
  ...notice,
  source: "formal",
  plan_id: "d".repeat(64),
  eligible: 2,
};
const url = "/api/commercial/opportunities/unit/reference-inventory?source=";
const title = "Reference migration preview";
const label = "Notices and attachments";
const submit = "Add source test mappings, up to ";
afterEach(() => {
  cleanup();
  req.mockReset();
  vi.clearAllMocks();
  vi.restoreAllMocks();
});
async function open() {
  req.mockResolvedValueOnce(preview);
  const ui = render(<ReferenceMigration {...panel} />);
  expect(req).not.toHaveBeenCalled();
  fireEvent.click(screen.getByText(title));
  await screen.findByText(label);
  expect(req).toHaveBeenCalledTimes(1);
  return ui;
}
async function inspect() {
  req.mockResolvedValueOnce(notice);
  fireEvent.click(screen.getByText(label));
  return screen.findByRole("checkbox");
}
it("loads each source on demand and binds each write to its own confirmation and revision", async () => {
  const ui = await open();
  expect(screen.queryByRole("checkbox")).toBeNull();
  const check = await inspect();
  expect(req.mock.calls[1][0]).toBe(url + "notice");
  expect(req.mock.calls[1][2]).toMatchObject({
    method: "GET",
    cache: "no-store",
  });
  expect(
    screen.getByText(/Missing 3 · Conflicting 2 · Unsupported 1/),
  ).toBeVisible();
  expect(ui.container.textContent).not.toContain(notice.references[0]);
  expect(screen.getByText(submit + "80")).toBeDisabled();
  fireEvent.click(check);
  expect(screen.getByText(submit + "80")).toBeEnabled();
  req.mockResolvedValueOnce(formal);
  fireEvent.click(screen.getByText("Formal responses"));
  const write = await screen.findByText(submit + "1");
  expect(write).toBeDisabled();
  expect(screen.getByRole("checkbox")).not.toBeChecked();
  fireEvent.click(screen.getByRole("checkbox"));
  req.mockResolvedValueOnce({
    ...formal,
    mapped: 2,
    references: [...formal.references, "e".repeat(64)],
  });
  write.focus();
  fireEvent.click(write);
  expect(screen.getByText("Formal responses")).toHaveFocus();
  await screen.findByText(/Live data is unchanged/);
  expect(req.mock.calls[3][0]).toBe(url + "formal");
  expect(req.mock.calls[3][2]).toMatchObject({
    method: "POST",
    body: JSON.stringify({ plan_id: formal.plan_id, expected_revision: 2 }),
  });
  expect(screen.queryByRole("checkbox")).toBeNull();
  expect(req).toHaveBeenCalledTimes(4);
});
it("requires fresh confirmation after a full batch and refuses dirty edits", async () => {
  const ui = await open();
  fireEvent.click(await inspect());
  req.mockResolvedValueOnce({
    ...notice,
    mapped: 81,
    references: [
      ...notice.references,
      ...Array.from({ length: 80 }, (_, n) => n.toString(16).padStart(64, "0")),
    ],
  });
  fireEvent.click(screen.getByText(submit + "80"));
  expect(await screen.findByText(submit + "1")).toBeDisabled();
  expect(screen.getByRole("checkbox")).not.toBeChecked();
  ui.rerender(<ReferenceMigration {...panel} dirty />);
  expect(screen.queryByRole("checkbox")).toBeNull();
  expect(await inspect()).toBeDisabled();
  expect(screen.getByText(submit + "80")).toBeDisabled();
});
it.each([
  { revision: 3 },
  { basis: "f".repeat(64) },
  { source: "formal" },
  { plan_id: "secret" },
  { blocked: 0 },
  { reasons: { unsafe: 6 } },
  { eligible: 0 },
  { references: [] },
  { references: ["secret"] },
  { mapped: 2, references: [...notice.references, ...notice.references] },
])("masks inconsistent inventory %j", async (diff) => {
  const ui = await open();
  req.mockResolvedValueOnce({ ...notice, ...diff });
  fireEvent.click(screen.getByText(label));
  await waitFor(() =>
    expect(panel.invalidate).toHaveBeenCalledWith(409, "reference_changed"),
  );
  expect(ui.container.textContent).not.toContain("secret");
  expect(screen.queryByText(label)).toBeNull();
  expect(screen.queryByRole("checkbox")).toBeNull();
});
it("clears denied write and never displays raw failures", async () => {
  const ui = await open();
  fireEvent.click(await inspect());
  req.mockRejectedValueOnce(new CommercialApiError(403, { code: "private" }));
  fireEvent.click(screen.getByText(submit + "80"));
  await waitFor(() =>
    expect(panel.invalidate).toHaveBeenCalledWith(403, "private"),
  );
  expect(ui.container.textContent).not.toContain("private");
  expect(screen.queryByText(label)).toBeNull();
});
it("allows a fresh read after a network failure without stale totals", async () => {
  const ui = await open();
  fireEvent.click(await inspect());
  req.mockRejectedValueOnce(new Error("private"));
  fireEvent.click(screen.getByText("Formal responses"));
  await screen.findByRole("alert");
  expect(screen.queryByRole("checkbox")).toBeNull();
  expect(ui.container.textContent).not.toContain("private");
  expect(await inspect()).not.toBeChecked();
});
it.each(["hidden", "owner", "board", "close"])(
  "aborts delayed results on %s",
  async (mode) => {
    const ui = await open();
    let resolve!: (value: typeof notice) => void;
    req.mockReturnValueOnce(
      new Promise((r) => {
        resolve = r;
      }),
    );
    fireEvent.click(screen.getByText(label));
    const signal = req.mock.calls[1][2]?.signal;
    if (mode === "hidden") {
      vi.spyOn(document, "hidden", "get").mockReturnValue(true);
      fireEvent(document, new Event("visibilitychange"));
    } else if (mode === "owner")
      ui.rerender(
        <ReferenceMigration
          {...panel}
          space={{ ...panel.space, role: "editor" }}
        />,
      );
    else if (mode === "board")
      ui.rerender(
        <ReferenceMigration {...panel} board={{ ...board, revision: 3 }} />,
      );
    else fireEvent.click(screen.getByText(title));
    await waitFor(() => expect(signal?.aborted).toBe(true));
    await act(async () => resolve(notice));
    expect(screen.queryByText(label)).toBeNull();
    expect(screen.queryByRole("checkbox")).toBeNull();
    expect(panel.invalidate).not.toHaveBeenCalled();
  },
);
it("presents a localized empty source without a write action", async () => {
  req.mockResolvedValueOnce(preview).mockResolvedValueOnce({
    ...notice,
    eligible: 0,
    mapped: 0,
    blocked: 0,
    reasons: {},
    references: [],
  });
  render(<ReferenceMigration {...panel} lang="zh" />);
  fireEvent.click(screen.getByText("引用迁移预演"));
  const region = within(
    await screen.findByRole("region", { name: "复核其他引用来源" }),
  );
  fireEvent.click(region.getByText("公告与附件"));
  expect(await region.findByText(/暂无可核对的引用/)).toBeVisible();
  expect(region.queryByRole("checkbox")).toBeNull();
});
