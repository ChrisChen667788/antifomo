import { it, expect } from "vitest";
import type { ServiceCase } from "@/lib/api/commercial-service-cases";
import type { Board, Case } from "./r22-service-copy";
import {
  dateIssue,
  responseBand,
  inQueue,
  previousRound,
} from "./r22-service-policy";
import { pausedForCustomer, serviceState } from "./r22-service-wait";

const snapshot = "2029-01-11T10:00:00Z";
const board = { observed_at: snapshot } as Board;
const issue = {
  state: "open",
  attention: "working",
  risk: [],
  clocks: {
    remaining_minutes: 95,
    first_response_minutes: null,
    response_due_at: "2029-01-11T19:00:00+08:00",
  },
} as unknown as Case;
it("keeps the one-hour and exact-due boundary distinct from actual lateness", () => {
  expect(responseBand(issue, snapshot)).toBe("soon");
  expect(responseBand(issue, "2029-01-11T09:59:59Z")).toBe("waiting");
  expect(responseBand(issue, "2029-01-11T11:00:00Z")).toBe("soon");
  expect(responseBand(issue, "2029-01-11T11:00:01Z")).toBe("late");
  expect(inQueue(issue, "response", snapshot)).toBe(true);
  expect(inQueue(issue, "followup", snapshot)).toBe(false);
});
it("never treats unresolved clocks as SLA success or zero response as missing", () => {
  expect(responseBand({ ...issue, risk: ["clock"] }, snapshot)).toBe("check");
  expect(
    responseBand(
      { ...issue, clocks: { ...issue.clocks, response_due_at: null } },
      snapshot,
    ),
  ).toBe("check");
  expect(
    responseBand(
      { ...issue, clocks: { ...issue.clocks, first_response_minutes: 0 } },
      snapshot,
    ),
  ).toBe("recorded");
  expect(responseBand({ ...issue, state: "closed" }, snapshot)).toBe("closed");
});
it("follows server approval, keeps internal time running and rejects obsolete waits", () => {
  const data = {
    contract: {},
    state: "waiting",
    contract_terms: { pause_rule: "approval" },
    pause_while_waiting: true,
    events: [{ action: "wait", wait_target: "customer" }],
  } as unknown as ServiceCase["data"];
  const clocks = {} as ServiceCase["clocks"];
  expect(pausedForCustomer(data, clocks)).toBe(false);
  expect(pausedForCustomer(data, { ...clocks, paused: true })).toBe(true);
  expect(
    pausedForCustomer(data, { ...clocks, paused: true, pending_review: true }),
  ).toBe(false);
  const internal = {
    ...data,
    events: [...data.events, { ...data.events[0], wait_target: "internal" }],
  };
  expect(pausedForCustomer(internal, clocks)).toBe(false);
  expect(serviceState(internal)).toBe("等待内部协作");
  expect(
    serviceState({
      ...internal,
      events: [...internal.events, { ...internal.events[0], action: "resume" }],
    }),
  ).toBe("等待对象待核");
});
it("does not validate a receipt against an earlier closure or block equivalent instants", () => {
  const closed = {
    ...issue,
    clocks: { ...issue.clocks, last_verified_at: snapshot },
  };
  const receipt = {
    action: "receipt" as const,
    valid: true,
    at: snapshot,
    note: "Sample",
    closure: "2029-01-11T18:00:00+08:00",
  };
  expect(previousRound(receipt, closed)).toBe(false);
  expect(
    previousRound({ ...receipt, closure: "2029-01-11T17:59:59+08:00" }, closed),
  ).toBe(true);
  expect(
    dateIssue(
      { start: "2029-01-10T20:00:00Z", end: "2029-01-11T09:59:59Z" },
      "value",
      board,
      closed,
    )?.name,
  ).toBe("end");
  expect(
    dateIssue({ received_at: snapshot }, "dispute", board, closed),
  ).toBeUndefined();
});
it("rejects elapsed change windows and retrospective corrective deadlines", () => {
  expect(
    dateIssue({ start: "2029-01-10T20:00:00Z", end: snapshot }, "plan", board)
      ?.name,
  ).toBe("end");
  expect(dateIssue({ due: snapshot }, "prevent", board)?.name).toBe("due");
  expect(
    dateIssue({ due: "2029-01-12T09:00:00Z" }, "prevent", board),
  ).toBeUndefined();
});
