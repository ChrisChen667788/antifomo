import { afterEach, expect, it, vi } from "vitest";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { commercialRequest, CommercialApiError } from "@/lib/api/commercial";
import type { TeamPanelProps } from "./r21-shared";
import { ServicePanel } from "./r22-service";
import { type Board, type Case } from "./r22-service-copy";

vi.mock("@/lib/api/commercial", async (original) => ({
  ...(await original<typeof import("@/lib/api/commercial")>()),
  commercialRequest: vi.fn(),
}));
const request = vi.mocked(commercialRequest);
afterEach(() => {
  cleanup();
  request.mockReset();
  vi.restoreAllMocks();
});
const props = {
  token: "demo",
  userId: "role",
  lang: "en",
  persona: "service",
  space: { space_id: "team" },
  opportunity: { id: "opp" },
  onExpired: vi.fn(),
  onForbidden: vi.fn(),
} as unknown as TeamPanelProps;
const item: Case = {
  id: "case_id",
  case_revision: 7,
  revision: 3,
  title: "Report delay",
  item: "API",
  owner: "M",
  state: "open",
  attention: "due",
  change: "none",
  criteria: "3 checks",
  risk: ["receipt", "value"],
  actions: ["plan", "respond"],
  current: true,
  linked: true,
  breach: false,
  clocks: {
    remaining_minutes: 12,
    due_at: "2027-01-04T13:50:00Z",
    response_due_at: "2027-01-04T13:50:00Z",
    first_response_minutes: null,
    reopen_count: 1,
    last_verified_at: null,
    overdue: false,
  },
  history: [],
  events: [],
  escalation: "pending",
  prevention_late: false,
  accepted: false,
  reviewed: false,
  received: false,
};
const board: Board = {
  observed_at: "2027-01-04T13:38:00Z",
  basis: "fixture",
  release_revision: 4,
  reference: "Q-101",
  criteria: "Check endpoint",
  contract: { revision: 1 },
  contract_ref: "SVC",
  missing: [],
  may_open: true,
  choices: [
    {
      title: "API",
      item_id: "handoff",
      delivery_revision: 8,
      criteria: "3 checks",
    },
  ],
  cases: [item],
  internal_ticket: "waiting",
};
const fields = () => JSON.parse(String(request.mock.calls[1][2]?.body));
const fill = (label: string, value: string) =>
  fireEvent.change(screen.getByLabelText(label), { target: { value } });
const confirm = () => fireEvent.click(screen.getByText("Confirm record"));

it("shows the missing proof, hides native writes and respects Chinese mode", async () => {
  request.mockResolvedValueOnce({
    ...board,
    missing: ["signature", "freeze"],
    may_open: false,
    cases: [],
  });
  render(<ServicePanel {...props} lang="zh" />);
  expect(await screen.findByText("登记客户签字凭据")).toBeInTheDocument();
  expect(screen.getByText(/冻结服务范围/)).toBeInTheDocument();
  expect(screen.queryByText("新建正式工单")).toBeNull();
});

it("creates only from the visible item, never submitting a browser-provided owner or SLA", async () => {
  request
    .mockResolvedValueOnce({ ...board, cases: [] })
    .mockResolvedValueOnce(board);
  render(<ServicePanel {...props} />);
  fireEvent.click(await screen.findByText("Open formal case"));
  fill("Case title", "Slow API");
  fill("Notes and evidence", "Three calls");
  confirm();
  expect(await screen.findByText("Report delay")).toBeInTheDocument();
  expect(request.mock.calls[1][0]).toEqual(
    "/api/commercial/opportunities/opp/fulfilment",
  );
  expect(fields()).toEqual({
    title: "Slow API",
    note: "Three calls",
    expected_revision: 0,
    action: "open",
    basis: "fixture",
    item_id: "handoff",
    idempotency_key: expect.any(String),
  });
});

