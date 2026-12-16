import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, it, expect, vi } from "vitest";
import type { ProjectProps } from "./project-tools";
import { DemandSubmission } from "./demand-events";
import { PortfolioPanel } from "./portfolio-panel";
const props = {
  token: "test",
  space: { space_id: "s", role: "owner" as const, name: "演练" },
  persona: "sales" as const,
  userId: "sales",
  opportunity: { id: "op" },
  assignees: [],
  onForbidden: vi.fn(),
  onExpired: vi.fn(),
  onOpen: vi.fn(),
};
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
const setup = (items: unknown[]) => {
  const sent: Record<string, unknown>[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (_url: string, init: RequestInit) => {
      if (init.method === "POST") sent.push(JSON.parse(String(init.body)));
      return Response.json({ items });
    }),
  );
  return sent;
};
const change = (name: string, value: string) =>
  fireEvent.change(screen.getByLabelText(name), { target: { value } });
const event = {
  source_kind: "service_case",
  event_id: "e",
  event_rev: 2,
  owner_id: "sales",
  reporter_id: "sales",
  cause: "config",
  issue_key: "导入",
  reason: "缺失",
};
it("提报人收到原场景标准和替代路径，再次失败只重开这一项", async () => {
  const sent = setup([
    {
      id: "c",
      revision: 1,
      data: event,
      callback: {
        decision_id: "d",
        decision_revision: 2,
        citation_revision: 1,
        review_on: "2031-02-01",
        alternative: "核文件",
        verify: "先验十条",
        choice: "schedule",
        result: { status: "pending" },
      },
    },
  ]);
  render(
    <DemandSubmission
      props={props as unknown as ProjectProps}
      kind="service_case"
      id="e"
      revision={2}
    />,
  );
  fireEvent.click(screen.getByText("提交产品缺口"));
  await screen.findByText(/先验十条/);
  expect(screen.getByText(/内部排期不构成客户承诺/)).toBeTruthy();
  change("现场复验", "no");
  change("实际观察与剩余问题", "仍有一条缺失");
  fireEvent.click(screen.getByText("提交原场景复验"));
  await waitFor(() =>
    expect(sent[0]).toMatchObject({
      decision_id: "d",
      decision_revision: 2,
      citation_revision: 1,
      solved: false,
    }),
  );
});
it("同名客户逐户核实，仅已验证项可送方法审阅", async () => {
  const sources = ["a", "b"].map((id, i) => ({
    account_id: id,
    account_name: "同名单位",
    identity_status: "candidate",
    opportunity_id: id,
    citation_id: id,
    citation_revision: 1,
    title: "商机" + id,
    event,
    verification: { status: i ? "verified" : "reopen" },
  }));
  const sent = setup([
    {
      key: "g",
      basis: "s",
      revision: 1,
      question: "导入",
      accounts: 2,
      projects: 2,
      occurrences: 2,
      sources,
    },
  ]);
  render(<PortfolioPanel {...props} />);
  fireEvent.click(await screen.findByText("导入 · 配置与实施核查"));
  expect(screen.getAllByText("整理为本地经验草稿")).toHaveLength(1);
  change("核对候选客户 同名单位 · a", "checked");
  change("核对候选客户 同名单位 · b", "checked");
  change("原场景复验标准", "一致");
  change("可分享的替代步骤", "核对列");
  change("取舍理由", "内部");
  change("下次复核日期", "2031-02-02");
  fireEvent.click(screen.getByText("登记产品取舍"));
  await waitFor(() =>
    expect(sent[0]).toMatchObject({
      checked_accounts: ["a", "b"],
      alternative: "核对列",
      verify: "一致",
    }),
  );
  expect(sent[0].check_a).toBeUndefined();
});
