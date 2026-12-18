import { afterEach, expect, it, vi } from "vitest";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { JointDiscovery } from "./r19-pursuit";
import type { ProjectProps } from "./project-tools";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
const project = {
  token: "test",
  userId: "seller",
  opportunity: { id: "oid" },
  space: { space_id: "sid", role: "editor" },
  assignees: [
    { user_id: "sa", name: "架构师" },
    { user_id: "seller", name: "销售" },
  ],
  onExpired: vi.fn(),
  onForbidden: vi.fn(),
} as unknown as ProjectProps;
const view = {
  opportunity_id: "oid",
  revision: 2,
  signal_revision: "s",
  signal_title: "合成机会",
  discovery: "还需确认",
  meetings: [
    {
      id: "m",
      facts: "业务经理说明问题。保留其他描述。",
      at: "2027-01-01T04:00:00Z",
      later: false,
    },
  ],
  questions: [
    {
      label: "业务影响",
      topic: "pain",
      quote: "本地运行",
      ask: "当前成本是多少？",
    },
  ],
  prior: [],
  links: [],
  chain: {
    roles: [
      {
        role: "user",
        label: "使用方",
        reached: ["业务经理"],
        lost: ["业务经理"],
      },
    ],
    next: "需要第二条路径",
    contacts: 1,
  },
  options: {},
  objections: [],
};
function click(name: string) {
  fireEvent.click(screen.getByRole("button", { name }));
}
function change(name: string, value: string) {
  fireEvent.change(screen.getByLabelText(name), { target: { value } });
}
async function setup(extra: Record<string, unknown> = {}, props = project) {
  const sent: Record<string, unknown>[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (_url: string, init?: RequestInit) => {
      if (init?.method === "POST") sent.push(JSON.parse(String(init.body)));
      return Response.json({ ...view, ...extra });
    }),
  );
  render(<JointDiscovery project={props} />);
  click("打开联访");
  await screen.findByText("合成机会");
  return sent;
}
it("2.230.1/2.230.2 separates lead excerpts from meeting evidence", async () => {
  const writes = await setup();
  expect(screen.getByText("当前成本是多少？")).toBeTruthy();
  change("客户事实原句", "0");
  change("核实维度", "pain");
  click("记录客户事实");
  await waitFor(() =>
    expect(writes[0]).toMatchObject({
      action: "fact",
      quote: "业务经理说明问题",
      topic: "pain",
      meeting_id: "m",
      signal_revision: "s",
      expected_revision: 2,
    }),
  );
});
it("2.231.1/2.231.2 direct paths preserve the cited contact", async () => {
  const writes = await setup();
  click("决策链");
  expect(screen.getByText(/依赖 业务经理/)).toBeTruthy();
  change("客户事实原句", "0");
  change("客户岗位代称", "业务经理");
  change("决策职责", "user");
  click("登记联络路径");
  await waitFor(() =>
    expect(writes[0]).toMatchObject({
      action: "link",
      alias: "业务经理",
      via: null,
      role: "user",
    }),
  );
});
it("2.232.1/2.232.2 stops using a stale judgement", async () => {
  await setup({
    route: {
      basis: { quote: "引用原文" },
      stale: true,
      option: "build",
      hypothesis: "自研适用",
      counterexample: "缺少维护人员",
    },
  });
  click("竞争路线");
  expect(screen.getByText(/情报或引用已变/)).toBeTruthy();
  expect(screen.queryByText("记录验证结果")).toBeNull();
});
it("2.233.1/2.233.2 the requester cannot accept their request", async () => {
  await setup({
    slot: { state: "request", assignee: "sa", requester: "seller" },
  });
  click("售前协同");
  expect(screen.queryByRole("option", { name: "接单" })).toBeNull();
  expect(screen.getByRole("option", { name: "撤回安排" })).toBeTruthy();
});
it("2.234.1/2.234.2 withholds expired evidence and hides feedback on tab changes", async () => {
  await setup({ feedback_stale: true });
  click("异议反馈");
  expect(screen.getByText(/旧反馈暂不展示/)).toBeTruthy();
  expect(screen.queryByText("保存会谈反馈")).toBeNull();
  fireEvent(document, new Event("visibilitychange"));
  expect(screen.queryByText("合成机会")).toBeNull();
});
it("2.235.1/2.235.2 a prior meeting cannot close a joint action", async () => {
  await setup({
    plan: {
      active: true,
      actions: [{ title: "准备样本", id: "a", owner_id: "sa", status: "open" }],
    },
  });
  click("共同下一步");
  expect(screen.getByText("准备样本")).toBeTruthy();
  expect(screen.getByText(/建单后的新会谈/)).toBeTruthy();
  expect(screen.queryByText("保存联访复盘")).toBeNull();
});
it("2.230.1 viewers never read internal discovery", () => {
  render(
    <JointDiscovery
      project={{ ...project, space: { ...project.space, role: "viewer" } }}
    />,
  );
  expect(screen.queryByText("打开联访")).toBeNull();
});
