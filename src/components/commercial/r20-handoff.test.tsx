import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { Opportunity } from "@/lib/api/commercial-business";
import type { BidSummary } from "./r7-radar";
import { GlobalHandoff } from "./r20-handoff";
import { clocks, handoff, zones, type Zone } from "./r20-handoff-data";

const base: Opportunity = {
  id: "project-private",
  owner_id: "person-private",
  title: "company-private",
  next_action: "quote-private",
  space_id: "space-private",
  account_id: "account-private",
  signal_id: "signal-private",
  revision: 6,
  stage: "proposal",
  stage_events: [],
  actions: [],
  latest_assessment: null,
  deadline: "2027-03-15T08:30:00+08:00",
};
const bid: BidSummary = {
  bid_id: "bid-private",
  package_key: "01",
  title: "lot-private",
  clock_title: "clock-private",
  rows: [
    {
      id: "id-private",
      label: "label-private",
      quote: "secret-private",
      state: "gap",
    },
  ],
  blockers: ["blocker-private"],
  terminated: false,
  decision: null,
  decision_current: false,
  decision_revision: 0,
  bid_revision: 4,
  recommendation_current: false,
  deadline: "2027-10-30T16:30:00Z",
  deadline_status: "upcoming",
};
const oldClipboard = Object.getOwnPropertyDescriptor(navigator, "clipboard");
afterEach(() => {
  cleanup();
  if (oldClipboard) Object.defineProperty(navigator, "clipboard", oldClipboard);
  else Reflect.deleteProperty(navigator, "clipboard");
});
function open() {
  const view = render(<GlobalHandoff opportunity={base} bids={[bid]} />);
  const button = screen.getByRole("button", { name: "跨时区交接" });
  expect(button).toHaveAttribute("aria-expanded", "false");
  fireEvent.click(button);
  return { view, button };
}
it("identifies the actual offset on both sides of the repeated US hour and the UK's spring jump", () => {
  expect(clocks("2026-11-01T05:30:00Z", "America/New_York")?.remote).toEqual({
    day: "2026-11-01",
    clock: "01:30",
    offset: "UTC-04:00",
  });
  expect(clocks("2026-11-01T06:30:00Z", "America/New_York")?.remote).toEqual({
    day: "2026-11-01",
    clock: "01:30",
    offset: "UTC-05:00",
  });
  expect(clocks("2026-03-29T00:59:59Z", "Europe/London")?.remote.clock).toBe(
    "00:59:59",
  );
  expect(clocks("2026-03-29T01:00:00Z", "Europe/London")?.remote.clock).toBe(
    "02:00",
  );
});
it("handles offset inputs, leap dates, fractional seconds, half-hour zones and changes of date", () => {
  const x = clocks("2028-03-01T00:00:09.100310+08:00", "Asia/Kolkata");
  expect(x?.difference).toBe(-1);
  expect(x?.remote).toEqual({
    day: "2028-02-29",
    clock: "21:30:09.10031",
    offset: "UTC+05:30",
  });
  expect(clocks("2026-12-31T15:59Z", "Australia/Sydney")?.difference).toBe(1);
  for (const zone of Object.keys(zones))
    expect(clocks("2026-12-31T16:00Z", zone as Zone)?.base.day).toBe(
      "2027-01-01",
    );
});
it("rejects ambiguous or invalid times instead of using the device zone", () => {
  for (const value of [
    null,
    "",
    "2027-11-20",
    "2027-11-20T10:20:00",
    "2027-11-20T12:30:00-00:00",
    "2027-02-29T12:30:00Z",
    "2027-11-20T25:30:00Z",
    "2027-11-20T05:30+17:30",
  ])
    expect(clocks(value, "Asia/Singapore")).toBeNull();
  expect(clocks(base.deadline, "__proto__" as Zone)).toBeNull();
  expect(
    handoff({ ...base, deadline: null }, [bid], null, "UTC", "en")?.text,
  ).toContain("Time unverified");
});
it("keeps the follow-up separate, drops identifiers and arbitrary lot text and marks ambiguous lot numbers", () => {
  const brief = handoff(base, [bid], null, "UTC", "en")!.text;
  expect(brief).toContain("Internal follow-up only");
  expect(brief).not.toMatch(/private|Lot|10-30/);
  const report = handoff(base, [bid], 0, "UTC", "en")!.text;
  expect(report).toContain("Lot 01 · v4");
  expect(report).toContain("Lot submission deadline");
  expect(report).not.toMatch(/private|03-15|[\u4E00-\u9FA5]/);
  expect(
    handoff(base, [{ ...bid, package_key: "private" }], 0, "UTC", "en")!.text,
  ).toContain("Confirm lot reference");
  expect(
    handoff(base, [bid, { ...bid, package_key: "第1包" }], 0, "UTC", "en")!
      .text,
  ).toContain("Confirm lot reference");
  expect(handoff(base, [], 0, "UTC", "en")).toBeNull();
});
it("suppresses old clocks if a lot is terminated, past, not verified, or the opportunity is closed", () => {
  for (const input of [
    { terminated: true },
    { deadline_status: "ended" },
    { deadline_status: "unknown" },
    { deadline_status: undefined },
  ]) {
    const result = handoff(base, [{ ...bid, ...input }], 0, "UTC", "both")!;
    expect(result.pair).toBeNull();
    expect(result.text).not.toContain("2027");
  }
  expect(
    handoff({ ...base, stage: "lost" }, [bid], 0, "UTC", "en")?.text,
  ).toContain("closed");
});
it("copies only the explicit current preview and clears it when the visible lot is removed", async () => {
  const writeText = vi.fn().mockResolvedValue(undefined);
  Object.defineProperty(navigator, "clipboard", {
    configurable: true,
    value: { writeText },
  });
  const { view, button } = open();
  const select = (key: string, value: string) =>
    fireEvent.change(screen.getByLabelText(key), { target: { value } });
  select("交接事项", bid.bid_id);
  select("接手地时区", "America/New_York");
  select("摘要语言", "en");
  const preview = screen.getByLabelText("交接摘要预览");
  expect(preview).toHaveAttribute("lang", "en");
  expect(preview).toHaveTextContent("New York");
  expect(writeText).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "复制摘要" }));
  await screen.findByText(/^已复制/);
  expect(writeText).toHaveBeenCalledExactlyOnceWith(preview.textContent);
  expect(writeText.mock.calls[0][0]).not.toContain("private");
  view.rerender(<GlobalHandoff opportunity={base} bids={[]} />);
  expect(screen.queryByLabelText("交接摘要预览")).not.toBeInTheDocument();
  expect(screen.queryByText("复制摘要")).not.toBeInTheDocument();
  fireEvent.keyDown(screen.getByLabelText("摘要语言"), { key: "Escape" });
  expect(button).toHaveFocus();
  expect(button).toHaveAttribute("aria-expanded", "false");
});
it("provides a selectable preview if the browser refuses clipboard permission", async () => {
  Object.defineProperty(navigator, "clipboard", {
    configurable: true,
    value: { writeText: vi.fn().mockRejectedValue(new Error("refused")) },
  });
  open();
  fireEvent.click(screen.getByRole("button", { name: "复制摘要" }));
  await waitFor(() =>
    expect(screen.getByRole("status")).toHaveTextContent("手动复制"),
  );
  expect(window.getSelection()?.toString()).toBe(
    screen.getByLabelText("交接摘要预览").textContent,
  );
});

it("honors only current bid decisions and distinguishes conditional holds from a no-bid decision", () => {
  function summarize(outcome: string, current = true) {
    const row = {
      ...bid,
      decision_current: current,
      decision: {
        id: "decision-private",
        revision: 1,
        created_at: "2026-12-01",
        data: {
          owner_id: "user-private",
          outcome,
          reason: "reason-private",
          failed_row_ids: [],
        },
      },
    };
    return handoff(base, [row], 0, "UTC", "en")!;
  }
  expect(summarize("decline").pair).toBeNull();
  expect(summarize("decline").text).not.toContain("private");
  expect(summarize("decline", false).pair).not.toBeNull();
  expect(summarize("hold").text).toContain("Decision on hold");
  expect(summarize("hold").pair).not.toBeNull();
});
