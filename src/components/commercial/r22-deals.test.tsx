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
import { DealsPanel } from "./r22-deals";

vi.mock("@/lib/api/commercial", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api/commercial")>()),
  commercialRequest: vi.fn(),
}));
const req = vi.mocked(commercialRequest);
afterEach(() => {
  cleanup();
  req.mockReset();
});
const props = {
  token: "isolated",
  userId: "seller",
  lang: "en",
  persona: "sales",
  space: { space_id: "workspace", role: "owner" },
  opportunity: { id: "example" },
  onExpired: vi.fn(),
  onForbidden: vi.fn(),
} as unknown as TeamPanelProps;
const view = {
  revision: 7,
  roles: ["sales"],
  stage: "lead",
  closed: false,
  changed: false,
  opportunity_revision: 1,
  promise_revision: 6,
  source_revision: "sig",
  source_version: 1,
  spans: [{ id: "passage", text: "Clear acceptance criteria" }],
  paths: {},
  blockers: ["sponsor", "single", "terms"],
  categories: ["pipeline"],
  next_id: null,
  patterns: [],
  ledger: {},
};
const command = () => JSON.parse(String(req.mock.calls[1][2]?.body));
const input = (label: string, value: string) =>
  fireEvent.change(screen.getByLabelText(label), { target: { value } });
const confirm = () => fireEvent.click(screen.getByText("Save to project"));
const base = {
  owner: "Sam",
  valid: true,
  at: "2028-12-01T09:00:00Z",
  note: "Verify client",
  span_id: "passage",
};
it("links the exact authorised source, actor-independent role and two revisions", async () => {
  req.mockResolvedValueOnce(view).mockResolvedValueOnce({
    ...view,
    revision: 8,
    ledger: {
      seats: { sponsor: { ...base, alias: "Unit A", stance: "backing" } },
    },
  });
  render(<DealsPanel {...props} />);
  fireEvent.click(
    await screen.findByRole("button", { name: "Map customer role · Sponsor" }),
  );
  input("Team or role alias, no personal contact details", "Unit A");
  expect(
    screen.getByRole("combobox", { name: "Introduction via" }),
  ).toBeInvalid();
  input("Introduction via", "direct");
  input("Position", "backing");
  input("Evidence or rationale", "Verify client");
  confirm();
  await screen.findByText("Unit A");
  expect(command()).toMatchObject({
    seat: "sponsor",
    alias: "Unit A",
    stance: "backing",
    via: null,
    opportunity_revision: 1,
    source_revision: "sig",
    span_id: "passage",
    expected_revision: 7,
  });
  expect(command()).not.toHaveProperty("owner");
});
it("preserves a failed form for corrected quantities and submits integers", async () => {
  req
    .mockResolvedValueOnce(view)
    .mockRejectedValueOnce(
      new CommercialApiError(422, { code: "deal_direction" }),
    );
  render(<DealsPanel {...props} />);
  fireEvent.click(await screen.findByText("Set a target"));
  input("Baseline", "4");
  input("Goal", "12");
  input("Sample size", "20");
  input("Metric, period and sample scope", "Pilot site");
  confirm();
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "Increase throughput",
  );
  expect(screen.getByLabelText("Baseline")).toHaveValue(4);
  expect(command()).toMatchObject({
    action: "target",
    current: 4,
    goal: 12,
    sample: 20,
  });
});
it("submits a dependency, buyer seat and timezone-aware deadline", async () => {
  const step = {
    ...base,
    id: "first",
    seat: "sponsor",
    due: "2028-12-01T16:30:00Z",
    state: "done",
    moves: [],
  };
  req
    .mockResolvedValueOnce({
      ...view,
      paths: { sponsor: ["sponsor"] },
      ledger: {
        seats: {
          sponsor: {
            ...base,
            alias: "Client team",
            stance: "backing",
            via: null,
          },
        },
        steps: [step],
      },
    })
    .mockResolvedValueOnce(view);
  render(<DealsPanel {...props} />);
  fireEvent.click(await screen.findByText("Add joint action"));
  input("Dependency", "first");
  input("Customer action", "Review dataset");
  fireEvent.change(screen.getByLabelText(/Agreed deadline/), {
    target: { value: "2029-01-01T12:30" },
  });
  input("Our action, owned by me", "Schedule test");
  confirm();
  await waitFor(() => expect(req).toHaveBeenCalledTimes(2));
  expect(command()).toMatchObject({
    action: "step",
    due: new Date("2029-01-01T12:30").toISOString(),
    seat: "sponsor",
    depends: "first",
    customer_task: "Review dataset",
  });
});
it("removes stale evidence after a conflict and forbids unearned forecast categories", async () => {
  req
    .mockResolvedValueOnce(view)
    .mockRejectedValueOnce(new CommercialApiError(409, {}));
  render(<DealsPanel {...props} />);
  fireEvent.click(await screen.findByText("Update forecast"));
  expect(screen.queryByText("Commit")).toBeNull();
  fireEvent.change(screen.getByLabelText(/Expected close/), {
    target: { value: "2029-01-01T12:30" },
  });
  input("Evidence or rationale", "Authorisation pending");
  confirm();
  expect(await screen.findByRole("alert")).toHaveTextContent("Reload");
  expect(command()).toMatchObject({
    category: "pipeline",
    promise_revision: 6,
  });
  expect(screen.queryByText("Clear acceptance criteria")).toBeNull();
});
it("supports independent outcome review in Chinese and removes open-stage actions", async () => {
  const closed = {
    ...view,
    stage: "lost",
    closed: true,
    roles: ["manager"],
    ledger: {
      outcome: {
        ...base,
        current: true,
        may_review: true,
        reason: "fit",
        correction: "Additional training",
      },
    },
  };
  req
    .mockResolvedValueOnce(closed)
    .mockResolvedValueOnce({ ...closed, ledger: {} });
  render(<DealsPanel {...props} lang="zh" />);
  fireEvent.click(await screen.findByText("复核归因"));
  expect(screen.queryByText("更新预测")).toBeNull();
  input("复核意见", "accept");
  input("具体依据或原因", "本期样本可信");
  fireEvent.click(screen.getByText("保存到项目"));
  await waitFor(() => expect(req).toHaveBeenCalledTimes(2));
  expect(command()).toMatchObject({
    action: "check_outcome",
    decision: "accept",
  });
  expect(command()).not.toHaveProperty("span_id");
});
it("does not expose reset controls to a seller or surface an earlier draft", async () => {
  req.mockResolvedValueOnce({ ...view, changed: true });
  render(<DealsPanel {...props} />);
  await screen.findByText(/previous plan is isolated/);
  expect(screen.queryByText("Start a new plan")).toBeNull();
  expect(screen.queryByText("Update forecast")).toBeNull();
});

