import { afterEach, expect, it, vi } from "vitest";
import {
  cleanup,
  render,
  screen,
  fireEvent,
  within,
} from "@testing-library/react";
import { commercialRequest } from "@/lib/api/commercial";
import { type TeamPanelProps } from "./r21-shared";
import { DailyQueue } from "./r22-daily";

vi.mock("@/lib/api/commercial", async (original) => ({
  ...(await original<typeof import("@/lib/api/commercial")>()),
  commercialRequest: vi.fn(),
}));
const req = vi.mocked(commercialRequest);
const props: Omit<TeamPanelProps, "opportunity"> = {
  lang: "en",
  space: { space_id: "s", name: "Demo", role: "owner" },
  userId: "owner",
  persona: "sales",
  token: "test",
  onExpired: vi.fn(),
  onForbidden: vi.fn(),
};
const projects = ["One", "Two", "Three"].map(
  (title) =>
    ({
      id: title,
      space_id: "s",
      title,
      stage: "lead",
      next_action: "Ask sponsor",
    }) as TeamPanelProps["opportunity"],
);
const rows = projects.map((p, n) => ({
  id: p.id,
  rank: n,
  basis: "basis",
  revision: 0,
  flags: n === 0 ? ["overdue"] : [],
  focus: "resume",
  tool: "work",
  owner: n === 2,
  can_delay: n > 0,
  counts: { review: 0, approved: 0, corrected: 0, checked: 0, changed: 0 },
}));
afterEach(() => {
  cleanup();
  req.mockReset();
});
it("counts only the current visible rows and restores focus when an empty filter is reset", async () => {
  req.mockResolvedValueOnce({
    rows: [...rows, { ...rows[0], id: "hidden" }],
    server_time: "2026-12-22T15:01Z",
  });
  render(
    <DailyQueue
      {...props}
      open={vi.fn()}
      zone="Asia/Singapore"
      projects={projects}
    />,
  );
  await screen.findByText("Action overdue");
  const group = within(screen.getByRole("group", { name: "Filter this page" }));
  const all = group.getByRole("button", { name: "All" });
  const urgent = group.getByRole("button", { name: "Urgent" });
  expect(all).toHaveAccessibleDescription("3");
  expect(urgent).toHaveAccessibleDescription("1");
  fireEvent.keyDown(all, { key: "ArrowRight" });
  expect(urgent).toHaveFocus();
  expect(screen.getAllByRole("listitem")).toHaveLength(1);
  fireEvent.keyDown(urgent, { key: "End" });
  fireEvent.click(screen.getByText("Show all on this page"));
  expect(all).toHaveFocus();
  expect(screen.getAllByRole("listitem")).toHaveLength(3);
  expect(req).toHaveBeenCalledTimes(1);
});
it("moves focus between project actions without opening or modifying work", async () => {
  const open = vi.fn();
  req.mockResolvedValueOnce({ rows, server_time: "2026-12-22T15:01Z" });
  render(
    <DailyQueue
      {...props}
      lang="zh"
      open={open}
      zone="Asia/Singapore"
      projects={projects}
    />,
  );
  const links = await screen.findAllByRole("button", { name: "查看跟进" });
  fireEvent.keyDown(links[0], { key: "ArrowDown" });
  expect(links[1]).toHaveFocus();
  fireEvent.keyDown(links[1], { key: "Home" });
  expect(links[0]).toHaveFocus();
  fireEvent.keyDown(links[0], { key: "End" });
  expect(links[2]).toHaveFocus();
  expect(open).not.toHaveBeenCalled();
  fireEvent.click(links[2]);
  expect(open).toHaveBeenCalledWith("Three", "work");
  expect(req).toHaveBeenCalledTimes(1);
});

it("filters only authorised rows by alert, preserves category counts and clears an empty intersection locally", async () => {
  req.mockResolvedValueOnce({
    rows: [...rows, { ...rows[0], id: "hidden", flags: ["lot_fill"] }],
    server_time: "2026-12-22T15:01Z",
  });
  render(
    <DailyQueue
      {...props}
      open={vi.fn()}
      zone="Asia/Singapore"
      projects={projects}
    />,
  );
  const select = await screen.findByLabelText("Filter by alert on this page");
  expect(screen.queryByRole("option", { name: /Bid evidence/ })).toBeNull();
  fireEvent.change(select, { target: { value: "overdue" } });
  expect(screen.getAllByRole("listitem")).toHaveLength(1);
  expect(
    screen.getByRole("button", { name: "All" }),
  ).toHaveAccessibleDescription("3");
  fireEvent.click(screen.getByText("Owned by me"));
  fireEvent.click(screen.getByText("Clear alert filter"));
  expect(select).toHaveFocus();
  expect(screen.getByText("Three")).toBeVisible();
  expect(screen.getAllByRole("listitem")).toHaveLength(1);
  expect(req).toHaveBeenCalledTimes(1);
});
