import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { R7Outcomes } from "./r7-outcomes";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it("clears earlier role observations when a new filter is pending or its date interval is invalid", async () => {
  const calls: string[] = [];
  const stats = {
    observations: 1,
    completed: 1,
    failed: 0,
    abandoned: 0,
    pairs: 1,
    slower: 1,
    unattested: 0,
    median_saved_minutes: -4,
    known_cost_fen: null,
    cost_samples: 0,
  };
  let finish!: () => void;
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: string) => {
      const url = new URL(input);
      calls.push(url.search);
      const rehearsal = url.searchParams.get("environment") === "rehearsal";
      if (rehearsal)
        await new Promise<void>((resolve) => {
          finish = resolve;
        });
      return Response.json({
        summary: stats,
        by_role: { sales: stats },
        items: rehearsal
          ? []
          : [
              {
                pilot_id: "trial",
                opportunity_id: "deal",
                role: "sales",
                outcome: "completed",
                difficulty: "routine",
                day: "2026-11-27",
                attested: true,
                saved_minutes: -4,
                missed_items: 0,
                rework_count: null,
              },
            ],
        limit: 25,
      });
    }),
  );
  const onOpen = vi.fn();
  render(
    <R7Outcomes
      token="isolated"
      space={{ space_id: "s", name: "测试空间", role: "owner" }}
      onOpen={onOpen}
      onExpired={vi.fn()}
      onForbidden={vi.fn()}
    />,
  );
  const row = await screen.findByRole("button", { name: "打开商机" });
  expect(row).toHaveAttribute(
    "data-return-focus",
    "observation-trial-deal-sales",
  );
  expect(
    screen.getByText(/节时 -4 分钟.*漏项 0.*返工 待核/),
  ).toBeInTheDocument();
  fireEvent.click(row);
  expect(onOpen).toHaveBeenCalledWith("deal");
  fireEvent.change(screen.getByLabelText("试点环境"), {
    target: { value: "rehearsal" },
  });
  await waitFor(() =>
    expect(calls.some((q) => q.includes("environment=rehearsal"))).toBe(true),
  );
  expect(screen.queryByRole("button", { name: "打开商机" })).toBeNull();
  expect(
    (screen.getByRole("button", { name: "导出筛选明细" }) as HTMLButtonElement)
      .disabled,
  ).toBe(true);
  finish();
  await screen.findByText("当前条件下暂无岗位观察。");
  fireEvent.change(screen.getByLabelText("观察始日"), {
    target: { value: "2026-11-27" },
  });
  const before = calls.length;
  fireEvent.change(screen.getByLabelText("观察止日"), {
    target: { value: "2026-01-01" },
  });
  await screen.findByRole("alert");
  expect(calls.length).toBe(before);
  finish();
});

it("keeps actual zero cost and an empty denominator distinct", async () => {
  const stats = {
    observations: 1,
    completed: 1,
    failed: 0,
    abandoned: 0,
    pairs: 0,
    slower: 0,
    unattested: 0,
    median_saved_minutes: null,
    known_cost_fen: 0,
    cost_samples: 1,
  };
  vi.stubGlobal(
    "fetch",
    vi.fn(async () =>
      Response.json({
        summary: stats,
        by_role: { sales: stats },
        items: [],
        limit: 25,
      }),
    ),
  );
  render(
    <R7Outcomes
      token="team"
      space={{ space_id: "s", name: "团队", role: "owner" }}
      onOpen={vi.fn()}
      onExpired={vi.fn()}
      onForbidden={vi.fn()}
    />,
  );
  expect(await screen.findByText("无成对样本")).toBeInTheDocument();
  expect(screen.getByRole("cell", { name: /0.00.*1 条/ })).toBeInTheDocument();
  expect(screen.getByRole("cell", { name: "0 / 1" })).toBeInTheDocument();
});
