import { useEffect, type ReactNode } from "react";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { commercialApi } from "@/lib/api/commercial";
import {
  businessApi,
  type BusinessAccount,
  type Opportunity,
} from "@/lib/api/commercial-business";
import { intelligenceApi } from "@/lib/api/intelligence";
import { BusinessPanel } from "./business-panel";
import { CompactWorkQueue } from "./compact-work-queue";
import {
  WorkspaceNavigationProvider,
  useNavigationSession,
  useWorkspaceNavigation,
} from "./workspace-navigation";

const space = {
  space_id: "00000000-0000-4000-a000-000000000001",
  name: "合成空间",
  role: "editor",
} as const;
const auth = {
  token: "fixture",
  userId: "me",
  onExpired: vi.fn(),
  onForbidden: vi.fn(),
};
function deal(n: number): Opportunity {
  const id = String(n).padStart(2, "0");
  return {
    id,
    space_id: space.space_id,
    account_id: "a",
    signal_id: "signal",
    owner_id: "me",
    title: "合成商机" + id,
    stage: "lead",
    next_action: "核对方案",
    deadline: null,
    revision: 1,
    stage_events: [],
    actions: [],
    latest_assessment: null,
    followup_priority: {
      basis: id,
      revision: 1,
      customer_fit: "unknown",
      qualification: "unknown",
      qualification_gap: "",
      bid_choice: null,
      source_title: "合成公告",
      source_revision: "1",
      submission: null,
      deadline_status: null,
      source_stage: null,
      source_type: null,
      preference: "normal",
      reason: "",
      requires_review: false,
      can_edit: true,
      fit_evidence: [],
      qualification_evidence: [],
    },
  };
}
function customer(id: string): BusinessAccount {
  return {
    id,
    space_id: space.space_id,
    name: "客户" + id,
    owner_id: "me",
    revision: 1,
    identifier_scheme: null,
    identifier_value: null,
    identity_status: "candidate",
    parent_id: null,
    merged_into_id: null,
    signal_ids: [],
    aliases: [],
    merges: [],
  };
}
function Session({
  children,
  tab,
  modern,
}: {
  children: ReactNode;
  tab: string;
  modern: boolean;
}) {
  const store = useNavigationSession();
  const nav = useWorkspaceNavigation();
  useEffect(() => {
    store.reset(space.space_id, modern, false, { tab });
  }, [store, modern, tab]);
  if (nav.route.tab !== tab || nav.route.opportunityId)
    return <output>{nav.route.opportunityId ?? nav.route.tab}</output>;
  return (
    <>
      <button onClick={() => nav.go({ tab: "drafts" })}>切页</button>
      {children}
    </>
  );
}
function mount(children: ReactNode, tab = "business", modern = true) {
  const confirm = vi.spyOn(window, "confirm").mockReturnValue(false);
  render(
    <WorkspaceNavigationProvider>
      <Session tab={tab} modern={modern}>
        {children}
      </Session>
    </WorkspaceNavigationProvider>,
  );
  return confirm;
}
function edit(label: string, value: string) {
  fireEvent.change(screen.getByLabelText(label), { target: { value } });
}
function click(name: string | RegExp) {
  fireEvent.click(screen.getByRole("button", { name }));
}
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  window.history.replaceState(null, "", "/commercial");
  localStorage.clear();
});

it("排序理由未保存时取消搜索、筛选、翻页、切行、刷新和跨页均保持原记录", () => {
  const refresh = vi.fn().mockResolvedValue(undefined);
  const confirm = mount(
    <CompactWorkQueue
      {...auth}
      spaceId={space.space_id}
      members={[]}
      refresh={refresh}
      canReview
      busy={false}
      error=""
      onOpen={vi.fn()}
      today={{
        policy_version: "fixture",
        actionable: Array.from({ length: 26 }, (_, i) => deal(i)),
        closed: [],
        exploration: [],
        evidence_needed: [],
      }}
    />,
    "today",
  );
  edit("搜索队列", "合成");
  click("跟进依据：合成商机00");
  edit("调整原因", "客户约定");
  edit("搜索队列", "会丢失正文的筛选");
  click("清空搜索");
  click(/我负责/);
  click(/待补证/);
  click("下一页");
  click("跟进依据：合成商机01");
  click("跟进依据：合成商机00");
  click("刷新今日工作");
  click("切页");
  expect(confirm).toHaveBeenCalledTimes(9);
  expect(refresh).not.toHaveBeenCalled();
  expect(localStorage.length).toBe(0);
  expect(screen.getByLabelText("搜索队列")).toHaveValue("合成");
  expect(screen.getByLabelText("调整原因")).toHaveValue("客户约定");
  confirm.mockReturnValueOnce(true);
  click("下一页");
  expect(screen.queryByLabelText("调整原因")).toBeNull();
  click("切页");
  expect(screen.getByText("drafts")).toBeVisible();
  expect(confirm).toHaveBeenCalledTimes(10);
});