it("uses generic prompts to make anonymous outcomes actionable without copying another project", async () => {
  req.mockResolvedValueOnce({
    ...view,
    patterns: [
      {
        stage: "lost",
        reason: "budget",
        count: 2,
        private_note: "Never reveal this",
      },
    ],
  });
  render(<DealsPanel {...props} />);
  await screen.findByText(/Who can approve the spend/);
  expect(screen.getByText(/Lost · Budget × 2/)).toBeVisible();
  expect(screen.queryByText("Never reveal this")).toBeNull();
});
it("cannot reopen a historical customer receipt as valid after a counterparty changes", async () => {
  req.mockResolvedValueOnce({
    ...view,
    ledger: {
      steps: [
        {
          ...base,
          id: "step",
          seat: "sponsor",
          due: "2028-12-02T00:00:00Z",
          state: "recheck",
          moves: [],
          can_move: true,
          receipt: { ...base, note: "Original reference", action: "done" },
        },
      ],
    },
  });
  render(<DealsPanel {...props} />);
  await screen.findByText(/Earlier receipt/);
  expect(screen.getByText("Reconfirm receipt")).toBeVisible();
  expect(screen.getByText("Log receipt")).toBeEnabled();
});

it("jumps to the underlying plan and protects a changed forecast from accidental cancellation", async () => {
  req.mockResolvedValueOnce(view);
  render(<DealsPanel {...props} />);
  fireEvent.click(await screen.findByRole("button", { name: /Open actions/ }));
  expect(
    screen.getByText("Joint action plan").closest("article"),
  ).toHaveFocus();
  fireEvent.click(screen.getByText("Update forecast"));
  fireEvent.change(screen.getByLabelText(/Expected close/), {
    target: { value: "2030-07-08T10:15" },
  });
  const discard = vi
    .spyOn(window, "confirm")
    .mockReturnValueOnce(false)
    .mockReturnValueOnce(true);
  try {
    fireEvent.keyDown(screen.getByLabelText(/Expected close/), {
      key: "Escape",
      isComposing: true,
    });
    expect(discard).not.toHaveBeenCalled();
    fireEvent.keyDown(screen.getByLabelText(/Expected close/), {
      key: "Escape",
    });
    expect(discard).toHaveBeenCalledTimes(1);
    expect(screen.getByDisplayValue("2030-07-08T10:15")).toBeVisible();
    fireEvent.click(screen.getByText("Cancel"));
    expect(screen.getByText("Update forecast")).toBeVisible();
    expect(req).toHaveBeenCalledTimes(1);
  } finally {
    discard.mockRestore();
  }
});

it("keeps concerns and unreachable contacts in the follow-up view, then returns focus to the specific role", async () => {
  req.mockResolvedValueOnce({
    ...view,
    paths: { sponsor: ["sponsor"], security: ["security"] },
    ledger: {
      seats: {
        sponsor: { ...base, alias: "Unit A", stance: "backing" },
        security: { ...base, alias: "Unit B", stance: "concern" },
        legal: { ...base, alias: "Unit C", stance: "backing" },
      },
    },
  });
  render(<DealsPanel {...props} />);
  fireEvent.click(
    await screen.findByRole("button", { name: /Follow-up roles/ }),
  );
  await waitFor(() =>
    expect(
      screen.getByText("Buying committee").closest("article"),
    ).toHaveFocus(),
  );
  expect(screen.queryByText("Unit A")).toBeNull();
  expect(screen.getByText("Unit B")).toBeVisible();
  expect(screen.getByText("Unit C")).toBeVisible();
  fireEvent.click(
    screen.getByRole("button", { name: "Map customer role · Security" }),
  );
  fireEvent.click(screen.getByText("Cancel"));
  await waitFor(() =>
    expect(
      screen.getByRole("button", { name: "Map customer role · Security" }),
    ).toHaveFocus(),
  );
  expect(screen.getByText("Needs follow-up · 5")).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  fireEvent.click(screen.getByText("Needs follow-up · 5"));
  expect(screen.getByText("Unit A")).toBeVisible();
  expect(req).toHaveBeenCalledTimes(1);
});

