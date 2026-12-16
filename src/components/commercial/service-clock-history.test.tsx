import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { CaseDetailProps } from "./service-case-events";
import { ServiceClockHistory } from "./service-clock-history";
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
function makeProps() {
  const start = "2026-11-12T17:30:00+08:00";
  const segments = [
    {
      start,
      end: "2026-11-12T18:00:00+08:00",
      reason: "internal",
      response_seconds: 1800,
      charged_seconds: 1800,
      calendar_rev: 1,
    },
  ];
  return {
    row: {
      id: "c",
      revision: 3,
      opportunity_id: "o",
      data: {
        owner_id: "svc",
        contract: { id: "contract", revision: 2 },
        events: [],
        state: "open",
        clock_revisions: [
          {
            case_revision: 2,
            effective_at: start,
            original: { charged_minutes: 30, segments },
            updated: { as_of: start, charged_minutes: 60, segments },
          },
        ],
      },
      clocks: { charged_minutes: 60, segments },
    },
    space: { role: "reviewer" },
    userId: "svc",
    busy: false,
    save: vi.fn(async () => true),
  } as unknown as CaseDetailProps;
}
it("keeps a calendar amendment visible and sends an internal alert without a customer response", async () => {
  const props = makeProps();
  render(<ServiceClockHistory {...props} />);
  fireEvent.click(screen.getByText(/合同计时明细/));
  expect(screen.getAllByText("内部等待计时")[0]).toBeVisible();
  expect(screen.getByText(/原 30 → 新 60 分钟/)).toBeVisible();
  fireEvent.change(screen.getByLabelText("提醒时钟"), { target: { value: "processing" } });
  fireEvent.change(screen.getByLabelText("已计入分钟阈值"), { target: { value: "45" } });
  fireEvent.click(screen.getByText("记录内部提醒"));
  await waitFor(() =>
    expect(props.save).toHaveBeenCalledWith("events", {
      action: "clock_warning",
      note: "内部提醒",
      warning: { clock_kind: "processing", threshold_minutes: 45 },
    }),
  );
});
it("blocks alerts for gaps and loads only this project's authorised hold documents", async () => {
  const p = makeProps();
  p.row.clocks.pending_review = true;
  p.row.data.state = "waiting";
  p.row.data.pause_while_waiting = true;
  p.row.data.contract_terms = {
    opens: "09:00",
    closes: "18:00",
    calendar: "custom",
    pause_rule: "approval",
  };
  p.row.data.events = [
    {
      action: "wait",
      wait_target: "customer",
      at: "",
      state: "waiting",
      actor_id: "svc",
      note: "",
      owner_id: "svc",
    },
  ];
  vi.stubGlobal(
    "fetch",
    vi.fn(async () =>
      Response.json({ receipt_files: [{ id: "a", filename: "客户批复", version: 1, sha256: "aa" }] }),
    ),
  );
  render(<ServiceClockHistory {...p} />);
  fireEvent.click(screen.getByText(/合同计时明细/));
  expect(screen.queryByText("记录内部提醒")).toBeNull();
  fireEvent.click(screen.getByText("选择项目暂停批复"));
  expect(await screen.findByText(/客户批复 · 第/)).toBeInTheDocument();
});
