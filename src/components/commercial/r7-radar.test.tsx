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

it("previews one recipient, one due date and a named client before dispatch", async () => {
  const calls = server([{
    check_id:"c",check_revision:2,applicant_id:"a",subject:"合成企业",title:"专项扶持",
    window_start:"2027-01-01",window_end:"2027-03-01",status:"eligible",criteria:[],decision:null,decision_revision:0,
  }]);
  render(<R7PolicyAction {...props}/>);
  const receiver=await screen.findByLabelText("销售接收人");
  fireEvent.change(receiver,{target:{value:"sale"}});
  fireEvent.change(screen.getByLabelText("回访日"),{target:{value:"2027-02-01"}});
  expect(screen.getByText(/派发预览 · 销售 · 2027-02-01/)).toBeTruthy();
  fireEvent.click(screen.getByText("派发销售回访"));
  await waitFor(()=>expect(calls[0]).toMatchObject({
    step:"assign",action_kind:"qualification",owner_id:"sale",check_id:"c",check_revision:2,
    due_on:"2027-02-01",expected_revision:0,amounts:[],
  }));
});

it("keeps a recorded intention separate from a denied budget and blocks expired advancement",async()=>{
  const calls=server([{
    check_id:"c",check_revision:1,applicant_id:"a",subject:"合成企业",title:"专项扶持",status:"closed",criteria:[],
    decision_revision:3,decision:{id:"follow",revision:3,data:{owner_id:"sale",disposition:"investigate",next_step:"补证",
      followup:{owner_id:"sale",action_kind:"procurement",due_on:"2027-02-01",status:"supplement",question:"核实预算",
        budget_state:"needs_verification",amounts:{intent:{value:"1000000",currency:"CNY",source:{quote:"采购意向预算100万元"}}},
        intent:{buyer:"合成企业",ref:{quote:"采购意向预算100万元"}},events:[{step:"supplement",reason:"暂缓",budget_counter:{quote:"预算未批准"}}]}}}
  }]);
  render(<R7PolicyAction {...props} initialCheck="c"/>);
  expect(await screen.findByText(/预算反证 · 预算未批准/)).toBeTruthy();
  expect(screen.getByText("1000000 CNY")).toBeTruthy();
  expect(screen.queryByText("推进申报")).toBeNull();
  fireEvent.change(screen.getByLabelText("办理说明"),{target:{value:"窗口关闭，停止跟进"}});
  fireEvent.click(screen.getByText("停止跟进"));
  await waitFor(()=>expect(calls[0]).toMatchObject({step:"abandon",expected_revision:3,owner_id:"sale",disposition:"archive"}));
});