it("keeps the follow-up filter and returns to the committee when the saved role no longer matches", async () => {
  const sponsor = { ...base, alias: "Sponsor A", stance: "backing" };
  const security = { ...base, alias: "Team B", stance: "concern" };
  const initial = {
    ...view,
    paths: { sponsor: ["sponsor"], security: ["security"] },
    ledger: { seats: { sponsor, security } },
  };
  req.mockResolvedValueOnce(initial).mockResolvedValueOnce({
    ...initial,
    revision: 8,
    ledger: {
      seats: { sponsor, security: { ...security, stance: "backing" } },
    },
  });
  render(<DealsPanel {...props} />);
  fireEvent.click(await screen.findByText("Needs follow-up · 5"));
  fireEvent.click(
    screen.getByRole("button", { name: "Map customer role · Security" }),
  );
  input("Position", "backing");
  input("Evidence or rationale", "Verified support");
  confirm();
  await waitFor(() =>
    expect(
      screen.getByText("Buying committee").closest("article"),
    ).toHaveFocus(),
  );
  expect(screen.queryByText("Team B")).toBeNull();
  fireEvent.click(screen.getByText("Needs follow-up · 4"));
  expect(screen.getByText("Team B")).toBeVisible();
  expect(req).toHaveBeenCalledTimes(2);
});

const actionPlan = {
  ...view,
  paths: { sponsor: ["sponsor"] },
  next_id: "current",
  ledger: {
    seats: { sponsor: { ...base, alias: "Client team", stance: "backing" } },
    steps: [
      {
        ...base,
        note: "Approve initial brief",
        id: "prior",
        seat: "sponsor",
        due: "2028-11-01T00:00:00Z",
        state: "done",
        moves: [],
        receipt: { ...base, action: "done", note: "Signed 2319" },
      },
      {
        ...base,
        note: "Check go-live date",
        customer_task: "Sign off",
        id: "current",
        seat: "sponsor",
        depends: "prior",
        due: "2028-12-01T00:00:00Z",
        state: "late",
        moves: [],
        can_move: true,
      },
      {
        ...base,
        note: "Update access list",
        owner: "Pat",
        customer_task: "Check scope",
        id: "step-with-space 3",
        seat: "sponsor",
        due: "2028-12-04T00:00:00Z",
        state: "block",
        moves: [],
        can_move: true,
      },
    ],
  },
};

it("filters the rows, never the dependency picker, and allows restoring the active list", async () => {
  req.mockResolvedValueOnce(actionPlan);
  render(<DealsPanel {...props} />);
  const list = await screen.findByRole("list", { name: "Action details" });
  expect(list.children).toHaveLength(3);
  fireEvent.click(screen.getByRole("button", { name: /Open actions/ }));
  expect(list.children).toHaveLength(2);
  expect(
    screen.queryByText("View receipt and evidence"),
  ).not.toBeInTheDocument();
  expect(screen.getByText(/After Approve initial brief/)).toBeVisible();
  fireEvent.click(screen.getByText("Add joint action"));
  expect(screen.getByLabelText("Dependency")).toHaveTextContent(
    "Approve initial brief",
  );
  fireEvent.click(screen.getByText("Cancel"));
  expect(screen.getByText("Open only · 2")).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  fireEvent.click(screen.getByText("Open only · 2"));
  expect(screen.getByText("View receipt and evidence")).toBeVisible();
  expect(req).toHaveBeenCalledTimes(1);
});

it("searches accessible action data and returns to the same action, without an IME-triggered jump", async () => {
  req.mockResolvedValueOnce(actionPlan);
  render(<DealsPanel {...props} />);
  const search = await screen.findByRole("searchbox", {
    name: "Search joint actions",
  });
  fireEvent.change(search, { target: { value: "pat ACCESS" } });
  const list = screen.getByRole("list", { name: "Action details" });
  expect(list.children).toHaveLength(1);
  search.focus();
  fireEvent.keyDown(search, { key: "Enter", isComposing: true });
  expect(search).toHaveFocus();
  fireEvent.keyDown(search, { key: "Enter" });
  expect(list.children[0]).toHaveFocus();
  fireEvent.click(screen.getByText("Reschedule"));
  fireEvent.click(screen.getByText("Cancel"));
  await waitFor(() => expect(screen.getByText("Reschedule")).toHaveFocus());
  const restored = screen.getByRole("searchbox", {
    name: "Search joint actions",
  });
  expect(restored).toHaveValue("pat ACCESS");
  fireEvent.keyDown(restored, { key: "Escape" });
  expect(restored).toHaveValue("");
  expect(req).toHaveBeenCalledTimes(1);
});

