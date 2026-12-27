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
  const ticketLink = screen.getByRole("button", {
    name: /Service ticket · Remaining 33 min · Shift pending/,
  });
  fireEvent.click(ticketLink);
  expect(
    screen.getByRole("heading", { name: "Pilot issue · Open" }),
  ).toHaveFocus();
  fireEvent.click(screen.getByText("Back to review"));
  expect(ticketLink).toHaveFocus();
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

it("keeps a pending review note while navigating between actions and the quote", async () => {
  request.mockResolvedValueOnce(base);
  render(<PromisesPanel {...props} />);
  const jump = await screen.findByText("Go to actions");
  const note = screen.getByLabelText("Decision note or receipt reference");
  fireEvent.click(jump);
  expect(note.closest("article")).toHaveFocus();
  fireEvent.change(note, { target: { value: "Check the milestones" } });
  fireEvent.click(screen.getByText("Back to review"));
  expect(jump).toHaveFocus();
  expect(note).toHaveValue("Check the milestones");
  expect(request).toHaveBeenCalledTimes(1);
});

it("keeps returned reviews in view and jumps past the quote without altering review permissions", async () => {
  request.mockResolvedValueOnce({
    ...base,
    roles: ["delivery"],
    state: "blocked",
    members: [{ id: "reviewer", name: "Team A" }],
    reviews: {
      finance: {
        actor: "reviewer",
        decision: "approve",
        revision: 1,
        note: "Pricing established",
      },
      legal: {
        actor: "reviewer",
        decision: "return",
        revision: 2,
        note: "Specify warranty period",
      },
    },
  });
  render(<PromisesPanel {...props} />);
  const jump = await screen.findByRole("button", {
    name: /Legal · Returned.*Delivery · Pending/,
  });
  fireEvent.click(jump);
  expect(screen.getByText("Department reviews")).toHaveFocus();
  expect(screen.getByText(/Specify warranty period/)).toBeVisible();
  fireEvent.click(screen.getByText("Approval notes · 1"));
  expect(screen.getByText(/Pricing established/)).toBeVisible();
  expect(screen.getByText("Delivery · Approve")).toBeDisabled();
  expect(screen.queryByText("Legal · Approve")).toBeNull();
  expect(request).toHaveBeenCalledTimes(1);
});

it("collapses the source checklist and returns keyboard focus without clearing the decision", async () => {
  request.mockResolvedValueOnce(base);
  render(<PromisesPanel {...props} />);
  const title = await screen.findByText("Review payment, scope and acceptance");
  const field = screen.getByLabelText("Decision note or receipt reference");
  fireEvent.change(field, { target: { value: "Verify pricing" } });
  fireEvent.click(title);
  expect(title.closest("details")).toHaveAttribute("open");
  fireEvent.click(screen.getByText("Collapse and return to checklist"));
  expect(title.closest("details")).not.toHaveAttribute("open");
  expect(title).toHaveFocus();
  expect(field).toHaveValue("Verify pricing");
  expect(request).toHaveBeenCalledTimes(1);
});

it("moves within an unsaved revision and requires explicit discard before returning to the revision button", async () => {
  request.mockResolvedValueOnce(base);
  render(<PromisesPanel {...props} />);
  fireEvent.click(await screen.findByText("Revise terms"));
  await waitFor(() =>
    expect(screen.getByLabelText("Evidence passage")).toHaveFocus(),
  );
  fireEvent.click(screen.getByRole("button", { name: "Acceptance" }));
  const field = screen.getByLabelText("Acceptance criteria and proof");
  expect(field).toHaveFocus();
  fireEvent.change(field, { target: { value: "Revised proof" } });
  fireEvent.click(screen.getByRole("button", { name: "Back to quotation" }));
  expect(screen.getByLabelText("Exact quotation")).toHaveFocus();
  fireEvent.click(screen.getByRole("button", { name: "Pricing" }));
  expect(screen.getByLabelText("Quote reference / edition")).toHaveFocus();
  const discard = vi
    .spyOn(window, "confirm")
    .mockReturnValueOnce(false)
    .mockReturnValueOnce(true);
  try {
    fireEvent.click(screen.getByText("Cancel revision"));
    expect(field).toHaveValue("Revised proof");
    fireEvent.click(screen.getByText("Cancel revision"));
    await waitFor(() => expect(screen.getByText("Revise terms")).toHaveFocus());
    expect(discard).toHaveBeenCalledTimes(2);
    expect(request).toHaveBeenCalledTimes(1);
  } finally {
    discard.mockRestore();
  }
});

