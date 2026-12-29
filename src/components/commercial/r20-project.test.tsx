import { useEffect } from "react";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import {
  findTools,
  sections,
  shortcuts,
  toolLabel,
} from "./r20-project-catalog";
import { ProjectFinder, ProjectHeader } from "./r20-project-nav";
import { ProjectTools, type ProjectProps } from "./project-tools";
import { WorkbenchEditionProvider } from "./workbench-edition";
import {
  WorkspaceNavigationProvider,
  useWorkspaceUnsaved,
  useWorkspaceNavigation,
  useNavigationSession,
  type WorkspaceRoute,
} from "./workspace-navigation";

vi.mock("./project-overview", () => ({
  ProjectOverview: () => <p>模拟概览</p>,
  ProjectHistory: () => null,
}));
vi.mock("./project-bid", () => ({ ProjectBid: () => <p>模拟标包</p> }));
vi.mock("./project-meetings", () => ({
  ProjectMeetings: () => <p>模拟会谈</p>,
  ProjectBidDecision: () => null,
}));
vi.mock("./first-visit-sheet", () => ({
  FirstVisitSheet: () => <p>模拟按包首访</p>,
}));
vi.mock("./opportunity-first-visit", () => ({
  VisitCardEvidence: () => null,
  OpportunityFirstVisit: () => null,
}));

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  history.replaceState({}, "", "/");
});

it("finds all tools by their current names, Chinese tasks, or normalized English terms", () => {
  expect(findTools("", true)).toHaveLength(24);
  for (const tool of sections) {
    expect(findTools(toolLabel(tool), true)[0]?.tool.id).toBe(tool.id);
  }
  for (const [query, id] of [
    ["回访与代岗", "followupCheck"],
    ["标书核对", "tenderCheck"],
    ["启动与复验", "deliveryCheck"],
    ["原文核对", "evidenceCheck"],
    ["经验与练习", "coachCheck"],
    ["PPTX", "slides"],
    ["伙伴范围", "partnerCheck"],
    ["补件", "responseBook"],
    ["售前申请", "meetings"],
    ["承诺", "fulfillment"],
    ["授权", "bid"],
    ["逾期", "plan"],
    ["SＬＡ", "service"],
    ["RＦP", "responseBook"],
    ["ＲＯＩ", "successPlan"],
    ["联访  决策链", "meetings"],
    ["Presales REQUEST", "meetings"],
  ]) {
    expect(findTools(query, true)[0]?.tool.id, query).toBe(id);
  }
  expect(findTools("售前申请", false)).toHaveLength(0);
});
it("keeps stage and persona suggestions advisory and never repeats the active tool", () => {
  expect(shortcuts("overview", "", "lead", true, "sales")[0].id).toBe(
    "meetings",
  );
  expect(shortcuts("overview", "", "proposal", true, "sa")[0].id).toBe(
    "responseBook",
  );
  expect(shortcuts("overview", "", "won", true, "service")[0].id).toBe(
    "service",
  );
  expect(shortcuts("overview", "", "won", true, "delivery")[0].id).toBe(
    "delivery",
  );
  expect(shortcuts("overview", "", "lost", true, "sales")[0].id).toBe("memory");
  for (const tool of sections) {
    const result = shortcuts(tool.group, tool.id, "won", true);
    expect(result.map((v) => v.id)).not.toContain(tool.id);
    expect(result.length).toBeLessThanOrEqual(3);
  }
});
it("suppresses navigation during IME composition and blank results, restores focus, and clears the local query", () => {
  const open = vi.fn();
  render(<ProjectFinder current="bid" reviewer onOpen={open} />);
  const trigger = screen.getByLabelText("查找商机工具");
  fireEvent.click(trigger);
  const box = screen.getByRole("combobox", { name: "搜索商机工具" });
  expect(box).toHaveFocus();
  const options = screen.getAllByRole("option");
  fireEvent.keyDown(box, { key: "ArrowUp" });
  expect(box).toHaveAttribute("aria-activedescendant", options.at(-1)?.id);
  fireEvent.keyDown(box, { key: "ArrowDown" });
  expect(box).toHaveAttribute("aria-activedescendant", options[0].id);
  fireEvent.change(box, { target: { value: "非业务关键词资料AAA" } });
  fireEvent.keyDown(box, { key: "Enter" });
  expect(screen.getByText("没有匹配的工具。")).toBeVisible();
  fireEvent.click(screen.getByText("查看全部工具"));
  expect(screen.getAllByRole("option")).toHaveLength(24);
  fireEvent.change(box, { target: { value: "售前申请" } });
  fireEvent.keyDown(box, { key: "Enter", isComposing: true });
  expect(open).not.toHaveBeenCalled();
  fireEvent.keyDown(box, { key: "Escape" });
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(trigger).toHaveFocus();
  fireEvent.click(trigger);
  expect(screen.getByLabelText("搜索商机工具")).toHaveValue("");
  fireEvent.click(screen.getByRole("option", { name: /标包资格与投标响应/ }));
  expect(open).not.toHaveBeenCalled();
});
it("ignores Alt+K while editing and leaves other open dialogs alone", () => {
  const open = vi.fn();
  render(
    <>
      <textarea aria-label="会谈草稿" />
      <ProjectFinder current="" reviewer onOpen={open} />
    </>,
  );
  const key = { altKey: true, code: "KeyK", key: "k" };
  fireEvent.keyDown(screen.getByLabelText("会谈草稿"), key);
  expect(screen.queryByRole("dialog")).toBeNull();
  const dialog = document.createElement("dialog");
  dialog.setAttribute("open", "");
  document.body.append(dialog);
  fireEvent.keyDown(window, key);
  expect(screen.queryByLabelText("搜索商机工具")).toBeNull();
  dialog.remove();
  fireEvent.keyDown(window, key);
  const box = screen.getByLabelText("搜索商机工具");
  fireEvent.change(box, { target: { value: "补件" } });
  fireEvent.keyDown(box, { key: "Enter" });
  expect(open).toHaveBeenCalledExactlyOnceWith("responseBook");
});