it("recovers from a zero-match filter including an out-of-scope receipt", async () => {
  req.mockResolvedValueOnce(actionPlan);
  render(<DealsPanel {...props} />);
  fireEvent.click(await screen.findByText("Open only · 2"));
  const search = screen.getByRole("searchbox", {
    name: "Search joint actions",
  });
  fireEvent.change(search, { target: { value: "2319" } });
  expect(
    screen.getByText("No action matches the current filters."),
  ).toBeVisible();
  fireEvent.click(screen.getByText("Clear filters"));
  expect(search).toHaveFocus();
  expect(
    screen.getByRole("list", { name: "Action details" }).children,
  ).toHaveLength(3);
  expect(screen.getByText("Open only · 2")).toHaveAttribute(
    "aria-pressed",
    "false",
  );
  expect(req).toHaveBeenCalledTimes(1);
});

it("follows an introduction past the follow-up filter and restores the original seat", async () => {
  req.mockResolvedValueOnce({
    ...view,
    paths: {
      sponsor: ["sponsor"],
      technical: ["sponsor", "technical"],
      security: ["sponsor", "technical", "security"],
    },
    ledger: {
      seats: {
        sponsor: { ...base, alias: "Unit A", stance: "backing" },
        technical: { ...base, alias: "Unit B", stance: "backing" },
        security: { ...base, alias: "Unit C", stance: "concern" },
      },
    },
  });
  render(<DealsPanel {...props} />);
  const filter = await screen.findByRole("button", { name: /Needs follow-up/ });
  fireEvent.click(filter);
  expect(filter).toHaveAttribute("aria-pressed", "true");
  fireEvent.click(
    screen.getByRole("button", { name: /Locate contact · Unit B/ }),
  );
  await waitFor(() =>
    expect(document.activeElement).toHaveAttribute(
      "data-section",
      "contact-technical",
    ),
  );
  fireEvent.click(
    document.activeElement!.querySelector('[aria-label^="Locate contact"]')!,
  );
  await waitFor(() =>
    expect(document.activeElement).toHaveAttribute(
      "data-section",
      "contact-sponsor",
    ),
  );
  fireEvent.click(screen.getByRole("button", { name: /Return to Security/ }));
  await waitFor(() =>
    expect(document.activeElement).toHaveAttribute(
      "data-section",
      "contact-security",
    ),
  );
  expect(filter).toHaveAttribute("aria-pressed", "true");
  expect(document.querySelector('[data-section="contact-sponsor"]')).toBeNull();
  expect(req).toHaveBeenCalledTimes(1);
});

it("shows valid branches, excludes expired contacts and focuses the destination without a write", async () => {
  req.mockResolvedValueOnce({
    ...view,
    paths: {
      sponsor: ["sponsor"],
      technical: ["sponsor", "technical"],
      security: ["sponsor", "technical", "security"],
      legal: [],
    },
    ledger: {
      seats: {
        sponsor: { ...base, alias: "Alpha", stance: "backing" },
        technical: { ...base, alias: "Beta", stance: "backing" },
        security: { ...base, alias: "Gamma", stance: "concern" },
        legal: { ...base, alias: "Delta", valid: false, stance: "unknown" },
      },
    },
  });
  render(<DealsPanel {...props} />);
  const show = await screen.findByRole("button", { name: /Introductions/ });
  expect(show).toHaveAttribute("aria-expanded", "false");
  fireEvent.click(show);
  expect(
    document.querySelector('[data-route="sponsor"]'),
  ).not.toHaveTextContent("Delta");
  fireEvent.click(screen.getByRole("button", { name: /Alpha → Beta → Gamma/ }));
  expect(document.activeElement).toHaveAttribute(
    "data-section",
    "contact-security",
  );
  expect(req).toHaveBeenCalledTimes(1);
});

