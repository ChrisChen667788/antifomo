import { useEffect } from "react";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import * as commercial from "@/lib/api/commercial";
import { intelligenceApi, type IntelligenceApi, type IntelligenceSignal } from "@/lib/api/intelligence";
import { WorkbenchEditionProvider } from "./workbench-edition";
import { projectApi } from "@/lib/api/commercial-project";
import type { BusinessApi, Opportunity } from "@/lib/api/commercial-business";
import { ProjectOverview } from "./project-overview";
import { BusinessPanel, TodayPanel } from "./business-panel";
import { ProjectTools } from "./project-tools";
import {
  WorkspaceNavigationProvider,
  useNavigationSession,
  useWorkspaceNavigation,
  WorkspaceRoute,
} from "./workspace-navigation";
import type { BidSummary } from "./r7-radar";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  history.replaceState({}, "", "/");
});
const id = (n: number) => "00000000-0000-4000-8000-" + n.toString().padStart(12, "0");
const space = { space_id: id(1), name: "采购小组", role: "reviewer" as const };
function opportunity(n: number): Opportunity {
  return {
    id: id(n),
    space_id: space.space_id,
    title: "项目 " + n,
    owner_id: "seller",
    account_id: "a",
    signal_id: "s",
    stage: "lead",
    next_action: "跟进 " + n,
    deadline: null,
    revision: 1,
    stage_events: [],
    actions: [],
    latest_assessment: null,
  };
}
const props = {
  token: "test",
  space,
  opportunity: opportunity(2),
  userId: "seller",
  assignees: [],
  onExpired: vi.fn(),
  onForbidden: vi.fn(),
};
function Session({ initial, children }: { initial: WorkspaceRoute; children: React.ReactNode }) {
  const store = useNavigationSession(),
    { modern } = useWorkspaceNavigation();
  useEffect(() => {
    store.reset(space.space_id, true, false, initial);
  }, [initial, store]);
  return modern ? children : null;
}
function mount(initial: WorkspaceRoute, node: React.ReactNode) {
  return render(
    <WorkspaceNavigationProvider>
      <Session initial={initial}>{node}</Session>
    </WorkspaceNavigationProvider>,
  );
}
function bid(n: number): BidSummary {
  return {
    bid_id: id(n),
    package_key: String(n).padStart(2, "0"),
    title: "范围 " + n,
    bid_revision: 3,
    deadline: null,
    clock_title: null,
    decision_current: false,
    recommendation_current: false,
    decision_revision: 0,
    decision: null,
    terminated: n === 1,
    blockers: ["须核实"],
    rows: [
      { id: id(n + 10), quote: "资质要求", label: "原厂授权", state: "gap", gap: "缺本包盖章授权" },
    ],
  };
}
it("keeps termination scoped to its lot and carries the selected live evidence row in the URL", async () => {
  const read = vi
    .spyOn(commercial, "commercialRequest")
    .mockResolvedValue({ items: [bid(1), bid(2)] });
  vi.spyOn(projectApi, "assignments").mockResolvedValue({ items: [] });
  mount({ tab: "business", opportunityId: props.opportunity.id }, <ProjectOverview {...props} />);
  await screen.findByText("已终止");
  const live = screen.getByRole("row", { name: /02 包/ });
  expect(within(live).getByText("待补证")).toBeVisible();
  expect(screen.getByLabelText("待核事项")).toHaveTextContent("02 包 · 原厂授权");
  expect(screen.getByText("下一步跟进")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: /查看条款与证据/ }));
  const query = new URLSearchParams(location.search);
  expect([query.get("section"), query.get("tool"), query.get("bidId"), query.get("rowId")]).toEqual(
    ["presales", "bid", id(2), id(12)],
  );
  fireEvent.click(screen.getByRole("button", { name: "查看 01 包" }));
  expect(new URLSearchParams(location.search).get("bidId")).toBe(id(1));
  expect(new URLSearchParams(location.search).has("rowId")).toBe(false);
  fireEvent.click(screen.getByRole("button", { name: "核查 02 包" }));
  expect(new URLSearchParams(location.search).get("bidId")).toBe(id(2));
  expect(new URLSearchParams(location.search).get("rowId")).toBe(id(12));
  read.mockRejectedValue(new commercial.CommercialApiError(403, { code: "source_access_denied" }));
  fireEvent.focus(window);
  await waitFor(() => expect(screen.queryByText("缺本包盖章授权")).not.toBeInTheDocument());
  expect(props.onForbidden).toHaveBeenCalledWith("source");
});
it("targets the selected row in the selected queue and clears the summary when access changes", async () => {
  const a = opportunity(3),
    b = opportunity(4),
    c = opportunity(5);
  const rows = {
    actionable: [a],
    evidence_needed: [b, c],
    closed: [],
    exploration: [],
    policy_version: "1",
  };
  const today = vi.fn().mockResolvedValue(rows);
  const open = vi.fn();
  mount(
    { tab: "today" },
    <TodayPanel {...props} api={{ today } as unknown as BusinessApi} onOpen={open} />,
  );
  await screen.findByRole("button", { name: a.title });
  fireEvent.click(screen.getByRole("button", { name: /待补证/ }));
  for (let i = 0; i < 20; i++) {
    const target = i % 2 === 0 ? c : b;
    fireEvent.click(screen.getByRole("button", { name: "查看摘要：" + target.title }));
    const summary = screen.getByRole("complementary");
    expect(within(summary).getByText(target.title)).toBeVisible();
    fireEvent.click(within(summary).getByRole("button", { name: /查看并处理商机/ }));
    expect(open).toHaveBeenLastCalledWith(target.id);
  }
  today.mockResolvedValue({ ...rows, evidence_needed: [c] });
  fireEvent.click(screen.getByRole("button", { name: "刷新今日工作" }));
  await screen.findByText(/原选中商机已不可见/);
  expect(screen.queryByRole("button", { name: "查看并处理商机" })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: /已结束或停止/ }));
  expect(within(screen.getByRole("complementary")).getByText(/当前分组没有/)).toBeVisible();
});
it("does not mount a mismatched cross-section deep link and exposes all legacy tools in the index", async () => {
  mount(
    { tab: "business", opportunityId: id(2), section: "history", tool: "bid", bidId: id(3) },
    <ProjectTools {...props} />,
  );
  await screen.findByText(/对象与当前分区不匹配/);
  const groupNav = within(screen.getByRole("navigation", { name: "商机分区" }));
  const labels = ["概览与行动", "售前与投标", "交付与服务", "资料与历史"];
  expect(groupNav.getAllByRole("button")).toHaveLength(labels.length);
  const glyphs = labels.map((name) => {
    const button = groupNav.getByRole("button", { name });
    const glyph = button.querySelector("svg");
    expect(glyph).toHaveAttribute("aria-hidden", "true");
    expect(glyph).toHaveAttribute("focusable", "false");
    return glyph?.querySelector("path")?.getAttribute("d");
  });
  expect(new Set(glyphs).size).toBe(labels.length);
  expect(groupNav.getByRole("button", { name: "资料与历史" })).toHaveAttribute("aria-current", "page");
  fireEvent.click(screen.getByText("全部工具"));
  const index = screen.getByText("全部工具").closest("details")!;
  const projectTools = [
    "AI 演示文稿", "回访与代岗", "标书核对", "启动与复验", "原文核对", "经验与练习", "伙伴范围",
    "六卡与行动", "商机首访单", "拜访准备与记录", "投标决策", "项目会审", "标包响应编审", "追单推演",
    "竞品异议", "标包资格与投标响应", "新人首访准备", "客户成功计划", "项目验收台账",
    "交付与服务移交", "工单与回访", "履约与续约", "资料与引用", "项目经验",
  ];
  expect(within(index).getAllByRole("button").map(button => button.textContent?.trim()).sort())
    .toEqual(projectTools.sort());
  expect(within(index).getByRole("button", { name: "标包响应编审" })).toBeVisible();
  expect(within(index).getByRole("button", { name: "客户成功计划" })).toBeVisible();
  expect(within(index).getByRole("button", { name: "追单推演" })).toBeVisible();
  expect(within(index).getByRole("button", { name: "项目验收台账" })).toBeVisible();
  expect(within(index).getByRole("button", { name: "新人首访准备" })).toBeVisible();
  expect(screen.queryByText("标包核查")).toBeNull();
});

