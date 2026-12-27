import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { CaseShift } from "./service-shift";
import type { CaseDetailProps } from "./service-case-events";
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
function makeProps() {
  return {
    row: {
      id: "case",
      revision: 4,
      opportunity_id: "other",
      data: {
        delivery_id: "d",
        delivery_revision: 2,
        item_id: "i",
        purpose: "service",
        owner_id: "service",
        state: "open",
        contract_ref: "约定",
        contract: { id: "terms", revision: 3 },
      },
      baseline: { open_issues: [{ title: "接口联调" }] },
      handover: {
        state: "pending",
        can_promise: true,
        on_duty: "owner",
        missing: ["回退权限待核", "维护窗口无效或已过期"],
      },
    },
    persona: "service",
    userId: "service",
    space: { role: "reviewer", space_id: "space" },
    assignees: [{ user_id: "owner", name: "原工程师" }],
    token: "demo",
    save: vi.fn(async () => true),
    reload: vi.fn(),
    onExpired: vi.fn(),
    onForbidden: vi.fn(),
    busy: false,
  } as unknown as CaseDetailProps;
}
it("lists unresolved items and keeps temporary duty until the incoming user confirms", async () => {
  const props = makeProps();
  const scope = {
    delivery_id: "d",
    revision: 2,
    item_id: "i",
    purpose: "service",
  };
  const current = {
    id: "lot",
    revision: 9,
    data: { scope, state: "operating", title: "上线演练甲" },
  };
  const other = {
    ...current,
    id: "b",
    data: {
      ...current.data,
      scope: { ...scope, item_id: "wrong" },
      title: "其他项",
    },
  };
  const requests = vi.fn(async (url: string) =>
    Response.json(
      url.endsWith("/service-contracts")
        ? { items: [] }
        : {
            items: [current, other],
            receipt_files: [
              {
                id: "a",
                filename: "窗口批复",
                version: 2,
                sha256: "a".repeat(64),
              },
            ],
          },
    ),
  );
  vi.stubGlobal("fetch", requests);
  render(<CaseShift {...props} />);
  expect(screen.getByText(/临时值守 · 原工程师/)).toBeVisible();
  expect(screen.getByText(/冻结时未签收 · 接口联调/)).toBeVisible();
  fireEvent.click(screen.getByText("核对本商机合同与签收批次"));
  expect(await screen.findByText(/上线演练甲/)).toBeInTheDocument();
  expect(requests.mock.calls.every(([url]) => url.includes("/other/"))).toBe(
    true,
  );
  expect(screen.queryByText(/其他项/)).toBeNull();
  for (const [key, value] of Object.entries({
    签收及演练已核的批次: "lot/9",
    维护审批原件: "a",
    本人已核实回退权限: "yes",
    批复开始: "2027-01-01T10:20",
    批复结束: "2027-01-02T12:30",
    首次巡检: "2027-01-01T11:20",
    观察期至: "2027-01-02T12:00",
    下一次回访: "2027-01-02T12:00",
    联系人: "现场",
    等待对象或无需等待: "无",
    临时升级路径: "主管",
  })) {
    fireEvent.change(screen.getByLabelText(key), { target: { value } });
  }
  fireEvent.click(screen.getByText("本人核对第 4 版并接班"));
  await waitFor(() =>
    expect(props.save).toHaveBeenCalledWith(
      "events",
      expect.objectContaining({
        action: "accept_shift",
        readback: expect.objectContaining({
          contract: { id: "terms", revision: 3 },
          lot: { id: "lot", revision: 9 },
          delivery_revision: 2,
          window_attachment_id: "a",
          rollback_allowed: true,
        }),
      }),
    ),
  );
});
it("accepts incomplete terms without promising a deadline and assigns an evidence owner", async () => {
  const props = makeProps();
  props.row.data.contract = undefined;
  props.row.handover!.can_promise = false;
  render(<CaseShift {...props} />);
  expect(
    screen.getByText(/手录条款待复核 · 已受理，不能承诺服务时限/),
  ).toBeVisible();
  fireEvent.click(screen.getByText("指定补证人"));
  fireEvent.change(screen.getByLabelText("由谁补证"), {
    target: { value: "owner" },
  });
  fireEvent.change(screen.getByLabelText("缺少的凭据及回访安排"), {
    target: { value: "请核对合同" },
  });
  fireEvent.click(screen.getByText("退回补证"));
  await waitFor(() =>
    expect(props.save).toHaveBeenCalledWith("events", {
      action: "return_shift",
      proof_owner_id: "owner",
      note: "请核对合同",
    }),
  );
});

it("keeps the on-duty engineer distinct from the incoming owner and internal wait", () => {
  const p = makeProps();
  p.assignees = [
    ...p.assignees,
    { user_id: "service", name: "接班工程师" } as (typeof p.assignees)[number],
  ];
  p.row.data.state = "waiting";
  p.row.data.pause_while_waiting = true;
  p.row.data.events = [
    {
      action: "wait",
      wait_target: "internal",
      note: "等研发核查",
      actor_id: "owner",
      owner_id: "service",
      state: "waiting",
      at: "2028-01-01T12:00:00Z",
    },
  ];
  p.row.clocks = {
    remaining_minutes: 22,
    paused: false,
  } as typeof p.row.clocks;
  render(<CaseShift {...p} />);
  expect(screen.getByText(/待接班 · 接班工程师/)).toHaveTextContent(
    "正式接管前仍由 原工程师 值守",
  );
  expect(screen.getByText(/当前等待 · 等待内部协作/)).toHaveTextContent(
    "按合同日历继续计时 · 等研发核查",
  );
  expect(screen.queryByText(/客户反馈/)).toBeNull();
});
it("separates an elapsed readback from a new scheduled visit and pending approval", () => {
  const p = makeProps();
  p.row.data.state = "waiting";
  p.row.data.events = [];
  p.row.data.shift = {
    readback: {
      next_visit_at: "2028-01-01T10:00:00Z",
      waiting_for: "本周旧安排",
      lot: { revision: 3 },
      window_start: "",
      window_end: "",
      first_inspection: "",
      observe_until: "",
    },
  } as unknown as typeof p.row.data.shift;
  p.row.data.r7_followup = {
    due_on: "2028-01-03",
    status: "pending",
    reason: "follow",
    action: "confirm",
  };
  p.row.clocks = {
    as_of: "2028-01-01T12:00:00Z",
    pending_review: true,
  } as typeof p.row.clocks;
  render(<CaseShift {...p} />);
  expect(screen.getByText(/当前等待 · 等待对象待核/)).toHaveTextContent(
    "计时待核",
  );
  expect(screen.getByText(/接班约定回访/)).toHaveTextContent(
    "约定时间已过，请核实回访记录",
  );
  expect(screen.getByText("下次回访 · 2028-01-03")).toBeVisible();
  expect(screen.getByText(/接班时登记的等待事项/)).toHaveTextContent(
    "本周旧安排",
  );
});
