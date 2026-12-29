import { afterEach, expect, it, vi } from "vitest";
import {
  act,
  cleanup,
  render,
  screen,
  fireEvent,
  waitFor,
  within,
} from "@testing-library/react";
import { CommercialApiError, commercialRequest } from "@/lib/api/commercial";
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

const stamp = "2026-12-22T15:01Z";
const large = Array.from({ length: 15 }, (_, i) => ({
  ...projects[0],
  id: "opp-" + i,
  title: "Project " + i,
  revision: 1,
}));
const hits = large
  .map((project, i) => ({
    ...rows[i === 14 ? 0 : 1],
    id: project.id,
  }))
  .reverse();
const first = {
  rows: hits.slice(0, 12),
  server_time: stamp,
  more: true,
  partial: false,
};
const body = (n: number) => JSON.parse(String(req.mock.calls[n][2]?.body));
const queue = (items = large) => (
  <DailyQueue
    {...props}
    open={vi.fn()}
    zone="Asia/Singapore"
    projects={items}
  />
);

it("uses the whole filtered roster for risk and excludes exactly delivered IDs on next, then restores the first page", async () => {
  req
    .mockResolvedValueOnce(first)
    .mockResolvedValueOnce({
      rows: [...hits.slice(12), hits[0]],
      server_time: stamp,
      more: false,
    })
    .mockResolvedValueOnce(first);
  render(queue());
  expect(await screen.findByText("Project 14")).toBeVisible();
  expect(body(0)).toEqual({
    candidates: large.map((p) => p.id),
    order: "priority",
    mine: false,
  });
  fireEvent.click(screen.getByText("Urgent"));
  expect(screen.getAllByRole("listitem")).toHaveLength(1);
  fireEvent.click(screen.getByText("Next"));
  expect(await screen.findByText("Project 0")).toBeVisible();
  expect(body(1).candidates).toEqual(["opp-0", "opp-1", "opp-2"]);
  expect(screen.queryByText("Project 14")).toBeNull();
  expect(screen.getAllByRole("listitem")).toHaveLength(3);
  await waitFor(() => {
    expect(
      screen.getAllByRole("button", { name: "Overview" })[0],
    ).toHaveFocus();
  });
  expect(screen.getByText("Next")).toBeDisabled();
  fireEvent.click(screen.getByText("Previous"));
  await screen.findByText("Project 14");
  expect(body(2)).toEqual(body(0));
  expect(screen.getByText("Previous")).toBeDisabled();
  expect(req).toHaveBeenCalledTimes(3);
});

it("invalidates the page boundary when the authorised opportunity scope changes", async () => {
  req
    .mockResolvedValueOnce(first)
    .mockResolvedValueOnce({
      rows: hits.slice(12),
      server_time: stamp,
      more: false,
    })
    .mockResolvedValueOnce({ ...first, rows: hits.slice(1, 13) });
  const host = render(queue());
  await screen.findByText("Project 14");
  fireEvent.click(screen.getByText("Next"));
  await screen.findByText("Project 0");
  host.rerender(queue(large.slice(0, -1)));
  expect(await screen.findByText("Project 13")).toBeVisible();
  expect(body(2).candidates).toEqual(large.slice(0, -1).map((p) => p.id));
  expect(screen.getByText("Previous")).toBeDisabled();
  expect(screen.queryByText("Project 14")).toBeNull();
});

it("changes global scope even during a slow request without restoring stale alerts", async () => {
  let finish!: (page: typeof first) => void;
  req
    .mockResolvedValueOnce(first)
    .mockImplementationOnce(
      () =>
        new Promise<typeof first>((resolve) => {
          finish = resolve;
        }),
    )
    .mockResolvedValueOnce({
      rows: [],
      server_time: stamp,
      more: false,
      partial: true,
    });
  render(queue());
  await screen.findByText("Project 14");
  const select = screen.getByLabelText("Across matching projects");
  fireEvent.change(select, { target: { value: "due" } });
  await vi.waitFor(() => expect(req).toHaveBeenCalledTimes(2));
  expect(body(1).order).toBe("due");
  fireEvent.change(select, { target: { value: "mine" } });
  await screen.findByText(/Some projects remain unchecked/);
  expect(body(2)).toMatchObject({ order: "priority", mine: true });
  finish(first);
  await vi.waitFor(() => expect(screen.getByText("Next")).toBeDisabled());
  expect(screen.queryByText("Project 14")).toBeNull();
  expect(screen.getByText(/Some projects remain unchecked/)).toBeVisible();
});

it("bounds unusually large scopes and explains the loaded-deadline fallback without fetching each page", async () => {
  const roster = Array.from({ length: 790 }, (_, i) => ({
    ...large[0],
    id: "p" + i,
    title: "Project " + i,
    deadline: i === 789 || i === 788 ? "2026-01-01T00:00Z" : null,
    stage: i === 788 ? ("lost" as const) : large[0].stage,
  }));
  req.mockResolvedValueOnce({ ...first, rows: [{ ...hits[0], id: "p789" }] });
  render(queue(roster));
  expect(await screen.findByText("Project 789")).toBeVisible();
  expect(screen.getByText(/Over 768 projects/)).toBeVisible();
  expect(body(0).order).toBe("deadline");
  expect(body(0).candidates[0]).toBe("p789");
  expect(body(0).candidates).not.toContain("p788");
  expect(body(0).candidates).toHaveLength(768);
  expect(req).toHaveBeenCalledTimes(1);
});

