import { afterEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { commercialRequest } from "@/lib/api/commercial";
import { DailyQueue } from "./r22-daily";
import { decodeViews, viewKey } from "./daily-views";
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
  expect(screen.queryAllByRole("listitem")).toHaveLength(0);
  click("Clear alert filter");
  expect(screen.getAllByRole("listitem")).toHaveLength(3);
});
