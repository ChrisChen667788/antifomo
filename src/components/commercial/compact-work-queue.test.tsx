import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { CompactWorkQueue } from "./compact-work-queue";
import type { Opportunity } from "@/lib/api/commercial-business";

function setup() {
  const props = {
    userId: "one",
    spaceId: "work",
    token: "",
    busy: false,
    canReview: true,
    members: [{ user_id: "one", name: "成员甲", role: "editor" as const }],
    today: {
      as_of: "2026-12-21T10:00:00Z",
      policy_version: "test",
      exploration: [],
      evidence_needed: [],
      closed: [],
      actionable: Array.from(
        { length: 26 },
        (_, i) =>
          ({
            id: String(i + 1).padStart(2, "0"),
            title: "测试跟进" + (i + 1),
            owner_id: "one",
            deadline: "2026-12-21T08:00:00Z",
            next_action: "核对范围",
            stage: "lead",
          }) as Opportunity,
      ),
    },
    error: "",
    onOpen: vi.fn(),
    onExpired: vi.fn(),
    onForbidden: vi.fn(),
    refresh: vi.fn().mockResolvedValue(undefined),
  };
  return { ...render(<CompactWorkQueue {...props} />), props };
}
afterEach(() => {
  cleanup();
  localStorage.clear();
  vi.restoreAllMocks();
});

it("restores search, filters, page and focus without storing a query or opening a record", async () => {
  const { props } = setup();
  const search = screen.getByLabelText("搜索队列");
  fireEvent.change(search, { target: { value: "核对范围" } });
  fireEvent.click(screen.getByRole("button", { name: /我负责/ }));
  fireEvent.click(screen.getByRole("button", { name: /今天跟进/ }));
  fireEvent.change(screen.getByLabelText("排序"), {
    target: { value: "priority" },
  });
  fireEvent.keyDown(screen.getByText("测试跟进1"), { key: "PageDown" });
  await waitFor(() => expect(screen.getByText("测试跟进26")).toHaveFocus());
  fireEvent.click(screen.getByText("清除筛选"));
  expect(search).toHaveFocus();
  expect(search).toHaveValue("");
  expect(screen.getByText("测试跟进1")).toBeVisible();
  fireEvent.click(screen.getByLabelText("撤销清除筛选"));
  expect(search).toHaveFocus();
  expect(search).toHaveValue("核对范围");
  expect(screen.getByText("测试跟进26")).toBeVisible();
  expect(screen.getByLabelText("排序")).toHaveValue("priority");
  expect(screen.getByRole("button", { name: /今天跟进/ })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  expect(screen.getByRole("button", { name: /我负责/ })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  expect(screen.queryByText("撤销清除")).toBeNull();
  expect(JSON.stringify(localStorage)).not.toContain("核对范围");
  expect(decodeURIComponent(location.href)).not.toContain("核对范围");
  fireEvent.keyDown(screen.getByText("测试跟进26"), { key: "PageUp" });
  await waitFor(() => expect(screen.getByText("测试跟进1")).toHaveFocus());
  expect(props.onOpen).not.toHaveBeenCalled();
  expect(props.refresh).not.toHaveBeenCalled();
});
it("invalidates search recovery on roster change and ignores modified or composing keys", () => {
  const { props, rerender } = setup();
  const search = screen.getByLabelText("搜索队列");
  fireEvent.change(search, { target: { value: "跟进26" } });
  fireEvent.keyDown(search, { key: "Enter", ctrlKey: true });
  fireEvent.keyDown(search, { key: "Escape", isComposing: true });
  expect(search).toHaveValue("跟进26");
  expect(props.onOpen).not.toHaveBeenCalled();
  fireEvent.keyDown(search, { key: "Escape" });
  expect(screen.getByLabelText("撤销清除搜索")).toBeVisible();
  rerender(<CompactWorkQueue {...props} members={[]} />);
  expect(screen.queryByText("撤销清除")).toBeNull();
});
it("keeps the trigger focused and avoids duplicate requests while refreshing", async () => {
  const { props } = setup();
  const button = screen.getByLabelText("刷新今日工作");
  let finish: () => void = () => {};
  props.refresh.mockReturnValueOnce(
    new Promise<void>((r) => {
      finish = r;
    }),
  );
  button.focus();
  fireEvent.click(button);
  fireEvent.click(button);
  expect(button).toHaveFocus();
  expect(button).toHaveAttribute("aria-busy", "true");
  expect(screen.getByRole("table")).toHaveAttribute("aria-busy", "true");
  expect(props.refresh).toHaveBeenCalledTimes(1);
  await act(async () => finish());
  expect(button).toHaveTextContent("已刷新");
  expect(button).toHaveFocus();
  props.refresh.mockRejectedValueOnce(new Error("test"));
  fireEvent.click(button);
  expect(await screen.findByText("刷新失败，请重试。")).toBeVisible();
  expect(button).toHaveTextContent("重试");
  fireEvent.click(button);
  await waitFor(() => expect(button).toHaveTextContent("已刷新"));
  expect(screen.queryByText("刷新失败，请重试。")).toBeNull();
});

it("keeps read failures until recovery, with a single keyboard retry and intact criteria", async () => {
  const { props, rerender } = setup();
  const search = screen.getByLabelText("搜索队列");
  fireEvent.change(search, { target: { value: "跟进26" } });
  const trigger = screen.getByLabelText("刷新今日工作");
  props.refresh.mockRejectedValueOnce(new Error("untrusted response"));
  vi.useFakeTimers();
  try {
    await act(async () => {
      fireEvent.click(trigger);
    });
    act(() => vi.advanceTimersByTime(4500));
    expect(screen.getByRole("alert")).toHaveTextContent("上次读取的记录");
    expect(screen.queryByText(/untrusted/)).toBeNull();
    expect(search).toHaveValue("跟进26");
    expect(screen.getByText("测试跟进26")).toBeVisible();
    rerender(<CompactWorkQueue {...props} today={null} />);
    expect(screen.getByRole("alert")).toHaveTextContent("队列尚未载入");
    expect(screen.queryByText("0 项")).toBeNull();
    expect(screen.getByText("数量待确认")).toBeVisible();
    expect(screen.queryByText(/正在读取/)).toBeNull();
    const retry = screen.getByRole("button", { name: "重新读取队列" });
    retry.focus();
    await act(async () => {
      fireEvent.click(retry);
    });
    rerender(<CompactWorkQueue {...props} />);
    expect(trigger).toHaveFocus();
    expect(search).toHaveValue("跟进26");
    expect(props.refresh).toHaveBeenCalledTimes(2);
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.getByText("测试跟进26")).toBeVisible();
    expect(props.onOpen).not.toHaveBeenCalled();
  } finally {
    vi.useRealTimers();
  }
});

it("offers the smallest reversible change when a search hides the selected owner's records", () => {
  const { props } = setup();
  const search = screen.getByLabelText("搜索队列");
  const mine = screen.getByRole("button", { name: /我负责/ });
  fireEvent.click(mine);
  fireEvent.change(search, { target: { value: "不存在的匹配" } });
  fireEvent.click(screen.getByRole("button", { name: "只清除关键词" }));
  expect(search).toHaveValue("");
  expect(search).toHaveFocus();
  expect(mine).toHaveAttribute("aria-pressed", "true");
  fireEvent.click(screen.getByRole("button", { name: "撤销清除搜索" }));
  expect(search).toHaveValue("不存在的匹配");
  expect(mine).toHaveAttribute("aria-pressed", "true");
  expect(props.refresh).not.toHaveBeenCalled();
  expect(props.onOpen).not.toHaveBeenCalled();
});

it("returns from an empty group to active work without discarding the query", () => {
  const { props } = setup();
  const search = screen.getByLabelText("搜索队列");
  fireEvent.change(search, { target: { value: "跟进26" } });
  fireEvent.click(screen.getByRole("button", { name: /待补证/ }));
  fireEvent.click(screen.getByRole("button", { name: "查看全部在办" }));
  expect(search).toHaveFocus();
  expect(search).toHaveValue("跟进26");
  expect(screen.getByText("测试跟进26")).toBeVisible();
  expect(props.onOpen).not.toHaveBeenCalled();
  expect(props.refresh).not.toHaveBeenCalled();
});

it("previews the exact result count and only relaxes the blocking date criterion", () => {
  const { props } = setup();
  const search = screen.getByLabelText("搜索队列");
  const mine = screen.getByRole("button", { name: /我负责/ });
  fireEvent.click(mine);
  fireEvent.change(search, { target: { value: "测试跟进26" } });
  fireEvent.change(screen.getByLabelText("跟进日期"), {
    target: { value: "unknown" },
  });
  expect(screen.getByText("不限跟进日期可查看 1 条商机。")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "不限跟进日期" }));
  expect(search).toHaveValue("测试跟进26");
  expect(screen.getByText("测试跟进26")).toBeVisible();
  expect(mine).toHaveAttribute("aria-pressed", "true");
  fireEvent.click(screen.getByLabelText("撤销清除筛选"));
  expect(screen.getByLabelText("跟进日期")).toHaveValue("unknown");
  expect(search).toHaveFocus();
  expect(search).toHaveValue("测试跟进26");
  expect(props.refresh).not.toHaveBeenCalled();
});

