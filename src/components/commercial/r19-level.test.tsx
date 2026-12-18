import { it, expect, vi, afterEach } from "vitest";
import { fireEvent, screen, render, cleanup } from "@testing-library/react";
import { LevelPanel } from "./r19-level-panel";
import { type Job, level, levelBrief } from "./r19-level";
afterEach(cleanup);
const calendar = {
  anchor: "2027-03-26",
  week: [1, 2, 3, 4, 5],
  daily: new Map([
    ["a", 8],
    ["b", 8],
  ]),
  exceptions: [],
};
const job: Job = {
  id: "1",
  title: "模拟环境",
  effort: 1,
  days: 1,
  before: [],
  owner: "a",
};
const another = { ...job, id: "2", title: "并发压测" };
it("2.236.1/.2 shared capacity exposes contention separately from calendar", () => {
  const r = level([job, another], calendar);
  expect(r).toMatchObject({
    floor: 1,
    freeDays: 3,
    days: 4,
    deadline: "2027-03-30",
    owners: [{ bottleneck: 1, minutes: 960, available: 960 }],
  });
  expect(level([job, { ...another, owner: "b" }], calendar)).toMatchObject({
    days: 3,
  });
  expect(
    level(
      [
        { ...job, effort: 0.25 },
        { ...another, effort: 0.75 },
      ],
      calendar,
    ),
  ).toMatchObject({ days: 3, owners: [{ bottleneck: 0 }] });
  expect(level([{ ...job, effort: undefined }], calendar)).toHaveProperty(
    "error",
  );
  expect(level([{ ...job, owner: "unknown" }], calendar)).toHaveProperty(
    "error",
  );
});
it("2.237.1/.2 reduces daily capacity and overrides workdays by person and date", () => {
  const small = { ...calendar, daily: new Map([["a", 4]]) };
  const half = { owner: "a", day: "2027-03-29", hours: 0 };
  expect(level([job], small)).toMatchObject({ days: 4 });
  expect(level([job], { ...small, exceptions: [half] })).toMatchObject({
    days: 5,
  });
  expect(
    level([job], {
      ...small,
      exceptions: [{ ...half, day: "2027-03-28", hours: 8 }],
    }),
  ).toMatchObject({ days: 2 });
  for (const exceptions of [
    [half, half],
    [{ ...half, hours: 0.1 }],
    [{ ...half, day: "2027-02-30" }],
    [{ ...half, owner: "b" }],
  ]) {
    expect(level([job], { ...calendar, exceptions })).toHaveProperty("error");
  }
  expect(level([job], { ...small, daily: new Map([["a", 0]]) })).toHaveProperty(
    "error",
  );
});
it("2.238.1/.2 prioritizes critical predecessor, respects original lower bounds and tiny effort", () => {
  const r = level(
    [job, another, { ...job, id: "3", days: 4, owner: "b", before: ["2"] }],
    calendar,
  );
  expect(r).toMatchObject({
    days: 7,
    priorityDays: 7,
    inputDays: 8,
    method: "关键项优先",
  });
  expect(level([{ ...job, effort: 0.0001 }], calendar)).toMatchObject({
    slots: [{ minutes: 1 }],
  });
  expect(level([{ ...job, effort: 0 }], calendar)).toMatchObject({
    days: 1,
    slots: [],
  });
  expect(level([{ ...job, days: 800 }], calendar)).toHaveProperty("error");
});
it("2.239.1/.2 pin, daily detail and anonymous readback", async () => {
  render(
    <LevelPanel
      tasks={[job, another]}
      people={[
        { user_id: "a", name: "甲" },
        { user_id: "b", name: "乙" },
      ]}
      anchor={calendar.anchor}
      limit="3"
      jump={vi.fn()}
    />,
  );
  fireEvent.click(screen.getByText(/人员排期/));
  fireEvent.click(await screen.findByText("记下本轮排期"));
  fireEvent.change(screen.getByLabelText("并发压测 试排负责人"), {
    target: { value: "b" },
  });
  expect(screen.getByRole("status").textContent).toContain("提前 1 天");
  expect(screen.getByLabelText("逐日检查投入")).toBeTruthy();
  const r = level([job, another], calendar);
  if ("error" in r) throw Error();
  expect(levelBrief(r, "3")).not.toContain("模拟环境");
  expect(levelBrief(r, "3")).toContain("超过上限 1 天");
});