const sharedRoles = {
  ...view,
  paths: {
    sponsor: ["sponsor"],
    economic: ["economic"],
    technical: ["sponsor", "technical"],
    security: ["sponsor", "technical", "security"],
  },
  ledger: {
    seats: {
      sponsor: { ...base, alias: "Team A", stance: "backing", via: null },
      economic: { ...base, alias: "team   a", stance: "backing", via: null },
      technical: {
        ...base,
        alias: "Technical committee",
        stance: "unknown",
        via: "sponsor",
      },
      security: {
        ...base,
        alias: "InfoSec",
        stance: "backing",
        via: "technical",
      },
    },
  },
};
it("distinguishes direct aliases, missing seats and unconfirmed upstream positions", async () => {
  req.mockResolvedValueOnce(sharedRoles);
  render(<DealsPanel {...props} />);
  fireEvent.click(await screen.findByText("Contact review"));
  expect(await screen.findByText(/Several roles share an alias/)).toBeVisible();
  expect(
    screen.getByText("Missing 2 · Unavailable 0 · Direct aliases 1"),
  ).toBeVisible();
  expect(
    screen.getByText(
      "Introduced by · Technical lead · Technical committee · Unknown",
    ),
  ).toBeVisible();
  expect(
    screen.getByText("Check introducer position · Technical lead · Unknown"),
  ).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: /Introductions/ }));
  expect(
    screen.getByRole("button", {
      name: /Team A → Technical committee → InfoSec → Security → Supports → Technical lead · Unknown/,
    }),
  ).toBeVisible();
  fireEvent.click(
    screen.getByRole("button", { name: /Legal Contact missing/ }),
  );
  await waitFor(() =>
    expect(document.activeElement).toHaveAttribute(
      "data-section",
      "contact-legal",
    ),
  );
  fireEvent.click(
    screen.getByRole("button", { name: /Map customer role · Legal/ }),
  );
  expect(
    screen.getByText(
      "Who can confirm liability and which clauses still need edits?",
    ),
  ).toBeVisible();
  input("Team or role alias, no personal contact details", "Ｔeam A");
  expect(
    screen.getByText(/Matching alias · Sponsor \/ Budget owner/),
  ).toBeVisible();
  expect(req).toHaveBeenCalledTimes(1);
});
it("returns to the exact review button from a contact outside the follow-up filter", async () => {
  req.mockResolvedValueOnce(sharedRoles);
  render(<DealsPanel {...props} />);
  const filter = await screen.findByRole("button", { name: /Needs follow-up/ });
  fireEvent.click(filter);
  expect(document.querySelector('[data-section="contact-sponsor"]')).toBeNull();
  fireEvent.click(screen.getByText("Contact review"));
  const origin = await screen.findByRole("button", {
    name: /Sponsor Support recorded/,
  });
  fireEvent.click(origin);
  await waitFor(() =>
    expect(document.activeElement).toHaveAccessibleName(
      "Sponsor · Team A · Supports",
    ),
  );
  fireEvent.click(screen.getByText("Return to contact review"));
  await waitFor(() => expect(origin).toHaveFocus());
  expect(filter).toHaveAttribute("aria-pressed", "true");
  expect(document.querySelector('[data-section="contact-sponsor"]')).toBeNull();
  expect(req).toHaveBeenCalledTimes(1);
});
it("never changes a revoked introduction to direct contact without explicit confirmation", async () => {
  req
    .mockResolvedValueOnce({
      ...sharedRoles,
      ledger: {
        seats: {
          ...sharedRoles.ledger.seats,
          sponsor: { ...sharedRoles.ledger.seats.sponsor, valid: false },
        },
      },
    })
    .mockResolvedValueOnce(view);
  render(<DealsPanel {...props} />);
  fireEvent.click(
    await screen.findByRole("button", {
      name: "Map customer role · Technical lead",
    }),
  );
  const via = screen.getByRole("combobox", { name: "Introduction via" });
  expect(via).toHaveValue("");
  expect(via).toBeInvalid();
  expect(via).not.toHaveTextContent("InfoSec");
  input("Evidence or rationale", "Verified direct access");
  confirm();
  expect(req).toHaveBeenCalledTimes(1);
  fireEvent.change(via, { target: { value: "direct" } });
  confirm();
  await waitFor(() => expect(req).toHaveBeenCalledTimes(2));
  expect(command()).toMatchObject({
    via: null,
    seat: "technical",
    span_id: "passage",
  });
});
it("rejects a stale route that references an absent role", async () => {
  req.mockResolvedValueOnce({ ...view, paths: { sponsor: ["sponsor"] } });
  render(<DealsPanel {...props} />);
  await screen.findByText("Map an accessible customer role first.");
  expect(screen.queryByText("Add joint action")).toBeNull();
  expect(screen.queryByText("Plan next step")).toBeNull();
});
it("requires a new citation when the previously cited passage has disappeared", async () => {
  req.mockResolvedValueOnce({
    ...sharedRoles,
    spans: [{ id: "new", text: "Different source" }],
  });
  render(<DealsPanel {...props} />);
  fireEvent.click(
    await screen.findByRole("button", { name: "Map customer role · Security" }),
  );
  expect(
    screen.getByText(/Prior check · Sam · Source unavailable/),
  ).toBeVisible();
  expect(
    screen.getByRole("combobox", { name: /Project evidence/ }),
  ).toHaveValue("");
  input("Evidence or rationale", "Need to verify new edition");
  confirm();
  expect(req).toHaveBeenCalledTimes(1);
});
it("retains only the explicitly selected passage when a new search excludes it", async () => {
  req
    .mockResolvedValueOnce({
      ...view,
      spans: [
        ...view.spans,
        { id: "budget", text: "Review FUNDING next month" },
      ],
    })
    .mockResolvedValueOnce(view);
  render(<DealsPanel {...props} />);
  fireEvent.click(
    await screen.findByRole("button", { name: "Map customer role · Sponsor" }),
  );
  const box = screen.getByRole("searchbox", {
    name: /Search project evidence/,
  });
  const select = screen.getByRole("combobox", { name: /Project evidence/ });
  input("Search project evidence", "month funding");
  expect(select).toHaveTextContent("2 · Review FUNDING");
  expect(select).not.toHaveTextContent("Clear acceptance");
  box.focus();
  fireEvent.keyDown(box, { key: "Enter", isComposing: true });
  expect(box).toHaveFocus();
  fireEvent.keyDown(box, { key: "Enter" });
  expect(select).toHaveFocus();
  fireEvent.change(select, { target: { value: "budget" } });
  input("Search project evidence", "Missing");
  expect(
    screen.getByText(/0 \/ 2 passages · Prior selection retained/),
  ).toBeVisible();
  expect(select).toHaveValue("budget");
  fireEvent.keyDown(box, { key: "Escape" });
  expect(box).toHaveValue("");
  input("Team or role alias, no personal contact details", "Team B");
  input("Introduction via", "direct");
  input("Evidence or rationale", "Funding confirmed");
  confirm();
  await waitFor(() => expect(req).toHaveBeenCalledTimes(2));
  expect(command()).toMatchObject({ span_id: "budget" });
  expect(command()).not.toHaveProperty("query");
});
it("preselects a reachable counterpart on creating a joint action from their card", async () => {
  req.mockResolvedValueOnce(sharedRoles).mockResolvedValueOnce(view);
  render(<DealsPanel {...props} />);
  const role = await screen.findByRole("region", {
    name: "Security · InfoSec · Supports",
  });
  fireEvent.click(
    Array.from(role.querySelectorAll("button")).find(
      (b) => b.textContent === "Plan next step",
    )!,
  );
  expect(
    screen.getByRole("combobox", { name: "Customer counterpart" }),
  ).toHaveValue("security");
  input("Customer action", "Check signoff");
  fireEvent.change(screen.getByLabelText(/Agreed deadline/), {
    target: { value: "2032-10-01T12:30" },
  });
  input("Our action, owned by me", "Send redacted sample");
  confirm();
  await waitFor(() => expect(req).toHaveBeenCalledTimes(2));
  expect(command()).toMatchObject({
    action: "step",
    seat: "security",
    customer_task: "Check signoff",
    note: "Send redacted sample",
  });
});
it("keeps query, risk scope and original task across prerequisite inspection", async () => {
  req.mockResolvedValueOnce(actionPlan);
  render(<DealsPanel {...props} />);
  const list = await screen.findByRole("list", { name: "Action details" });
  input("Action scope", "risk");
  expect(list.children).toHaveLength(2);
  input("Search joint actions", "sign OFF");
  expect(list.children).toHaveLength(1);
  fireEvent.click(screen.getByText(/Trace dependencies/));
  fireEvent.click(
    screen.getByRole("button", {
      name: /Approve initial brief · Receipt recorded/,
    }),
  );
  await waitFor(() => expect(list.children[0]).toHaveFocus());
  expect(list.children[0]).toHaveAttribute("data-plan-row", "prior");
  fireEvent.click(screen.getByText("Back to original action"));
  await waitFor(() => expect(list.children[0]).toHaveFocus());
  expect(list.children[0]).toHaveAttribute("data-plan-row", "current");
  expect(screen.getByLabelText("Action scope")).toHaveValue("risk");
  expect(screen.getByLabelText("Search joint actions")).toHaveValue("sign OFF");
  expect(req).toHaveBeenCalledTimes(1);
});
it("opens the priority task and role actions even when a personal filter hides them", async () => {
  req.mockResolvedValueOnce({
    ...actionPlan,
    ledger: {
      ...actionPlan.ledger,
      steps: actionPlan.ledger.steps.map((s) => ({
        ...s,
        mine: s.owner === "Pat",
      })),
    },
  });
  render(<DealsPanel {...props} />);
  const list = await screen.findByRole("list", { name: "Action details" });
  input("Action scope", "mine");
  expect(list.children).toHaveLength(1);
  fireEvent.click(screen.getByText("Inspect this action"));
  expect(list.children[0]).toHaveAttribute("data-plan-row", "current");
  fireEvent.click(screen.getByText("Return to priority"));
  await waitFor(() =>
    expect(screen.getByText("Inspect this action")).toHaveFocus(),
  );
  fireEvent.click(
    screen.getByRole("button", { name: /Linked actions · 2\/3 open/ }),
  );
  expect(list.children).toHaveLength(3);
  fireEvent.click(screen.getByText("Back to contact"));
  await waitFor(() =>
    expect(document.activeElement).toHaveAttribute(
      "data-section",
      "contact-sponsor",
    ),
  );
  expect(list.children).toHaveLength(1);
  expect(screen.getByLabelText("Action scope")).toHaveValue("mine");
});
it("shows receipt impact and dependent actions before editing the originating role", async () => {
  req.mockResolvedValueOnce(actionPlan);
  render(<DealsPanel {...props} />);
  fireEvent.click(
    await screen.findByRole("button", { name: "Map customer role · Sponsor" }),
  );
  fireEvent.click(
    screen.getByText(/Receipts and dependent actions to recheck · 2/),
  );
  expect(screen.getByText(/Check go-live date · Sponsor · Sam/)).toBeVisible();
  fireEvent.click(screen.getByText(/Prior check/));
  expect(screen.getByText("Verify client")).toBeVisible();
  expect(req).toHaveBeenCalledTimes(1);
});
it("shows a deadline window, the lost receipt warning and a hard reschedule limit", async () => {
  const [prior, current, next] = actionPlan.ledger.steps;
  req.mockResolvedValueOnce({
    ...actionPlan,
    ledger: {
      ...actionPlan.ledger,
      steps: [
        prior,
        { ...current, receipt: { ...base, action: "block" } },
        {
          ...next,
          depends: "current",
          moves: Array.from({ length: 20 }, (_, i) => ({
            ...base,
            at: String(i),
            previous: prior.due,
            reason: "terms",
          })),
        },
      ],
    },
  });
  render(<DealsPanel {...props} />);
  expect(
    await screen.findByText("Reschedule limit reached (20)"),
  ).toBeVisible();
  fireEvent.click(screen.getByText("Reschedule"));
  expect(screen.getByText(/After prerequisite/)).toHaveTextContent(
    "Approve initial brief",
  );
  expect(
    screen.getByText(/Before earliest dependent action/),
  ).toHaveTextContent("Update access list");
  expect(screen.getByText(/Rescheduling removes this action/)).toBeVisible();
  expect(req).toHaveBeenCalledTimes(1);
});
it("keeps a closed project read-only while allowing Chinese evidence review", async () => {
  req.mockResolvedValueOnce({ ...actionPlan, closed: true, stage: "won" });
  render(<DealsPanel {...props} lang="zh" />);
  fireEvent.click(await screen.findByText("联系核查"));
  expect(
    await screen.findByText("待查人选", {
      selector: "li:nth-child(2) button span",
    }),
  ).toBeVisible();
  expect(screen.queryByText("约定下一步")).toBeNull();
  expect(screen.queryByText("添加共同行动")).toBeNull();
  expect(screen.queryByText("登记回执")).toBeNull();
  expect(screen.queryByText("更新")).toBeNull();
  expect(req).toHaveBeenCalledTimes(1);
});

