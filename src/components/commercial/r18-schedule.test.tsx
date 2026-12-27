import { it, expect, vi, afterEach } from "vitest";
import { render, screen, cleanup, fireEvent } from "@testing-library/react";
import { schedule, calendarEnd, margin } from "./r18-plan";
import { ScenarioPlanner } from "./r18-schedule";
afterEach(cleanup);
const steps = [
  { id: "test", days: 4, before: ["setup", "brief"] },
  { id: "setup", days: 3, before: [] },
  { id: "brief", days: 2, before: [] },
  { id: "audit", days: 2, before: [] },
];
it("2.216.1/2.217.1 resolves an unordered merge, computes late starts and identifies both paths in a tie", () => {
  const result = schedule(steps);
  expect(result).toEqual({
    days: 7,
    windows: [
      { id: "setup", start: 0, finish: 3, slack: 0 },
      { id: "brief", start: 0, finish: 2, slack: 1 },
      { id: "audit", start: 0, finish: 2, slack: 5 },
      { id: "test", start: 3, finish: 7, slack: 0 },
    ],
  });
  const tie = schedule([...steps, { id: "extra", days: 7, before: [] }]);
  expect(
    "days" in tie && tie.windows.filter((w) => !w.slack).map((w) => w.id),
  ).toEqual(["setup", "extra", "test"]);
});
it("2.216.2 explicitly blocks cycles, unknown predecessors, missing days and unsafe dates", () => {
  for (const bad of [
    { days: 1, before: ["test"] },
    { days: undefined, before: [] },
    { days: -1, before: [] },
    { days: 0.2, before: [] },
    { days: 0, before: ["other"] },
    { days: 1, before: ["brief", "brief"] },
  ]) {
    expect(
      schedule(steps.map((t) => (t.id === "setup" ? { ...t, ...bad } : t))),
    ).toHaveProperty("error");
  }
  expect(calendarEnd("2027-02-29", 1)).toBeNull();
  expect(calendarEnd("2028-02-28", 2)).toBe("2028-03-01");
  expect(calendarEnd("9999-12-31", 1)).toBeNull();
});
it("2.217.2 keeps missing money separate from zero, handles decimals", () => {
  expect(margin("0", null)).toBe("待补估算");
  expect(margin("0", 0)).toBe("刚好用尽");
  expect(margin("3.50", 3.63)).toBe("超出 0.13");
  expect(margin("2", 1.1)).toBe("余 0.9");
  expect(margin("2.4", 1, 0)).toBe("上限无效");
});
it("2.216/217 requires a fresh dependency decision, compares, opens original and blocks cycles", () => {
  const jump = vi.fn();
  render(
    <ScenarioPlanner
      choices={[
        { id: "A", days: 2, title: "安装" },
        { id: "B", days: 3, title: "复测" },
      ]}
      estimate={{ effort: 2, cost: null }}
      jump={jump}
    />,
  );
  fireEvent.click(screen.getByText(/联排变更/));
  fireEvent.click(screen.getByLabelText(/已核对依赖/));
  fireEvent.click(screen.getByText(/设为本页/));
  fireEvent.click(screen.getByLabelText("复测 依赖 安装"));
  expect(screen.queryByText(/组合顺延/)).toBeNull();
  fireEvent.click(screen.getByLabelText(/已核对依赖/));
  expect(screen.getByText(/工期 \+2 天/)).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "安装" }));
  expect(jump).toHaveBeenCalledWith("A");
  fireEvent.click(screen.getByLabelText("安装 依赖 复测"));
  expect(screen.getByRole("alert").textContent).toMatch(/循环依赖/);
});
