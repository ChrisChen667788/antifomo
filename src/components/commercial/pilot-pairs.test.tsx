import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, it, expect, vi } from "vitest";
import { PilotPairs } from "./pilot-pairs";
const props = {
  path: "/pilot/id",
  token: "test",
  projects: [["op", "模拟项目"]] as [string, string][],
  manager: false,
  confirmed: true,
  active: true,
  editable: true,
  onForbidden: vi.fn(),
  onExpired: vi.fn(),
};
const task = {
  task_ref: "T001",
  view: "author",
  pair_id: "P001",
  arm: "local",
  brief: "原始案情",
  lot: "A01",
  opportunity_id: "op",
  deliverable: "投标偏离表",
  outcome: "assigned",
  done: false,
};
const stats = {
  assigned: 8,
  people: 4,
  completed: 6,
  abandoned: 1,
  failed: 1,
  unjudged: 0,
  qualified: 5,
  disputed: 1,
  pairs: 2,
  paired_people: 2,
  help_count: 4,
  returned: 1,
  novices: {
    sales: { qualified: 3, people: 4 },
    sa: { qualified: 2, people: 4 },
  },
};
const reviews = [
  { verdict: "pass", reason: "依据齐全" },
  { verdict: "fail", reason: "缺条件" },
];
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
const setup = (items: unknown[], panel: object = {}, auth: object = {}) => {
  const sent: Record<string, unknown>[] = [];
  const mock = vi.fn(async (url: string, init: RequestInit) => {
    expect(url).toContain("/pilot/id/paired-tasks");
    if (init.method === "POST") sent.push(JSON.parse(String(init.body)));
    return Response.json({
      items,
      revision: 4,
      can_assign: false,
      paused: false,
      cohort_id: "test",
      summary: null,
      ...panel,
    });
  });
  vi.stubGlobal("fetch", mock);
  render(<PilotPairs {...props} {...auth} />);
  fireEvent.click(screen.getByText("双题演练与独立复核"));
  return { sent, mock };
};
const change = (name: string, value: string) =>
  fireEvent.change(screen.getByLabelText(name), { target: { value } });
it("四岗确认之前不读取试题", async () => {
  const { mock } = setup([task], {}, { active: false });
  await screen.findByText(/四个账号/);
  expect(mock).not.toHaveBeenCalled();
  expect(screen.queryByText("原始案情")).toBeNull();
});
it("负责人首次分配逐岗熟练度与冻结组号", async () => {
  const { sent } = setup(
    [],
    { revision: 0, cohort_id: null, can_assign: true },
    { manager: true, confirmed: false },
  );
  await screen.findByText("分配双题");
  change("演练组编号", "north");
  for (const key of ["销售", "售前", "交付", "服务"])
    change(key + "熟练度", key === "销售" ? "new" : "experienced");
  fireEvent.click(screen.getByText("分配双题"));
  await waitFor(() =>
    expect(sent[0]).toMatchObject({
      action: "assign",
      cohort_id: "north",
      experience: {
        sales: "new",
        sa: "experienced",
        delivery: "experienced",
        service: "experienced",
      },
      expected_revision: 0,
      idempotency_key: expect.any(String),
    }),
  );
});
it("退回后允许重提，第一题未完成时不展示第二题，放弃记原因和求助", async () => {
  const { sent } = setup(
    [
      { ...task, outcome: "returned" },
      { ...task, task_ref: "T002", brief: "下一题" },
    ],
    { summary: stats },
  );
  fireEvent.click(await screen.findByText(/投标偏离表/));
  expect(
    screen.getByText(
      /办理编号 T001 · 对照组编号 P001 · 本地方案 · 项目 模拟项目/,
    ),
  ).toBeTruthy();
  expect(screen.queryByText("下一题")).toBeNull();
  expect(screen.queryByLabelText("演练汇总")).toBeNull();
  change("办理结果", "abandoned");
  change("本次标包编号", "A01");
  change("求助次数", "2");
  fireEvent.click(screen.getByText("再次提交本题"));
  expect(sent).toHaveLength(0);
  change("异常或退回原因", "范围不足");
  fireEvent.click(screen.getByText("再次提交本题"));
  await waitFor(() =>
    expect(sent[0]).toMatchObject({
      action: "submit",
      task_ref: "T001",
      outcome: "abandoned",
      reason: "范围不足",
      help_count: 2,
      lot: "A01",
      expected_revision: 4,
    }),
  );
  expect(sent[0].product).toBeUndefined();
});
it("接手人只见产物，不提前给原案情、评分或者参考答案", async () => {
  const { sent } = setup([
    {
      ...task,
      view: "receiver",
      product: "现场产物",
      standard: ["标准答案"],
      reviews,
      matches: { owner: true },
    },
  ]);
  fireEvent.click(await screen.findByText(/接手复述 · 1/));
  fireEvent.click(screen.getByText(/投标偏离表/));
  expect(screen.getByText("现场产物")).toBeTruthy();
  expect(document.body.textContent).not.toMatch(
    /原始案情|标准答案|缺条件|T001|模拟项目|经办人 · 一致/,
  );
  change("下一动作", "重跑");
  change("必须停下的条件", "未核实");
  change("经办人", "模拟接手");
  change("办理日期", "2026-12-15");
  fireEvent.click(screen.getByText("提交接手复述"));
  await waitFor(() =>
    expect(sent[0]).toMatchObject({
      action: "retell",
      owner: "模拟接手",
      due_on: "2026-12-15",
      next_action: "重跑",
      stop_condition: "未核实",
    }),
  );
});
it("盲评前不露对方意见，错包评分必填依据", async () => {
  const { sent } = setup([
    {
      ...task,
      view: "judge",
      product: "交接物",
      standard: ["核对原件"],
      reviews,
    },
  ]);
  fireEvent.click(await screen.findByText(/独立盲评 · 1/));
  fireEvent.click(screen.getByText(/投标偏离表/));
  expect(screen.getByText("核对原件")).toBeTruthy();
  expect(document.body.textContent).not.toMatch(/原始案情|缺条件|T001/);
  change("评审结论", "wrong_lot");
  fireEvent.click(screen.getByText("提交独立评分"));
  expect(sent).toHaveLength(0);
  change("独立评分依据", "标包不符");
  fireEvent.click(screen.getByText("提交独立评分"));
  await waitFor(() =>
    expect(sent[0]).toMatchObject({
      action: "score",
      verdict: "wrong_lot",
      reason: "标包不符",
    }),
  );
});
it("争议保留两份原意见，作者看到接手差异，暂停禁止续写", async () => {
  setup(
    [
      {
        ...task,
        done: true,
        outcome: "completed",
        reviews,
        disputed: true,
        matches: { owner: false, next_action: true },
      },
      { ...task, task_ref: "t2", view: "receiver", product: "其他产物" },
    ],
    { paused: true, summary: stats },
    { manager: true },
  );
  await screen.findByText(/本组已暂停/);
  expect(
    screen.getByText(/完成 6 \/ 8（75.0%） · 放弃 1 \/ 8（12.5%）/),
  ).toBeTruthy();
  expect(screen.getByText("3 / 4（75.0%）")).toBeTruthy();
  expect(screen.getByText("2 / 4（50.0%）")).toBeTruthy();
  expect(screen.getByText(/转评审负责人/)).toBeTruthy();
  expect(screen.getByText(/缺条件/)).toBeTruthy();
  expect(screen.getByText(/经办人 · 待核/)).toBeTruthy();
  fireEvent.click(screen.getByText(/接手复述 · 1/));
  expect(screen.queryByText("提交接手复述")).toBeNull();
});
