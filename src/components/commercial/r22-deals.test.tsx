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
