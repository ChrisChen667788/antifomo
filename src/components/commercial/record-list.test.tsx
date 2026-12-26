import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type {
  BusinessAccount,
  Opportunity,
} from "@/lib/api/commercial-business";
import { RecordList } from "./record-list";
import { WorkflowStrip } from "./workspace-controls";

afterEach(cleanup);
function setup() {
  const openRecord = vi.fn(),
    collaborate = vi.fn();
  const accounts = [{ name: "示例客户", id: "account" }] as BusinessAccount[];
  const opportunities = [
    {
      id: "later",
      title: "算力核对",
      account_id: "account",
      stage: "lead",
      deadline: "2027-02-01T12:00:00Z",
      next_action: "检查合同",
    },
    {
      id: "early",
      title: "交付排期",
      stage: "won",
      deadline: "2027-01-31T12:00:00Z",
      next_action: "安排联调",
    },
    {
      id: "no-date",
      title: "试点",
      stage: "solution",
      deadline: null,
      next_action: "检查合同",
    },
  ] as Opportunity[];
  render(
    <RecordList
      {...{ openRecord, collaborate, accounts, opportunities }}
      customers={false}
      members={[]}
      userId="one"
      openAccount={vi.fn()}
    />,
  );
  return { openRecord, collaborate };
}
it("narrows records without transferring focus on IME confirmation and opens only a single match", () => {
  const { openRecord } = setup();
  const input = screen.getByRole("searchbox");
  fireEvent.change(input, { target: { value: "检查合同" } });
  fireEvent.keyDown(input, { key: "Enter" });
  expect(openRecord).not.toHaveBeenCalled();
  fireEvent.change(input, { target: { value: "示例客户 检查" } });
  fireEvent.keyDown(input, { key: "Enter", isComposing: true });
  expect(openRecord).not.toHaveBeenCalled();
  fireEvent.keyDown(input, { key: "Enter" });
  expect(openRecord).toHaveBeenCalledWith("later");
  fireEvent.keyDown(input, { key: "Escape" });
  expect(screen.getByRole("status")).toHaveTextContent("3 / 3");
});
it("sorts dates with unscheduled records last and opens the selected collaboration context", () => {
  const { collaborate } = setup();
  fireEvent.change(screen.getByLabelText("商机排序"), {
    target: { value: "due" },
  });
  const links = screen.getAllByRole("button", { name: /进入项目协同/ });
  expect(links[2]).toHaveAccessibleName("进入项目协同 · 试点");
  fireEvent.click(links[0]);
  expect(collaborate).toHaveBeenCalledWith("early");
  fireEvent.change(screen.getByLabelText("商机阶段筛选"), {
    target: { value: "won" },
  });
  expect(screen.getByRole("status")).toHaveTextContent("1 / 3");
  fireEvent.click(screen.getByText("清除筛选"));
  const density = screen.getByRole("button", { name: "紧凑行" });
  fireEvent.click(density);
  expect(density).toHaveAttribute("aria-pressed", "true");
});
it("moves workflow focus without submitting or activating the destination", () => {
  const open = vi.fn();
  render(
    <WorkflowStrip active="a" en={false}>
      <button onClick={open}>跟进</button>
      <button onClick={open}>投标</button>
    </WorkflowStrip>,
  );
  const first = screen.getByText("跟进"),
    second = screen.getByText("投标");
  first.focus();
  fireEvent.keyDown(first, { key: "End" });
  expect(second).toHaveFocus();
  fireEvent.keyDown(second, { key: "ArrowRight" });
  expect(first).toHaveFocus();
  expect(open).not.toHaveBeenCalled();
});