it.each([false, true])(
  "keeps short signed notes inline and folds verbose reviews (long=%s)",
  async (long) => {
    const reviews = Object.fromEntries(
      ["finance", "legal", "delivery"].map((role) => [
        role,
        {
          decision: "approve",
          actor: "reviewer",
          revision: 3,
          note: role + (long ? " milestone".repeat(6) : " approved"),
        },
      ]),
    );
    request.mockResolvedValueOnce({ ...base, reviews });
    render(<PromisesPanel {...props} />);
    const review = await screen.findByText(/legal (approved|milestone)/);
    if (long) {
      expect(review).not.toBeVisible();
      fireEvent.click(screen.getByText("Approval notes · 3"));
    } else {
      expect(screen.queryByText(/Approval notes/)).toBeNull();
    }
    expect(review).toBeVisible();
  },
);

it("keeps the exact currency and amount and labels each review without relying on color", async () => {
  request.mockResolvedValueOnce({
    ...base,
    proposal: { ...proposal, amount: "9007199254740993.07" },
  });
  render(<PromisesPanel {...props} />);
  const price = (
    await screen.findByText("9007199254740993.07", { selector: "dd b" })
  ).closest("dd");
  expect(price?.textContent).toBe("SGD 9007199254740993.07");
  expect(
    document.querySelectorAll('[data-department] p svg[aria-hidden="true"]'),
  ).toHaveLength(3);
});

it("does not confuse an expired authorisation with a valid handoff or payment", async () => {
  request.mockResolvedValueOnce({
    ...base,
    state: "stale",
    usable: false,
    handoff: { status: "accepted", owner: "previous" },
    paid: true,
    signed: false,
    receipts: { pay: { revision: 1, actor: "finance", note: "recorded" } },
  });
  render(<PromisesPanel {...props} />);
  const facts = await screen.findByRole("list", {
    name: "Commitments and receipts",
  });
  expect(
    Array.from(facts.querySelectorAll("li"), (el) => el.dataset.receipt),
  ).toEqual(["warning", "done", "open", "done"]);
  expect(facts).toHaveTextContent("Recheck");
  expect(facts).toHaveTextContent("Signature Not recorded");
});