it("opens an empty mobile outlook at the requested section and keeps populated reviews visible", async () => {
  vi.stubGlobal("matchMedia", () => ({ matches: true }));
  try {
    req.mockResolvedValue(view);
    const first = render(<DealsPanel {...props} />);
    const jump = await screen.findByRole("button", { name: /Comparison/ });
    const details = first.container.querySelector<HTMLDetailsElement>(
      "details[data-outlook]",
    )!;
    expect(details.open).toBe(false);
    fireEvent.click(jump);
    expect(details.open).toBe(true);
    expect(document.activeElement).toBe(
      details.querySelector('[data-section="value"]'),
    );
    first.unmount();
    req.mockResolvedValue({
      ...view,
      ledger: {
        target: { ...base, current: 25, goal: 18, unit: "hours", sample: 20 },
      },
    });
    const second = render(<DealsPanel {...props} />);
    await screen.findByRole("button", { name: /Comparison/ });
    expect(
      second.container.querySelector<HTMLDetailsElement>(
        "details[data-outlook]",
      )?.open,
    ).toBe(true);
  } finally {
    vi.unstubAllGlobals();
  }
});

it("keeps reported forecast, eligibility and close-date slippage separate from approval", async () => {
  req.mockResolvedValueOnce({
    ...view,
    categories: ["pipeline", "best_case"],
    ledger: {
      forecast: {
        ...base,
        category: "pipeline",
        closes: "2030-03-16T02:00:00Z",
        current: true,
        accepted: false,
        may_review: false,
      },
      history: [
        {
          at: "2028-11-05T00:00:00Z",
          category: "pipeline",
          closes: "2030-03-05T00:00:00Z",
          slipped: false,
        },
        {
          at: "2028-11-21T00:00:00Z",
          category: "best_case",
          closes: "2030-03-05T00:00:00Z",
          slipped: true,
        },
      ],
    },
  });
  render(<DealsPanel {...props} />);
  const path = await screen.findByRole("list", {
    name: "Internal forecast categories and eligibility",
  });
  const rows = path.querySelectorAll("li");
  expect(rows).toHaveLength(3);
  expect(rows[0]).toHaveAttribute("aria-current", "true");
  expect(rows[0]).toHaveTextContent(/Pipeline.*Submitted/);
  expect(rows[1]).toHaveTextContent(/Best case.*Eligible/);
  expect(rows[2]).toHaveTextContent(/Commit.*Unavailable/);
  expect(screen.getByText("Pending independent review")).toBeVisible();
  expect(screen.getByText("Later than previous")).toBeVisible();
  expect(screen.getByText("Last 2 revisions · delayed 1 time")).toBeVisible();
  fireEvent.click(
    screen.getByRole("button", {
      name: "Review outstanding commit checks · 3",
    }),
  );
  expect(document.querySelector('[data-section="summary"]')).toHaveFocus();
  expect(req).toHaveBeenCalledTimes(1);
});

