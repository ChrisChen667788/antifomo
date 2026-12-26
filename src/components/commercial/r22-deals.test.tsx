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
      ledger: { steps: [step] },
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
  expect(screen.getByText("Record receipt")).toBeEnabled();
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
    await screen.findByRole("button", { name: /Roles to follow up/ }),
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
