import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, it, expect, vi } from "vitest";
import type { ProjectProps } from "./project-tools";
import {
  DemandSubmission,
  DemandSource,
  type DemandEvent,
} from "./demand-events";
const props = {
  token: "test",
  space: { space_id: "s", role: "reviewer" },
  persona: "sales",
  userId: "sales",
  opportunity: { id: "op" },
  assignees: [{ user_id: "sales", name: "销售" }],
  onForbidden: vi.fn(),
  onExpired: vi.fn(),
} as unknown as ProjectProps;
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
const setup = () => {
  const sent: Record<string, unknown>[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (_url: string, init: RequestInit) => {
      if (init.method === "POST") sent.push(JSON.parse(String(init.body)));
      return Response.json({ items: [] });
    }),
  );
  return sent;
};
const change = (name: string, value: string) =>
  fireEvent.change(screen.getByLabelText(name), { target: { value } });
it.each([
  "competitor_objection",
  "r12_bid_book",
  "r11_acceptance_lot",
  "service_case",
] as const)("授权事件 %s 先预览再按原事件归档，不猜损失", async (kind) => {
  const sent = setup();
  render(<DemandSubmission props={props} kind={kind} id="e" revision={4} />);
  fireEvent.click(screen.getByText("提交产品缺口"));
  await screen.findByText(/分享预览/);
  for (const k of [
    "问题简称",
    "客户问题（脱敏）",
    "受阻环节",
    "复现条件",
    "输入",
    "期望输出",
    "实际结果及影响",
    "当前绕行办法",
    "不适用反例",
    "待验证假设",
  ])
    change(k, k + "值");
  change("回访日期", "2031-05-01");
  change("回访人", "sales");
  change("原因与分流", "config");
  expect(screen.getByText(/原因与分流 · 配置与实施核查/)).toBeTruthy();
  expect(sent).toHaveLength(0);
  fireEvent.click(screen.getByText("确认提交缺口"));
  await waitFor(() =>
    expect(sent[0]).toMatchObject({
      source_kind: kind,
      event_id: "e",
      event_rev: 4,
      cost_minutes: null,
      cause: "config",
    }),
  );
  expect(sent[0].loss_amount).toBeUndefined();
});
it("退回保留原商机和引用版次", async () => {
  const sent = setup();
  const event = {
    source_kind: "service_case",
    issue_key: "导入",
    reason: "缺行",
    owner_id: "sales",
    excerpt: "上传异常",
    cause: "config",
    counterexample: "在线不复现",
  } as DemandEvent;
  render(
    <DemandSource
      auth={props}
      token="t"
      refresh={vi.fn()}
      source={{
        event,
        citation_id: "cid",
        citation_revision: 3,
        opportunity_id: "op",
      }}
    />,
  );
  fireEvent.click(screen.getByText(/服务工单第/));
  expect(screen.getByText(/在线不复现/)).toBeTruthy();
  change("缺件及复验要求", "请补环境");
  fireEvent.click(screen.getByText("退回原提报人"));
  await waitFor(() =>
    expect(sent[0]).toMatchObject({
      expected_revision: 3,
      owner_id: "sales",
      follow_up: "请补环境",
    }),
  );
});
