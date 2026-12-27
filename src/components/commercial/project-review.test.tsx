import { cleanup, render, screen, fireEvent, waitFor } from "@testing-library/react";
import { afterEach, it, expect, vi } from "vitest";
import { Opportunity } from "@/lib/api/commercial-business";
import { ProjectReview } from "./project-review";
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
it("uses the actual project and persona, retaining a concrete gap for the role opinion", async () => {
  const review = {
    id: "rev",
    revision: 1,
    data: {
      question: "是否投入 POC",
      requested_roles: ["sales", "sa", "manager"],
      decision_owner_id: "other",
      status: "open",
      opinions: [
        {
          role: "sa",
          position: "support",
          reason: "有可复核来源",
          evidence_excerpts: [{ label: "拜访记录 · 第 1 版", quote: "已核实脱敏测试样本" }],
        },
      ],
      show_discussion: true,
    },
  };
  const calls: { url: string; data: Record<string, unknown> }[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (u: string, opt: RequestInit) => {
      const url = new URL(u);
      let result: unknown = { items: [] };
      if (url.pathname.endsWith("/decision-reviews")) result = { items: [review] };
      if (url.pathname.endsWith("/signals/sig")) result = { id: "sig", revision_id: "r", spans: [] };
      if (url.pathname.endsWith("/coaching")) result = { targets: [], materials: [], manager_comments: [] };
      if (url.pathname.endsWith("/opinions")) {
        calls.push({ url: url.pathname, data: JSON.parse(String(opt.body)) });
        result = review;
      }
      return new Response(JSON.stringify(result), { status: 200 });
    }),
  );
  render(
    <ProjectReview
      userId="me"
      persona="sales"
      token="t"
      space={{ space_id: "s", name: "甲", role: "reviewer" }}
      opportunity={{ id: "opp", signal_id: "sig" } as Opportunity}
      assignees={[]}
      onExpired={vi.fn()}
      onForbidden={vi.fn()}
    />,
  );
  await screen.findByRole("heading", { name: "是否投入 POC" });
  expect(screen.getByText("已核实脱敏测试样本")).toBeInTheDocument();
  fireEvent.click(screen.getByText("记录岗位意见"));
  const role = screen.getByLabelText("意见岗位") as HTMLSelectElement;
  expect(Array.from(role.options, (o) => o.value)).toEqual(["", "sales"]);
  fireEvent.change(role, { target: { value: "sales" } });
  fireEvent.change(screen.getByLabelText("建议"), {
    target: { value: "defer" },
  });
  fireEvent.change(screen.getByLabelText("意见依据"), {
    target: { value: "预算仍待核对" },
  });
  fireEvent.change(screen.getByLabelText("缺少的证据"), {
    target: { value: "预算批复" },
  });
  fireEvent.click(screen.getByRole("button", { name: "提交岗位意见" }));
  await waitFor(() => expect(calls).toHaveLength(1));
  expect(calls[0].data).toMatchObject({
    role: "sales",
    gap: "预算批复",
    references: [],
    expected_revision: 1,
  });
  expect(screen.queryByText("登记决策")).toBeNull();
});

it("starts sales engineers in their own practice and keeps other roles available for reading", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (u: string) => {
      const url = new URL(u);
      let value: unknown = { items: [] };
      if (url.pathname.endsWith("/signals/sig")) value = { id: "sig", spans: [] };
      if (url.pathname.endsWith("/coaching"))
        value = {
          targets: [{ key: "interface", question: "核对接口版本" }],
          materials: [],
          manager_comments: [],
          next_action: "安排接口联调",
        };
      return new Response(JSON.stringify(value), { status: 200 });
    }),
  );
  render(
    <ProjectReview
      userId="sa"
      persona="sa"
      token="t"
      space={{ space_id: "s", name: "甲", role: "editor" }}
      opportunity={{ id: "opp", signal_id: "sig" } as Opportunity}
      assignees={[]}
      onExpired={vi.fn()}
      onForbidden={vi.fn()}
    />,
  );
  await screen.findByRole("button", { name: "检查演练遗漏" });
  expect((screen.getByLabelText("演练角色") as HTMLSelectElement).value).toBe("sa");
  expect(screen.getByText(/安排接口联调/)).toBeInTheDocument();
  fireEvent.change(screen.getByLabelText("演练角色"), {
    target: { value: "sales" },
  });
  await screen.findByText("核对接口版本");
  expect(screen.queryByRole("button", { name: "检查演练遗漏" })).toBeNull();
});

it("shows revoked customer tests as paused without exposing a start action", async () => {
  vi.stubGlobal("fetch", vi.fn(async (u:string) => {
    const path=new URL(u).pathname;
    const data=path.endsWith("/signals")?[]:path.endsWith("/decision-reviews")?{items:[{id:"r",revision:6,data:{
      question:"验证是否投入",status:"decided",requested_roles:["sales","sa","delivery","service"],
      decision_owner_id:"me",opinions:[],decision:{choice:"adopt"},opinion_count:4,
      prohibition:"未经授权不得承诺交期",basis:{poc_id:"p",poc_revision:1}
    }}]}:path.endsWith("/start")?{item:{revision:2,data:{status:"paused",blocked:true,spent_fen:300,exit_at:"2031-12-31T00:00:00Z"}}}:
    path.endsWith("/signals/sig")?{id:"sig",revision_id:"s",spans:[]}:
    path.endsWith("/coaching")?{targets:[],materials:[],manager_comments:[]}:{items:[]};
    return new Response(JSON.stringify(data));
  }));
  render(<ProjectReview userId="me" persona="sales" token="t" space={{space_id:"s",name:"合成",role:"owner"}}
    opportunity={{id:"o",signal_id:"sig"} as Opportunity} assignees={[]} onExpired={vi.fn()} onForbidden={vi.fn()}/>);
  fireEvent.click(await screen.findByText("核对启动条件"));
  expect(await screen.findByText(/已耗 3 元/)).toBeInTheDocument();
  expect(screen.queryByText("启动客户验证")).toBeNull();
});
