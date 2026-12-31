import { afterEach, expect, it, vi } from "vitest";
import {
  act,
  cleanup,
  fireEvent,
  render,
  waitFor,
  screen,
} from "@testing-library/react";
import { commercialRequest } from "@/lib/api/commercial";
import { DailyQueue } from "./r22-daily";
import { scopeDelta, decodeViews, viewKey } from "./daily-views";
import type { TeamPanelProps } from "./r21-shared";
vi.mock("@/lib/api/commercial", async (original) => ({
  ...(await original<typeof import("@/lib/api/commercial")>()),
  commercialRequest: vi.fn(),
}));
const req = vi.mocked(commercialRequest);
const projects = Array.from(
  { length: 3 },
  (_, i) =>
    ({
      id: "secret-id" + i,
      title: "Private project" + i,
      space_id: "s",
      stage: "lead",
      revision: 1,
    }) as TeamPanelProps["opportunity"],
);
const rows = projects.map((p, i) => ({
  id: p.id,
  rank: i,
  flags: i === 0 ? ["overdue"] : [],
  owner: i === 1,
  tool: "work",
  focus: "resume",
  counts: { review: 0, approved: 0, corrected: 0, checked: 0, changed: 0 },
}));
const page = { rows, server_time: "2026-12-22T15:01Z" };
const props = {
  lang: "en" as const,
  userId: "viewer1",
  token: "secret-token",
  persona: "sales",
  space: { space_id: "s", name: "Demo", role: "owner" as const },
  onExpired: vi.fn(),
  onForbidden: vi.fn(),
  zone: "UTC",
  open: vi.fn(),
  projects,
};
const key = viewKey("viewer1", "s", "owner");
afterEach(() => {
  cleanup();
  req.mockReset();
  sessionStorage.removeItem(key);
});
function click(name: string | RegExp) {
  fireEvent.click(screen.getByRole("button", { name }));
}
it("rejects invalid or injected data and deduplicates valid entries", () => {
  const entry = { order: "mine", alert: "overdue", category: 2 };
  expect(
    decodeViews(
      JSON.stringify([
        entry,
        entry,
        { ...entry, title: "private" },
        { ...entry, order: "bad" },
        { ...entry, alert: "constructor" },
        { ...entry, category: 98 },
      ]),
      ["overdue"],
    ),
  ).toEqual([entry]);
  expect(decodeViews("bad", [])).toEqual([]);
  expect(
    decodeViews(JSON.stringify(Array(7).fill(entry)), ["overdue"]),
  ).toEqual([]);
});
it("saves only codes and switches two personal filters in the real queue", async () => {
  req.mockResolvedValue(page);
  render(<DailyQueue {...props} />);
  const summary = await screen.findByText(/Personal views/);
  fireEvent.click(summary);
  click("Urgent");
  fireEvent.change(screen.getByLabelText("Filter by alert on this page"), {
    target: { value: "overdue" },
  });
  click("Save current view");
  fireEvent.change(screen.getByLabelText("Filter by alert on this page"), {
    target: { value: "" },
  });
  click("All");
  click("Save current view");
  expect(JSON.parse(sessionStorage.getItem(key)!)).toEqual([
    { order: "priority", alert: "overdue", category: 1 },
    { order: "priority", alert: "", category: 0 },
  ]);
  expect(sessionStorage.getItem(key)).not.toMatch(/secret|Private/);
  click(/Use Urgent/);
  expect(screen.getByText(/Added 0 · Removed 2/)).toBeTruthy();
  click("Cancel preview");
  expect(screen.getAllByRole("listitem")).toHaveLength(3);
  click(/Use Urgent/);
  click("Apply view");
  expect(screen.getAllByRole("listitem")).toHaveLength(1);
  expect(screen.getByLabelText("Filter by alert on this page")).toHaveValue(
    "overdue",
  );
  click(/Remove view Urgent/);
  expect(screen.getAllByRole("listitem")).toHaveLength(1);
  fireEvent.keyDown(summary, { key: "Escape" });
  expect(summary).toHaveFocus();
  expect(req).toHaveBeenCalledTimes(1);
});
it("isolates tabs by account, workspace and role while reloading authorized state", async () => {
  req.mockResolvedValue(page);
  const { rerender } = render(<DailyQueue {...props} />);
  fireEvent.click(await screen.findByText(/Personal views/));
  click("Urgent");
  click("Save current view");
  for (const diff of [
    { userId: "other" },
    { space: { ...props.space, space_id: "s2" } },
    { space: { ...props.space, role: "reviewer" as const } },
  ]) {
    rerender(<DailyQueue {...props} {...diff} />);
    expect(screen.queryByText(/Personal views/)).toBeNull();
    await screen.findByText(/Personal views · 0/);
    expect(screen.getAllByRole("listitem")).toHaveLength(3);
  }
  rerender(<DailyQueue {...props} lang="zh" />);
  expect(await screen.findByText(/个人视图 · 1/)).toBeTruthy();
});
it("does not widen a saved alert missing from the new results", async () => {
  sessionStorage.setItem(
    key,
    JSON.stringify([{ order: "priority", category: 0, alert: "sla" }]),
  );
  req.mockResolvedValue(page);
  render(<DailyQueue {...props} />);
  fireEvent.click(await screen.findByText(/Personal views/));
  click(/Use All/);
  click("Apply view");
  expect(screen.queryAllByRole("listitem")).toHaveLength(0);
  click("Clear alert filter");
  expect(screen.getAllByRole("listitem")).toHaveLength(3);
});