it("binds a planned change to both revisions and validates UTC boundaries", async () => {
  request.mockResolvedValueOnce(board).mockResolvedValueOnce(board);
  render(<ServicePanel {...props} />);
  fireEvent.click(await screen.findByText("Propose maintenance"));
  fill("Risk level", "high");
  fill("Window opens (UTC)", "2027-02-01T16:00");
  fill("Window closes (UTC)", "2027-02-01T15:00");
  fill("Retest and pass condition", "Three green responses");
  fill("Rollback trigger and steps", "Restore old image");
  fill("Notes and evidence", "Shift 2");
  confirm();
  expect(await screen.findByRole("alert")).toBeInTheDocument();
  expect(request).toHaveBeenCalledTimes(1);
  fill("Window closes (UTC)", "2027-02-01T17:00");
  confirm();
  await waitFor(() => expect(request).toHaveBeenCalledTimes(2));
  expect(fields()).toMatchObject({
    action: "plan",
    start: "2027-02-01T16:00Z",
    end: "2027-02-01T17:00Z",
    rollback_plan: "Restore old image",
    case_id: "case_id",
    expected_revision: 3,
    case_revision: 7,
  });
});

it("clears role-dependent customer data on denial", async () => {
  request
    .mockResolvedValueOnce(board)
    .mockRejectedValueOnce(
      new CommercialApiError(403, { code: "fulfilment_role" }),
    );
  render(<ServicePanel {...props} />);
  fireEvent.click(await screen.findByText("Record first response"));
  fill("Notes and evidence", "Reply ID");
  confirm();
  expect(await screen.findByRole("alert")).toBeInTheDocument();
  expect(screen.queryByText("Report delay")).toBeNull();
  expect(screen.queryByText(/Q-101/)).toBeNull();
});

it("keeps a conflict visible, disabling resubmission until refresh", async () => {
  request
    .mockResolvedValueOnce(board)
    .mockRejectedValueOnce(
      new CommercialApiError(409, { code: "fulfilment_case_revision" }),
    );
  render(<ServicePanel {...props} />);
  fireEvent.click(await screen.findByText("Record first response"));
  fill("Notes and evidence", "Reply ID");
  confirm();
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "Cancel and refresh",
  );
  expect(screen.getByText("Confirm record")).toBeDisabled();
  expect(screen.getByDisplayValue("Reply ID")).toBeInTheDocument();
});

it("shows the missed SLA, rollback requirement and recorded rather than projected outcomes", async () => {
  request.mockResolvedValueOnce({
    ...board,
    cases: [
      {
        ...item,
        actions: ["rollback"],
        breach: true,
        change: "rollback_due",
        history: [
          {
            action: "value",
            by: "A",
            valid: true,
            note: "Review",
            at: board.observed_at,
            metric: "Latency",
            before: "200",
            after: "100",
            unit: "ms",
            direction: "lower",
            improvement: "100",
            improvement_pct: "50",
          },
        ],
      },
    ],
  });
  render(<ServicePanel {...props} />);
  expect(await screen.findByText(/Rollback required/)).toBeInTheDocument();
  expect(screen.getByText(/missed a response/)).toBeInTheDocument();
  expect(screen.getByText(/Improvement toward goal/)).toHaveTextContent(
    "100 ms · 50%",
  );
  expect(screen.queryByText("Confirm test passed")).toBeNull();
});

it("separates cases, preserving the selected case when data is refreshed", async () => {
  const another = {
    ...item,
    id: "case_new",
    title: "Escaped alert",
    actions: ["take"],
  };
  request
    .mockResolvedValueOnce({ ...board, cases: [item, another] })
    .mockResolvedValueOnce({ ...board, cases: [another, item] });
  render(<ServicePanel {...props} />);
  fireEvent.change(await screen.findByRole("combobox"), {
    target: { value: "case_new" },
  });
  expect(screen.getByText("Take escalation")).toBeInTheDocument();
  fireEvent.click(screen.getByText("Refresh"));
  await waitFor(() => expect(request).toHaveBeenCalledTimes(2));
  expect(screen.getByRole("combobox")).toHaveValue("case_new");
});
it("preserves draft work across unrelated rerenders but erases it in the background", async () => {
  request
    .mockResolvedValueOnce(board)
    .mockResolvedValueOnce({ ...board, missing: ["signature"], cases: [] });
  const page = render(<ServicePanel {...props} />);
  fireEvent.click(await screen.findByText("Record first response"));
  fill("Notes and evidence", "Private draft");
  page.rerender(<ServicePanel {...props} onForbidden={vi.fn()} />);
  expect(screen.getByDisplayValue("Private draft")).toBeInTheDocument();
  const hidden = vi.spyOn(document, "hidden", "get").mockReturnValue(true);
  fireEvent(document, new Event("visibilitychange"));
  expect(screen.queryByDisplayValue("Private draft")).toBeNull();
  expect(screen.queryByText("Report delay")).toBeNull();
  hidden.mockReturnValue(false);
  fireEvent(document, new Event("visibilitychange"));
  expect(
    await screen.findByText("Record signed contract evidence"),
  ).toBeInTheDocument();
  expect(request).toHaveBeenCalledTimes(2);
});