it("keeps the last project after twenty alternating deep links whose reads resolve out of order", async () => {
  const a = opportunity(31),
    b = opportunity(32);
  const pending: { id: string; resolve: (value: Opportunity) => void }[] = [];
  const empty = vi.fn().mockResolvedValue([]);
  const api = {
    accounts: empty,
    assignees: empty,
    opportunities: empty,
    opportunity: (_token: string, id: string) =>
      new Promise<Opportunity>((resolve) => pending.push({ id, resolve })),
  } as unknown as BusinessApi;
  const intelligenceApi = { signals: empty } as unknown as IntelligenceApi;
  const workspaceApi = { reviews: empty, drafts: empty } as unknown as commercial.CommercialApi;
  function Switcher() {
    const { go } = useWorkspaceNavigation();
    return (
      <>
        <button onClick={() => go({ opportunityId: a.id, section: "history" })}>打开 A</button>
        <button onClick={() => go({ opportunityId: b.id, section: "history" })}>打开 B</button>
        <BusinessPanel
          api={api}
          intelligenceApi={intelligenceApi}
          workspaceApi={workspaceApi}
          space={space}
          token="test"
          userId="seller"
          teamProjects
          onExpired={props.onExpired}
          onForbidden={props.onForbidden}
        />
      </>
    );
  }
  mount({ tab: "business", opportunityId: a.id, section: "history" }, <Switcher />);
  await waitFor(() => expect(pending).toHaveLength(1));
  for (let i = 1; i < 20; i++) {
    fireEvent.click(screen.getByRole("button", { name: i % 2 ? "打开 B" : "打开 A" }));
    await waitFor(() => expect(pending).toHaveLength(i + 1));
  }
  await act(async () => {
    pending[19].resolve(b);
  });
  expect(await screen.findByRole("heading", { level: 1, name: b.title })).toBeVisible();
  await act(async () => {
    for (const request of pending.slice(0, -1).reverse())
      request.resolve(request.id === a.id ? a : b);
  });
  expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(b.title);
  expect(screen.queryByText(a.title)).toBeNull();
});

