import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { ProjectProps } from "./project-tools";
import { R7ServicePanel } from "./r7-service-panel";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
const user = "service";
const props: ProjectProps = {
  token: "isolated",
  userId: user,
  persona: "service",
  space: { space_id: "space", name: "内测空间", role: "editor" },
  opportunity: { id: "original" } as ProjectProps["opportunity"],
  assignees: [],
  onExpired: vi.fn(),
  onForbidden: vi.fn(),
};
const pin = {
  delivery_id: "d",
  revision: 3,
  purpose: "service",
  item_id: "i",
  title: "现场吞吐",
  criteria: "约定场景通过",
  owner_id: user,
};
const funnel = {
  accepted: 0,
  proposed: 0,
  returned: 0,
  won: 0,
  lost: 0,
  won_per_accepted: null,
};
const ticket = {
  id: "case",
  revision: 6,
  data: {
    title: "支持工单",
    owner_id: user,
    contract_ref: "AB-1",
    contract: { id: "a", revision: 2 },
    reviews: [],
    expansions: [],
    r7_followup: {
      reason: "客户等待新驱动",
      action: "周一复验",
      due_on: "2026-11-30",
      status: "pending",
    },
    r7_replies: [],
  },
  diagnosis: {
    state: "overdue",
    remaining_minutes: -5,
    waiting_minutes: 30,
    due_at: "2026-11-27T09:30:00+08:00",
  },
};
function fixture(data: unknown) {
  const writes: { path: string; body: Record<string, unknown> }[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: RequestInfo | URL, options?: RequestInit) => {
      if (options?.method === "POST") {
        writes.push({
          path: String(url),
          body: JSON.parse(String(options.body)),
        });
        return Response.json({});
      }
      return Response.json(data);
    }),
  );
  return writes;
}
function change(label: string, value: string) {
  fireEvent.change(screen.getByLabelText(label), { target: { value } });
}

it("submits a fractional target pinned to the exact frozen item", async () => {
  const writes = fixture({ scopes: [pin], metrics: [], cases: [], funnel });
  render(<R7ServicePanel {...props} />);
  fireEvent.click(await screen.findByText("为冻结承诺登记指标"));
  change("冻结范围", "d/3/service/i");
  change("指标名称", "吞吐率");
  change("判定条件", "at_least");
  change("目标值", "42.5");
  change("计量单位", "请求/秒");
  fireEvent.click(screen.getByRole("button", { name: "登记目标" }));
  await waitFor(() => expect(writes).toHaveLength(1));
  expect(writes[0].path).toMatch(/original\/fulfillment\/metrics$/);
  expect(writes[0].body).toMatchObject({
    scope: { delivery_id: "d", revision: 3, purpose: "service", item_id: "i" },
    expected_revision: 0,
    target: 42.5,
    unit: "请求/秒",
  });
});
it("shows pinned contractual overdue status and logs the actual customer reply against the case revision", async () => {
  const writes = fixture({ scopes: [], metrics: [], cases: [ticket], funnel });
  render(<R7ServicePanel {...props} />);
  fireEvent.click(screen.getByRole("button", { name: "合同履约" }));
  expect(
    await screen.findByText(/AB-1 · 固定修订 2 · 已超时/),
  ).toBeInTheDocument();
  expect(screen.getByText(/周一复验/)).toBeInTheDocument();
  change("回访场次或记录编号", "电话 07");
  change("客户实际反馈", "复验完成并已恢复");
  fireEvent.click(screen.getByRole("button", { name: "保存客户回访" }));
  await waitFor(() =>
    expect(writes[0]?.body).toMatchObject({
      expected_revision: 6,
      conversation: "电话 07",
      feedback: "复验完成并已恢复",
    }),
  );
  expect(writes[0].path).toMatch(/fulfillment\/cases\/case\/replies$/);
});
it("lets only the assigned sales operator record a terminal outcome with a selected reply", async () => {
  const reply = {
    id: "actual",
    conversation: "回访 5",
    feedback: "客户已签续约单",
  };
  const candidate = {
    id: "candidate",
    status: "accepted",
    owner_id: "sales",
    department: "研发部",
    value: "扩容",
    next_step: "核对签章",
    counterevidence: "预算流程",
    opportunity_id: "new",
  };
  const writes = fixture({
    scopes: [],
    metrics: [],
    cases: [
      {
        ...ticket,
        data: { ...ticket.data, r7_replies: [reply], expansions: [candidate] },
      },
    ],
    funnel: { ...funnel, accepted: 1, won_per_accepted: 0 },
  });
  const view = render(<R7ServicePanel {...props} />);
  fireEvent.click(screen.getByRole("button", { name: "续约结果" }));
  expect(await screen.findByText(/接手后成交率 0.0%/)).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "核对阶段并结案" })).toBeNull();
  view.rerender(<R7ServicePanel {...props} userId="sales" persona="sales" />);
  change("客户回访依据", "actual");
  change("关联商机终态", "won");
  change("结案原因", "客户签署扩容合同");
  fireEvent.click(screen.getByRole("button", { name: "核对阶段并结案" }));
  await waitFor(() =>
    expect(writes[0]?.body).toMatchObject({
      expected_revision: 6,
      reply_id: "actual",
      candidate_id: "candidate",
      outcome: "won",
    }),
  );
  expect(writes[0].path).toMatch(/fulfillment\/cases\/case\/outcomes$/);
});

