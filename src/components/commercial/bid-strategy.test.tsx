import { afterEach, expect, it, vi } from "vitest";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { BidStrategy } from "./bid-strategy";
import { coach } from "./bid-strategy-compete";
import type { Book } from "./r12-bid-editor";
import type { ProjectProps } from "./project-tools";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
const project = {
  token: "test",
  space: { space_id: "s", role: "editor" },
  opportunity: { id: "p" },
  assignees: [],
  userId: "me",
  onExpired: vi.fn(),
  onForbidden: vi.fn(),
} as unknown as ProjectProps;
const book: Book = {
  package_key: "01",
  revision: 4,
  bid_revision: 2,
  sha256: "hash",
  clock: "2030-06-15T02:00:00Z",
  document: "",
  citation_count: 1,
  blockers: [],
  rows: [],
  coverage: [],
  sources: {},
  receipts: [],
  questions: [],
  reply_keys: [],
  queue: [],
  criteria: [
    {
      id: "first",
      row_id: "a",
      status: "verified",
      ready: true,
      pin: { quote: "P95不超过200毫秒" },
      check: "离线检索",
      obligation: "required",
    },
  ],
  sections: [
    {
      id: "paragraph",
      heading: "响应时间",
      wording: "P95不超过0.25秒",
      criteria: ["first"],
      author: "other",
    },
  ],
};
const snapshot = {
  bid_id: "bid",
  package_key: "01",
  revision: 4,
  bid_revision: 2,
  sha256: "hash",
  plan: {
    tasks: [
      {
        id: "a",
        label: "性能",
        target: "first",
        quote: "P95不超过200毫秒",
        kind: "scoring",
        points: 1200,
        stage: "补充证明",
        hard: false,
        ready: false,
        estimate: 45,
      },
    ],
    holds: [],
    verdict: "按计划补齐",
    left: 10000,
    budget: 240,
    reserve: 30,
    capacity: 240,
    required: 0,
    deficit: 0,
    extra: 45,
    picks: ["a"],
    covered: 0,
    projected: 1200,
    ceiling: 1200,
  },
  audit: {
    findings: [
      {
        section: "paragraph",
        criterion: "first",
        metric: "p95",
        reason: "可能未达标",
        actual: ["0.25秒"],
        rule: "200毫秒",
      },
    ],
    disagreements: [],
  },
};
const claim = {
  id: "entry",
  revision: 2,
  subject: "样本厂商",
  title: "离线检索报告",
  product_version: "3.1",
  body: "仅支持指定环境",
  scope: "测试环境",
  limitations: "仅适用于本地安装",
  kind: "tested",
  terms: ["检索"],
  quotes: ["报告原句"],
  expires_at: "2031-02-15T00:00:00Z",
  expires_soon: true,
  conflicts: [
    { title: "另一份说明", body: "支持情况不同", warnings: ["支持状态相反"] },
  ],
};
const matching = {
  bid_id: "bid",
  target: "first",
  revision: 4,
  bid_revision: 2,
  stamp: "observed",
  items: [claim],
  roles: [
    { id: "sa", label: "售前", advice: "核对范围", question: "环境相同吗？" },
  ],
};
function click(name: string) {
  fireEvent.click(screen.getByRole("button", { name }));
}
function set(name: string, value: string) {
  fireEvent.change(screen.getByLabelText(name), { target: { value } });
}
function setup({
  view = book,
  match = matching,
  initial = snapshot,
  role = "editor",
} = {}) {
  const posts: Record<string, unknown>[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (path: string, init?: RequestInit) => {
      if (path.includes("brief=compete")) return Response.json(match);
      if (init?.method === "POST") {
        const post = JSON.parse(String(init.body));
        posts.push(post);
        if (path.endsWith("/objections"))
          return Response.json({ data: { state: "supported" } });
        return Response.json({
          ...snapshot,
          plan: {
            ...snapshot.plan,
            budget: post.budget,
            capacity: post.budget,
            projected: null,
            picks: [],
          },
        });
      }
      return Response.json(initial);
    }),
  );
  const props = {
    project: {
      ...project,
      space: { ...project.space, role: role as ProjectProps["space"]["role"] },
    },
    book: view,
    bidId: "bid",
    url: "/book",
    busy: false,
    open: vi.fn(),
    send: vi.fn(async () => true),
  };
  render(<BidStrategy {...props} />);
  return { ...props, posts };
}
it("2.205.1 refuses a sibling response", async () => {
  setup({ initial: { ...snapshot, bid_id: "sibling" } });
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "标包或正文已变化",
  );
  expect(screen.queryByText("按计划补齐")).toBeNull();
});
it("2.205.2/2.206.1/2.206.2 recalculates without mutating a signed response", async () => {
  const { send, posts, open } = setup();
  await screen.findByText("按计划补齐");
  set("性能工时", "80");
  set("可投入工时（分钟）", "35");
  expect(screen.getByRole("status")).toHaveTextContent("重新试算后显示");
  click("重新试算");
  await screen.findByText(/已按本次输入重算/);
  expect(posts).toEqual([
    expect.objectContaining({
      action: "simulate_bid",
      budget: 35,
      reserve: 30,
      bid_revision: 2,
      expected_revision: 4,
      effort: [{ row_id: "a", minutes: 80 }],
    }),
  ]);
  expect(send).not.toHaveBeenCalled();
  click("应答核对");
  click("投标推演");
  expect(screen.getByLabelText("可投入工时（分钟）")).toHaveValue(35);
  click("核对依据");
  expect(open).toHaveBeenCalledWith("evidence", "first");
});
it("2.207/2.208 revision keeps the exact paragraph and never signs", async () => {
  const props = setup();
  await screen.findByText("按计划补齐");
  click("应答核对");
  expect(screen.getByText("可能未达标")).toBeInTheDocument();
  click("核对这段");
  set("修订正文", "P95不超过200毫秒");
  set("修订说明", "按原文调整");
  click("提交修订并送审");
  await waitFor(() =>
    expect(props.send).toHaveBeenCalledWith({
      action: "revise_section",
      target: "paragraph",
      wording: "P95不超过200毫秒",
      reason: "按原文调整",
    }),
  );
});
it("2.208.2 permits independent review of the selected revision", async () => {
  const view = structuredClone(book);
  view.sections[0].redlines = [
    { by: "other", at: "2026-01-01T00:00:00Z", reason: "修订说明" },
  ];
  view.sections[0].redline_state = "pending";
  const { send } = setup({ view });
  await screen.findByText("按计划补齐");
  click("段落修订");
  set("复核结论", "return");
  set("复核依据", "样本数据不足");
  click("保存复核结论");
  await waitFor(() =>
    expect(send).toHaveBeenCalledWith({
      target: "paragraph",
      action: "review_section",
      decision: "return",
      reason: "样本数据不足",
    }),
  );
});
it("2.209.1 withholds mismatched evidence", async () => {
  setup({ match: { ...matching, target: "different" } });
  await screen.findByText("按计划补齐");
  click("竞品应对");
  click("匹配已审竞品依据");
  await screen.findByText(/标包或原句已更新/);
  expect(screen.queryByText(/报告原句/)).toBeNull();
});
it("2.209.2/2.210.1 flags conflicting sources and handles each role", () => {
  expect(coach("sa", "保证支持检索。", ["检索"], true)).toContain(
    "把绝对承诺改成可核实的条件。",
  );
  expect(
    coach("sa", "检索依据不一致，能否在同一环境复测？", ["检索"], true),
  ).toEqual([]);
  expect(coach("sales", "检索的业务影响需要谁确认？", ["检索"], false)).toEqual(
    [],
  );
  expect(coach("delivery", "检索验收需要谁确认？", ["检索"], false)).toEqual(
    [],
  );
});
it("2.210.2 requires a follow-up and saves the source, role and exact demand stamp", async () => {
  const { posts } = setup();
  await screen.findByText("按计划补齐");
  click("竞品应对");
  click("匹配已审竞品依据");
  await screen.findByText(/支持状态相反/);
  set("我准备怎么问", "一定能完成检索。");
  click("检查问法");
  expect(screen.queryByText("保存到项目竞品异议")).toBeNull();
  set("我准备怎么问", "检索依据不一致，能否在同一环境复测？");
  click("检查问法");
  set("还需谁提供什么反证", "补报告");
  click("保存到项目竞品异议");
  await screen.findByText(/核查问题已留在本项目/);
  expect(posts).toEqual([
    expect.objectContaining({
      entry_id: "entry",
      entry_revision: 2,
      bid_focus: {
        bid_id: "bid",
        target: "first",
        stamp: "observed",
        role: "sa",
      },
    }),
  ]);
  fireEvent(document, new Event("visibilitychange"));
  expect(screen.queryByText(/报告原句/)).toBeNull();
});
