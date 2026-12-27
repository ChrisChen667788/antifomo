import { afterEach, expect, it } from "vitest";
import { cleanup, render, screen, fireEvent } from "@testing-library/react";
import { type DecisionView } from "./v3-deals-data";
import type { Room } from "./r22-deals-data";
import {
  AnswerReview,
  answerChanges,
  MeetingBrief,
  agenda,
  verifiedQuote,
} from "./meeting-brief";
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
  matter: "m",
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
  { person: undefined },
  { matter: "other" },
  { matter: undefined },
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

it("distinguishes a changed position from a withdrawn reply and never resurrects old text", () => {
  const past = {
    ...receipt,
    id: "past",
    quote: "Not current",
    opinion: "yes",
    historical: true,
  };
  const updated = { ...view, receipts: [past, receipt] };
  const { rerender } = render(
    <AnswerReview room={room} view={updated} english />,
  );
  fireEvent.click(screen.getByText("Review reply changes"));
  expect(screen.getByText("Declined")).toBeVisible();
  expect(screen.queryByText("Not current")).toBeNull();
  fireEvent.click(screen.getByText("Earlier reply status"));
  expect(screen.getByText("Previously agreed")).toBeVisible();
  rerender(
    <AnswerReview
      room={room}
      view={{ ...view, receipts: [past, { ...receipt, withdrawn: true }] }}
      english
    />,
  );
  expect(screen.getByText("Withdrawn, ask again")).toBeVisible();
  expect(screen.queryByText("Hold")).toBeNull();
  expect(answerChanges({ ...view, receipts: [past] }, room)[0].status).toBe(
    "recheck",
  );
  expect(
    answerChanges({ ...view, receipts: [receipt, receipt] }, room)[0].status,
  ).toBe("recheck");
});
it("separates an affirmative answer from an approved commitment and filters closed items", () => {
  const resolved = {
    ...view,
    tasks: [{ ...task, state: "done" }],
    receipts: [{ ...receipt, opinion: "yes" }],
  };
  render(<AnswerReview room={room} view={resolved} english />);
  fireEvent.click(screen.getByText("Review reply changes"));
  expect(screen.getByText("Affirmative response")).toBeVisible();
  expect(screen.getByText(/separate approval/)).toBeVisible();
  fireEvent.click(screen.getByText("Follow-up only"));
  expect(screen.queryByText("Hold")).toBeNull();
  expect(screen.getByRole("status")).toHaveTextContent("0 / 1 actions");
});

it("keeps a completed action open for review when its receipt has no matching scope", () => {
  for (const scope of [
    { person: undefined },
    { matter: undefined },
    { matter: "different" },
  ]) {
    const incomplete = {
      ...view,
      tasks: [{ ...task, state: "done" }],
      receipts: [{ ...receipt, opinion: "yes", ...scope }],
    };
    expect(agenda(incomplete, room, true)).toMatchObject([
      { quote: undefined },
    ]);
    expect(answerChanges(incomplete, room)).toMatchObject([
      { status: "recheck", quote: undefined },
    ]);
  }
});

it.each([{ matter: "  " }, { person: "" }])(
  "rejects a blank scope even when both records agree on %j",
  (blank) => {
    expect(
      verifiedQuote(
        { ...task, ...blank },
        { ...receipt, ...blank },
        room.spans,
      ),
    ).toBeUndefined();
  },
);
