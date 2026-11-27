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
