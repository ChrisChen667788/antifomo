import { afterEach, expect, it, vi } from "vitest";
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { PortfolioPanel } from "./portfolio-panel";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
const props = {
  space: { space_id: "s", name: "隔离空间", role: "owner" as const },
  token: "test",
  onExpired: vi.fn(),
  onForbidden: vi.fn(),
  onOpen: vi.fn(),
};
it("drops previous demand notes on scope recheck, even if an older read arrives later", async () => {
  const row = {
    key: "demand",
    question: "限阅方案缺口",
    basis: "first",
    revision: 1,
    accounts: 1,
    projects: 1,
    occurrences: 2,
    sources: [],
    decision: {
      choice: "defer",
      reason: "受限项目的取舍说明",
      review_on: "2027-01-01",
      current: false,
    },
  };
  let finish!: (r: Response) => void;
  const read = vi
    .fn()
    .mockResolvedValueOnce(Response.json({ items: [row] }))
    .mockImplementationOnce(
      () =>
        new Promise<Response>((resolve) => {
          finish = resolve;
        }),
    )
    .mockResolvedValueOnce(Response.json({ items: [] }));
  vi.stubGlobal("fetch", read);
  render(<PortfolioPanel {...props} />);
  fireEvent.click(await screen.findByText(row.question));
  expect(screen.getByText(/受限项目的取舍说明/)).toBeInTheDocument();
  fireEvent.change(screen.getByLabelText("取舍理由"), {
    target: { value: "尚未提交的受限判断" },
  });
  fireEvent.focus(window);
  await waitFor(() => expect(read).toHaveBeenCalledTimes(2));
  expect(screen.queryByText(/受限项目的取舍说明/)).not.toBeInTheDocument();
  expect(
    screen.queryByDisplayValue("尚未提交的受限判断"),
  ).not.toBeInTheDocument();
  fireEvent.focus(window);
  await screen.findByText("当前可读商机尚无已登记的产品缺口。");
  await act(async () => {
    finish(Response.json({ items: [row] }));
  });
  expect(screen.queryByText(row.question)).not.toBeInTheDocument();
  read.mockResolvedValueOnce(Response.json({ items: [row] }));
  fireEvent.focus(window);
  expect(await screen.findByLabelText("取舍理由")).toHaveValue("");
});

it("restores a draft only after the same authorized demand and revision are read back", async () => {
  const row = {
    key: "one",
    question: "待核原文",
    basis: "pins",
    revision: 2,
    accounts: 1,
    projects: 1,
    occurrences: 1,
    sources: [],
    decision: null,
  };
  let finish!: (response: Response) => void;
  const read = vi
    .fn()
    .mockResolvedValueOnce(Response.json({ items: [row] }))
    .mockImplementationOnce(
      () =>
        new Promise<Response>((resolve) => {
          finish = resolve;
        }),
    )
    .mockResolvedValueOnce(
      Response.json({ items: [{ ...row, basis: "changed" }] }),
    );
  vi.stubGlobal("fetch", read);
  render(<PortfolioPanel {...props} />);
  fireEvent.click(await screen.findByText(row.question));
  fireEvent.change(screen.getByLabelText("取舍理由"), {
    target: { value: "需先对齐接口范围" },
  });
  fireEvent.change(screen.getByLabelText("下次复核日期"), {
    target: { value: "2031-05-02" },
  });
  fireEvent.focus(window);
  await waitFor(() => expect(read).toHaveBeenCalledTimes(2));
  expect(
    screen.queryByDisplayValue("需先对齐接口范围"),
  ).not.toBeInTheDocument();
  await act(async () => {
    finish(Response.json({ items: [row] }));
  });
  expect(await screen.findByLabelText("取舍理由")).toHaveValue(
    "需先对齐接口范围",
  );
  expect(screen.getByLabelText("下次复核日期")).toHaveValue("2031-05-02");
  fireEvent.focus(window);
  await waitFor(() =>
    expect(screen.getByLabelText("取舍理由")).toHaveValue(""),
  );
});
it("separates closed and undated projects, leaves their date unset and opens the exact selected project", async () => {
  const pipeline = {
    business_day: "2030-01-01",
    counts: { overdue: 0, scheduled: 0, undated: 1, closed: 1 },
    checkpoints: [],
    items: [
      {
        opportunity_id: "a",
        title: "周期结束",
        stage: "won",
        followup: "closed",
        due: null,
      },
      {
        opportunity_id: "b",
        title: "尚约时间",
        stage: "discovery",
        followup: "undated",
        due: null,
      },
    ],
  };
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string) =>
      Response.json(url.includes("/pipeline") ? pipeline : { items: [] }),
    ),
  );
  render(<PortfolioPanel {...props} />);
  fireEvent.click(screen.getByText("商机组合复盘"));
  fireEvent.click(await screen.findByRole("button", { name: "日期待定 1" }));
  fireEvent.click(screen.getByText(/查看匹配商机/));
  expect(screen.queryByText("周期结束")).not.toBeInTheDocument();
  fireEvent.click(screen.getByText("尚约时间"));
  expect(props.onOpen).toHaveBeenCalledWith("b");
});

