import { afterEach, expect, it, vi } from "vitest";
import {
  cleanup,
  render,
  screen,
  fireEvent,
  waitFor,
} from "@testing-library/react";
import { commercialRequest, CommercialApiError } from "@/lib/api/commercial";
import type { TeamPanelProps } from "./r21-shared";
import { PromisesPanel } from "./r21-promises";

vi.mock("@/lib/api/commercial", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api/commercial")>()),
  commercialRequest: vi.fn(),
}));
const request = vi.mocked(commercialRequest);
afterEach(() => {
  cleanup();
  request.mockReset();
});
const props = {
  token: "demo",
  userId: "analyst",
  lang: "en",
  persona: "sales",
  space: { space_id: "team", role: "owner" },
  opportunity: { id: "opp" },
  onExpired: vi.fn(),
  onForbidden: vi.fn(),
} as unknown as TeamPanelProps;
const proposal = {
  author: "author",
  quote: "Evaluate scope",
  span_id: "passage",
  quote_ref: "Q-02",
  amount: "15.00",
  currency: "SGD",
  payment: "30 days",
  clause: "Limit",
  objective: "Test",
  schedule: "Two weeks",
  exclusions: "No travel",
  acceptance: "QA report",
  customer_tasks: "Fixtures",
  risk: "Data",
  scope: "Singapore",
  expiry: "2031-02-01T10:32:21.500Z",
  contract: null,
};
const base = {
  revision: 4,
  roles: ["sales"],
  state: "review",
  signal: {
    title: "Synthetic brief",
    version: 1,
    revision_id: "v-source",
    spans: [{ text: "Evaluate scope", id: "passage" }],
  },
  reviews: {},
  contracts: [],
  members: [],
  events: [],
  proposal,
  linked_cases: [],
};
const command = () => JSON.parse(String(request.mock.calls[1][2]?.body));

it("checks exact source and preserves expiry precision in a payment-only revision", async () => {
  request
    .mockResolvedValueOnce(base)
    .mockResolvedValueOnce({ ...base, revision: 5 });
  render(<PromisesPanel {...props} />);
  fireEvent.click(await screen.findByText("Revise terms"));
  const quote = screen.getByLabelText("Exact quotation");
  fireEvent.change(quote, { target: { value: "fabricated" } });
  const submit = screen.getByText("Submit for review");
  expect(submit).toBeDisabled();
  fireEvent.change(quote, { target: { value: proposal.quote } });
  fireEvent.change(screen.getByLabelText("Payment schedule and conditions"), {
    target: { value: "45 days" },
  });
  fireEvent.click(submit);
  await waitFor(() => expect(request).toHaveBeenCalledTimes(2));
  expect(command()).toMatchObject({
    action: "submit",
    expected_revision: 4,
    signal_revision: "v-source",
    terms: {
      expiry: proposal.expiry,
      quote: proposal.quote,
      payment: "45 days",
      currency: "SGD",
      contract: null,
    },
  });
  expect(command().terms.author).toBeUndefined();
});

it("restricts review actions to the assigned department and clears inaccessible quotes", async () => {
  request
    .mockResolvedValueOnce({ ...base, roles: ["finance"] })
    .mockRejectedValueOnce(
      new CommercialApiError(403, { code: "promise_role" }),
    );
  const page = render(<PromisesPanel {...props} />);
  const note = await screen.findByLabelText(
    "Decision note or receipt reference",
  );
  expect(screen.queryByText("Legal · Approve")).toBeNull();
  expect(screen.getByText("Finance · Approve")).toBeDisabled();
  fireEvent.change(note, { target: { value: "Reviewed total" } });
  page.rerender(<PromisesPanel {...props} lang="zh" />);
  fireEvent.click(screen.getByText("财务 · 通过"));
  await screen.findByRole("alert");
  expect(command()).toMatchObject({
    action: "review",
    department: "finance",
    decision: "approve",
    note: "Reviewed total",
  });
  expect(screen.queryByText(proposal.quote)).toBeNull();
});

it("keeps the current service owner and charged minutes visible until shift acceptance", async () => {
  const board = {
    ...base,
    stage: "won",
    state: "issued",
    roles: ["service"],
    members: [{ id: "previous", name: "First shift", service: true }],
    handoff: { status: "accepted", owner: "previous" },
    ticket: {
      title: "Pilot issue",
      state: "open",
      calendar: "24x7",
      owner_id: "previous",
      pending: "analyst",
      contract: { revision: 2 },
      current_revision: 3,
      clocks: { charged_minutes: 27, remaining_minutes: 33, reopen_count: 0 },
      events: [],
    },
  };
  request
    .mockResolvedValueOnce(board)
    .mockResolvedValueOnce({ ...board, revision: 5 });
  render(<PromisesPanel {...props} />);
  const button = await screen.findByText("Take over shift");
  expect(screen.getByText(/Charged 27 min/)).toBeInTheDocument();
  expect(screen.getByText(/First shift.*→/)).toBeInTheDocument();
  expect(screen.queryByText("Record first response")).toBeNull();
  fireEvent.change(
    screen.getByLabelText("Decision note or receipt reference"),
    { target: { value: "Following up" } },
  );
  fireEvent.click(button);
  await waitFor(() => expect(request).toHaveBeenCalledTimes(2));
  expect(command()).toMatchObject({
    action: "accept_shift",
    expected_revision: 4,
    note: "Following up",
  });
  expect(command().owner_id).toBeUndefined();
});
