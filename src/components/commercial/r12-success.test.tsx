import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { ProjectProps } from "./project-tools";
import { R12Success } from "./r12-success";
import {
  actionFields,
  bodyFor,
  type Plan,
  type Board,
} from "./r12-success-fields";

const props = {
  token: "local",
  userId: "server",
  persona: "service",
  space: { space_id: "s", role: "reviewer" },
  opportunity: { id: "project" },
  assignees: [
    {
      user_id: "server",
      name: "服务班长",
      persona: "service",
      role: "reviewer",
    },
    { user_id: "seller", name: "销售同事", persona: "sales", role: "editor" },
  ],
  onExpired: vi.fn(),
  onForbidden: vi.fn(),
} as unknown as ProjectProps;
const ticket = { id: "case", revision: 4, title: "隔离接口工单" };
const plan: Plan = {
  id: "plan",
  revision: 1,
  today: "2026-12-02",
  actions: ["targets"],
  blocking: ["尚未设定"],
  can_renew: false,
  source: { title: ticket.title, current_revision: 4 },
  window: null,
  delivery_outcomes: [],
  renewal_checklist: [],
  data: {
    stage: "active",
    title: "业务接口采用",
    ticket,
    commitments: [{ id: "required", title: "可用账号" }],
    interventions: [],
    observations: [],
    history: [],
  },
};
const empty: Board = { choices: [ticket], items: [] };
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
it("pins the chosen service case, separates commitment lines and submits numeric thresholds on the saved revision", async () => {
  let board = empty;
  const commands: Record<string, unknown>[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (_u: string, init: RequestInit) => {
      if (init.method === "POST") {
        commands.push(JSON.parse(String(init.body)));
        board = { choices: [ticket], items: [plan] };
        return Response.json(plan);
      }
      return Response.json(board);
    }),
  );
  render(<R12Success {...props} />);
  fireEvent.change(await screen.findByLabelText("来源服务工单"), {
    target: { value: "case" },
  });
  fireEvent.change(screen.getByLabelText("计划名称"), {
    target: { value: plan.data.title },
  });
  fireEvent.change(screen.getByLabelText("服务承诺（每行一项）"), {
    target: { value: "可用账号\n\n  请求稳定 " },
  });
  fireEvent.click(screen.getByRole("button", { name: "建立客户成功计划" }));
  expect(
    await screen.findByRole("heading", { name: "业务接口采用 · 持续跟踪" }),
  ).toBeVisible();
  expect(commands[0]).toMatchObject({
    expected_revision: 0,
    ticket: { id: "case", revision: 4 },
    commitments: ["可用账号", "请求稳定"],
  });
  fireEvent.change(screen.getByLabelText("目标采用率（%）"), {
    target: { value: "80" },
  });
  fireEvent.change(screen.getByLabelText("目标请求成功率（%）"), {
    target: { value: "95" },
  });
  fireEvent.click(screen.getByRole("button", { name: "设定健康阈值" }));
  await waitFor(() =>
    expect(commands[1]).toMatchObject({
      action: "targets",
      expected_revision: 1,
      adoption: 80,
      reliability: 95,
    }),
  );
});
it("ignores a delayed response after switching projects and hides previously visible data after a revoked refresh", async () => {
  let resolve: ((r: Response) => void) | undefined;
  let allowed = true;
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string) => {
      if (String(url).includes("/project/"))
        return new Promise<Response>((r) => {
          resolve = r;
        });
      return Response.json(
        allowed ? { ...empty, items: [plan] } : { choices: [], items: [] },
      );
    }),
  );
  const ui = render(<R12Success {...props} />);
  await waitFor(() => expect(resolve).toBeDefined());
  ui.rerender(
    <R12Success
      {...props}
      opportunity={{ ...props.opportunity, id: "next" }}
    />,
  );
  await screen.findByRole("heading", { name: "业务接口采用 · 持续跟踪" });
  await act(async () =>
    resolve!(
      Response.json({
        ...empty,
        items: [{ ...plan, data: { ...plan.data, title: "上一商机私有计划" } }],
      }),
    ),
  );
  expect(screen.queryByText(/上一商机私有计划/)).not.toBeInTheDocument();
  allowed = false;
  fireEvent.focus(window);
  await screen.findByText(/先在本商机登记/);
  expect(
    screen.queryByRole("heading", { name: "业务接口采用 · 持续跟踪" }),
  ).not.toBeInTheDocument();
});
it("offers eligible decision branches and pairs each intervention with a different assignee", () => {
  const row = {
    ...plan,
    data: {
      ...plan.data,
      interventions: [
        {
          id: "i",
          issue: "批量失败",
          measure: "核查连接",
          owner_id: "server",
          due_on: "2026-12-02",
          status: "open",
          attempts: [],
        },
      ],
    },
  };
  const pick = actionFields("reassign", row, props);
  expect(pick[0].options).toEqual([["i/seller", "批量失败 → 销售同事"]]);
  expect(bodyFor(pick, { assignment: "i/seller", reason: "轮值" })).toEqual({
    item: "i",
    owner_id: "seller",
    reason: "轮值",
  });
  expect(
    actionFields("propose", row, props)[0].options?.map((o) => o[0]),
  ).toEqual(["adjust", "exit"]);
});