it("previews only matching records, steps within results, then opens the correct opportunity", () => {
  const { openRecord } = setup();
  fireEvent.change(screen.getByLabelText("搜索商机档案"), {
    target: { value: "检查合同" },
  });
  fireEvent.click(
    screen.getByRole("button", {
      name: "速览第 1 项",
      description: "算力核对",
    }),
  );
  const drawer = screen.getByRole("dialog", { name: "算力核对" });
  expect(drawer).toHaveTextContent("1 / 2");
  fireEvent.keyDown(drawer, { key: "ArrowRight" });
  expect(screen.getByRole("dialog", { name: "试点" })).toHaveTextContent(
    "2 / 2",
  );
  expect(openRecord).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "打开完整档案" }));
  expect(openRecord).toHaveBeenCalledWith("no-date");
  expect(screen.queryByRole("dialog")).toBeNull();
});
it("restores focus without changing the route on Escape", () => {
  const { openRecord, collaborate } = setup();
  const origin = screen.getByRole("button", {
    name: "速览第 2 项",
    description: "交付排期",
  });
  origin.focus();
  fireEvent.click(origin);
  fireEvent.keyDown(screen.getByRole("dialog"), { key: "Escape" });
  expect(origin).toHaveFocus();
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(openRecord).not.toHaveBeenCalled();
  expect(collaborate).not.toHaveBeenCalled();
});
it("keeps the active column and last previewed record when returning to a filtered list", () => {
  const { openRecord, collaborate } = setup();
  const search = screen.getByRole("searchbox");
  fireEvent.change(search, { target: { value: "检查合同" } });
  const first = screen.getByRole("button", { name: /算力核对.*下一步/ });
  const last = screen.getByRole("button", { name: /试点.*下一步/ });
  fireEvent.keyDown(search, { key: "ArrowDown" });
  expect(first).toHaveFocus();
  fireEvent.keyDown(first, { key: "ArrowRight" });
  expect(screen.getByLabelText("关闭速览")).toHaveFocus();
  fireEvent.keyDown(screen.getByRole("dialog"), { key: "ArrowRight" });
  fireEvent.keyDown(screen.getByRole("dialog"), { key: "Escape" });
  expect(last).toHaveFocus();
  fireEvent.keyDown(last, { key: "Home" });
  expect(first).toHaveFocus();
  fireEvent.keyDown(first, { key: "End" });
  expect(last).toHaveFocus();
  fireEvent.keyDown(last, { key: "Escape" });
  expect(search).toHaveFocus();
  expect(search).toHaveValue("检查合同");
  fireEvent.keyDown(search, { key: "Escape" });
  expect(search).toHaveValue("");
  const peek = screen.getByRole("button", { name: "速览第 1 项" });
  const next = screen.getByRole("button", { name: "速览第 2 项" });
  fireEvent.keyDown(peek, { key: "ArrowDown" });
  expect(next).toHaveFocus();
  fireEvent.click(next);
  fireEvent.click(screen.getByLabelText("上一条商机"));
  fireEvent.click(screen.getByLabelText("关闭速览"));
  expect(peek).toHaveFocus();
  expect(openRecord).not.toHaveBeenCalled();
  expect(collaborate).not.toHaveBeenCalled();
});
it("keeps composition and modified keys local and returns focus on reset", () => {
  const { openRecord } = setup();
  const search = screen.getByRole("searchbox");
  search.focus();
  fireEvent.change(search, { target: { value: "试点" } });
  fireEvent.keyDown(search, { key: "Escape", isComposing: true });
  expect(search).toHaveValue("试点");
  fireEvent.keyDown(search, { key: "Enter", metaKey: true });
  expect(openRecord).not.toHaveBeenCalled();
  fireEvent.keyDown(search, { key: "ArrowDown", shiftKey: true });
  expect(search).toHaveFocus();
  fireEvent.keyDown(search, { key: "ArrowDown" });
  fireEvent.keyDown(document.activeElement!, {
    key: "ArrowRight",
    altKey: true,
  });
  expect(screen.queryByRole("dialog")).toBeNull();
  fireEvent.change(search, { target: { value: "无匹配" } });
  fireEvent.click(screen.getByText("查看全部"));
  expect(search).toHaveFocus();
  expect(screen.getByRole("status")).toHaveTextContent("3 / 3");
});
it("navigates customers independently and cannot resurrect a missing preview", () => {
  const openAccount = vi.fn();
  const resources = {
    accounts: [
      { id: "one", name: "客户甲", identity_status: "candidate" },
      { id: "two", name: "客户乙", identity_status: "strong" },
    ] as BusinessAccount[],
    opportunities: [
      { id: "record", title: "企业核对", stage: "lead" },
    ] as Opportunity[],
    members: [],
    userId: "one",
    openAccount,
    openRecord: vi.fn(),
  };
  const { rerender } = render(<RecordList {...resources} customers={false} />);
  fireEvent.change(screen.getByRole("searchbox"), {
    target: { value: "企业" },
  });
  fireEvent.click(screen.getByLabelText("速览第 1 项"));
  expect(screen.getByRole("dialog")).toBeVisible();
  rerender(<RecordList {...resources} customers />);
  const search = screen.getByRole("searchbox");
  expect(search).toHaveValue("");
  fireEvent.keyDown(search, { key: "ArrowUp" });
  const second = screen.getByRole("button", { name: /客户乙/ });
  expect(second).toHaveFocus();
  fireEvent.keyDown(second, { key: "ArrowRight" });
  expect(screen.queryByRole("dialog")).toBeNull();
  fireEvent.click(second);
  expect(openAccount).toHaveBeenCalledWith("two");
  rerender(<RecordList {...resources} customers={false} />);
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(screen.getByRole("searchbox")).toHaveValue("企业");
});

