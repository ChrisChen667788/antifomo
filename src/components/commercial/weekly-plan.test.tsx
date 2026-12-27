import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, it, expect, vi } from "vitest";
import { PortfolioPanel } from "./portfolio-panel";
import { AssignmentReceipt } from "./weekly-plan";
const auth = {
  space: { space_id: "s", name: "合成", role: "owner" as const },
  token: "synthetic",
  onExpired: vi.fn(),
  onForbidden: vi.fn(),
  onOpen: vi.fn(),
};
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
const row = {
  id: "a",
  revision: 7,
  owner_id: "old",
  project: "联合验证",
  title: "完成联调",
  stage: "proposal",
  status: "open",
  in_focus: true,
  opportunity_id: "p",
  due_at: null,
  coordination: {},
  blocker: "blocked",
  latest_review: { review_id: "r", review_revision: 3 },
  blocked_by: ["测试环境"],
  parallel: ["整理用例"],
  choices: [{ id: "d", title: "整理用例", revision: 8 }],
};
const enter = (label: RegExp, value: string) =>
  fireEvent.change(screen.getByLabelText(label), { target: { value } });
it("显示可并行事项，改派锁定会审和原行动修订", async () => {
  const sent: Record<string, unknown>[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init: RequestInit) => {
      if (init.method === "POST") {
        sent.push(JSON.parse(String(init.body)));
        return Response.json({});
      }
      return Response.json(
        url.includes("/weekly?")
          ? {
              total: 1,
              items: [row],
              assignees: [
                { user_id: "old", name: "原经办人" },
                { user_id: "new", name: "新经办人" },
              ],
            }
          : { items: [] },
      );
    }),
  );
  render(<PortfolioPanel {...auth} />);
  fireEvent.click(screen.getByText("周会协调"));
  fireEvent.click(await screen.findByText("完成联调"));
  expect(screen.getByText(/仍可并行 · 整理用例/)).toBeTruthy();
  expect(screen.queryByRole("option", { name: "核实产物并完成" })).toBeNull();
  enter(/拟接收人/, "new");
  enter(/拟跟进日/, "2031-04-10");
  enter(/差异原因/, "请接收并核对");
  fireEvent.click(screen.getByRole("button", { name: "提请改派" }));
  await waitFor(() =>
    expect(sent[0]).toMatchObject({
      action: "propose",
      assignee_id: "new",
      follow_up_on: "2031-04-10",
      expected_revision: 7,
      review_id: "r",
      review_revision: 3,
    }),
  );
});
it("拟接收人在项目行动退回，不能更改原责任和期限", async () => {
  const sent: Record<string, unknown>[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (_: string, init: RequestInit) => {
      sent.push(JSON.parse(String(init.body)));
      return Response.json({});
    }),
  );
  const reload = vi.fn();
  render(
    <AssignmentReceipt
      auth={auth}
      token="synthetic"
      spaceId="s"
      task={{
        ...row,
        weekly_receipt: {
          pending: { assignee_id: "new", due_at: "2031-04-10T10:00:00Z" },
          reason: "检查原件",
          can_respond: true,
          abandoned: false,
        },
      }}
      reload={reload}
    />,
  );
  expect(screen.getByText(/接收前保留原责任/)).toBeTruthy();
  enter(/移交回执/, "return");
  enter(/缺件和退回原因/, "缺少报告");
  fireEvent.click(screen.getByRole("button", { name: "退回并保留原责" }));
  await waitFor(() => expect(reload).toHaveBeenCalledOnce());
  expect(sent[0]).toMatchObject({
    action: "return",
    expected_revision: 7,
    reason: "缺少报告",
  });
  expect(sent[0]).not.toHaveProperty("assignee_id");
  expect(sent[0]).not.toHaveProperty("follow_up_on");
});