it("reads revision history and hides independent verification from the person who submitted the sample", async () => {
  const metric = {
    id: "metric",
    revision: 2,
    owner_id: user,
    criteria: "约定场景通过",
    commitment: "接口等待",
    sample_current: true,
    data: {
      state: "awaiting_review",
      metric: "耗时",
      target: 20,
      comparison: "at_most",
      unit: "ms",
      sample: {
        observed: 18,
        delta: -2,
        author: user,
        environment: "本地集成台",
        at: "2026-11-12T09:00:00+08:00",
        evidence: { quote: "本机记录 18 ms" },
      },
    },
  };
  const handler = vi.fn(async (url: RequestInfo | URL) =>
    Response.json(
      String(url).endsWith("/history")
        ? {
            items: [
              {
                ...metric,
                revision: 1,
                data: {
                  ...metric.data,
                  state: "awaiting_sample",
                  sample: null,
                },
              },
              metric,
            ],
          }
        : { scopes: [], metrics: [metric], cases: [], funnel },
    ),
  );
  vi.stubGlobal("fetch", handler);
  render(<R7ServicePanel {...props} />);
  fireEvent.click(
    await screen.findByRole("button", { name: "查看实测与复验历史" }),
  );
  await waitFor(() =>
    expect(screen.getByText(/修订 2 · 待独立核实/)).toBeInTheDocument(),
  );
  expect(screen.getByText(/修订 1 · 待实测/)).toBeInTheDocument();
  expect(screen.getByText(/已提交，待另一人复验/)).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "保存核实意见" })).toBeNull();
  expect(
    handler.mock.calls.some(([url]) =>
      String(url).endsWith("/metrics/metric/history"),
    ),
  ).toBe(true);
});

it("does not silently select another ticket when the requested ticket has been removed", async () => {
  fixture({ scopes: [], metrics: [], cases: [ticket], funnel });
  render(<R7ServicePanel {...props} initialCaseId="removed" />);
  expect(await screen.findByRole("status")).toHaveTextContent(
    /正在读取|所选工单/,
  );
  await screen.findByText("所选工单已不可用，请从当前列表重新选择。");
  expect(screen.queryByText(/AB-1 · 固定修订/)).toBeNull();
  change("服务工单", ticket.id);
  expect(screen.getByText(/AB-1 · 固定修订/)).toBeInTheDocument();
});
it("keeps an editable draft on conflict, compares the refreshed revision and submits it only on request", async () => {
  let revision = 6;
  const writes: Record<string, unknown>[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (_url: RequestInfo | URL, init?: RequestInit) => {
      if (init?.method === "POST") {
        writes.push(JSON.parse(String(init.body)));
        if (writes.length === 1) {
          revision = 7;
          return Response.json(
            { detail: "Revision conflict" },
            { status: 409 },
          );
        }
        return Response.json({ revision: 8 });
      }
      return Response.json({
        scopes: [],
        metrics: [],
        cases: [{ ...ticket, revision }],
        funnel,
      });
    }),
  );
  render(<R7ServicePanel {...props} initialCaseId={ticket.id} />);
  await screen.findByText(/AB-1 · 固定修订/);
  change("回访场次或记录编号", "访谈 A");
  change("客户实际反馈", "有新验收要求");
  fireEvent.click(screen.getByRole("button", { name: "保存客户回访" }));
  expect(await screen.findByText(/原记录已更新/)).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "重新读取并比对记录" }));
  await waitFor(() =>
    expect(
      screen.queryByRole("button", { name: "重新读取并比对记录" }),
    ).toBeNull(),
  );
  expect(screen.getByLabelText("客户实际反馈")).toHaveValue("有新验收要求");
  expect(writes).toHaveLength(1);
  fireEvent.click(screen.getByRole("button", { name: "保存客户回访" }));
  expect(await screen.findByText(/当前修订 8/)).toBeInTheDocument();
  expect(writes.map((w) => w.expected_revision)).toEqual([6, 7]);
});

