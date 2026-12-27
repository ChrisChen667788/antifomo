import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
} from "@testing-library/react";
import { vi, expect, it, afterEach } from "vitest";
import { RecordList } from "./record-list";
import type {
  Opportunity,
  BusinessAccount,
} from "@/lib/api/commercial-business";
import { inWindow } from "./record-views";
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.restoreAllMocks();
  localStorage.clear();
});
const props = {
  userId: "rep",
  spaceId: "space",
  customers: false,
  members: [],
  openRecord: vi.fn(),
  openAccount: vi.fn(),
  opportunities: [
    {
      id: "1",
      owner_id: "rep",
      title: "内部演示",
      stage: "lead",
      deadline: null,
    },
    {
      id: "2",
      owner_id: "other",
      title: "测试机会",
      stage: "won",
      deadline: "2028-01-01T02:00Z",
    },
  ] as Opportunity[],
  accounts: [
    {
      id: "c",
      name: "测试客户",
      identity_status: "candidate",
      owner_id: "other",
    },
  ] as BusinessAccount[],
};
function choose(label: string, value: string) {
  fireEvent.change(screen.getByLabelText(label), { target: { value } });
}
function click(text: string | RegExp) {
  fireEvent.click(screen.getByText(text));
}
it("saves only explicit conditions and reapplies them against the current authorised list", () => {
  const { rerender } = render(<RecordList {...props} />);
  click("由我负责");
  choose("商机阶段筛选", "lead");
  choose("跟进时间范围", "unset");
  choose("商机排序", "due");
  click("紧凑");
  choose("搜索商机档案", "内部演示");
  click(/我的视图/);
  click("固定当前条件");
  expect(localStorage.length).toBe(1);
  expect(JSON.stringify(localStorage)).not.toContain("内部演示");
  expect(screen.getByText(/临时搜索/)).toBeVisible();
  click("清除筛选");
  expect(screen.getByRole("status")).toHaveTextContent("2 / 2");
  click("撤销清除");
  expect(screen.getByRole("status")).toHaveTextContent("1 / 2");
  expect(screen.getByLabelText("跟进时间范围")).toHaveValue("unset");
  expect(screen.getByRole("button", { name: "由我负责" })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  rerender(
    <RecordList {...props} opportunities={props.opportunities.slice(1)} />,
  );
  expect(screen.queryByText("内部演示")).toBeNull();
  click("清除筛选");
  click(/^由我负责 · 线索/);
  expect(screen.getByRole("searchbox")).toHaveFocus();
  expect(screen.getByRole("searchbox")).toHaveValue("");
  expect(screen.getByRole("status")).toHaveTextContent("0 / 1");
  expect(screen.queryByText("撤销清除")).toBeNull();
});
it("keeps pins isolated by member, workspace and customer list", () => {
  const { rerender } = render(<RecordList {...props} />);
  click(/我的视图/);
  click("固定当前条件");
  for (const change of [
    { userId: "second" },
    { spaceId: "another" },
    { customers: true },
  ]) {
    rerender(<RecordList {...props} {...change} />);
    expect(screen.queryByText("取消固定")).toBeNull();
  }
  rerender(<RecordList {...props} />);
  click(/我的视图/);
  click("取消固定");
  expect(localStorage.length).toBe(0);
  expect(screen.getByText(/我的视图/)).toHaveFocus();
});
it("accepts remote removals without applying remote filters, ignoring invalid and foreign pins", () => {
  render(<RecordList {...props} />);
  click(/我的视图/);
  click("固定当前条件");
  const key = localStorage.key(0)!;
  choose("搜索商机档案", "测试机会");
  act(() => {
    localStorage.removeItem(key);
    localStorage.setItem(key.replace('"all"', '"invalid"'), "1");
    window.dispatchEvent(new StorageEvent("storage", { key }));
  });
  expect(screen.queryByText("取消固定")).toBeNull();
  expect(screen.getByRole("searchbox")).toHaveValue("测试机会");
});
it("reports a denied save without discarding the filter", () => {
  render(<RecordList {...props} />);
  click(/我的视图/);
  click("由我负责");
  vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
    throw Error("quota");
  });
  click("固定当前条件");
  expect(screen.getByText(/禁止保存/)).toBeVisible();
  expect(screen.getByRole("status")).toHaveTextContent("1 / 2");
});
it("moves a deadline into the overdue queue while the user reads", () => {
  vi.useFakeTimers();
  vi.setSystemTime(new Date("2028-01-01T01:59:50Z"));
  render(<RecordList {...props} />);
  choose("跟进时间范围", "overdue");
  expect(screen.getByRole("status")).toHaveTextContent("0 / 2");
  act(() => vi.advanceTimersByTime(30001));
  expect(screen.getByRole("status")).toHaveTextContent("1 / 2");
});
it("keeps open deadlines and exact boundaries distinct", () => {
  expect(inWindow(86400000, "soon", 0)).toBe(true);
  expect(inWindow(86400001, "soon", 0)).toBe(false);
  expect(inWindow(86400001, "week", 0)).toBe(true);
  expect(inWindow(0, "overdue", 0)).toBe(false);
  expect(inWindow(-1, "week", 0)).toBe(false);
  expect(inWindow(Infinity, "unset", 0)).toBe(true);
  expect(inWindow(Infinity, "overdue", 0)).toBe(false);
});
