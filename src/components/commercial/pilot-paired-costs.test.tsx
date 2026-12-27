import {
  cleanup,
  fireEvent,
  render,
  screen,
  within,
  waitFor,
} from "@testing-library/react";
import { afterEach, it, expect, vi } from "vitest";
import { PairedCosts } from "./pilot-paired-costs";
const props = {
  token: "test",
  cohort: "group",
  path: "/pilot/id",
  onForbidden: vi.fn(),
  onExpired: vi.fn(),
};
const scope = { role: "sa", experience: "new", arm: "local", missing: [] };
const row = {
  ...scope,
  assigned: 3,
  qualified: 2,
  failed: 1,
  abandoned: 0,
  disputed: 0,
  minutes: 10,
  shifted_minutes: 4,
  waiting: 7,
  unit_minutes: 5,
  total_fen: 700,
  unit_fen: 350,
  known_fen: 700,
  duplicates: 1,
  details: [
    {
      task_ref: "F1",
      outcome: "failed",
      minutes: 2,
      qualified: false,
      events: 2,
      pair_key: "abcd1234",
      actual_path: "local",
      attempts: 2,
      help_count: 1,
      order: 1,
      missing: [],
    },
  ],
};
const comparison = { ...scope, pairs: 2, base: "baseline", saving_pct: 37.5 };
const payload = {
  cohort_id: "group",
  digest: "a".repeat(64),
  groups: [row],
  comparisons: [comparison],
  unmatched_logs: 1,
  eligible_for_review: false,
  external_actions: 0,
};
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
const open = async (extra: object = {}) => {
  const mock = vi.fn(async (url: string, init: RequestInit) => {
    expect(url).toContain("/pilot/id/paired-costs");
    expect(init.method ?? "GET").toBe("GET");
    return Response.json({ ...payload, ...extra });
  });
  vi.stubGlobal("fetch", mock);
  render(<PairedCosts {...props} />);
  expect(mock).not.toHaveBeenCalled();
  fireEvent.click(screen.getByText("配对成本与跨岗投入"));
  await waitFor(() => expect(mock).toHaveBeenCalledTimes(1));
  return mock;
};
it("按等质配对分列净节时和负值，演练无启用操作", async () => {
  const mock = await open({
    comparisons: [
      comparison,
      { ...comparison, base: "local", arm: "enhanced", saving_pct: -12.5 },
    ],
  });
  expect(await screen.findByText(/净节时 37.5%/)).toBeTruthy();
  expect(screen.getByText(/额外投入 12.5%/)).toBeTruthy();
  expect(screen.queryByText(/回收期|净节时 -/)).toBeNull();
  expect(screen.queryByRole("button", { name: /启用/ })).toBeNull();
  expect(mock).toHaveBeenCalledTimes(1);
});
it("失败与重复凭据可以展开核对，700 分分摊两份合格产物", async () => {
  await open();
  await screen.findByText("7.00 元");
  expect(
    screen.getByText(/实际路径 原生工作台 · 提交 2 次 · 求助 1 次/),
  ).toBeTruthy();
  expect(screen.getByText("3.50 元")).toBeTruthy();
  fireEvent.click(screen.getByText(/失败 1 · 放弃 0/));
  expect(
    screen.getByText(/其他岗位投入 4 人分钟.*去重剔除费用凭据 1 行/),
  ).toBeTruthy();
  expect(
    screen.getByText(/F1 · 失败 · 未计入合格 · 2 行有效工时/),
  ).toBeTruthy();
});
it("缺费率、零分母保留未知，真零费用仍为 0，岗位筛选隔离", async () => {
  await open({
    groups: [
      { ...row, total_fen: null, unit_fen: null, missing: ["工时单价待核"] },
      {
        ...row,
        role: "service",
        qualified: 0,
        total_fen: 0,
        unit_fen: null,
        minutes: 0,
        unit_minutes: null,
        known_fen: 0,
        details: [],
      },
    ],
    comparisons: [
      { ...comparison, saving_pct: null, pairs: 0, missing: ["无基线"] },
    ],
  });
  await screen.findByText(/已知 7.00 元/);
  expect(screen.getByText("0.00 元")).toBeTruthy();
  expect(screen.getByText(/净节时未知 · 无基线/)).toBeTruthy();
  fireEvent.change(screen.getByLabelText("核算岗位"), {
    target: { value: "service" },
  });
  expect(screen.queryByText(/已知 7.00 元/)).toBeNull();
  const table = screen.getByRole("table");
  expect(within(table).getAllByText("未知")).toHaveLength(2);
  expect(document.body.textContent).not.toMatch(/NaN|Infinity/);
});
it("响应与当前组不符不显示旧台账", async () => {
  await open({ cohort_id: "other" });
  expect(await screen.findByRole("alert")).toBeTruthy();
  expect(screen.queryByRole("table")).toBeNull();
  expect(screen.queryByText(/F1/)).toBeNull();
});
