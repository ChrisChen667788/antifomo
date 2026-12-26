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