const revisionBoard = {
  ...base,
  state: "issued",
  usable: true,
  proposal: { ...proposal, author: "analyst", contract: null },
  review_fields: {
    legal: ["clause", "acceptance", "contract", "scope", "author"],
    finance: ["payment", "amount", "contract", "scope", "author"],
    delivery: ["schedule", "acceptance", "contract", "scope", "author"],
  },
  reviews: Object.fromEntries(
    ["legal", "finance", "delivery"].map((role) => [
      role,
      { actor: role, decision: "approve", note: "OK", revision: 3 },
    ]),
  ),
};
it("shows only approvals impacted by the edited field, clears the preview on undo", async () => {
  request.mockResolvedValue(revisionBoard);
  render(<PromisesPanel {...props} />);
  fireEvent.click(await screen.findByText("Revise terms"));
  const button = screen.getByText("Submit for review");
  expect(button).toBeDisabled();
  const field = screen.getByLabelText("Payment schedule and conditions");
  fireEvent.change(field, { target: { value: "60 days" } });
  expect(button).not.toBeDisabled();
  expect(screen.getByText("Review required · Finance")).toBeTruthy();
  expect(
    screen.getByText(/Expected to retain approval · Legal, Delivery/),
  ).toBeTruthy();
  expect(screen.getByText(/Submitting invalidates/)).toBeTruthy();
  fireEvent.change(field, { target: { value: "30 days " } });
  expect(button).toBeDisabled();
  expect(screen.queryByText(/Submitting invalidates/)).toBeNull();
  expect(request).toHaveBeenCalledTimes(1);
});
it("requires an explicit choice when a pinned contract went missing", async () => {
  request.mockResolvedValue({
    ...revisionBoard,
    proposal: {
      ...revisionBoard.proposal,
      contract: { id: "old", revision: 1 },
    },
  });
  render(<PromisesPanel {...props} />);
  fireEvent.click(await screen.findByText("Revise terms"));
  expect(screen.getByText(/Select a current revision/)).toBeTruthy();
  fireEvent.change(screen.getByLabelText("Payment schedule and conditions"), {
    target: { value: "90 days" },
  });
  expect(screen.getByText("Submit for review")).toBeDisabled();
  fireEvent.change(screen.getByLabelText("Service contract revision"), {
    target: { value: "" },
  });
  expect(screen.getByText("Submit for review")).toBeEnabled();
  expect(
    screen.getByText(/Review required · Legal, Finance, Delivery/),
  ).toBeTruthy();
});
it("targets the field rejected by delivery even when other terms changed", async () => {
  request.mockResolvedValue({
    ...revisionBoard,
    state: "blocked",
    usable: false,
    handoff: { status: "returned", field: "schedule", owner: "u" },
  });
  render(<PromisesPanel {...props} />);
  fireEvent.click(await screen.findByText("Revise terms"));
  fireEvent.change(screen.getByLabelText("Payment schedule and conditions"), {
    target: { value: "60 days" },
  });
  fireEvent.click(screen.getByText("Find returned field"));
  const input = screen.getByLabelText("Delivery schedule");
  expect(input).toHaveFocus();
  expect(screen.getByText("Submit for review")).toBeDisabled();
  fireEvent.change(input, { target: { value: "4 weeks" } });
  expect(screen.getByText("Submit for review")).toBeEnabled();
});

it.each([true, false])(
  "revalidates a write across a hidden tab before rendering, return early=%s",
  async (early) => {
    const hidden = vi.spyOn(document, "hidden", "get").mockReturnValue(false);
    try {
      let resolve!: (x: unknown) => void;
      const board = { ...base, roles: ["finance"] };
      request
        .mockResolvedValueOnce(board)
        .mockImplementationOnce(
          () =>
            new Promise((done) => {
              resolve = done;
            }),
        )
        .mockRejectedValueOnce(
          new CommercialApiError(403, { code: "source_access_denied" }),
        );
      const onForbidden = vi.fn();
      render(<PromisesPanel {...props} onForbidden={onForbidden} />);
      fireEvent.change(
        await screen.findByLabelText("Decision note or receipt reference"),
        { target: { value: "Review" } },
      );
      fireEvent.click(screen.getByText("Finance · Approve"));
      hidden.mockReturnValue(true);
      fireEvent(document, new Event("visibilitychange"));
      expect(screen.queryByText(proposal.quote)).toBeNull();
      if (early) {
        hidden.mockReturnValue(false);
        fireEvent(document, new Event("visibilitychange"));
      }
      resolve({
        ...board,
        revision: 5,
        proposal: { ...proposal, quote: "late secret" },
      });
      await waitFor(() =>
        expect(screen.getByText("Reload")).not.toBeDisabled(),
      );
      expect(screen.queryByText("late secret")).toBeNull();
      if (!early) {
        expect(request).toHaveBeenCalledTimes(2);
        hidden.mockReturnValue(false);
        fireEvent(document, new Event("visibilitychange"));
      }
      await waitFor(() => expect(onForbidden).toHaveBeenCalledWith("source"));
      expect(request).toHaveBeenCalledTimes(3);
      expect(request.mock.calls[2][2]?.method).toBeUndefined();
      expect(screen.queryByText(proposal.quote)).toBeNull();
    } finally {
      hidden.mockRestore();
    }
  },
);

