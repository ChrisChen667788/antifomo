import {
  render,
  screen,
  fireEvent,
  cleanup,
  waitFor,
} from "@testing-library/react";
import { vi, it, expect, afterEach } from "vitest";
import type { ProjectProps } from "./project-tools";
import type { IntelligenceProps } from "./source-panels";
import { R7BidDecision, R7Coverage, R7PolicyAction } from "./r7-radar";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
const props: ProjectProps = {
  token: "test",
  userId: "sale",
  space: { space_id: "space", role: "editor", name: "合成空间" },
  opportunity: {
    id: "deal",
    space_id: "space",
    account_id: "account",
    signal_id: "signal",
    title: "合成项目",
    owner_id: "sale",
    stage: "lead",
    next_action: "核实",
    deadline: null,
    revision: 1,
    stage_events: [],
    actions: [],
    latest_assessment: null,
  },
  assignees: [{ user_id: "sale", name: "销售", role: "editor" }],
  onExpired: vi.fn(),
  onForbidden: vi.fn(),
};
function server(items: unknown[]) {
  const calls: Record<string, unknown>[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (_: string, init: RequestInit) => {
      if (init.body) calls.push(JSON.parse(String(init.body)));
      return new Response(JSON.stringify({ items }));
    }),
  );
  return calls;
}

it("2.27 shows individual missing URLs and saves an edited manifest using its exact period revision", async () => {
  const calls = server([
    {
      id: "period",
      revision: 3,
      data: {
        source_id: "src",
        start: "2026-11-01",
        end: "2026-11-07",
        manifest_ref: "目录",
        expected_urls: ["https://example.org/a"],
      },
      source_name: "政策栏目",
      covered_on_time: 0,
      missing: 1,
      late: 0,
      period_closed: true,
      rows: [{ url: "https://example.org/a", status: "missing" }],
    },
  ]);
  render(
    <R7Coverage
      {...props}
      api={
        {
          sources: vi.fn().mockResolvedValue([{ id: "src", name: "政策栏目" }]),
        } as unknown as IntelligenceProps["api"]
      }
    />,
  );
  fireEvent.click(await screen.findByRole("button", { name: /政策栏目/ }));
  expect(screen.getByText(/待补采 · https/)).toBeTruthy();
  fireEvent.change(screen.getByLabelText("清单依据"), {
    target: { value: "目录更正" },
  });
  fireEvent.click(screen.getByRole("button", { name: "保存核查周期" }));
  await waitFor(() =>
    expect(calls[0]).toMatchObject({
      source_id: "src",
      expected_revision: 3,
      manifest_ref: "目录更正",
      expected_urls: ["https://example.org/a"],
    }),
  );
});

it("2.28 displays the policy excerpt and blocks advancement until the applicant conditions are verified", async () => {
  const calls = server([
    {
      check_id: "policy",
      title: "数字化专项",
      subject: "申请企业",
      window_start: null,
      window_end: null,
      status: "investigate",
      criteria: [
        {
          dimension: "subject",
          state: "unknown",
          reason: "补申请材料",
          quote: "企业为申报主体",
        },
      ],
      decision: null,
      decision_revision: 0,
    },
  ]);
  render(<R7PolicyAction {...props} />);
  expect(await screen.findByText(/企业为申报主体/)).toBeTruthy();
  expect(
    (screen.getByRole("option", { name: "推进申报" }) as HTMLOptionElement)
      .disabled,
  ).toBe(true);
  fireEvent.change(screen.getByLabelText("下一步动作"), {
    target: { value: "向客户核实主体" },
  });
  fireEvent.click(screen.getByRole("button", { name: "保存政策研判" }));
  await waitFor(() =>
    expect(calls[0]).toMatchObject({
      owner_id: "sale",
      disposition: "investigate",
      next_step: "向客户核实主体",
    }),
  );
});

it("2.29 marking a failed supplier qualification blocks the recommendation and records the relevant clause", async () => {
  const calls = server([
    {
      bid_id: "bid",
      bid_revision: 4,
      package_key: "A",
      title: "软件平台",
      blockers: [],
      decision_revision: 0,
      decision: null,
      rows: [
        {
          id: "req",
          label: "有效资质",
          quote: "需具备资质",
          proof_quote: "证明文件",
          state: "met",
          owner_id: "sale",
        },
      ],
    },
  ]);
  render(<R7BidDecision {...props} />);
  fireEvent.click(await screen.findByRole("checkbox", { name: /有效资质/ }));
  expect(
    (screen.getByRole("option", { name: "建议投标" }) as HTMLOptionElement)
      .disabled,
  ).toBe(true);
  fireEvent.change(screen.getByLabelText("本包决策理由"), {
    target: { value: "证书需补办" },
  });
  fireEvent.click(screen.getByRole("button", { name: "保存投标决策" }));
  await waitFor(() =>
    expect(calls[0]).toMatchObject({
      bid_id: "bid",
      bid_revision: 4,
      outcome: "hold",
      failed_row_ids: ["req"],
    }),
  );
});