it("can undo the last clear without changing the preferred sort or density", () => {
  const { openRecord } = setup();
  const search = screen.getByRole("searchbox");
  const stage = screen.getByLabelText("商机阶段筛选");
  const order = screen.getByLabelText("商机排序");
  fireEvent.change(search, { target: { value: "检查合同" } });
  fireEvent.change(stage, { target: { value: "solution" } });
  fireEvent.change(order, { target: { value: "due" } });
  fireEvent.click(screen.getByText("清除筛选"));
  expect(search).toHaveFocus();
  const undo = screen.getByRole("button", { name: "撤销清除筛选" });
  fireEvent.click(screen.getByLabelText("紧凑行"));
  fireEvent.click(undo);
  expect(stage).toHaveValue("solution");
  expect(order).toHaveValue("due");
  expect(search).toHaveValue("检查合同");
  expect(search).toHaveFocus();
  expect(screen.getByRole("status")).toHaveTextContent("1 / 3");
  expect(screen.getByLabelText("紧凑行")).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  expect(screen.queryByText("撤销清除")).toBeNull();
  expect(openRecord).not.toHaveBeenCalled();
  fireEvent.keyDown(search, { key: "Escape" });
  expect(stage).toHaveValue("solution");
  fireEvent.click(screen.getByLabelText("撤销清除搜索"));
  expect(search).toHaveValue("检查合同");
  fireEvent.click(screen.getByText("清除筛选"));
  fireEvent.change(search, { target: { value: "无关" } });
  fireEvent.change(search, { target: { value: "" } });
  expect(screen.queryByText("撤销清除")).toBeNull();
});

it("drops the undo snapshot on directory and identity changes", () => {
  const props = {
    accounts: [
      { id: "ac", name: "客户乙", identity_status: "strong" },
    ] as BusinessAccount[],
    opportunities: [],
    members: [],
    userId: "one",
    openAccount: vi.fn(),
    openRecord: vi.fn(),
    customers: true,
  };
  const { rerender } = render(<RecordList {...props} />);
  function clear() {
    fireEvent.change(screen.getByRole("searchbox"), {
      target: { value: "乙" },
    });
    fireEvent.click(screen.getByText("清除筛选"));
    expect(screen.getByLabelText("撤销清除筛选")).toBeVisible();
  }
  clear();
  rerender(<RecordList {...props} customers={false} />);
  rerender(<RecordList {...props} />);
  expect(screen.queryByText("撤销清除")).toBeNull();
  clear();
  rerender(<RecordList {...props} userId="other" />);
  expect(screen.queryByText("撤销清除")).toBeNull();
});