it("does not silently substitute the first available passage after a source revision", async () => {
  request.mockResolvedValue({
    ...revisionBoard,
    state: "stale",
    reason: "evidence",
    usable: false,
    signal: { ...base.signal, spans: [{ id: "new", text: "Different basis" }] },
  });
  render(<PromisesPanel {...props} />);
  fireEvent.click(await screen.findByText("Revise terms"));
  expect(screen.getByLabelText("Exact quotation")).toHaveValue("");
  expect(screen.getByText("Submit for review")).toBeDisabled();
  fireEvent.change(screen.getByLabelText("Evidence passage"), {
    target: { value: "new" },
  });
  expect(screen.getByLabelText("Exact quotation")).toHaveValue(
    "Different basis",
  );
  expect(screen.getByText("Submit for review")).toBeEnabled();
});

it("moves returned and pending reviews ahead of the quote and binds each shortcut to submitted fields", async () => {
  request.mockResolvedValueOnce({
    ...base,
    state: "blocked",
    roles: ["delivery"],
    reviews: {
      finance: {
        actor: "a",
        revision: 1,
        decision: "approve",
        note: "Pricing established",
      },
      legal: {
        actor: "b",
        revision: 2,
        decision: "return",
        note: "Clarify scope",
      },
    },
  });
  render(<PromisesPanel {...props} />);
  await screen.findByText("Department reviews");
  const cards = Array.from(document.querySelectorAll("[data-department]"));
  expect(cards.map((el) => el.getAttribute("data-department"))).toEqual([
    "legal",
    "delivery",
    "finance",
  ]);
  expect(
    cards[0].compareDocumentPosition(screen.getByText("SGD")) &
      Node.DOCUMENT_POSITION_FOLLOWING,
  ).toBeTruthy();
  const note = screen.getByLabelText("Decision note or receipt reference");
  fireEvent.change(note, { target: { value: "Local draft" } });
  const details = screen
    .getByText("Review payment, scope and acceptance")
    .closest("details");
  for (const [role, target] of [
    ["Legal", "clause"],
    ["Finance", "payment"],
    ["Delivery", "acceptance"],
  ]) {
    const origin = screen.getByRole("button", {
      name: new RegExp("^" + role + " (Clause|Payment|Acceptance)$"),
    });
    fireEvent.click(origin);
    expect(details).toHaveAttribute("open");
    expect(
      document.querySelector('[data-term-field="' + target + '"]'),
    ).toHaveFocus();
    fireEvent.click(screen.getByText("Back to " + role + " review"));
    expect(details).not.toHaveAttribute("open");
    expect(origin).toHaveFocus();
  }
  expect(note).toHaveValue("Local draft");
  expect(request).toHaveBeenCalledTimes(1);
});

it("preserves a checklist the reviewer already opened and returns to the end of long comments", async () => {
  request.mockResolvedValueOnce({
    ...base,
    roles: ["legal"],
    reviews: {
      finance: {
        actor: "a",
        revision: 1,
        decision: "approve",
        note: "Pricing confirmed. ".repeat(25),
      },
    },
  });
  render(<PromisesPanel {...props} />);
  const summary = await screen.findByText(
    "Review payment, scope and acceptance",
  );
  fireEvent.click(summary);
  fireEvent.click(screen.getByRole("button", { name: "Legal Clause" }));
  fireEvent.click(screen.getByText("Back to Legal review"));
  expect(summary.closest("details")).toHaveAttribute("open");
  fireEvent.click(screen.getByText("Approval notes · 1"));
  const end = screen.getByText("Continue to decision note");
  fireEvent.click(end);
  const note = screen.getByLabelText("Decision note or receipt reference");
  expect(note).toHaveFocus();
  fireEvent.change(note, { target: { value: "Check amendment" } });
  fireEvent.click(screen.getByText("Back to review"));
  expect(end).toHaveFocus();
  expect(note).toHaveValue("Check amendment");
  expect(request).toHaveBeenCalledTimes(1);
});

