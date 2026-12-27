import { cleanup, render, screen, fireEvent } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { DailySchedule } from "./daily-schedule";
import { schedule } from "./daily-schedule-data";
import { allocate, freshDraft } from "./daily-budget-data";

afterEach(cleanup);
const now = "2026-01-01T08:00:00+08:00";
const projects = [
  { id: "a", title: "投标", deadline: "2026-01-01T08:15:00+08:00" },
  { id: "b", title: "合同", deadline: "2026-01-01T11:00:00+08:00" },
  { id: "c", title: "回访" },
];
const data = schedule(projects, "Asia/Shanghai", now)!;
it("counts spare minutes only once, warns if a task would run late and tries the next fitting item", () => {
  const result = allocate(data, {
    ...freshDraft(data),
    capacity: "55",
    durations: new Map([["c", "20"]]),
  });
  expect(result.tasks.map((task) => task.status)).toEqual([
    "allocated",
    "overflow",
    "allocated",
  ]);
  expect(result.used).toBe(50);
  expect(result.tasks[0].atRisk).toBe(true);
});
it.each(["-1", "1.3", "45e2", "", "1441"])(
  "rejects invalid minute drafts %s",
  (capacity) => {
    expect(allocate(data, { ...freshDraft(data), capacity }).valid).toBe(false);
  },
);
it("does not touch deadlines while manually moving and restoring tasks", () => {
  const before = JSON.stringify(projects);
  const open = vi.fn();
  const { rerender } = render(
    <DailySchedule
      projects={projects}
      now={now}
      zone="Asia/Shanghai"
      lang="zh"
      open={open}
    />,
  );
  fireEvent.click(screen.getByText("跟进时间预算"));
  const cap = screen.getByLabelText("今日可用分钟");
  fireEvent.change(cap, { target: { value: "30" } });
  expect(screen.getByText("预计完成时已超期")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "优先安排 · 合同" }));
  expect(screen.queryByText("预计完成时已超期")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "改排明天 · 投标" }));
  expect(screen.getByText("改排日期晚于实际截止日")).toBeVisible();
  const date = screen.getByLabelText("跟进日期 · 投标");
  expect(date).toHaveValue("2026-01-02");
  fireEvent.change(date, { target: { value: "2026-01-05" } });
  fireEvent.click(screen.getByRole("button", { name: "撤销" }));
  expect(date).toHaveValue("2026-01-02");
  fireEvent.click(screen.getByRole("button", { name: "改回今天 · 投标" }));
  expect(screen.queryByLabelText("跟进日期 · 投标")).toBeNull();
  expect(JSON.stringify(projects)).toBe(before);
  expect(open).not.toHaveBeenCalled();
  rerender(
    <DailySchedule
      projects={projects.slice(1)}
      now={now}
      zone="Asia/Shanghai"
      lang="zh"
      open={open}
    />,
  );
  fireEvent.click(screen.getByText("跟进时间预算"));
  expect(screen.getByLabelText("今日可用分钟")).toHaveValue(120);
  expect(screen.queryByText("投标")).toBeNull();
});