it("mounts only the expanded priority form and returns focus to the same row after reordering", async () => {
  const a = opportunity(51),
    b = opportunity(52);
  for (const item of [a, b])
    item.followup_priority = {
      basis: item.id,
      revision: 1,
      customer_fit: "unknown",
      qualification: "unknown",
      qualification_gap: "",
      bid_choice: null,
      source_title: "公告",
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
    };
  const first = {
    actionable: [a, b],
    evidence_needed: [],
    closed: [],
    exploration: [],
    policy_version: "1",
  };
  const today = vi
    .fn()
    .mockResolvedValueOnce(first)
    .mockResolvedValue({
      ...first,
      actionable: [b, { ...a, followup_priority: { ...a.followup_priority!, revision: 2 } }],
    });
  const save = vi.spyOn(commercial, "commercialRequest").mockResolvedValue({});
  mount(
    { tab: "today" },
    <TodayPanel {...props} api={{ today } as unknown as BusinessApi} onOpen={vi.fn()} />,
  );
  const summaries = await screen.findAllByText("跟进依据与排序");
  expect(screen.queryByLabelText("调整原因")).toBeNull();
  fireEvent.click(summaries[0]);
  const field = await screen.findByLabelText("调整原因");
  fireEvent.change(field, { target: { value: "核实签章" } });
  fireEvent.click(summaries[0]);
  fireEvent.click(summaries[0]);
  expect(screen.getByLabelText("调整原因")).toHaveValue("核实签章");
  fireEvent.click(screen.getByRole("button", { name: "保存排序判断" }));
  await waitFor(() => expect(save).toHaveBeenCalledTimes(1));
  await waitFor(() =>
    expect(document.activeElement).toHaveAttribute("data-return-focus", "priority-" + a.id),
  );
  expect(screen.getAllByText("跟进依据与排序")[1]).toBe(summaries[0]);
});

