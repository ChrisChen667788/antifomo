import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ServiceQueue } from "./service-queue";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it("clears the previous case when the refreshed queue cannot be read", async () => {
  const item = {
    id: "ticket",
    opportunity_id: "project",
    opportunity_title: "合成项目",
    baseline: { item: "可用性", revision: 1 },
    data: { title: "需核对的验收记录", owner_id: "member", state: "open" },
    clocks: { work_minutes: 0, waiting_minutes: 0, remaining_minutes: null },
  };
  const fetcher = vi
    .fn()
    .mockResolvedValueOnce(Response.json({ items: [item] }))
    .mockRejectedValueOnce(new TypeError("Connection interrupted"));
  vi.stubGlobal("fetch", fetcher);
  try {
    render(
      <ServiceQueue
        token="test"
        space={{ space_id: "space", name: "项目组", role: "owner" }}
        userId="member"
        onOpen={vi.fn()}
        onExpired={vi.fn()}
        onForbidden={vi.fn()}
      />,
    );
    expect(
      await screen.findByRole("button", { name: item.data.title }),
    ).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "刷新工单" }));
    await waitFor(() =>
      expect(
        screen.queryByRole("button", { name: item.data.title }),
      ).toBeNull(),
    );
    expect(fetcher).toHaveBeenCalledTimes(2);
    expect(screen.queryByText("当前筛选下没有工单。")).toBeNull();
  } finally {
    vi.unstubAllGlobals();
  }
});

it("distinguishes zero, paused contract time and a manually registered limit", async () => {
  const base = {
    id: "on-time",
    opportunity_id: "project",
    opportunity_title: "隔离项目",
    baseline: { item: "响应时限", revision: 2 },
    data: {
      title: "到期工单",
      owner_id: "member",
      state: "open",
      contract: { id: "contract", revision: 2 },
    },
    clocks: {
      work_minutes: 0,
      waiting_minutes: 0,
      remaining_minutes: 0,
      overdue: false,
    },
  };
  const paused = {
    ...base,
    id: "paused",
    data: {
      ...base.data,
      title: "暂停工单",
      state: "waiting",
      pause_while_waiting: true,
      events: [
        { action: "wait", note: "上一轮反馈" },
        { action: "wait", note: "客户补充验收文件" },
      ],
    },
    clocks: { ...base.clocks, remaining_minutes: 38 },
  };
  const manual = {
    ...base,
    id: "manual",
    data: { ...base.data, title: "人工登记", contract: null },
    clocks: { ...base.clocks, remaining_minutes: -6, overdue: true },
  };
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => Response.json({ items: [base, paused, manual] })),
  );
  const open = vi.fn();
  render(
    <ServiceQueue
      token="test"
      space={{ space_id: "s", name: "隔离", role: "owner" }}
      userId="member"
      onOpen={open}
      onExpired={vi.fn()}
      onForbidden={vi.fn()}
    />,
  );
  expect(await screen.findByText("剩余 0 分钟")).toBeInTheDocument();
  expect(
    screen.getByText("暂停 · 等待客户反馈 · 客户补充验收文件"),
  ).toBeInTheDocument();
  expect(screen.queryByText(/上一轮反馈/)).toBeNull();
  expect(screen.getByText("合同计时待核")).toBeInTheDocument();
  expect(screen.getByText("人工登记 · 已超时 6 分钟")).toBeInTheDocument();
  const row = screen.getByRole("button", { name: "暂停工单" });
  expect(row).toHaveAttribute("data-return-focus", "case-paused");
  fireEvent.click(row);
  expect(open).toHaveBeenCalledWith("project", "paused");
});

it("keeps scoped filter groups and recovers from an empty personal queue", async () => {
  const fetcher = vi.fn(async () => Response.json({ items: [] }));
  vi.stubGlobal("fetch", fetcher);
  render(
    <ServiceQueue
      token="test"
      space={{ space_id: "s", name: "试用", role: "owner" }}
      userId="u"
      onOpen={vi.fn()}
      onExpired={vi.fn()}
      onForbidden={vi.fn()}
    />,
  );
  const fallback = await screen.findByRole("button", {
    name: "查看团队未结工单",
  });
  expect(screen.getByRole("group", { name: "时限提醒" })).toHaveTextContent(
    "团队待首响",
  );
  fireEvent.click(fallback);
  await screen.findByText("当前筛选下没有工单。");
  expect(screen.getByRole("button", { name: "团队未结" })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  expect(screen.queryByRole("button", { name: "查看团队未结工单" })).toBeNull();
  expect(fetcher).toHaveBeenCalledTimes(2);
});
