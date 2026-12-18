import { afterEach, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ProjectProps } from "./project-tools";
import { ProjectForm } from "./project-form";
import { OpportunityFirstVisit } from "./opportunity-first-visit";
import { ProjectDelivery } from "./project-delivery";
import * as delivery from "./project-delivery-data";
import { BookReader, Evidence, type Book } from "./r12-bid-editor";
import { CaseEvents, type CaseDetailProps } from "./service-case-events";
import { casesApi } from "@/lib/api/commercial-service-cases";

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  sessionStorage.clear();
});
const project = {
  token: "synthetic",
  space: { space_id: "desk", name: "演练", role: "editor" },
  userId: "sales",
  opportunity: {
    id: "opp",
    space_id: "desk",
    account_id: "account",
    signal_id: "signal",
    title: "同名项目",
    type: "sales",
    owner_id: "sales",
    stage: "lead",
    deadline: null,
    revision: 2,
    next_action: "原定行动",
    stage_events: [],
    actions: [],
    latest_assessment: null,
  },
  assignees: [
    { name: "售前", user_id: "sa", role: "editor" },
    { name: "销售", user_id: "sales", role: "editor" },
  ],
  onExpired: vi.fn(),
  onForbidden: vi.fn(),
} as ProjectProps;
const card = {
  id: "approved",
  space_id: "desk",
  project_id: "opp",
  audience: "project",
  kind: "procedure",
  status: "approved",
  review_ref: "review",
  revision: 2,
  content_digest: "b".repeat(64),
  display_ttl_ms: 25000,
  skill_fields: {
    role: "售前",
    steps: "按原环境复核样本",
    stop: "无授权时停止",
    handoff: "交核对表",
    applies: "材料不完整",
  },
};
const pin = { memory_id: "approved", card_revision: 2, content_digest: card.content_digest };
const change = (field: string, value: string) =>
  fireEvent.change(screen.getByLabelText(field), { target: { value } });
const click = (name: string) => fireEvent.click(screen.getByRole("button", { name }));
function cards(items: unknown[] = [card]) {
  return vi.fn(async (uri: string) => {
    const url = new URL(uri);
    if (url.searchParams.get("project_id") !== "opp") return new Response(null, { status: 404 });
    return Response.json(url.pathname.endsWith("/approved") ? card : { items });
  });
}
function editor(send = vi.fn().mockResolvedValue(true), scope = project) {
  return (
    <ProjectForm
      skill={{
        project: scope,
        opportunity: scope.opportunity.id,
        target: "case/5",
        field: "note",
        label: "处置笔记",
      }}
      fields={[{ key: "note", label: "内部笔记", initial: "原始笔记" }]}
      submit="保存记录"
      busy={false}
      send={send}
    />
  );
}
async function preview() {
  click("采用到本单");
  await screen.findByText(/停止条件.*无授权时停止/);
}

it("只显示本项目有有效授权的已审结构化卡，预览不登记，取消和手工补关联保留原文", async () => {
  const send = vi.fn().mockResolvedValue(true);
  vi.stubGlobal(
    "fetch",
    cards([
      ...[
        { project_id: "other" },
        { space_id: "other" },
        { kind: "lesson" },
        { display_ttl_ms: undefined },
        { status: "candidate" },
        { status: "revoked" },
        { review_ref: null },
        { audience: "personal" },
        { skill_fields: null },
        { content_digest: "old" },
      ].map((m) => ({ ...card, ...m })),
      card,
    ]),
  );
  render(editor(send));
  await preview();
  expect(screen.getAllByRole("option")).toHaveLength(1);
  expect(screen.getByRole("button", { name: "保存记录" })).toBeDisabled();
  change("拟写入处置笔记", "调整后的行动");
  click("确认带入");
  expect(screen.getByLabelText("内部笔记")).toHaveValue("调整后的行动");
  click("取消引用并恢复原文");
  expect(screen.getByLabelText("内部笔记")).toHaveValue("原始笔记");
  expect(send).not.toHaveBeenCalled();
  await preview();
  click("保留原文并补关联");
  click("保存记录");
  await waitFor(() => expect(send).toHaveBeenCalledWith({ note: "原始笔记" }, pin));
});

it("断网后遮蔽，匹配原卡版才恢复编辑，修订已变禁止旧稿回流", async () => {
  const fetch = cards();
  vi.stubGlobal("fetch", fetch);
  render(editor());
  await preview();
  click("确认带入");
  change("内部笔记", "经办人改写");
  fireEvent(window, new Event("offline"));
  expect(screen.getByLabelText("内部笔记")).toHaveValue("");
  expect(screen.getByRole("button", { name: "保存记录" })).toBeDisabled();
  click("重新核对授权");
  await screen.findByDisplayValue("经办人改写");
  fireEvent(window, new Event("offline"));
  fetch.mockResolvedValueOnce(Response.json({ ...card, revision: 3 }));
  click("重新核对授权");
  await screen.findByRole("alert");
  expect(screen.queryByDisplayValue("经办人改写")).toBeNull();
  expect(sessionStorage.length).toBe(0);
});