it("candidate queue compares 48 near-identical project titles, filters dates and owners and only fetches the directory once", async () => {
  const records = Array.from({length:48},(_,i)=>({
    ...opportunity(100+i), title:"企业知识治理与数字化一体化转型公共服务平台升级与应用示范项目 · "+(i+1),
    owner_id:i%2?"architect":"seller", deadline:i===2 ? null : i%2?"2026-12-02T02:00:00Z":"2026-12-01T15:59:00Z",
    queue_context:{account_name:"采购单位"+(i+1),package_number:String(i+1).padStart(2,"0")},
  }));
  const today = vi.fn().mockResolvedValue({as_of:"2026-12-02T01:00:00Z", actionable:[], evidence_needed:records, closed:[], exploration:[]});
  const assignees=vi.fn().mockResolvedValue([{user_id:"architect",name:"售前甲",role:"reviewer"}]);
  const onOpen=vi.fn();
  mount({tab:"today"},<WorkbenchEditionProvider value><TodayPanel {...props} api={{today,assignees} as unknown as BusinessApi} onOpen={onOpen}/></WorkbenchEditionProvider>);
  const ledger=await screen.findByRole("table",{name:"商机工作队列"});
  expect(within(ledger).getAllByRole("row")).toHaveLength(26);
  expect(screen.getByText("第 1–25 项，共 48 项 · 第 1/2 页")).toBeVisible();
  fireEvent.click(screen.getByRole("button",{name:"下一页"}));
  expect(screen.getByText("第 26–48 项，共 48 项 · 第 2/2 页")).toBeVisible();
  expect(within(ledger).getAllByRole("row").at(-1)).toHaveTextContent(records[2].title);
  fireEvent.change(screen.getByLabelText("跟进日期"),{target:{value:"unknown"}});
  fireEvent.click(within(ledger).getByRole("button",{name:records[2].title}));
  expect(onOpen).toHaveBeenCalledWith(records[2].id);
  fireEvent.change(screen.getByLabelText("商机主责"),{target:{value:"architect"}});
  expect(screen.getByText("当前筛选没有匹配的商机。")).toBeVisible();
  fireEvent.click(screen.getByRole("button",{name:"清除筛选"}));
  fireEvent.change(screen.getByLabelText("跟进日期"),{target:{value:"past"}});
  expect(within(screen.getByRole("table")).queryByText("采购单位2")).toBeNull();
  expect(within(screen.getByRole("table")).getByText("采购单位1")).toBeVisible();
  expect(today).toHaveBeenCalledTimes(1);expect(assignees).toHaveBeenCalledTimes(1);
});

it("restores only allowed filters for the same login and space, prioritizes a sanitized link and rechecks assignees", async () => {
  const storage = new Map<string,string>();
  vi.stubGlobal("localStorage", {getItem:(key:string)=>storage.get(key) ?? null, setItem:(key:string,value:string)=>storage.set(key,value)});
  const otherSpace = { ...space, space_id: id(501) };
  const api = {
    today: vi.fn().mockResolvedValue({actionable:[],evidence_needed:[],closed:[],exploration:[],assignments:[]}),
    assignees: vi.fn().mockResolvedValue([{user_id:id(45), name:"同事",role:"reviewer"}]),
  } as unknown as BusinessApi;
  function open(actor: string, target=space, link="") {
    history.replaceState({}, "", "/commercial?space="+target.space_id+"&tab=today"+link);
    return render(<WorkbenchEditionProvider value><TodayPanel {...props} space={target} userId={actor} api={api} onOpen={vi.fn()}/></WorkbenchEditionProvider>);
  }
  let view=open(id(500));
  await screen.findByRole("option", {name:"同事"});
  fireEvent.click(screen.getByRole("button",{name:/待补证/}));
  fireEvent.change(screen.getByLabelText("跟进日期"),{target:{value:"unknown"}});
  fireEvent.change(screen.getByLabelText("商机主责"),{target:{value:id(45)}});
  const saved=JSON.parse([...storage.values()][0]);
  expect(saved).toEqual({view:"evidence_needed",due:"unknown",sort:"due",owner:id(45)});
  view.unmount();
  for (const [actor,target] of [[id(500),otherSpace],[id(502),space]] as const) {
    view=open(actor,target);
    await screen.findByRole("option",{name:"同事"});
    expect(screen.getByRole("button",{name:/全部在办/})).toHaveAttribute("aria-pressed","true");
    expect(screen.getByLabelText("商机主责")).toHaveValue("");
    expect(screen.getByLabelText("跟进日期")).toHaveValue("all");
    view.unmount();
  }
  view=open(id(500));
  await screen.findByRole("option",{name:"同事"});
  expect(screen.getByRole("button",{name:/待补证/})).toHaveAttribute("aria-pressed","true");
  expect(screen.getByLabelText("商机主责")).toHaveValue(id(45));
  expect(screen.getByLabelText("跟进日期")).toHaveValue("unknown");
  view.unmount();
  view=open(id(500),space,"&queue_view=actionable&queue_sort=priority&queue_due=free_text");
  await screen.findByRole("option",{name:"同事"});
  expect(screen.getByRole("button",{name:/可行动/})).toHaveAttribute("aria-pressed","true");
  expect(screen.getByLabelText("跟进日期")).toHaveValue("unknown");
  expect(screen.getByLabelText("排序")).toHaveValue("priority");
  view.unmount();
  vi.mocked(api.assignees).mockResolvedValue([]);
  open(id(500));
  await screen.findByText("当前筛选没有匹配的商机。");
  expect(screen.getByLabelText("商机主责")).toHaveValue("");
  expect(screen.queryByRole("option",{name:"同事"})).toBeNull();
});