it("limits history filters to the current case and guards edited forms", async () => {
  const audit = {
    action: "plan",
    by: "Demo",
    at: board.observed_at,
    valid: true,
    note: "Update patch",
    reference: "REF78",
  };
  request.mockResolvedValueOnce({
    ...board,
    cases: [
      { ...item, history: [audit] },
      {
        ...item,
        id: "case_new",
        history: [{ ...audit, note: "Verify again" }],
      },
    ],
  });
  render(<ServicePanel {...props} />);
  fireEvent.click(
    await screen.findByText(/Change, acceptance and renewal records/),
  );
  fill("Search case history", "not found");
  expect(screen.queryByText("Update patch")).toBeNull();
  fireEvent.click(screen.getByText("Clear"));
  expect(screen.getByText("Update patch")).toBeVisible();
  const filter = screen.getByLabelText("Search case history");
  fill("Search case history", "ref78");
  fireEvent.keyDown(filter, { key: "Enter" });
  expect(screen.getByLabelText("Acceptance records")).toHaveFocus();
  fireEvent.keyDown(filter, { key: "Escape" });
  expect(filter).toHaveValue("");
  expect(screen.getByText("Update patch")).toBeVisible();
  fireEvent.change(screen.getByRole("combobox"), {
    target: { value: "case_new" },
  });
  expect(screen.getByLabelText("Search case history")).toHaveValue("");
  fireEvent.click(screen.getByText("Record first response"));
  fill("Notes and evidence", "Keep this");
  vi.spyOn(window, "confirm").mockReturnValue(false);
  fireEvent.click(screen.getByText("Cancel"));
  expect(screen.getByDisplayValue("Keep this")).toBeVisible();
  expect(request).toHaveBeenCalledTimes(1);
});

it("keeps case navigation read-only, locks it while editing and places actions ahead of the history", async () => {
  request.mockResolvedValueOnce({
    ...board,
    cases: [item, { ...item, id: "another", title: "Another case" }],
  });
  render(<ServicePanel {...props} />);
  const back = await screen.findByText("Previous case");
  expect(back).toBeDisabled();
  fireEvent.click(screen.getByText("Next case"));
  expect(screen.getByText("Another case")).toBeVisible();
  expect(screen.getByText("Next case")).toBeDisabled();
  const respond = screen.getByText("Record first response");
  expect(
    respond.compareDocumentPosition(screen.getByLabelText("Case events")) &
      Node.DOCUMENT_POSITION_FOLLOWING,
  ).toBeTruthy();
  fireEvent.click(respond);
  expect(back).toBeDisabled();
  fireEvent.click(screen.getByText("Cancel"));
  fireEvent.click(back);
  expect(screen.getByText("Report delay")).toBeVisible();
  expect(request).toHaveBeenCalledTimes(1);
});

it("identifies a lone case without a redundant case picker", async () => {
  request.mockResolvedValueOnce(board);
  render(<ServicePanel {...props} />);
  expect(await screen.findByText(/Contract case · case_id/)).toBeVisible();
  expect(screen.queryByRole("combobox")).toBeNull();
});

it("previews the types of evidence and case events that actually exist", async () => {
  request.mockResolvedValueOnce({
    ...board,
    cases: [
      {
        ...item,
        history: [
          {
            action: "plan",
            risk: "high",
            rollback_plan: "Use snapshot",
            at: board.observed_at,
            note: "Schedule",
            valid: true,
          },
        ],
        events: [{ action: "respond", at: board.observed_at, state: "open" }],
      },
    ],
  });
  render(<ServicePanel {...props} />);
  const history = (
    await screen.findByText(/Change, acceptance and renewal records/)
  ).closest("summary");
  expect(history).toHaveTextContent("Rollback plan");
  expect(history).not.toHaveTextContent("Outcome measures");
  const timeline = screen
    .getByText(/Recent formal case events/)
    .closest("summary");
  expect(timeline).toHaveTextContent("First response");
  expect(timeline).not.toHaveTextContent("Closure");
});