it("到期主动遮蔽，旧账号请求在新项目打开后释放不恢复", async () => {
  vi.useFakeTimers();
  let release!: (r: Response) => void;
  const fetch = cards();
  vi.stubGlobal("fetch", fetch);
  const root = render(editor());
  await act(async () => {
    click("采用到本单");
  });
  click("确认带入");
  expect(screen.getByLabelText("内部笔记")).toHaveValue(card.skill_fields.steps);
  await act(async () => {
    vi.advanceTimersByTime(25001);
  });
  expect(screen.getByLabelText("内部笔记")).toHaveValue("");
  expect(screen.getByRole("button", { name: "保存记录" })).toBeDisabled();
  fetch.mockImplementationOnce(
    () =>
      new Promise((resolve) => {
        release = resolve;
      }),
  );
  click("重新核对授权");
  root.rerender(
    editor(undefined, {
      ...project,
      token: "another",
      opportunity: { ...project.opportunity, id: "other" },
    }),
  );
  await act(async () => {
    release(Response.json(card));
  });
  expect(screen.getByLabelText("内部笔记")).toHaveValue("原始笔记");
  expect(screen.queryByText(/已选第/)).toBeNull();
});

it("首访在同一命令携带引用和可核对的两岗任务，禁止半份分工或同人重复派工", async () => {
  const commands: unknown[] = [];
  const records: unknown[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, opts: RequestInit = {}) => {
      const path = new URL(url).pathname;
      if (path.endsWith("/meeting-guide"))
        return Response.json({ role: "sales", questions: ["谁决定"], people: [], materials: [] });
      if (path.endsWith("/memories")) return cards()(url);
      if (opts.method === "POST") {
        const body = JSON.parse(String(opts.body));
        commands.push(body);
        const note = {
          id: "meeting",
          data: {
            ...body,
            assignment_id: "primary-id",
            partner_assignment_id: "partner-id",
            verify_next: "先核对排队时间",
          },
        };
        records.push(note);
        return Response.json(note);
      }
      return Response.json({ items: records });
    }),
  );
  render(<OpportunityFirstVisit {...project} />);
  await screen.findByText("谁决定");
  change("本次要促成什么决定", "批准试验");
  change("客户答复", "尚无结论");
  change("接手经办人", "sales");
  change("跟进期限（北京时间）", "2027-05-05T15:00");
  click("保存首访并分派");
  await screen.findByText(/请同时填写决定/);
  change("最缺哪条信息", "授权渠道");
  change("谁来核实", "sa");
  fireEvent.click(screen.getByText("还原一笔操作，安排另一岗跟进"));
  for (const [type, message] of [
    ["input", /缺失时暂停/],
    ["local_only", /仅在授权现场/],
    ["approval", /先不要追加算力/],
  ]) {
    change("卡在哪一步", String(type));
    expect(screen.getByText(message)).toBeInTheDocument();
  }
  change("联访协作人", "sales");
  change("另一岗要交付的结果", "复现报告");
  click("保存首访并分派");
  await screen.findByText(/须与主行动负责人不同/);
  expect(commands).toEqual([]);
  change("联访协作人", "sa");
  await preview();
  click("确认带入");
  change("下一步", "复核第一个样本");
  click("保存首访并分派");
  await screen.findByText(/partner-id/);
  expect(screen.getByText(/primary-id/)).toBeInTheDocument();
  expect(commands).toEqual([
    expect.objectContaining({
      next_action: "复核第一个样本",
      skill_ref: pin,
      owner_id: "sales",
      brief: {
        decision: "批准试验",
        unknown: "授权渠道",
        verifier_id: "sa",
        bottleneck: "approval",
        partner_id: "sa",
        partner_action: "复现报告",
      },
    }),
  ]);
});