const id = (n: number) =>
  "00000000-0000-4000-8000-" + String(n).padStart(12, "0");
const props: ProjectProps = {
  token: "demo",
  space: { space_id: id(1), name: "演练", role: "reviewer" },
  opportunity: {
    space_id: id(1),
    id: id(2),
    stage: "discovery",
    title: "演练机会",
    account_id: id(3),
    owner_id: id(4),
    signal_id: id(5),
    next_action: "回访",
    deadline: null,
    revision: 1,
    stage_events: [],
    actions: [],
    latest_assessment: null,
  },
  assignees: [],
  persona: "sales",
  userId: id(4),
  onExpired: vi.fn(),
  onForbidden: vi.fn(),
};
const origin: WorkspaceRoute = {
  tab: "business",
  opportunityId: id(2),
  section: "presales",
  tool: "bid",
  bidId: id(6),
  rowId: id(7),
};
function Mounted({
  route,
  dirty = false,
  data = props,
}: {
  route: WorkspaceRoute;
  dirty?: boolean;
  data?: ProjectProps;
}) {
  const nav = useNavigationSession();
  const { modern } = useWorkspaceNavigation();
  useEffect(() => nav.reset(id(1), true, false, route), [nav, route]);
  useWorkspaceUnsaved(modern && dirty);
  return modern ? <ProjectTools {...data} /> : null;
}
function project(route: WorkspaceRoute, data = props, dirty = false) {
  render(
    <WorkspaceNavigationProvider>
      <WorkbenchEditionProvider value>
        <Mounted route={route} data={data} dirty={dirty} />
      </WorkbenchEditionProvider>
    </WorkspaceNavigationProvider>,
  );
}
it("honors the existing dirty-route check and clears unrelated lot IDs after a confirmed switch", () => {
  const prompt = vi
    .spyOn(window, "confirm")
    .mockReturnValueOnce(false)
    .mockReturnValueOnce(true);
  project(origin, props, true);
  const starting = location.href;
  const switchTool = () => {
    fireEvent.click(screen.getByLabelText("查找商机工具"));
    const box = screen.getByLabelText("搜索商机工具");
    fireEvent.change(box, { target: { value: "售前申请" } });
    fireEvent.keyDown(box, { key: "Enter" });
  };
  switchTool();
  expect(location.href).toBe(starting);
  expect(screen.getByText("模拟标包")).toBeVisible();
  switchTool();
  expect(screen.getByText("模拟会谈")).toBeVisible();
  const params = new URLSearchParams(location.search);
  expect([
    params.get("opportunityId"),
    params.get("section"),
    params.get("tool"),
  ]).toEqual([id(2), "presales", "meetings"]);
  expect(
    params.has("bidId") ||
      params.has("rowId") ||
      location.href.includes("售前申请"),
  ).toBe(false);
  expect(prompt).toHaveBeenCalledTimes(2);
});
it("preserves the selected lot only on its explicit first visit action", () => {
  project(origin);
  fireEvent.click(screen.getByText("填写本包首访单"));
  expect(screen.getByText("模拟按包首访")).toBeVisible();
  const params = new URLSearchParams(location.search);
  expect([
    params.get("bidId"),
    params.get("rowId"),
    params.get("tool"),
  ]).toEqual([id(6), id(7), "firstVisit"]);
});
it("offers one-step joint discovery from a fresh opportunity", () => {
  project({ tab: "business", opportunityId: id(2) });
  const tools = screen.getByRole("navigation", { name: "当前分区工具" });
  fireEvent.click(within(tools).getByText("联访与售前协同"));
  expect(screen.getByText("模拟会谈")).toBeVisible();
});
it("prioritises service instead of a first visit after a win", () => {
  project(
    { tab: "business", opportunityId: id(2) },
    {
      ...props,
      opportunity: { ...props.opportunity, stage: "won" },
      persona: "service",
    },
  );
  expect(screen.queryByText("填写商机首访单")).toBeNull();
  expect(screen.getByText("工单与回访")).toBeVisible();
});
it("copies the full reference only on request and handles denied clipboard access", async () => {
  const writeText = vi
    .fn()
    .mockRejectedValueOnce(new Error())
    .mockResolvedValue(undefined);
  vi.stubGlobal("navigator", { clipboard: { writeText } });
  render(
    <ProjectHeader
      id={id(6)}
      title="演练商机"
      owner="销售"
      account="虚构公司"
      stage="需求发现"
      back={vi.fn()}
      canBack
    />,
  );
  expect(writeText).not.toHaveBeenCalled();
  const button = screen.getByLabelText("复制商机编号");
  fireEvent.click(button);
  await waitFor(() =>
    expect(screen.getByRole("status")).toHaveTextContent(id(6)),
  );
  fireEvent.click(button);
  await screen.findByText("已复制商机编号");
  expect(writeText).toHaveBeenLastCalledWith(id(6));
  expect(screen.queryByRole("status")).toBeNull();
});

