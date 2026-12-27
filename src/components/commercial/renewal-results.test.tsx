import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, it, expect, vi } from "vitest";
import type { ProjectProps } from "./project-tools";
import { RenewalResults } from "./renewal-results";
const props = {
  token: "test",
  space: { space_id: "s", role: "reviewer" },
  persona: "sales",
  userId: "sales",
  opportunity: { id: "op" },
  assignees: [],
  onForbidden: vi.fn(),
  onExpired: vi.fn(),
} as unknown as ProjectProps;
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
const fixture = (actions: string[], status = "accepted") => {
  const sent: Record<string, unknown>[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (_url: string, init: RequestInit) => {
      if (init.method === "POST") sent.push(JSON.parse(String(init.body)));
      return Response.json({
        items: [
          {
            handoff_id: "h",
            handoff_rev: 2,
            period: {
              internal_choice: "renew",
              totals: {},
              usage: [],
              missing_days: [],
              usage_diagnostics: {},
              tickets: [],
              commitments: [],
              outcomes: [],
            },
            actions,
            status,
            revision: 1,
            result: {},
            expansions: {},
          },
        ],
        proofs: [],
        totals: { pending: 1, known: 0 },
      });
    }),
  );
  render(<RenewalResults props={props} />);
  fireEvent.click(screen.getByText("按合同期间登记客户决定"));
  return sent;
};
const set = (label: string, value: string) =>
  fireEvent.change(screen.getByLabelText(label), { target: { value } });
it("内部建议与未决分开，切换签署条件不能带入回访日", async () => {
  const sent = fixture(["result"]);
  await screen.findByText(/内部意见 · 建议续约/);
  expect(screen.getByText(/已知选择 0/)).toBeTruthy();
  set("客户选择", "adjust");
  expect(screen.getByLabelText("已签范围变化")).toBeTruthy();
  expect(screen.queryByLabelText("下次确认日期")).toBeNull();
  set("客户选择", "pending");
  set("使用方意见", "希望增加");
  set("出资方意见", "未定");
  set("回传服务的待办", "请核实范围");
  set("下次确认日期", "2026-12-24");
  fireEvent.click(screen.getByText("登记客户决定"));
  await waitFor(() =>
    expect(sent[0]).toMatchObject({
      choice: "pending",
      handoff_rev: 2,
      expected_revision: 1,
      next_check: "2026-12-24",
    }),
  );
  expect(sent[0].proof_ref).toBeUndefined();
});
it("退回要求列出缺件，不开放终局登记", async () => {
  const sent = fixture(["accept", "return"], "waiting");
  await screen.findByText(/内部意见/);
  set("办理交接", "return");
  expect(screen.queryByLabelText("客户选择")).toBeNull();
  set("请列出缺件", "成效原件待补");
  fireEvent.click(screen.getByRole("button", { name: "退回补件" }));
  await waitFor(() =>
    expect(sent[0]).toMatchObject({ action: "return", note: "成效原件待补" }),
  );
});
