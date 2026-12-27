import {
  render,
  fireEvent,
  screen,
  within,
  cleanup,
} from "@testing-library/react";
import { it, expect, vi, afterEach } from "vitest";
import {
  CompactWorkQueue,
  businessTime,
  queueInitial,
} from "./compact-work-queue";
import { workbenchMatch, Launcher, rankedDestinations } from "./r20-launcher";
import type { Opportunity } from "@/lib/api/commercial-business";

function item(id: string, title: string, deadline: string | null): Opportunity {
  return {
    id,
    title,
    space_id: "work",
    account_id: "co",
    owner_id: id === "01" ? "me" : "team",
    signal_id: "n",
    stage: "proposal",
    deadline,
    revision: 2,
    next_action: "确认复测范围",
    queue_context: { account_name: "东区团队", package_number: null },
    latest_assessment: null,
    stage_events: [],
    actions: [],
  };
}
function queue() {
  const open = vi.fn();
  render(
    <CompactWorkQueue
      userId="me"
      token=""
      spaceId="work"
      refresh={async () => {}}
      canReview
      busy={false}
      onOpen={open}
      members={[{ user_id: "me", name: "鹿鸣", role: "editor" }]}
      error=""
      onExpired={vi.fn()}
      onForbidden={vi.fn()}
      today={{
        as_of: "2026-10-25T16:00:00Z",
        policy_version: "check",
        actionable: [
          item("01", "售前技术方案 A1", "2026-10-25T16:00:00Z"),
          item("02", "分包核对", "2026-10-25T15:59:59Z"),
        ],
        evidence_needed: [item("03", "初次访谈", null)],
        closed: [],
        exploration: [],
      }}
    />,
  );
  return open;
}
afterEach(() => {
  cleanup();
  localStorage.clear();
  vi.restoreAllMocks();
});
it("北京日期跨午夜，快捷筛选互斥，组合筛选可清空", () => {
  queue();
  fireEvent.click(screen.getByRole("button", { name: /今天跟进/ }));
  expect(screen.getByRole("button", { name: /售前技术方案/ })).toBeVisible();
  expect(screen.queryByText("分包核对")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: /已过期/ }));
  expect(screen.getByText("分包核对")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: /我负责/ }));
  expect(screen.queryByRole("table")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "清除筛选" }));
  expect(within(screen.getByRole("table")).getAllByRole("row")).toHaveLength(4);
  expect(businessTime("2026-02-30")).toBe("日期待核");
});
it("队列检索联合匹配，任意多行不直达，关键词不进链接或持久偏好", () => {
  const open = queue(),
    box = screen.getByLabelText("搜索队列");
  fireEvent.change(box, { target: { value: "东区 复测" } });
  fireEvent.keyDown(box, { key: "Enter" });
  expect(open).not.toHaveBeenCalled();
  fireEvent.change(box, { target: { value: "东区  ａ１ 鹿鸣" } });
  fireEvent.keyDown(box, { key: "Enter", isComposing: true });
  expect(open).not.toHaveBeenCalled();
  fireEvent.keyDown(box, { key: "Enter" });
  expect(open).toHaveBeenCalledWith("01");
  expect(decodeURIComponent(location.href)).not.toContain("鹿鸣");
  expect(JSON.stringify(localStorage)).not.toContain("鹿鸣");
  fireEvent.keyDown(box, { key: "Escape" });
  expect(box).toHaveValue("");
  expect(within(screen.getByRole("table")).getByText("阶段")).toBeVisible();
});
it("只显示已提供的目的地，按键切换，回车选择", () => {
  const go = vi.fn();
  const { container } = render(
    <Launcher
      entries={[
        { key: "today", label: "工作队列", group: "业务工作", icon: "today" },
        {
          key: "service",
          label: "交付与服务",
          group: "业务工作",
          icon: "ticket",
        },
      ]}
      go={go}
    />,
  );
  const dialog = container.querySelector("dialog")!;
  dialog.showModal = () => {
    dialog.open = true;
  };
  dialog.close = () => {
    dialog.open = false;
  };
  fireEvent.keyDown(document, { ctrlKey: true, key: "k" });
  expect(dialog.open).toBe(true);
  const box = screen.getByRole("combobox");
  fireEvent.change(box, { target: { value: "组织配置" } });
  expect(screen.queryByRole("option")).toBeNull();
  fireEvent.change(box, { target: { value: "业务" } });
  fireEvent.keyDown(box, { key: "ArrowDown" });
  fireEvent.keyDown(box, { key: "Enter" });
  expect(go).toHaveBeenCalledWith("service");
  expect(dialog.open).toBe(false);
  expect(workbenchMatch("SLA 核对", "ＳＬＡ　核")).toBe(true);
});

