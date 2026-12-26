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
    cases: [{
      ...item,
      history: [{ action: "plan", risk: "high", rollback_plan: "Use snapshot", at: board.observed_at, note: "Schedule", valid: true }],
      events: [{ action: "respond", at: board.observed_at, state: "open" }],
    }],
  });
  render(<ServicePanel {...props} />);
  const history = (await screen.findByText(/Change, acceptance and renewal records/)).closest("summary");
  expect(history).toHaveTextContent("Rollback plan");
  expect(history).not.toHaveTextContent("Outcome measures");
  const timeline = screen.getByText(/Recent formal case events/).closest("summary");
  expect(timeline).toHaveTextContent("First response");
  expect(timeline).not.toHaveTextContent("Closure");
});