it("does not mark a superseded filing as current or estimate win probability", async () => {
  req.mockResolvedValueOnce({
    ...view,
    ledger: {
      forecast: {
        ...base,
        category: "commit",
        closes: "2030-03-16T02:00:00Z",
        current: false,
        accepted: false,
        may_review: false,
      },
    },
  });
  render(<DealsPanel {...props} lang="zh" />);
  const path = await screen.findByRole("list", {
    name: "内部预测档位与申报条件",
  });
  expect(path.querySelector("[aria-current]")).toBeNull();
  expect(path).not.toHaveTextContent("%");
  expect(path).toHaveTextContent("内部承诺条件未齐");
  expect(screen.getByText("依据已变，需重提")).toBeVisible();
  expect(screen.queryByText("较上期推迟")).toBeNull();
});

it("keeps the blockers available, follows a shortcut out of focus mode and leaves data unchanged", async () => {
  req.mockResolvedValueOnce(view);
  render(<DealsPanel {...props} />);
  const choose = await screen.findByRole("group", {
    name: "Plan reading view",
  });
  const roles = choose.querySelector("[data-chapter=contacts]")!;
  fireEvent.click(roles);
  expect(roles).toHaveAttribute("aria-pressed", "true");
  expect(screen.getByText(/Before committing/)).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: /Open actions/ }));
  await waitFor(() =>
    expect(document.activeElement).toHaveAttribute("data-section", "steps"),
  );
  expect(choose.querySelector("[data-chapter=steps]")).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  fireEvent.click(choose.querySelector("[data-chapter=all]")!);
  expect(choose.querySelector("[data-chapter=all]")).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  expect(req).toHaveBeenCalledTimes(1);
});