it("discards an unsaved weekly handoff when the underlying action leaves the manager's readable queue", async () => {
  const row = {
    id: "a1",
    title: "联络采购接口人",
    project: "数据项目",
    opportunity_id: "p1",
    owner_id: null,
    blocker: "returned",
    revision: 2,
    due_at: null,
    decision: null,
    status: "returned",
  };
  const queue = {
    day: "2026-11-28",
    items: [row],
    assignees: [{ user_id: "sa", name: "方案架构师" }],
  };
  let data = queue;
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string) =>
      Response.json(url.includes("/weekly?") ? data : { items: [] }),
    ),
  );
  render(<PortfolioPanel {...props} />);
  fireEvent.click(screen.getByText("周会协调"));
  fireEvent.click(await screen.findByText(row.title));
  fireEvent.change(screen.getByLabelText("决议和下一步"), {
    target: { value: "草稿协调意见" },
  });
  fireEvent.focus(window);
  await screen.findByDisplayValue("草稿协调意见");
  data = { ...queue, items: [] };
  fireEvent.focus(window);
  await screen.findByText(/近七天也没有周会决议/);
  data = queue;
  fireEvent.focus(window);
  expect(await screen.findByLabelText("决议和下一步")).toHaveValue("");
  fireEvent.click(screen.getByText("打开项目行动"));
  expect(props.onOpen).toHaveBeenCalledWith("p1", "a1");
});

it("rechecks the current action after a competing coordination decision", async () => {
  const row = {
    id: "a2",
    title: "核实服务条件",
    project: "联合验证",
    opportunity_id: "p2",
    owner_id: null,
    blocker: "unassigned",
    revision: 1,
    due_at: null,
    decision: null,
    status: "open",
  };
  const queue = {
    day: "2026-11-28",
    total: 1,
    items: [row],
    assignees: [{ user_id: "sa", name: "陈工" }],
  };
  let committed = false;
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      if (init?.method === "POST") {
        committed = true;
        return Response.json({ detail: "revision changed" }, { status: 409 });
      }
      return Response.json(
        url.includes("/weekly?")
          ? {
              ...queue,
              items: committed
                ? [
                    {
                      ...row,
                      blocker: null,
                      owner_id: "sa",
                      revision: 2,
                      decision: "同事已安排现场核对",
                    },
                  ]
                : [row],
            }
          : { items: [] },
      );
    }),
  );
  render(<PortfolioPanel {...props} />);
  fireEvent.click(screen.getByText("周会协调"));
  fireEvent.click(await screen.findByText(row.title));
  fireEvent.change(screen.getByLabelText("协调后负责人"), {
    target: { value: "sa" },
  });
  fireEvent.change(screen.getByLabelText(/跟进日期/), {
    target: { value: "2031-05-01" },
  });
  fireEvent.change(screen.getByLabelText("决议和下一步"), {
    target: { value: "重复分派" },
  });
  fireEvent.click(screen.getByRole("button", { name: "确认分派并加入待办" }));
  await screen.findByText(/同事已安排现场核对/);
  expect(screen.queryByLabelText("决议和下一步")).not.toBeInTheDocument();
  expect(screen.getByRole("alert")).toHaveTextContent("请按最新清单处理");
});

it("周会议题跨页过滤，失效的汇总不产生下载", async () => {
  const urls: URL[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (raw: string) => {
      const url = new URL(raw, "https://example.test/");
      urls.push(url);
      if (!url.pathname.includes("/weekly"))
        return Response.json({ items: [] });
      if (url.searchParams.has("brief_digest"))
        return Response.json({ fingerprint: "changed" });
      const focus = url.searchParams.get("focus") || "all";
      return Response.json({
        items: [],
        total: 0,
        day: "2026-12-18",
        assignees: [],
        agenda: {
          focus,
          rows: focus === "all" ? 46 : 3,
          counts: { urgent: 30, owner: 2, handoff: 3, dependency: 8 },
          fingerprint: "a".repeat(64),
        },
      });
    }),
  );
  render(<PortfolioPanel {...props} />);
  fireEvent.click(screen.getByText("周会协调"));
  fireEvent.click(await screen.findByText("交接待处理 3"));
  fireEvent.click(await screen.findByText(/下载本议题汇总（3 项/));
  expect(await screen.findByText(/议题范围已变化/)).toBeTruthy();
  const params = urls.at(-1)!.searchParams;
  expect(params.get("brief_digest")).toBe("a".repeat(64));
  expect(params.get("focus")).toBe("handoff");
});
