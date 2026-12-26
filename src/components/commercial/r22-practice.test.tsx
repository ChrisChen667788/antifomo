import { afterEach, expect, it, vi } from "vitest";
import {
  cleanup,
  render,
  screen,
  fireEvent,
  waitFor,
  act,
} from "@testing-library/react";
import { commercialRequest, CommercialApiError } from "@/lib/api/commercial";
import { type TeamPanelProps } from "./r21-shared";
import { PracticePanel } from "./r22-practice";
import { DailyQueue } from "./r22-daily";
vi.mock("@/lib/api/commercial", async (original) => ({
  ...(await original<typeof import("@/lib/api/commercial")>()),
  commercialRequest: vi.fn(),
}));
const req = vi.mocked(commercialRequest);
const opportunity = {
  id: "opp",
  space_id: "s",
  stage: "lead",
  title: "Synthetic follow-up",
  next_action: "Ask sponsor",
} as TeamPanelProps["opportunity"];
const p: TeamPanelProps = {
  lang: "en",
  space: { space_id: "s", name: "Test", role: "owner" },
  userId: "A",
  persona: "sales",
  opportunity,
  token: "dummy",
  onExpired: vi.fn(),
  onForbidden: vi.fn(),
};
const zone = "Asia/Singapore";
const facts = {
  stage: "lead",
  state: "empty",
  handoff: "none",
  active_cases: 0,
  signed: false,
  paid: false,
  service: "none",
  reviews: [],
};
const sheet = {
  progress: facts,
  jobs: ["sales", "manager"],
  signal_version: 3,
  spans: [{ id: "r", text: "Sample excerpt only" }],
  revision: 2,
  basis: "test",
  patterns: { sales: { needs_revision: 1, no_change: 2, prevented_rework: 1 } },
  items: [],
};
const item = {
  id: "key",
  mine: false,
  job: "sales",
  author: "Trainee",
  at: "2026-12-20T08:00Z",
  before: facts,
  decision: "verify",
  expected: "verify",
  status: "waiting",
  can_review: true,
  quote: "Sample excerpt only",
  rationale: "Verify test criteria",
  round: 1,
};
const show = () => render(<PracticePanel {...p} zone={zone} next={vi.fn()} />);
const row = {
  id: "opp",
  rank: 0,
  basis: "basis",
  revision: 0,
  flags: ["lot_risk"],
  focus: "resume",
  tool: "bidroom",
  can_delay: false,
  counts: { review: 0, corrected: 0, approved: 0, checked: 0, changed: 0 },
};
afterEach(() => {
  cleanup();
  req.mockReset();
  vi.restoreAllMocks();
});
it("290/291 lists only current project ids and deep-links to blocked lot", async () => {
  req.mockResolvedValue({
    rows: [row, { ...row, id: "other" }],
    server_time: item.at,
  });
  const open = vi.fn();
  render(
    <DailyQueue {...p} open={open} zone={zone} projects={[opportunity]} />,
  );
  expect(await screen.findByText("Lot blocked")).toBeVisible();
  expect(screen.queryByText("Later 4h")).toBeNull();
  fireEvent.click(screen.getByText("Bid review →"));
  expect(open).toHaveBeenCalledWith("opp", "bidroom");
});
it("292 saves personal focus against the selected project revision", async () => {
  req
    .mockResolvedValueOnce({ rows: [row], server_time: item.at })
    .mockResolvedValueOnce(row)
    .mockResolvedValueOnce({
      rows: [{ ...row, focus: "pin" }],
      server_time: item.at,
    });
  render(
    <DailyQueue {...p} open={vi.fn()} zone={zone} projects={[opportunity]} />,
  );
  fireEvent.click(await screen.findByText("Pin"));
  expect(await screen.findByText("Reset")).toBeInTheDocument();
  expect(JSON.parse(String(req.mock.calls[1][2]?.body))).toMatchObject({
    basis: "basis",
    expected_revision: 0,
    action: "pin",
  });
});
it("295 carries the exact selected evidence and disposes of stale results", async () => {
  req
    .mockResolvedValueOnce(sheet)
    .mockRejectedValueOnce(new CommercialApiError(409, "stale"));
  show();
  fireEvent.click(await screen.findByText("Use selected excerpt"));
  fireEvent.change(screen.getByLabelText("Next step"), {
    target: { value: "verify" },
  });
  fireEvent.change(screen.getByLabelText(/Reason, owner/), {
    target: { value: "Follow up on Monday" },
  });
  fireEvent.click(screen.getByText("Submit decision"));
  await screen.findByRole("alert");
  expect(screen.queryByText("Sample excerpt only")).toBeNull();
  expect(JSON.parse(String(req.mock.calls[1][2]?.body))).toMatchObject({
    span_id: "r",
    quote: "Sample excerpt only",
    job: "sales",
    expected_revision: 2,
  });
});
it("296 presents role-limited feedback without copying other projects", async () => {
  req.mockResolvedValueOnce(sheet);
  show();
  fireEvent.click(await screen.findByText("Reviewed feedback from peers"));
  expect(screen.getByText(/Prior feedback requests revisions/)).toBeVisible();
});
it("297 protects an open manager draft from parallel submission", async () => {
  req.mockResolvedValueOnce({ ...sheet, items: [item] });
  show();
  fireEvent.change(await screen.findByLabelText("Review decision"), {
    target: { value: "scope" },
  });
  expect(screen.getByLabelText("Next step")).toBeDisabled();
  expect(screen.getByText("Withdraw entry")).toBeDisabled();
  expect(screen.getByText("Record review")).not.toBeDisabled();
});
it("300 late replies cannot restore excerpts after tab is hidden", async () => {
  let resolve!: (value: typeof sheet) => void;
  req.mockImplementationOnce(
    () =>
      new Promise((r) => {
        resolve = r;
      }),
  );
  show();
  await waitFor(() => expect(req).toHaveBeenCalled());
  vi.spyOn(document, "hidden", "get").mockReturnValue(true);
  await act(async () => {
    document.dispatchEvent(new Event("visibilitychange"));
    resolve(sheet);
  });
  expect(screen.queryByText("Sample excerpt only")).toBeNull();
});
