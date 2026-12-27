import { expect, it, vi, afterEach } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import {
  Coordination,
  caseTimeline,
  replyStats,
  ReadStatus,
} from "./r18-coordination";
import type {
  ServiceCase,
  InternalRead,
} from "@/lib/api/commercial-service-cases";
afterEach(cleanup);
const first: InternalRead = {
  revision: 2,
  request_revision: 2,
  actor_id: "a",
  receiver_id: "b",
  focus: "retest",
  note: "复测请核证据",
  action: "request",
  at: "2026-04-01T06:10:00Z",
  due_at: "2026-04-01T08:10:00Z",
};
const waiting = {
  history: [first],
  state: "request" as const,
  assigned_to_me: true,
  as_of: first.at,
  overdue: true,
};
const row = {
  data: {
    state: "open",
    owner_id: "a",
    events: [{ at: "2026-04-01T06:00:00Z", note: "请求超时", action: "open" }],
  },
} as ServiceCase;
const props = {
  row,
  userId: "a",
  people: [
    { user_id: "a", name: "甲" },
    { user_id: "b", name: "乙" },
  ],
  manager: false,
  busy: false,
  writable: true,
  save: vi.fn().mockResolvedValue(true),
};
it("2.212.1 / .2 captures explicit Shanghai wall time and a different person", () => {
  render(<Coordination {...props} />);
  fireEvent.click(screen.getByText("内部协办"));
  expect(screen.queryByRole("option", { name: "甲" })).toBeNull();
  fireEvent.change(screen.getByLabelText("协办人"), { target: { value: "b" } });
  fireEvent.change(screen.getByLabelText("回复期限（上海）"), {
    target: { value: "2028-09-10T14:10" },
  });
  fireEvent.change(screen.getByRole("textbox"), {
    target: { value: " 看日志 " },
  });
  fireEvent.click(screen.getByText("发起协办"));
  expect(props.save).toHaveBeenCalledWith("coordination", {
    action: "request",
    receiver_id: "b",
    focus: "triage",
    note: "看日志",
    due_at: "2028-09-10T06:10:00.000Z",
  });
});
it("2.213 / 2.214 targets only the pending read and exposes an independent clock", () => {
  const view = render(
    <Coordination
      {...props}
      row={{ ...row, coordination: waiting }}
      userId="b"
    />,
  );
  fireEvent.change(screen.getByRole("textbox"), {
    target: { value: "缺原始记录" },
  });
  fireEvent.click(screen.getByText("退回补充"));
  expect(props.save).toHaveBeenCalledWith("coordination", {
    action: "return",
    request_revision: 2,
    note: "缺原始记录",
  });
  view.rerender(<ReadStatus value={waiting} />);
  expect(screen.getByText(/协办超期.*16:10/)).toBeTruthy();
  view.rerender(
    <Coordination
      {...props}
      row={{ ...row, coordination: { ...waiting, state: "stale" } }}
      userId="b"
    />,
  );
  expect(screen.queryByText("退回补充")).toBeNull();
});
it("2.215.1 chronological trace preserves request pairing and separates work events", () => {
  const timeline = caseTimeline({ ...row, coordination: waiting });
  expect(timeline.map((e) => [e.note, e.internal])).toEqual([
    ["请求超时", false],
    ["复测请核证据", true],
  ]);
});
it("2.215.2 no replies invented for a recall, unmatched event or pending round", () => {
  const events: InternalRead[] = [
    first,
    { ...first, action: "return", at: first.due_at, revision: 3 },
    { ...first, revision: 4, request_revision: 4 },
    { ...first, action: "withdraw", revision: 5, request_revision: 4 },
    { ...first, action: "confirm", revision: 8, request_revision: 7 },
  ];
  expect(replyStats(events)).toEqual({
    requests: 2,
    replies: 1,
    returned: 1,
    late: 1,
    longest: 120,
  });
  expect(replyStats([first]).longest).toBeNull();
});