it("keeps typed search when broadening a section and never grants hidden options", () => {
  render(<ProjectFinder current="bid" reviewer={false} onOpen={vi.fn()} />);
  fireEvent.click(screen.getByLabelText("查找商机工具"));
  const query = screen.getByLabelText("搜索商机工具");
  fireEvent.click(screen.getByRole("button", { name: "交付与服务" }));
  expect(query).toHaveFocus();
  fireEvent.change(query, { target: { value: "RFP" } });
  expect(screen.getByText("没有匹配的工具。")).toBeVisible();
  fireEvent.click(screen.getByText("查看其他分区的 1 项结果"));
  expect(query).toHaveValue("RFP");
  expect(screen.getByRole("option", { name: /标包响应编审/ })).toBeVisible();
  fireEvent.click(screen.getByLabelText("清空搜索"));
  expect(query).toHaveFocus();
  expect(query).toHaveValue("");
  fireEvent.change(query, { target: { value: "售前申请" } });
  expect(screen.queryByRole("option")).toBeNull();
});
it("moves within tabs and open disclosures without navigating and restores focus on Escape", () => {
  project(origin);
  const groups = within(screen.getByRole("navigation", { name: "商机分区" }));
  const active = groups.getByRole("button", { name: "售前与投标" });
  fireEvent.keyDown(active, { key: "ArrowRight" });
  expect(groups.getByRole("button", { name: "交付与服务" })).toHaveFocus();
  expect(screen.getByText("模拟标包")).toBeVisible();
  const summary = screen.getByLabelText(/切换分区工具/);
  fireEvent.click(summary);
  fireEvent.keyDown(summary, { key: "ArrowDown" });
  const menu = within(screen.getByRole("group", { name: "分区内可用工具" }));
  expect(menu.getAllByRole("button")[0]).toHaveFocus();
  fireEvent.keyDown(menu.getAllByRole("button")[0], { key: "Escape" });
  expect(summary).toHaveFocus();
  expect(summary.closest("details")?.open).toBe(false);
});