it("does not count additions as rank changes", () => {
  expect(scopeDelta(["a", "b", "c"], ["x", "a", "b"], false)).toEqual({
    added: 1,
    removed: 1,
    moved: 0,
    partial: false,
  });
  expect(scopeDelta(["a", "b", "c"], ["b", "a", "a"], true)).toEqual({
    added: 0,
    removed: 1,
    moved: 2,
    partial: true,
  });
});
it("previews server order without touching the active scope and applies via the live endpoint", async () => {
  const many = Array.from({ length: 13 }, (_, n) => ({
    ...projects[0],
    id: "secret-id" + n,
  }));
  sessionStorage.setItem(
    key,
    JSON.stringify([{ order: "deadline", category: 0, alert: "" }]),
  );
  req.mockResolvedValueOnce(page).mockResolvedValue({
    ...page,
    rows: [rows[1], rows[0], { ...rows[0], id: "hidden" }],
  });
  render(<DailyQueue {...props} projects={many} />);
  fireEvent.click(await screen.findByText(/Personal views/));
  click(/Use Earliest/);
  await screen.findByText(
    /Added 0 · Removed 1 · Reordered among shared projects 2/,
  );
  expect(screen.getByLabelText("Across matching projects")).toHaveValue(
    "priority",
  );
  click("Apply view");
  await screen.findByText(/Personal views/);
  expect(screen.getByLabelText("Across matching projects")).toHaveValue(
    "deadline",
  );
  expect(req).toHaveBeenCalledTimes(3);
});
it("uses Escape to cancel a pending reorder and ignores the late response", async () => {
  const many = Array.from({ length: 13 }, (_, n) => ({
    ...projects[0],
    id: "secret-id" + n,
  }));
  sessionStorage.setItem(
    key,
    JSON.stringify([{ order: "deadline", category: 0, alert: "" }]),
  );
  let finish!: (v: unknown) => void;
  req.mockResolvedValueOnce(page).mockImplementationOnce(
    () =>
      new Promise((resolve) => {
        finish = resolve;
      }),
  );
  render(<DailyQueue {...props} projects={many} />);
  const summary = await screen.findByText(/Personal views/);
  fireEvent.click(summary);
  click(/Use Earliest/);
  const cancel = screen.getByRole("button", { name: "Cancel preview" });
  expect(cancel).toHaveFocus();
  fireEvent.keyDown(cancel, { key: "Escape" });
  expect(summary).toHaveFocus();
  expect(req.mock.calls[1][2]?.signal?.aborted).toBe(true);
  finish(page);
  expect(screen.queryByRole("button", { name: "Apply view" })).toBeNull();
  expect(screen.getByLabelText("Across matching projects")).toHaveValue(
    "priority",
  );
});

it.each(["resolved", "failed", "pending"])(
  "does not resurrect a %s preview when the user returns to a filter",
  async (state) => {
    const many = Array.from({ length: 13 }, (_, n) => ({
      ...projects[0],
      id: "secret-id" + n,
    }));
    sessionStorage.setItem(
      key,
      JSON.stringify([{ order: "deadline", category: 0, alert: "" }]),
    );
    let respond!: (data: unknown) => void;
    req.mockResolvedValueOnce(page);
    if (state === "pending") {
      req.mockImplementationOnce(
        () =>
          new Promise((resolve) => {
            respond = resolve;
          }),
      );
    } else if (state === "failed") {
      req.mockRejectedValueOnce(new Error("offline"));
    } else {
      req.mockResolvedValueOnce(page);
    }
    req.mockResolvedValueOnce({ ...page, rows: [rows[0]] });
    render(<DailyQueue {...props} projects={many} />);
    fireEvent.click(await screen.findByText(/Personal views/));
    click(/Use Earliest/);
    await screen.findByText(
      state === "resolved"
        ? /Added 0 · Removed 0/
        : state === "failed"
          ? /Preview unavailable/
          : /Checking view/,
    );
    click("Urgent");
    expect(req.mock.calls[1][2]?.signal?.aborted).toBe(true);
    click("All");
    if (state === "pending") await act(async () => respond(page));
    expect(screen.queryByRole("group", { name: "View preview" })).toBeNull();
    click(/Use Earliest/);
    expect(await screen.findByText(/Added 0 · Removed 2/)).toBeVisible();
  },
);

it("requires explicit consent to merge allowed codes from a matching tab", async () => {
  const bus = {
    postMessage: vi.fn(),
    close: vi.fn(),
    onmessage: undefined as undefined | ((e: { data: string }) => void),
  };
  let channel = "";
  vi.stubGlobal(
    "BroadcastChannel",
    class {
      constructor(name: string) {
        channel = name;
        return bus;
      }
    },
  );
  try {
    req.mockResolvedValue(page);
    const mounted = render(<DailyQueue {...props} />);
    fireEvent.click(await screen.findByText(/Personal views/));
    // The panel may be painted before React flushes its subscription effect.
    await waitFor(() => {
      expect(channel).toBe(key);
      expect(bus.onmessage).toBeTypeOf("function");
    });
    const clean = { category: 1, order: "priority", alert: "" };
    act(() =>
      bus.onmessage?.({
        data: JSON.stringify([
          { ...clean, token: "secret-token", title: "hidden" },
          clean,
        ]),
      }),
    );
    expect(sessionStorage.getItem(key)).toBeNull();
    click("Ignore");
    expect(screen.queryByText("Merge views")).toBeNull();
    act(() =>
      bus.onmessage?.({
        data: JSON.stringify([
          { ...clean, token: "secret-token", title: "hidden" },
          clean,
        ]),
      }),
    );
    click("Merge views");
    expect(JSON.parse(sessionStorage.getItem(key)!)).toEqual([clean]);
    click("Send views to other tabs");
    expect(JSON.parse(bus.postMessage.mock.calls[0][0])).toEqual([clean]);
    mounted.unmount();
    expect(bus.close).toHaveBeenCalled();
  } finally {
    vi.unstubAllGlobals();
  }
});