it("moves from search to the queue and back without opening a record on focus", () => {
  const open = queue();
  const input = screen.getByLabelText("搜索队列");
  const rows = Array.from(document.querySelectorAll(".cu-record-link"));
  input.focus();
  fireEvent.keyDown(input, { key: "ArrowDown" });
  expect(rows[0]).toHaveFocus();
  fireEvent.keyDown(rows[0], { key: "End" });
  expect(rows.at(-1)).toHaveFocus();
  fireEvent.keyDown(rows.at(-1)!, { key: "Escape" });
  expect(input).toHaveFocus();
  expect(open).not.toHaveBeenCalled();
});

it("prioritises visible names over a synonym, preserving order within a rank", () => {
  const entries = [
    { key: "business", label: "商机档案", group: "工作台", icon: "business" },
    { key: "p", label: "学校项目", group: "线索", icon: "business" },
    { key: "a", label: "项目 02", group: "线索", icon: "business" },
    { key: "b", label: "项目 01", group: "线索", icon: "business" },
    { key: "c", label: "项目", group: "线索", icon: "business" },
  ] as const;
  expect(rankedDestinations([...entries], " 项目 ").map((i) => i.key)).toEqual([
    "c",
    "a",
    "b",
    "p",
    "business",
  ]);
  expect(
    rankedDestinations([...entries], "项目　０１").map((i) => i.key),
  ).toEqual(["b"]);
  expect(rankedDestinations([...entries], "权限管理")).toHaveLength(0);
});

it("recovers a restricted search scope without clearing the query or opening a result", () => {
  const go = vi.fn();
  const { container } = render(
    <Launcher
      project
      go={go}
      entries={[
        {
          key: "dealroom",
          label: "客户推进",
          group: "当前项目",
          icon: "network",
        },
        { key: "open/1", label: "园区调度", group: "线索", icon: "business" },
      ]}
    />,
  );
  const dialog = container.querySelector("dialog")!;
  dialog.showModal = () => {
    dialog.open = true;
  };
  fireEvent.click(screen.getByRole("button", { name: "快速前往" }));
  fireEvent.click(screen.getByRole("button", { name: "工作流程" }));
  const query = screen.getByRole("combobox");
  fireEvent.change(query, { target: { value: "园区" } });
  expect(screen.queryByRole("option")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: /查看全部结果/ }));
  expect(query).toHaveValue("园区");
  expect(query).toHaveFocus();
  expect(screen.getByRole("option")).toHaveTextContent("园区调度");
  expect(go).not.toHaveBeenCalled();
});
it("shows the actionable and evidence groups from the API and uses the person's name", () => {
  queue();
  expect(screen.getByText("初次访谈").closest("tr")).toHaveTextContent(
    "待补证",
  );
  expect(screen.getByText("分包核对").closest("tr")).toHaveTextContent(
    "可行动",
  );
  expect(queueInitial(" 陈晗 · 售前", false)).toBe("陈");
  expect(queueInitial("mia · delivery", false)).toBe("M");
  expect(queueInitial(undefined, true)).toBe("我");
});
it("行距变更不改搜索、选中视图和记录，也不写入共用筛选", () => {
  const open = queue();
  const field = screen.getByRole("searchbox", { name: "搜索队列" });
  fireEvent.change(field, { target: { value: "初次" } });
  const toggle = screen.getByRole("button", { name: "紧凑行" });
  const title = screen.getByRole("button", { name: "初次访谈" });
  const table = screen.getByRole("table", { name: "商机工作队列" });
  const saved = JSON.stringify(localStorage);
  expect(toggle).toHaveAttribute("aria-controls", table.id);
  fireEvent.click(toggle);
  expect(toggle).toHaveAttribute("aria-pressed", "true");
  expect(title).toHaveAccessibleDescription("东区团队");
  expect(title).toHaveTextContent("东区团队");
  expect(field).toHaveValue("初次");
  expect(within(table).getAllByRole("row")).toHaveLength(2);
  expect(open).not.toHaveBeenCalled();
  expect(JSON.stringify(localStorage)).toEqual(saved);
  fireEvent.click(toggle);
  expect(toggle).toHaveAttribute("aria-pressed", "false");
});