it("shows the priority row from another chapter and restores the chapter on return", async () => {
  req.mockResolvedValueOnce(actionPlan);
  render(<DealsPanel {...props} />);
  const open = await screen.findByText("Inspect this action");
  const roles = screen.getByRole("button", { name: "Show Roles" });
  fireEvent.click(roles);
  fireEvent.click(open);
  await waitFor(() =>
    expect(document.activeElement).toHaveAttribute("data-plan-row", "current"),
  );
  expect(document.querySelector("[data-reading]")).toHaveAttribute(
    "data-reading",
    "steps",
  );
  fireEvent.click(screen.getByText("Return to priority"));
  await waitFor(() => expect(open).toHaveFocus());
  expect(roles).toHaveAttribute("aria-pressed", "true");
});
it("reviews only at-risk work from commitment checks, without losing a prior query", async () => {
  req.mockResolvedValueOnce({ ...actionPlan, blockers: ["plan"] });
  render(<DealsPanel {...props} />);
  const jump = await screen.findByRole("button", {
    name: /Review at-risk actions · 2/,
  });
  const list = screen.getByRole("list", { name: "Action details" });
  input("Search joint actions", "Approve");
  fireEvent.click(screen.getByRole("button", { name: "Show Outlook" }));
  fireEvent.click(jump);
  expect(list.children).toHaveLength(2);
  expect(list.firstChild).toHaveAttribute("data-plan-row", "current");
  await waitFor(() => expect(list.closest("article")).toHaveFocus());
  fireEvent.click(screen.getByText("Back to checks"));
  await waitFor(() => expect(jump).toHaveFocus());
  expect(screen.getByLabelText("Search joint actions")).toHaveValue("Approve");
  expect(document.querySelector("[data-reading]")).toHaveAttribute(
    "data-reading",
    "outlook",
  );
  expect(list.children).toHaveLength(1);
  expect(req).toHaveBeenCalledTimes(1);
});
it.each([true, false])(
  "shares only the same source AND author, preserving per-role notes (%s)",
  async (same) => {
    const names = [
      "sponsor",
      "economic",
      "technical",
      "procurement",
      "security",
      "legal",
    ];
    const seats = Object.fromEntries(
      names.map((name, i) => [
        name,
        {
          ...base,
          alias: "Client " + i,
          stance: "backing",
          note: "Private context " + i,
          owner: !same && i === 5 ? "Pat" : base.owner,
        },
      ]),
    );
    req.mockResolvedValueOnce({
      ...view,
      ledger: { seats },
      paths: Object.fromEntries(names.map((k) => [k, [k]])),
    });
    render(<DealsPanel {...props} />);
    await screen.findByText("Buying committee");
    expect(!!document.querySelector("[data-shared-source]")).toBe(same);
    for (let i = 0; i < 6; i++) {
      const details = document.querySelector(
        '[data-section="contact-' + names[i] + '"] details',
      )!;
      expect(details).toHaveTextContent("Private context " + i);
      expect(details).toHaveTextContent(seats[names[i]].owner);
      expect(details).toHaveTextContent("Clear acceptance criteria");
    }
  },
);

it("navigates chapters from either end while preserving a typed filter and visible focus", async () => {
  req.mockResolvedValueOnce(actionPlan);
  render(<DealsPanel {...props} />);
  const all = await screen.findByRole("button", { name: "Show All" });
  const roles = screen.getByRole("button", { name: "Show Roles" });
  const steps = screen.getByRole("button", { name: "Show Actions" });
  const outlook = screen.getByRole("button", { name: "Show Outlook" });
  input("Search joint actions", "Approve");
  all.focus();
  fireEvent.keyDown(all, { key: "End", metaKey: true });
  fireEvent.keyDown(all, { key: "ArrowLeft", isComposing: true });
  expect(all).toHaveFocus();
  fireEvent.keyDown(all, { key: "ArrowLeft" });
  expect(outlook).toHaveFocus();
  expect(all).toHaveAttribute("aria-pressed", "true");
  fireEvent.keyDown(outlook, { key: "Home" });
  expect(all).toHaveFocus();
  fireEvent.click(roles);
  const footer = screen.getByRole("navigation", { name: "Continue reading" });
  const jump = (title: string) => {
    const button = Array.from(footer.querySelectorAll("button")).find(
      (el) => el.textContent === title,
    );
    expect(button).toBeTruthy();
    fireEvent.click(button!);
  };
  jump("Actions");
  await waitFor(() => expect(steps).toHaveFocus());
  expect(steps).toHaveAttribute("aria-pressed", "true");
  expect(screen.getByLabelText("Search joint actions")).toHaveValue("Approve");
  jump("Outlook");
  await waitFor(() => expect(outlook).toHaveFocus());
  jump("All");
  await waitFor(() => expect(all).toHaveFocus());
  expect(footer).not.toBeInTheDocument();
  expect(req).toHaveBeenCalledTimes(1);
});