it("candidate dossier opens the cited lot and paragraph in the overview and switches only to the chosen terminal notice", async () => {
  const live=bid(2), stopped=bid(1);
  const pinned={signal_id:id(21),revision_id:id(22),span_id:id(23),quote:"本包授权书"};
  live.rows[0]={...live.rows[0],requirement_ref:pinned,requirement_source:{...pinned,title:"采购公告",version:1,paragraph:2}};
  stopped.termination_source={signal_id:id(31),revision_id:id(32),span_id:id(33),title:"01包终止公告",version:2,paragraph:2};
  vi.spyOn(commercial,"commercialRequest").mockResolvedValue({items:[stopped,live]});
  vi.spyOn(projectApi,"assignments").mockResolvedValue({items:[]});
  const read=vi.spyOn(intelligenceApi,"signalRevisions").mockImplementation(async(_token,signal)=>{
    const liveSource=signal===id(21), revision=liveSource?id(22):id(32);
    return [{space_id:props.space.space_id,id:signal,revision_id:revision,version:liveSource?1:2,title:liveSource?"采购公告":"终止公告",spans:[
      {id:"first",revision_id:revision,text:"公告抬头"},{id:liveSource?id(23):id(33),revision_id:revision,text:liveSource?"仅 02 包提交签章页":"01 包终止，停止响应"},
    ]}] as IntelligenceSignal[];
  });
  mount({tab:"business",opportunityId:props.opportunity.id},<WorkbenchEditionProvider value><ProjectTools {...props}/></WorkbenchEditionProvider>);
  const table=await screen.findByRole("table",{name:"标包核查"});
  expect(within(table).getAllByRole("row")[1]).toHaveTextContent("02 包");
  expect(screen.queryByRole("button",{name:"准备 01 包首访"})).toBeNull();
  fireEvent.click(within(table).getByRole("button",{name:"核对 02 包 原厂授权原文"}));
  await screen.findByText("仅 02 包提交签章页");
  expect(new URLSearchParams(location.search).get("rowId")).toBe(live.rows[0].id);
  expect(read).toHaveBeenCalledWith(props.token,id(21));
  fireEvent.click(within(table).getByRole("button",{name:"核对 01 包 终止依据原文"}));
  await screen.findByText("01 包终止，停止响应");
  expect(screen.queryByText("仅 02 包提交签章页")).toBeNull();
  expect(new URLSearchParams(location.search).has("rowId")).toBe(false);
  expect(read).toHaveBeenCalledWith(props.token,id(31));
});

it("clears source-derived labels and accessible names before slow permission reads finish and ignores older authorized results", async () => {
  const scoped = bid(2);
  const marker = "受限签发材料标签";
  const quote = "仅原有授权人可读的条款";
  const ref = {signal_id:id(80),revision_id:id(81),span_id:id(82),quote};
  scoped.rows[0] = {...scoped.rows[0], label:marker, quote, requirement_source:{...ref,title:marker,version:1,paragraph:1}};
  const read = vi.spyOn(commercial,"commercialRequest").mockResolvedValue({items:[scoped]});
  const taskRead = vi.spyOn(projectApi,"assignments").mockResolvedValue({items:[]});
  vi.spyOn(intelligenceApi,"signalRevisions").mockResolvedValue([{space_id:space.space_id,id:ref.signal_id,revision_id:ref.revision_id,version:1,title:marker,spans:[{id:ref.span_id,revision_id:ref.revision_id,text:quote}]}] as IntelligenceSignal[]);
  mount({tab:"business",opportunityId:props.opportunity.id,bidId:scoped.bid_id,rowId:scoped.rows[0].id},<WorkbenchEditionProvider value><ProjectOverview {...props}/></WorkbenchEditionProvider>);
  await screen.findByText(quote);
  await screen.findByRole("button",{name:"核对 02 包 "+marker+"原文"});
  let older!: (result:{items:BidSummary[]})=>void, assignments!: (result:{items:[]})=>void;
  read.mockImplementationOnce(()=>new Promise(resolve=> { older = resolve; }));
  taskRead.mockImplementationOnce(()=>new Promise(resolve=> { assignments = resolve; }));
  fireEvent.focus(window);
  const checkClean = () => {
    expect(document.body.innerHTML).not.toContain(marker);
    expect(document.body.innerHTML).not.toContain(quote);
    expect(screen.queryByRole("table",{name:"标包核查"})).toBeNull();
  };
  checkClean();
  read.mockResolvedValue({items:[]});
  fireEvent.focus(window);
  await screen.findByText("此包或指定依据当前不可用。");
  checkClean();
  await act(async()=> { older({items:[scoped]}); assignments({items:[]}); });
  checkClean();
});