async function business(modern = true) {
  const createOpportunity = vi.fn().mockResolvedValue(deal(2));
  const confirm = mount(
    <BusinessPanel
      {...auth}
      space={space}
      api={{
        ...businessApi,
        assignees: vi
          .fn()
          .mockResolvedValue([{ user_id: "me", name: "本人", role: "editor" }]),
        opportunities: vi.fn().mockResolvedValue([deal(1)]),
        accounts: vi.fn().mockResolvedValue([customer("a"), customer("b")]),
        createOpportunity,
      }}
      intelligenceApi={{
        ...intelligenceApi,
        signals: vi.fn().mockResolvedValue([{ id: "signal", title: "信号" }]),
      }}
      workspaceApi={{
        ...commercialApi,
        reviews: vi.fn().mockResolvedValue([]),
        drafts: vi.fn().mockResolvedValue([]),
      }}
    />,
    "business",
    modern,
  );
  await screen.findByRole("button", { name: /合成商机01/ });
  return { confirm, createOpportunity };
}
it("接受线索时取消打开已有商机不会关闭表单，保存成功自动打开新商机", async () => {
  const { confirm, createOpportunity } = await business();
  click("接受线索为商机");
  edit("商机标题", "合成商机02");
  click(/合成商机01/);
  click("客户主体");
  click("切页");
  expect(confirm).toHaveBeenCalledTimes(3);
  expect(screen.getByLabelText("商机标题")).toHaveValue("合成商机02");
  edit("客户主体", "a");
  edit("触发信号", "signal");
  edit("接受线索的理由", "根据公开资料");
  edit("明确下一步动作", "预约访谈");
  click("确认接受线索");
  await waitFor(() => expect(screen.getByText("02")).toBeVisible());
  expect(createOpportunity).toHaveBeenCalledTimes(1);
  expect(confirm).toHaveBeenCalledTimes(3);
});

it.each([true, false])(
  "客户创建、合并与切换记录时保护未保存编辑，现代布局 %s",
  async (modern) => {
    const { confirm } = await business(modern);
    click("客户主体");
    click("新建客户主体");
    edit("主体名称", "新客户");
    click(/客户a/);
    click("商机");
    expect(screen.getByLabelText("主体名称")).toHaveValue("新客户");
    confirm.mockReturnValueOnce(true);
    click(/客户a/);
    edit("合并或撤销依据", "待核对");
    click(/客户b/);
    click("新建客户主体");
    click("刷新客户与商机");
    if (modern) click("切页");
    expect(screen.getByLabelText("合并或撤销依据")).toHaveValue("待核对");
    expect(confirm).toHaveBeenCalledTimes(modern ? 7 : 6);
  },
);

it("inspects the focused reason in place and honours unsaved edits when collapsing", () => {
  const open = vi.fn();
  const confirm = mount(
    <CompactWorkQueue
      {...auth}
      spaceId={space.space_id}
      members={[]}
      refresh={vi.fn()}
      canReview
      busy={false}
      error=""
      onOpen={open}
      today={{
        policy_version: "test",
        actionable: [deal(0)],
        closed: [],
        exploration: [],
        evidence_needed: [],
      }}
    />,
    "today",
  );
  const row = screen.getByRole("button", { name: "合成商机00" });
  const reason = screen.getByRole("button", { name: "跟进依据：合成商机00" });
  row.focus();
  fireEvent.keyDown(row, { key: "ArrowRight", isComposing: true });
  expect(reason).toHaveAttribute("aria-expanded", "false");
  fireEvent.keyDown(row, { key: "ArrowRight" });
  fireEvent.keyDown(row, { key: "ArrowRight" });
  expect(row).toHaveFocus();
  expect(reason).toHaveAttribute("aria-expanded", "true");
  edit("调整原因", "保留");
  fireEvent.keyDown(row, { key: "ArrowLeft" });
  expect(confirm).toHaveBeenCalledTimes(1);
  expect(screen.getByLabelText("调整原因")).toHaveValue("保留");
  confirm.mockReturnValueOnce(true);
  fireEvent.keyDown(row, { key: "Escape" });
  expect(reason).toHaveAttribute("aria-expanded", "false");
  expect(open).not.toHaveBeenCalled();
});
