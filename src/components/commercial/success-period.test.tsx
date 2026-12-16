import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, it, expect, vi } from "vitest";
import type { ProjectProps } from "./project-tools";
import { SuccessPeriod, type Period } from "./success-period";
const props = {
  token: "test",
  space: { space_id: "s", role: "reviewer" },
  persona: "service",
  userId: "owner",
  opportunity: { id: "op" },
  assignees: [
    { user_id: "sales", name: "模拟销售", persona: "sales" },
    { user_id: "owner", name: "模拟服务", persona: "service" },
  ],
  onForbidden: vi.fn(),
  onExpired: vi.fn(),
} as unknown as ProjectProps;
export const body: Period = {
  account_id: "account",
  contract_id: "c",
  contract_ref: "合成合同",
  contract_revision: 2,
  period_start: "2026-12-07",
  period_end: "2026-12-14",
  notice_on: null,
  plan_revision: 5,
  totals: { met: 1, gap: 1, unknown: 1 },
  missing_days: ["2026-12-09"],
  decline: true,
  usage: [
    {
      observed_on: "2026-12-08",
      active: 0,
      eligible: 7,
      evidence: "日报",
      corrected: false,
    },
  ],
  tickets: [],
  commitments: [],
  outcomes: [],
  usage_diagnostics: {
    duplicate: 0,
    outside_period: 0,
    received: 1,
    undated: 0,
    invalid: 0,
  },
};
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
it("查阅期内缺测和确证零值并冻结到选中销售", async () => {
  const sent: Record<string, unknown>[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init: RequestInit) => {
      if (init.method === "POST") sent.push(JSON.parse(String(init.body)));
      return Response.json(
        url.includes("revision=") || init.method === "POST"
          ? {
              id: "p",
              revision: 1,
              data: {
                ...body,
                note: "待回访",
                owner_id: "owner",
                sales_id: "sales",
              },
            }
          : { preview: body, basis: "frozen", latest: null },
      );
    }),
  );
  render(<SuccessPeriod props={props} planId="plan" today="2026-12-13" />);
  fireEvent.click(screen.getByText("按合同期间交接给销售"));
  expect(await screen.findByText(/12-09 · 使用未知/)).toBeTruthy();
  expect(screen.getByText(/0 \/ 7 人/)).toBeTruthy();
  fireEvent.change(screen.getByLabelText("销售接收人"), {
    target: { value: "sales" },
  });
  fireEvent.change(screen.getByLabelText("待核原因与补证动作"), {
    target: { value: "补齐缺测" },
  });
  fireEvent.click(screen.getByRole("button", { name: "发出本期交接" }));
  await waitFor(() =>
    expect(sent[0]).toMatchObject({
      basis: "frozen",
      expected_revision: 0,
      plan_revision: 5,
      sales_id: "sales",
      period_start: "2026-12-07",
      period_end: "2026-12-14",
    }),
  );
  await screen.findByText(/补证人 模拟服务/);
});
it("切换观察日期时隐藏旧数值，销售只能核对", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string) =>
      url.includes("12-07")
        ? Response.json({ preview: body, basis: "x", latest: null })
        : Response.json({ detail: "不可见" }, { status: 403 }),
    ),
  );
  render(
    <SuccessPeriod
      props={{ ...props, persona: "sales" }}
      planId="p"
      today="2026-12-13"
    />,
  );
  fireEvent.click(screen.getByText("按合同期间交接给销售"));
  await screen.findByText(/合成合同/);
  expect(screen.queryByText("发出本期交接")).toBeNull();
  fireEvent.change(screen.getByLabelText(/观察起日/), {
    target: { value: "2026-12-08" },
  });
  await waitFor(() => expect(props.onForbidden).toHaveBeenCalled());
  expect(screen.queryByText(/合成合同/)).toBeNull();
});
