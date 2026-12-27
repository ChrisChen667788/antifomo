import { afterEach, expect, it } from "vitest";
import { cleanup, render, screen, fireEvent } from "@testing-library/react";
import { type DecisionView } from "./v3-deals-data";
import type { Room } from "./r22-deals-data";
import { MeetingBrief, agenda, verifiedQuote } from "./meeting-brief";
afterEach(cleanup);
const task: DecisionView["tasks"][number] = {
  id: "t",
  assignee: "u",
  role: "sales",
  person: "signer",
  matter: "m",
  gate: "any",
  supported: true,
  depends: [],
  state: "block",
  customer_task: "Confirm scope",
  due: "2026-12-01T04:00Z",
};
const receipt = {
  id: "r",
  item: "t",
  span_id: "s",
  valid: true,
  opinion: "no",
  quote: "Hold",
  offset: 1,
  person: "signer",
  withdrawn: false,
};
const room = { spans: [{ id: "s", text: "💡Hold" }] } as Room;
const view = {
  users: [{ id: "u", self: true, roles: ["sales"], name: "Sam" }],
  tasks: [
    task,
    { ...task, id: "x", assignee: "a", customer_task: "Ask finance" },
  ],
  receipts: [receipt],
} as DecisionView;
it("renders assigned questions using code point offsets and only expands to team explicitly", () => {
  render(<MeetingBrief view={view} room={room} english />);
  expect(screen.queryByText("Hold")).toBeNull();
  fireEvent.click(screen.getByText("Meeting questions"));
  expect(screen.getByText("Hold")).toBeVisible();
  expect(screen.getByText(/Sam/)).toBeVisible();
  expect(screen.queryByText("Ask finance")).toBeNull();
  fireEvent.click(screen.getByText("My actions only"));
  expect(screen.getByText("Ask finance")).toBeVisible();
});
it.each([
  { offset: 2 },
  { valid: false },
  { historical: true },
  { withdrawn: true },
  { span_id: "other" },
  { person: "other" },
  { opinion: "yes" },
  { quote: "Bad" },
])("fails closed for %j", (patch) => {
  expect(
    verifiedQuote(task, { ...receipt, ...patch }, room.spans),
  ).toBeUndefined();
});
it("never trusts an unconfirmed handoff, missing source or ambiguous answer", () => {
  expect(
    agenda(view, { ...room, changed: true }, true)[0].quote,
  ).toBeUndefined();
  expect(
    agenda({ ...view, receipts: [receipt, receipt] }, room, true)[0].quote,
  ).toBeUndefined();
  expect(agenda({ ...view, users: [] }, room, true)).toHaveLength(0);
  expect(
    agenda(
      {
        ...view,
        tasks: [{ ...task, state: "done" }],
        receipts: [{ ...receipt, opinion: "yes" }],
      },
      room,
      true,
    ),
  ).toHaveLength(0);
});