const second: Case = {
  ...item,
  id: "active-two",
  title: "Billing callback",
  owner: "Lina",
  state: "waiting",
  attention: "paused",
  escalation: "none",
  actions: ["resume"],
  clocks: { ...item.clocks, first_response_minutes: 0 },
  events: [{ action: "wait", state: "waiting", at: board.observed_at }],
};
const finished: Case = {
  ...item,
  id: "closed",
  title: "Interface check",
  state: "closed",
  attention: "closed",
  escalation: "none",
  actions: ["receipt"],
  clocks: { ...item.clocks, last_verified_at: "2027-01-04T12:00:00Z" },
};

it("searches handoff cases, drills into the chosen issue and returns without writes", async () => {
  request.mockResolvedValueOnce({ ...board, cases: [item, second, finished] });
  render(<ServicePanel {...props} />);
  fireEvent.click(await screen.findByText(/Shift review/));
  const box = await screen.findByRole("searchbox", {
    name: "Search contract cases",
  });
  expect(
    screen.getByRole("button", { name: "Response due or late · 1" }),
  ).toBeVisible();
  expect(
    screen.getByRole("button", { name: "Closed without acceptance · 1" }),
  ).toBeVisible();
  fireEvent.click(
    screen.getByRole("button", { name: "Waiting or paused · 1" }),
  );
  fill("Search contract cases", "lina CALL");
  const button = screen.getByRole("button", { name: /Billing callback/ });
  box.focus();
  fireEvent.keyDown(box, { key: "Enter", isComposing: true });
  expect(box).toHaveFocus();
  fireEvent.keyDown(box, { key: "Enter" });
  expect(button).toHaveFocus();
  fireEvent.click(button);
  await waitFor(() =>
    expect(
      screen.getByRole("heading", { name: "Billing callback" }),
    ).toHaveFocus(),
  );
  expect(screen.getByText(/Resolution clock paused/)).toBeVisible();
  fireEvent.click(screen.getByText("Return to shift review"));
  expect(button).toHaveFocus();
  expect(box).toHaveValue("lina CALL");
  fireEvent.keyDown(box, { key: "Escape" });
  expect(box).toHaveValue("");
  fill("Search contract cases", "empty");
  fireEvent.click(screen.getByText("Reset filters"));
  expect(box).toHaveFocus();
  expect(
    screen.getByRole("heading", { name: "Billing callback" }),
  ).toBeVisible();
  expect(request).toHaveBeenCalledTimes(1);
});
it("never invents an internal waiting party from abbreviated native events", async () => {
  request.mockResolvedValueOnce({
    ...board,
    cases: [
      {
        ...second,
        attention: "working",
        events: [
          { action: "accept_shift", at: board.observed_at, state: "waiting" },
          ...second.events,
        ],
      },
    ],
  });
  render(<ServicePanel {...props} lang="zh" />);
  fireEvent.click(await screen.findByText(/最近的正式工单状态/));
  expect(screen.getByText(/开始等待，类型请查工单/)).toBeVisible();
  expect(screen.getByText(/确认接班/)).toBeVisible();
  expect(screen.queryByText(/等待内部处理/)).toBeNull();
  expect(screen.getByText(/等待不代表停表/)).toBeVisible();
});
it("blocks a second stale write after cancelling a revision conflict", async () => {
  request
    .mockResolvedValueOnce(board)
    .mockRejectedValueOnce(new CommercialApiError(409, {}))
    .mockResolvedValueOnce(board);
  render(<ServicePanel {...props} />);
  fireEvent.click(await screen.findByText("Record first response"));
  fill("Notes and evidence", "Actual reply");
  confirm();
  await screen.findByRole("alert");
  vi.spyOn(window, "confirm").mockReturnValue(true);
  fireEvent.click(screen.getByText("Cancel"));
  expect(screen.getByText("Open formal case")).toBeDisabled();
  expect(screen.getByText("Record first response")).toBeDisabled();
  await waitFor(() => expect(screen.getByText("Refresh")).toHaveFocus());
  fireEvent.click(screen.getByText("Refresh"));
  await waitFor(() =>
    expect(screen.getByText("Record first response")).toBeEnabled(),
  );
  expect(request).toHaveBeenCalledTimes(3);
});
it("will not switch to another visible case after a withdrawn selection", async () => {
  request
    .mockResolvedValueOnce({ ...board, cases: [item, second] })
    .mockResolvedValueOnce({ ...board, cases: [second] });
  render(<ServicePanel {...props} />);
  await screen.findByText("Report delay");
  fireEvent.click(screen.getByText("Refresh"));
  const choose = await screen.findByRole("combobox", {
    name: /Previous case unavailable/,
  });
  expect(choose).toHaveValue("");
  expect(screen.queryByText("Resume")).toBeNull();
  fireEvent.change(choose, { target: { value: second.id } });
  expect(screen.getByText("Resume")).toBeVisible();
  expect(request).toHaveBeenCalledTimes(2);
});
it("erases access-controlled data if the server returns a gone response", async () => {
  request
    .mockResolvedValueOnce(board)
    .mockRejectedValueOnce(new CommercialApiError(410, {}));
  render(<ServicePanel {...props} />);
  await screen.findByText("Report delay");
  fireEvent.click(screen.getByText("Refresh"));
  await screen.findByRole("alert");
  expect(screen.queryByText("Report delay")).toBeNull();
  expect(screen.queryByText(/Q-101/)).toBeNull();
});
it("corrects a pre-closure receipt in place and submits at the exact UTC boundary", async () => {
  request
    .mockResolvedValueOnce({ ...board, cases: [finished] })
    .mockResolvedValueOnce({
      ...board,
      cases: [{ ...finished, accepted: true, risk: ["value"] }],
    });
  render(<ServicePanel {...props} />);
  const frames: FrameRequestCallback[] = [];
  vi.spyOn(window, "requestAnimationFrame").mockImplementation((run) =>
    frames.push(run),
  );
  fireEvent.click(await screen.findByText("Record customer acceptance"));
  expect(
    screen.getByRole("heading", { name: "Record customer acceptance" }),
  ).toHaveFocus();
  fill("Customer reference", "AC-5");
  fill("Received (UTC)", "2027-01-04T11:59");
  fill("Notes and evidence", "Customer signed");
  confirm();
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "at or after this verified closure",
  );
  // Flush any old navigation frame only after the user has corrected focus.
  for (const run of frames.splice(0)) run(performance.now());
  expect(screen.getByLabelText("Received (UTC)")).toHaveFocus();
  expect(request).toHaveBeenCalledTimes(1);
  fill("Received (UTC)", "2027-01-04T12:00");
  confirm();
  await screen.findByText(/Customer acceptance · Valid this closure/);
  expect(fields()).toMatchObject({
    received_at: "2027-01-04T12:00Z",
    case_id: "closed",
    reference: "AC-5",
    basis: "fixture",
  });
  expect(fields()).not.toHaveProperty("accepted");
});
it("filters obsolete evidence by cycle, author and reference without restoring acceptance", async () => {
  request.mockResolvedValueOnce({
    ...board,
    cases: [
      {
        ...finished,
        history: [
          {
            action: "dispute",
            at: board.observed_at,
            note: "Incorrect volume",
            cycle: 1,
            by: "Kim",
            valid: true,
          },
          {
            action: "receipt",
            at: "2026-10-01T12:00:00Z",
            note: "Previous edition",
            reference: "OLD-92",
            cycle: 0,
            by: "Pat",
            valid: true,
          },
        ],
      },
    ],
  });
  render(<ServicePanel {...props} />);
  fireEvent.click(
    await screen.findByText(/Change, acceptance and renewal records/),
  );
  fireEvent.click(screen.getByRole("button", { name: "Prior or expired · 1" }));
  fill("Search case history", "pat OLD-92");
  expect(screen.getByText("Previous edition")).toBeVisible();
  expect(screen.queryByText("Incorrect volume")).toBeNull();
  expect(screen.getByText(/Prior round/)).toHaveTextContent(
    "Historical receipt",
  );
  expect(
    screen.getByText(/Customer acceptance · Current receipt needed/),
  ).toBeVisible();
  expect(screen.queryByText("Accept sales handoff")).toBeNull();
});
it("ignores IME Escape and restores the original action on a clean cancel", async () => {
  request.mockResolvedValueOnce(board);
  render(<ServicePanel {...props} />);
  fireEvent.click(await screen.findByText("Record first response"));
  const note = screen.getByLabelText("Notes and evidence");
  fireEvent.keyDown(note, { key: "Escape", isComposing: true });
  expect(note).toBeVisible();
  fireEvent.keyDown(note, { key: "Escape" });
  await waitFor(() =>
    expect(screen.getByText("Record first response")).toHaveFocus(),
  );
  expect(request).toHaveBeenCalledTimes(1);
});
