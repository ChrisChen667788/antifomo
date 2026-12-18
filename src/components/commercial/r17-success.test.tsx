import { afterEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import type { Plan } from "./r12-success-fields";
import {
  HealthRecovery,
  priorities,
  recovery,
  RenewalQueue,
} from "./r17-success";
afterEach(cleanup);
const point = {
  observed_on: "2026-12-18",
  active: 28,
  eligible: 37,
  adoption: 75.68,
  successful: 96,
  requests: 100,
  reliability: 96,
  health: "amber" as const,
  evidence: "隔离演练",
};
const t = { adoption: 80, reliability: 98 };
const p = {
  id: "a",
  today: "2026-12-18",
  source: { current_revision: 1 },
  blocking: [],
  window: { status: "open", deadline: "2026-12-21", days_left: 3 },
  data: {
    title: "合成业务",
    ticket: { revision: 1 },
    targets: t,
    observations: [{ ...point, eligible: 35 }, point],
    stage: "active",
    commitments: [],
    interventions: [],
  },
} as unknown as Plan;
it("2.189 uses exact counts, distinguishes same denominator from appended traffic and detects an impossible recovery", () => {
  expect(recovery(point, t, 100)).toEqual({
    activate: 2,
    shortfall: 2,
    streak: 100,
    successes: 100,
  });
  expect(recovery(point, { ...t, reliability: 100 }, 10).streak).toBeNull();
  expect(
    recovery({ ...point, successful: 100 }, { ...t, reliability: 100 }, 10)
      .streak,
  ).toBe(0);
  expect(
    recovery(
      { ...point, successful: 97999, requests: 100000, reliability: 98 },
      t,
      1,
    ).shortfall,
  ).toBe(1);
});
it("2.189 warns on changing populations and rejects invalid inputs", () => {
  render(<HealthRecovery data={p.data} />);
  fireEvent.click(screen.getByText(/恢复目标试算/));
  expect(screen.getByText(/两期分母不同/)).toBeTruthy();
  fireEvent.change(screen.getByRole("spinbutton"), { target: { value: "99" } });
  expect(screen.getByText(/即使全部成功/)).toBeTruthy();
  fireEvent.change(screen.getByRole("spinbutton"), {
    target: { value: "1.5" },
  });
  expect(screen.getByText(/请输入 1/)).toBeTruthy();
});
const due = {
  ...p,
  id: "b",
  data: {
    ...p.data,
    title: "到期干预",
    interventions: [
      {
        owner_id: "service",
        issue: "观察",
        due_on: "2026-12-18",
        status: "submitted",
      },
    ],
  },
} as Plan;
const urgent = {
  ...p,
  id: "c",
  window: { ...p.window!, days_left: 0, deadline: "2026-12-18" },
  data: { ...p.data, title: "今日通知" },
};
it("2.190 ranks unconfirmed deadlines, open interventions and then seven-day notices, omitting completed handovers", () => {
  const ack = {
    ...urgent,
    id: "d",
    data: { ...urgent.data, notice: { acknowledged: {} } },
  } as Plan;
  const completed = { ...p, id: "e", data: { ...p.data, stage: "completed" } };
  expect(
    priorities([completed, ack, p, due, urgent]).map((x) => x.plan.id),
  ).toEqual(["c", "b", "a", "d"]);
  expect(priorities([ack])[0].urgent).toBe(false);
  expect(
    priorities([
      {
        ...due,
        data: {
          ...due.data,
          interventions: [
            { ...due.data.interventions[0], status: "confirmed" },
          ],
        },
      },
    ])[0].due,
  ).toHaveLength(0);
});
it("2.190 filters to the changed ticket and opens that exact plan", () => {
  const open = vi.fn();
  render(
    <RenewalQueue
      items={[
        urgent,
        { ...p, source: { ...p.source, current_revision: 2 } },
        due,
      ]}
      open={open}
      member={(x) => x}
    />,
  );
  fireEvent.click(screen.getByText(/续约与干预次序/));
  fireEvent.click(screen.getByText("工单有更新 1"));
  expect(screen.queryByText("今日通知")).toBeNull();
  fireEvent.click(screen.getByText("合成业务"));
  expect(open).toHaveBeenCalledWith("a");
});