it("shows the pinned stopped clock separately from the revisable customer plan and treats missing terms as unknown", async () => {
  const { WorkbenchEditionProvider } = await import("./workbench-edition");
  const paused = {
    ...ticket,
    clocks: { remaining_minutes: 380, overdue: false },
    data: {
      ...ticket.data,
      state: "waiting",
      pause_while_waiting: true,
      events: [{ action: "wait", note: "联调窗口待确认" }],
    },
    diagnosis: {
      ...ticket.diagnosis,
      state: "paused",
      remaining_minutes: 380,
      due_at: null,
      followup_status: "pending",
    },
  };
  const withoutTerms = {
    ...paused,
    id: "unbound",
    data: {
      ...paused.data,
      title: "未绑合同的旧工单",
      contract: null,
      contract_ref: "",
      sla_minutes: 8,
      state: "open",
      r7_followup: null,
    },
    clocks: { remaining_minutes: -5, overdue: true },
    diagnosis: { ...paused.diagnosis, state: "overdue" },
  };
  const writes = fixture({
    scopes: [],
    metrics: [],
    cases: [paused, withoutTerms],
    funnel,
  });
  render(
    <WorkbenchEditionProvider value>
      <R7ServicePanel {...props} initialCaseId="case" />
    </WorkbenchEditionProvider>,
  );
  expect(
    await screen.findByRole("table", { name: "本项目服务工单" }),
  ).toBeInTheDocument();
  expect(screen.getAllByText("已暂停 · 暂停时余 6 小时 20 分")).toHaveLength(2);
  expect(screen.getByText("时限未知 · 缺适用合同")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "未绑合同的旧工单" }));
  expect(screen.getAllByText("时限未知 · 缺适用合同")).toHaveLength(2);
  expect(screen.queryByText(/已超时 5 分钟/)).toBeNull();
  expect(
    screen.getByRole("button", { name: "核对工单与合同规则" }),
  ).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "支持工单" }));
  expect(writes).toHaveLength(0);
  change("回访日期", "2026-12-04");
  fireEvent.click(screen.getByRole("button", { name: "保存回访安排" }));
  await waitFor(() =>
    expect(writes[0]?.body).toMatchObject({
      plan: "reschedule",
      expected_revision: 6,
      due_on: "2026-12-04",
    }),
  );
});

it("presents frozen items even before targets exist and distinguishes a returned sales decision from a pending one", async () => {
  const { WorkbenchEditionProvider } = await import("./workbench-edition");
  fixture({
    scopes: [pin],
    metrics: [],
    cases: [
      {
        ...ticket,
        clocks: { remaining_minutes: null, overdue: null },
        data: {
          ...ticket.data,
          expansions: [
            {
              id: "exp",
              department: "信息处",
              owner_id: "sales",
              status: "returned",
              proposed_by: user,
              reply_id: "reply",
              decision_reason: "缺少范围",
              next_step: "请确认范围",
            },
          ],
          r7_replies: [
            { id: "reply", conversation: "电话 17", feedback: "有二期需求" },
          ],
        },
      },
    ],
    funnel,
  });
  render(
    <WorkbenchEditionProvider value>
      <R7ServicePanel {...props} />
    </WorkbenchEditionProvider>,
  );
  expect(
    await screen.findByRole("region", { name: "待登记指标的冻结承诺" }),
  ).toHaveTextContent("约定场景通过");
  fireEvent.click(screen.getByRole("button", { name: "续约结果" }));
  const receipts = screen.getByRole("region", { name: "续约交接回执" });
  for (const value of [
    "信息处 · 销售已退回",
    "电话 17 · 有二期需求",
    "缺少范围",
    "请确认范围",
    "支持工单",
  ])
    expect(receipts).toHaveTextContent(value);
});