it("opens the selected alert's authorised workflow even when the top alert belongs to another team", async () => {
  const open = vi.fn();
  req.mockResolvedValueOnce({
    rows: [
      {
        ...rows[0],
        flags: ["overdue", "lot_fill"],
        alert_tools: { overdue: "work", lot_fill: "bidroom" },
      },
    ],
    server_time: stamp,
  });
  render(
    <DailyQueue
      {...props}
      zone="Asia/Singapore"
      open={open}
      projects={projects}
    />,
  );
  expect(await screen.findByRole("button", { name: "Overview" })).toBeVisible();
  fireEvent.change(screen.getByLabelText("Filter by alert on this page"), {
    target: { value: "lot_fill" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Bid review" }));
  expect(open).toHaveBeenCalledWith("One", "bidroom");
  expect(req).toHaveBeenCalledTimes(1);
});

it("announces a personal change and returns focus to the moved project", async () => {
  req
    .mockResolvedValueOnce({ rows, server_time: stamp })
    .mockResolvedValueOnce({ ...rows[2], focus: "pin" })
    .mockResolvedValueOnce({
      rows: [rows[0], { ...rows[2], focus: "pin" }, rows[1]],
      server_time: stamp,
    });
  render(
    <DailyQueue
      {...props}
      zone="Asia/Singapore"
      open={vi.fn()}
      projects={projects}
    />,
  );
  const pin = (await screen.findAllByText("Pin"))[2];
  pin.focus();
  fireEvent.click(pin);
  expect(await screen.findByText("Pinned for you only.")).toBeVisible();
  // The status renders before the effect that restores focus after a refresh.
  await waitFor(() => {
    const moved = screen.getByRole("group", { name: "Three" });
    expect(
      within(moved).getByRole("button", { name: "Overview" }),
    ).toHaveFocus();
  });
});

it("does not take focus back when the user leaves during a priority refresh", async () => {
  const refreshed = {
    rows: [rows[0], { ...rows[2], focus: "pin" }, rows[1]],
    server_time: stamp,
  };
  let finish!: (page: typeof refreshed) => void;
  req
    .mockResolvedValueOnce({ rows, server_time: stamp })
    .mockResolvedValueOnce({ ...rows[2], focus: "pin" })
    .mockImplementationOnce(
      () =>
        new Promise<typeof refreshed>((resolve) => {
          finish = resolve;
        }),
    );
  render(
    <>
      <button type="button">Outside queue</button>
      <DailyQueue
        {...props}
        zone="Asia/Singapore"
        open={vi.fn()}
        projects={projects}
      />
    </>,
  );
  const pin = (await screen.findAllByText("Pin"))[2];
  pin.focus();
  fireEvent.click(pin);
  await waitFor(() => expect(req).toHaveBeenCalledTimes(3));
  const outside = screen.getByRole("button", { name: "Outside queue" });
  outside.focus();
  await act(async () => finish(refreshed));
  expect(screen.getByText("Pinned for you only.")).toBeVisible();
  expect(screen.getByRole("group", { name: "Three" })).toBeVisible();
  expect(outside).toHaveFocus();
});

it("rechecks seen rows, conceals stale results and restarts the same roster on change", async () => {
  const checkpoint = { stamp: "a".repeat(64), issued_at: stamp };
  req
    .mockResolvedValueOnce({ ...first, checkpoint })
    .mockRejectedValueOnce(
      new CommercialApiError(409, { code: "practice_refresh" }),
    )
    .mockResolvedValueOnce(first);
  render(queue());
  expect(await screen.findByText("Project 14")).toBeVisible();
  fireEvent.click(screen.getByText("Next"));
  const restart = await screen.findByRole("button", {
    name: "Recheck from start",
  });
  expect(body(1).checkpoint).toEqual({
    ...checkpoint,
    reviewed: first.rows.map((r) => r.id),
  });
  expect(screen.queryAllByRole("listitem")).toHaveLength(0);
  await waitFor(() => expect(restart).toHaveFocus());
  fireEvent.click(restart);
  expect(await screen.findByText("Project 14")).toBeVisible();
  expect(body(2)).toEqual(body(0));
});

it("keeps the deadline calendar scoped to the current visible page", async () => {
  req
    .mockResolvedValueOnce(first)
    .mockResolvedValueOnce({
      rows: hits.slice(12),
      server_time: stamp,
      more: false,
    });
  render(queue());
  const firstTab = await screen.findByText("Deadline calendar");
  const summary = firstTab.closest("summary")!;
  fireEvent.click(summary);
  const panel = summary.closest("details")!;
  expect(await within(panel).findByText("Project 14")).toBeVisible();
  expect(within(panel).queryByText("Project 0")).toBeNull();
  fireEvent.click(screen.getByText("Next"));
  await screen.findByText("Project 0");
  expect(panel).not.toBeInTheDocument();
  expect(screen.queryByText("Project 14")).toBeNull();
});
