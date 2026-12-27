import { afterEach, expect, it, vi } from "vitest";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { EscalationBrief, escalation, ResponseTiming } from "./r17-dispatch";
import { ServiceQueue } from "./service-queue";
import type { ServiceCase } from "@/lib/api/commercial-service-cases";
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
const row = {
  id: "svc",
  revision: 3,
  opportunity_id: "deal",
  opportunity_title: "示例",
  baseline: { item: "联调", revision: 2 },
  clocks: {
    response_status: "due",
    first_response_minutes: null,
    response_due_at: "2026-02-01T01:00:00+00:00",
    reopen_count: 2,
  },
  handover: {
    state: "pending",
    on_duty: "值班员",
    can_promise: true,
    missing: ["维护窗口失效"],
  },
  data: {
    state: "open",
    title: "商机接口排查",
    owner_id: "other",
    contract: { id: "1" },
    shift: {
      received: true,
      receiver_id: "值班员",
      readback: { escalation: "联系技术主管", contact: "私密联系人" },
    },
  },
} as unknown as ServiceCase;
it("2.187 uses server pagination for team urgency independently of my own cases", async () => {
  const fetcher = vi
    .fn()
    .mockImplementation(async () => Response.json({ items: [row] }));
  vi.stubGlobal("fetch", fetcher);
  render(
    <ServiceQueue
      token="x"
      space={{ space_id: "s", name: "服务测试", role: "owner" }}
      userId="me"
      onOpen={vi.fn()}
      onExpired={vi.fn()}
      onForbidden={vi.fn()}
    />,
  );
  fireEvent.click(screen.getByText("首响一小时内到期或已过期"));
  expect(await screen.findByText(row.data.title)).toBeTruthy();
  expect(screen.getByText(/首响临期.*09:00/)).toBeTruthy();
  expect(String(fetcher.mock.calls.at(-1)?.[0])).toContain("view=first_hour");
  fireEvent.click(screen.getByText("今日应访及逾期"));
  await waitFor(() =>
    expect(String(fetcher.mock.calls.at(-1)?.[0])).toContain("view=visit_due"),
  );
});
it("2.187 unknown and paused clocks never imply an unverified deadline", () => {
  render(<ResponseTiming clocks={{ ...row.clocks, pending_review: true }} />);
  expect(screen.getByText(/时限待核/)).toBeTruthy();
  expect(screen.queryByText(/首响临期/)).toBeNull();
});
it("2.188 hides historical escalation until active duty is verified, rehearses locally", () => {
  expect(escalation(row).current).toBeUndefined();
  render(<EscalationBrief row={row} member={(x) => x} />);
  fireEvent.click(screen.getByText(/交班与升级核查/));
  expect(screen.queryByText("联系技术主管")).toBeNull();
  expect(screen.getByText(/已重开 2 次/)).toBeTruthy();
  screen.getAllByRole("checkbox").forEach((el) => fireEvent.click(el));
  expect(screen.getByText(/复述完成/)).toBeTruthy();
  expect(row.handover?.state).toBe("pending");
});
it("2.188 shows verified escalation without repeating private contact fields", () => {
  const confirmed: ServiceCase = {
    ...row,
    handover: {
      state: "accepted",
      on_duty: "值班员",
      missing: [],
      can_promise: true,
    },
  };
  render(<EscalationBrief row={confirmed} member={(x) => x} />);
  expect(screen.getByText("联系技术主管")).toBeTruthy();
  expect(screen.queryByText("私密联系人")).toBeNull();
});