it.each([
  ["today", "不限主责", "today"],
  ["unknown", "不限日期与主责", "all"],
] as const)(
  "widens only the necessary criteria for %s",
  (date, action, expected) => {
    const { props, rerender } = setup();
    rerender(
      <CompactWorkQueue
        {...props}
        members={[
          ...props.members,
          { user_id: "two", name: "成员乙", role: "editor" },
        ]}
      />,
    );
    const search = screen.getByLabelText("搜索队列");
    const owner = screen.getByLabelText("商机主责");
    const due = screen.getByLabelText("跟进日期");
    fireEvent.change(search, { target: { value: "跟进26" } });
    fireEvent.change(owner, { target: { value: "two" } });
    fireEvent.change(due, { target: { value: date } });
    fireEvent.click(screen.getByRole("button", { name: action }));
    expect(search).toHaveValue("跟进26");
    expect(owner).toHaveValue("");
    expect(due).toHaveValue(expected);
    expect(screen.getByText("测试跟进26")).toBeVisible();
    fireEvent.click(screen.getByLabelText("撤销清除筛选"));
    expect(owner).toHaveValue("two");
    expect(due).toHaveValue(date);
    expect(search).toHaveValue("跟进26");
    expect(props.refresh).not.toHaveBeenCalled();
  },
);

it("establishes the same return target for keyboard search and a pointer that does not focus", () => {
  const { props } = setup();
  const query = screen.getByLabelText("搜索队列");
  fireEvent.change(query, { target: { value: "测试跟进26" } });
  const record = screen.getByText("测试跟进26").closest("button");
  query.focus();
  fireEvent.keyDown(query, { key: "Enter" });
  expect(record).toHaveFocus();
  query.focus();
  fireEvent.click(record!);
  expect(record).toHaveFocus();
  expect(props.onOpen).toHaveBeenCalledTimes(2);
});