it.each(["assess", "remedy"])("仅向内部满足度判断 %s 传卡版，不改变原始条款", async (action) => {
  vi.stubGlobal("fetch", cards());
  const send = vi.fn().mockResolvedValue(true);
  const book = {
    revision: 3,
    bid_revision: 5,
    rows: [{ id: "row", proof_available: false }],
    queue: [],
    questions: [],
    criteria: [
      {
        id: "c",
        row_id: "row",
        status: "gap",
        check: "核验指标",
        pin: { quote: "原条款" },
        assignment: action === "remedy" ? { owner_id: "sales" } : undefined,
      },
    ],
  } as unknown as Book;
  render(
    <BookReader.Provider value={project}>
      <Evidence
        book={book}
        edit
        editor={false}
        busy={false}
        send={send}
        assignees={project.assignees}
        userId="sales"
        entries={[]}
        getEntries={vi.fn()}
        clarificationUrl=""
      />
    </BookReader.Provider>,
  );
  change("满足度", "gap");
  await preview();
  click("确认带入");
  click(action === "assess" ? "提交满足度判断" : "提交补证");
  await waitFor(() =>
    expect(send).toHaveBeenCalledWith(
      expect.objectContaining({
        action,
        target: "c",
        result: "gap",
        note: card.skill_fields.steps,
        skill_ref: pin,
      }),
    ),
  );
  expect(book.criteria[0].pin.quote).toBe("原条款");
});

it("移交审核将已调整的理由与交接项版次共同提交", async () => {
  const posts: unknown[] = [];
  const d = {
    id: "delivery",
    revision: 9,
    data: {
      title: "验收演练",
      delivery_owner_id: "sales",
      changes: [],
      freezes: {},
      items: [{ id: "handoff", title: "交接演练项", owner_id: "sales", source: {}, status: "pending" }],
    },
  };
  vi.spyOn(delivery, "deliveryContext").mockResolvedValue({
    projects: [d],
    signals: [],
    sources: [],
    pocs: [],
    packs: [],
  } as unknown as delivery.DeliveryContext);
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, opts: RequestInit = {}) => {
      if (url.includes("/memories")) return cards()(url);
      if (opts.method === "POST") {
        posts.push({ path: new URL(url).pathname, ...JSON.parse(String(opts.body)) });
        return Response.json(d);
      }
      return Response.json({ items: [], affected: [], dispositions: [] });
    }),
  );
  render(<ProjectDelivery {...project} />);
  fireEvent.click(await screen.findByText(/交接演练项/, { selector: "summary" }));
  change("逐项核对", "return");
  await preview();
  click("确认带入");
  change("接收或退回理由", "缺少样本，需要复核");
  click("记录接收结果");
  await waitFor(() =>
    expect(posts).toEqual([
      expect.objectContaining({
        path: expect.stringMatching(/handoffs\/handoff\/review$/),
        expected_revision: 9,
        decision: "return",
        reason: "缺少样本，需要复核",
        skill_ref: pin,
      }),
    ]),
  );
});

it("首响手工输入、带入和编辑都不进入浏览器存储", async () => {
  const save = vi.fn().mockResolvedValue(true);
  const row = {
    id: "case",
    opportunity_id: "opp",
    revision: 3,
    data: { state: "open", events: [], owner_id: "sales" },
  } as unknown as CaseDetailProps["row"];
  vi.spyOn(casesApi, "read").mockResolvedValue(row);
  vi.stubGlobal("fetch", cards());
  render(<CaseEvents {...project} row={row} save={save} busy={false} reload={vi.fn()} />);
  expect(screen.queryByText("采用到本单")).toBeNull();
  change("处置动作", "respond");
  change("处理依据或回访笔记", "内部旧稿");
  await preview();
  click("确认带入");
  change("处理依据或回访笔记", "带入后编辑的首响");
  expect(JSON.stringify(sessionStorage)).not.toContain("内部旧稿");
  expect(JSON.stringify(sessionStorage)).not.toMatch(/按原环境|带入后编辑|approved/);
  click("提交处置记录");
  await waitFor(() =>
    expect(save).toHaveBeenCalledWith("events", {
      expected_revision: 3,
      idempotency_key: expect.any(String),
      action: "respond",
      note: "带入后编辑的首响",
      skill_ref: pin,
    }),
  );
});

it("工单核版期间断网，后到的核版结果不能放行旧引用", async () => {
  const save = vi.fn().mockResolvedValue(true);
  const row = {
    id: "case",
    opportunity_id: "opp",
    revision: 3,
    data: { state: "open", events: [], owner_id: "sales" },
  } as unknown as CaseDetailProps["row"];
  let release!: (r: typeof row) => void;
  vi.spyOn(casesApi, "read").mockImplementation(
    () =>
      new Promise((resolve) => {
        release = resolve;
      }),
  );
  vi.stubGlobal("fetch", cards());
  render(<CaseEvents {...project} row={row} save={save} busy={false} reload={vi.fn()} />);
  change("处置动作", "respond");
  await preview();
  click("确认带入");
  click("提交处置记录");
  expect(screen.getByRole("button", { name: "提交处置记录" })).toBeDisabled();
  fireEvent(window, new Event("offline"));
  await act(async () => {
    release(row);
  });
  expect(save).not.toHaveBeenCalled();
  expect(screen.getByLabelText("处理依据或回访笔记")).toHaveValue("");
});