it("filters approved cards without clearing an unsent review or hiding returned departments", async () => {
  request.mockResolvedValueOnce({
    ...base, state:"blocked", roles:["delivery"],
    reviews:{
      finance:{ actor:"a", revision:1, decision:"approve", note:"Verified" },
      legal:{ actor:"b", revision:2, decision:"return", note:"Clarify scope" },
    },
  });
  render(<PromisesPanel {...props} />);
  const toggle = await screen.findByRole("button", {name:/Outstanding reviews only/});
  const note = screen.getByLabelText("Decision note or receipt reference");
  fireEvent.change(note,{target:{value:"Review draft"}});
  fireEvent.click(toggle);
  expect(toggle).toHaveAttribute("aria-pressed","true");
  expect(document.querySelector("[data-department=finance]")).toBeNull();
  expect(document.querySelector("[data-department=legal]")).toBeVisible();
  expect(document.querySelector("[data-department=delivery]")).toBeVisible();
  fireEvent.click(toggle);
  expect(document.querySelector("[data-department=finance]")).toBeVisible();
  expect(note).toHaveValue("Review draft");
  expect(request).toHaveBeenCalledTimes(1);
});

it("jumps to the first missing term in a new proposal and preserves the selected evidence", async () => {
  request.mockResolvedValue({ ...base, state: "empty", proposal: null });
  render(<PromisesPanel {...props} lang="zh" />);
  const meter = await screen.findByRole("progressbar", { name: "已填写必填项" });
  expect(meter).toHaveAttribute("max", "15");
  expect(meter).toHaveAttribute("aria-valuetext", "已填写 2 项，共 15 项");
  const jump = screen.getByRole("button", { name: "定位待填项 · 币种" });
  const currency = screen.getByLabelText("币种");
  expect(jump).toHaveAttribute("aria-controls", currency.id);
  fireEvent.click(jump);
  expect(currency).toHaveFocus();
  fireEvent.change(currency, { target: { value: "SGD" } });
  expect(meter).toHaveAttribute("value", "3");
  fireEvent.change(screen.getByLabelText("报价编号 / 版本"), { target: { value: "   " } });
  fireEvent.click(screen.getByRole("button", { name: "定位待填项 · 报价编号 / 版本" }));
  expect(screen.getByLabelText("报价编号 / 版本")).toHaveFocus();
  expect(screen.getByLabelText("原文摘录")).toHaveValue(proposal.quote);
  expect(request).toHaveBeenCalledTimes(1);
});

it("separates a full meter from evidence and price corrections without losing a revised amount", async () => {
  request.mockResolvedValue(revisionBoard);
  render(<PromisesPanel {...props} />);
  fireEvent.click(await screen.findByText("Revise terms"));
  const amount = screen.getByLabelText("Amount");
  const excerpt = screen.getByLabelText("Exact quotation");
  fireEvent.change(amount, { target: { value: "11.234" } });
  fireEvent.change(excerpt, { target: { value: "Unverified passage" } });
  const meter = screen.getByRole("progressbar", { name: "Required fields filled" });
  expect(meter).toHaveAttribute("value", "15");
  expect(screen.queryByText("Required fields filled")).toBeNull();
  const jump = screen.getByRole("button", { name: "Review field · Exact quotation" });
  fireEvent.click(jump);
  expect(excerpt).toHaveFocus();
  expect(excerpt).toHaveAccessibleDescription(/Use an exact quotation/);
  fireEvent.change(excerpt, { target: { value: proposal.quote } });
  fireEvent.click(screen.getByRole("button", { name: "Review field · Amount" }));
  expect(amount).toHaveFocus();
  expect(amount).toHaveValue("11.234");
  expect(amount).toHaveAccessibleDescription(/positive amount/);
  expect(amount).toHaveAttribute("aria-invalid", "true");
  fireEvent.submit(amount.closest("form")!);
  expect(request).toHaveBeenCalledTimes(1);
  fireEvent.change(amount, { target: { value: "0.01" } });
  expect(amount).not.toHaveAttribute("aria-invalid");
  expect(screen.queryByText("Required fields filled")).toBeVisible();
  expect(request).toHaveBeenCalledTimes(1);
});
